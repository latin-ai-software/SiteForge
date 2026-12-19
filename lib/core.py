import json
import os
from datetime import datetime

import redis
from flask import (
    Response,
    abort,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

from lib.data.settings import get_theme
from lib.site_engine.config import load_engine_config
from lib.site_engine.design import load_design
from lib.data.sophia_db import (
    SophiaDBUnavailableError,
    load_json_document,
    save_json_document,
)
from lib.netdefense.auth.identitas_auth import IdentitasAuthManager
from lib.routes.setup.index import is_setup_completed
from lib.security import CSRFProtection
from lib.site_engine.config import load_engine_config
from lib.site_engine.design import design_admin_stylesheet_url


def register_core_routes(
    application,
    base_path,
    rate_limiter,
    get_client_ip,
    cluster_redis_client,
    plugin_registry,
):
    @application.route("/health")
    def health_check():
        if cluster_redis_client is not None:
            try:
                cluster_redis_client.ping()
            except redis.RedisError:
                return {"status": "unhealthy", "dependency": "redis"}, 503
        return {"status": "healthy"}, 200

    @application.route("/consent/analytics", methods=["POST"])
    def analytics_consent():
        data = request.get_json(silent=True)
        if data and data.get("consent"):
            session["analytics_consent"] = True
        response = make_response(jsonify({"status": "ok"}))
        if data and data.get("consent"):
            response.set_cookie(
                "analytics_consent",
                "true",
                max_age=365 * 24 * 60 * 60,
            )
        return response

    @application.route("/data/uploads/<filename>")
    def uploaded_file(filename):
        if "user" not in session:
            abort(403)

        auth_manager = IdentitasAuthManager(base_path)
        if auth_manager.get_user_role(session["user"]) != "administrator":
            abort(403)

        uploads_directory = os.path.join(base_path, "data", "uploads")
        return send_from_directory(uploads_directory, filename)

    @application.route("/uploads/<filename>")
    def uploaded_file_legacy(filename):
        uploads_directory = os.path.join(base_path, "data", "uploads")
        return send_from_directory(uploads_directory, filename)

    @application.route("/favicon.ico")
    def favicon():
        settings_file = os.path.join(base_path, "data", "settings.json")
        settings = load_json_document(settings_file, {})
        favicon_filename = settings.get("favicon_filename")
        if favicon_filename:
            uploads_directory = os.path.join(base_path, "data", "uploads")
            return send_from_directory(uploads_directory, favicon_filename)

        fallback_path = os.path.join(application.static_folder, "favicon.ico")
        if os.path.isfile(fallback_path):
            return send_from_directory(application.static_folder, "favicon.ico")
        return "", 404

    @application.template_filter("datetimeformat")
    def datetimeformat(value):
        if not value:
            return "Unbekannt"
        return datetime.fromtimestamp(value).strftime("%d.%m.%Y, %H:%M")

    @application.route("/robots.txt")
    def robots_txt():
        settings_file = os.path.join(base_path, "data", "settings.json")
        settings = load_json_document(settings_file, {})
        if not settings.get("allow_robot_indexing", False):
            return Response("User-agent: *\nDisallow: /\n", mimetype="text/plain")

        agents = [
            line.strip()
            for line in settings.get("robot_user_agents", "").splitlines()
            if line.strip()
        ] or ["*"]
        body = "\n".join(
            [*(f"User-agent: {agent}" for agent in agents), "Allow: /", ""]
        )
        return Response(body, mimetype="text/plain")

    @application.before_request
    def check_setup_required():
        allowed_paths = (
            "/setup",
            "/static",
            "/uploads",
            "/health",
            "/favicon.ico",
            "/robots.txt",
        )
        if request.path.startswith(allowed_paths):
            return None
        if not is_setup_completed(base_path):
            return redirect(url_for("setup.setup_page"))
        return None

    @application.before_request
    def check_rate_limits():
        ip = get_client_ip()
        if rate_limiter.is_rate_limited(f"ip_{ip}"):
            application.logger.warning(
                "Rate limit exceeded for IP %s on %s.",
                ip,
                request.path,
            )
            abort(429)
        return None

    @application.before_request
    def track_visitor():
        excluded_paths = (
            "/admin",
            "/static",
            "/uploads",
            "/consent",
            "/health",
        )
        if request.path.startswith(excluded_paths):
            return None

        settings_file = os.path.join(base_path, "data", "settings.json")
        settings = load_json_document(settings_file, {})
        if not settings.get("enable_analytics", False):
            return None
        if not (
            settings.get("require_cookie_consent", False)
            or settings.get("enable_analytics", False)
        ):
            return None

        has_consent = (
            session.get("analytics_consent", False)
            or request.cookies.get("analytics_consent") == "true"
        )
        if not has_consent:
            return None

        analytics_file = os.path.join(base_path, "data", "analytics.json")
        analytics = load_json_document(analytics_file, {"visitors": []})
        analytics.setdefault("visitors", [])
        analytics["visitors"].append(
            {
                "timestamp": datetime.now().isoformat(),
                "ip": get_client_ip(),
                "user_agent": request.headers.get("User-Agent", ""),
                "path": request.path,
                "method": request.method,
            }
        )
        analytics["visitors"] = analytics["visitors"][-10000:]
        save_json_document(analytics_file, analytics)
        return None

    @application.context_processor
    def inject_template_context():
        engine_config = load_engine_config(base_path)
        active_design = engine_config.get("active_design", "classic-2000s")
        try:
            design = load_design(base_path, active_design)
            design_public_css = (
                f"{design.public_context()['static_url']}/style.css"
            )
        except Exception:
            design_public_css = (
                f"/designs/{active_design}/static/style.css"
            )
        return {
            "active_theme": get_theme(),
            "csrf_token": CSRFProtection.generate_token,
            "active_design": active_design,
            "design_public_css": design_public_css,
            "design_admin_css": design_admin_stylesheet_url(
                base_path,
                active_design,
            ),
        }

    @application.context_processor
    def inject_plugin_check():
        from lib.data.notification_manager import NotificationManager

        notification_count = 0
        try:
            if "user" in session:
                auth = IdentitasAuthManager(base_path)
                if auth.get_user_role(session["user"]) == "administrator":
                    notification_manager = NotificationManager(base_path)
                    notification_count = notification_manager.get_unread_count()
        except Exception:
            application.logger.warning(
                "Notification context is unavailable.",
                exc_info=True,
            )

        return {
            "is_plugin_loaded": plugin_registry.is_loaded,
            "is_plugin_available": plugin_registry.is_available,
            "notification_unread_count": notification_count,
        }

    @application.context_processor
    def inject_build_info():
        build_info_path = os.path.join(base_path, "data", "build_info.json")
        try:
            with open(build_info_path, encoding="utf-8") as build_info_file:
                return {"build_info": json.load(build_info_file)}
        except FileNotFoundError:
            return {"build_info": None}
        except (OSError, json.JSONDecodeError):
            application.logger.warning(
                "Build information could not be read.",
                exc_info=True,
            )
            return {"build_info": None}

    @application.errorhandler(429)
    def rate_limit_error(_error):
        return (
            render_template(
                "error.html",
                error_code=429,
                error_message="Too many requests. Please try again later.",
            ),
            429,
        )

    @application.errorhandler(403)
    def forbidden_error(_error):
        return (
            render_template(
                "error.html",
                error_code=403,
                error_message="Access denied.",
            ),
            403,
        )

    @application.errorhandler(404)
    def not_found_error(_error):
        return (
            render_template(
                "error.html",
                error_code=404,
                error_message="Page not found.",
            ),
            404,
        )

    @application.errorhandler(500)
    def server_error(error):
        original_exception = getattr(error, "original_exception", None)
        if cluster_redis_client is not None and isinstance(
            original_exception,
            redis.RedisError,
        ):
            return (
                Response(
                    "Shared cluster storage is temporarily unavailable.",
                    status=503,
                    mimetype="text/plain",
                )
            )
        return (
            render_template(
                "error.html",
                error_code=500,
                error_message="Internal server error.",
            ),
            500,
        )

    @application.errorhandler(SophiaDBUnavailableError)
    def storage_unavailable(_error):
        return (
            render_template(
                "error.html",
                error_code=503,
                error_message=(
                    "Application storage is temporarily unavailable. "
                    "Please try again later."
                ),
            ),
            503,
        )
