import logging
import os
import sys
import threading
import time
from pathlib import Path

import yaml
from flask import Flask, current_app
from jinja2 import ChoiceLoader, FileSystemLoader
from flask_translator import Translator
from werkzeug.middleware.proxy_fix import ProxyFix

from config import get_config
from lib.core import register_core_routes
from lib.data import modmail_models, notification_models
from lib.data.sophia_db import configure_document_store
from lib.plugins import load_plugins
from lib.routes.admin.help import admin_help_bp
from lib.routes.admin.manage.analytics.index import admin_analytics_bp
from lib.routes.admin.manage.api_docs.index import admin_api_docs_bp
from lib.routes.admin.manage.backup import backup_bp
from lib.routes.admin.manage.engine import admin_engine_bp
from lib.routes.admin.manage.media.index import admin_media_bp
from lib.routes.admin.manage.notifications.index import admin_notifications_bp
from lib.routes.admin.manage.posts.index import admin_posts_bp
from lib.routes.admin.manage.seo.index import admin_seo_bp
from lib.routes.admin.manage.settings.index import admin_settings_bp
from lib.routes.admin.manage.templates.index import admin_templates_bp
from lib.routes.admin.manage.theme_creator import theme_creator_bp
from lib.routes.admin.manage.users.index import admin_users_bp
from lib.routes.create.post.index import post_create_bp
from lib.routes.data.youtube import youtube_bp
from lib.routes.modmail import modmail_bp
from lib.routes.root.auth import auth_bp
from lib.routes.root.index import root_bp
from lib.routes.setup.index import setup_bp
from lib.site_engine.design import design_bp
from lib.security import RateLimiter, SecureConfig, add_security_headers
from lib.security.cluster_session import RedisSessionInterface
from lib.security.encrypted_files import init_encryption
from logging_config import setup_logging

ROOT_DIR = Path(__file__).resolve().parent.parent
VENDOR_DIR = ROOT_DIR / "vendor"
if VENDOR_DIR.is_dir() and str(VENDOR_DIR) not in sys.path:
    sys.path.insert(0, str(VENDOR_DIR))


def _is_pytest_running() -> bool:
    return (
        os.environ.get("PYTEST_CURRENT_TEST") is not None
        or "pytest" in sys.modules
        or os.environ.get("CI", "").lower() == "true"
    )


def _configure_cluster(application):
    if not application.config.get("LOAD_BALANCING_ENABLED"):
        return None

    import redis

    redis_url = application.config.get(
        "REDIS_URL",
        "redis://localhost:6379/0",
    )
    try:
        redis_client = redis.Redis.from_url(redis_url, decode_responses=True)
        redis_client.ping()
    except (redis.RedisError, ValueError) as exc:
        raise RuntimeError(
            "Load balancing mode requires a reachable Redis instance at "
            "REDIS_URL. Start Redis or disable LOAD_BALANCING_ENABLED."
        ) from exc

    namespace = application.config.get(
        "LOAD_BALANCING_NAMESPACE",
        "siteforge",
    )
    application.session_interface = RedisSessionInterface(
        redis_client=redis_client,
        prefix=f"{namespace}:session:",
        timeout=application.config.get("PERMANENT_SESSION_LIFETIME", 3600),
    )
    application.extensions["siteforge_cluster_redis"] = redis_client
    return redis_client


class UTF8Translator(Translator):
    def _get_file_data(self):
        language = self._language or current_app.config.get(
            "DEFAULT_LANG",
            "en",
        )
        translation_file = Path(current_app.root_path) / "translations" / (
            f"messages.{language}.yaml"
        )
        with translation_file.open(encoding="utf-8") as source:
            return yaml.safe_load(source)

    def translate(self, key: str, **kwargs):
        if self._language is None:
            self._language = self.app.config.get("DEFAULT_LANG", "en")
        return super().translate(key, **kwargs)


def _configure_translator(application):
    application.config["DEFAULT_LANG"] = "de"
    application.config["DEFAULT_MESSAGE"] = "Translation Error"
    application.config["TRANSLATIONS_PATH"] = "translations"
    translator = UTF8Translator()
    translator.init_app(application)
    translator._language = application.config.get("DEFAULT_LANG", "en")
    application.jinja_env.globals["t"] = translator.translate

    @application.context_processor
    def inject_translator():
        translator._language = (
            translator._language
            or application.config.get("DEFAULT_LANG", "en")
        )
        return {"t": translator.translate}

    application.extensions["siteforge_translator"] = translator


def _configure_proxy(application):
    is_testing_mode = bool(
        application.config.get("TESTING")
        or os.environ.get("PYTEST_CURRENT_TEST") is not None
        or os.environ.get("CI", "").lower() == "true"
    )
    trusted_proxy_ips = set() if is_testing_mode else {
        entry.strip()
        for entry in os.environ.get("TRUSTED_PROXY_IPS", "").split(",")
        if entry.strip()
    }
    application.wsgi_app = ProxyFix(
        application.wsgi_app,
        x_for=int(bool(trusted_proxy_ips)),
        x_proto=int(bool(trusted_proxy_ips)),
        x_host=int(bool(trusted_proxy_ips)),
        x_prefix=int(bool(trusted_proxy_ips)),
        x_port=int(bool(trusted_proxy_ips)),
    )

    def get_client_ip():
        from flask import request

        remote_ip = request.remote_addr or "unknown"
        if is_testing_mode:
            return remote_ip
        forwarded_for = request.headers.get("X-Forwarded-For", "").strip()
        if not forwarded_for or remote_ip not in trusted_proxy_ips:
            return remote_ip
        candidates = [
            entry.strip()
            for entry in forwarded_for.split(",")
            if entry.strip()
        ]
        return candidates[0] if candidates else remote_ip

    application.extensions["siteforge_get_client_ip"] = get_client_ip
    return get_client_ip


def _configure_rate_limiter(application, base_path, cluster_redis_client):
    if application.config.get("TESTING"):
        test_limits = os.path.join(base_path, "data", "rate_limits_testing.json")
        test_lockouts = os.path.join(base_path, "data", "lockouts_testing.json")
        for path in (test_limits, test_lockouts):
            Path(path).unlink(missing_ok=True)
        return RateLimiter(
            base_path,
            redis_url=application.config.get("REDIS_URL"),
            load_balancing_enabled=application.config.get(
                "LOAD_BALANCING_ENABLED",
                False,
            ),
            namespace=application.config.get(
                "LOAD_BALANCING_NAMESPACE",
                "siteforge",
            ),
            redis_client=cluster_redis_client,
            limits_file=test_limits,
            lockouts_file=test_lockouts,
        )

    return RateLimiter(
        base_path,
        redis_url=application.config.get("REDIS_URL"),
        load_balancing_enabled=application.config.get(
            "LOAD_BALANCING_ENABLED",
            False,
        ),
        namespace=application.config.get(
            "LOAD_BALANCING_NAMESPACE",
            "siteforge",
        ),
        redis_client=cluster_redis_client,
    )


def _register_blueprints(application):
    blueprints = (
        setup_bp,
        design_bp,
        post_create_bp,
        root_bp,
        admin_templates_bp,
        admin_posts_bp,
        admin_users_bp,
        admin_settings_bp,
        admin_media_bp,
        admin_help_bp,
        auth_bp,
        admin_analytics_bp,
        admin_notifications_bp,
        admin_seo_bp,
        admin_api_docs_bp,
        backup_bp,
        admin_engine_bp,
        youtube_bp,
        modmail_bp,
        theme_creator_bp,
    )
    for blueprint in blueprints:
        application.register_blueprint(blueprint)


def _start_background_services(application, rate_limiter):
    if _is_pytest_running():
        return

    logger = logging.getLogger(__name__)

    def cleanup_rate_limits():
        while True:
            time.sleep(3600)
            try:
                rate_limiter.cleanup_old_data()
            except Exception:
                logger.exception("Rate-limit cleanup failed.")

    cleanup_thread = threading.Thread(
        target=cleanup_rate_limits,
        daemon=True,
        name="siteforge-rate-limit-cleanup",
    )
    cleanup_thread.start()

    from updater.update_loop import start_update_loop

    start_update_loop()


def create_app(config_name=None):
    application = Flask("siteforge", root_path=str(ROOT_DIR))
    application.jinja_loader = ChoiceLoader([
        application.jinja_loader,
        FileSystemLoader(str(ROOT_DIR / "designs")),
    ])
    application.config["JSON_AS_ASCII"] = False
    application.config["DEFAULT_LANG"] = "de"
    application.jinja_env.enable_async = False

    base_path = str(ROOT_DIR)
    application.config.update(SecureConfig.get_config(base_path))
    application.config.from_object(get_config(config_name))
    application.extensions["siteforge_base_path"] = base_path

    _configure_translator(application)
    cluster_redis_client = _configure_cluster(application)
    get_client_ip = _configure_proxy(application)

    init_encryption(base_path)
    configure_document_store(
        base_path,
        testing=application.config.get("TESTING", False),
    )
    add_security_headers(application)
    setup_logging(application)

    rate_limiter = _configure_rate_limiter(
        application,
        base_path,
        cluster_redis_client,
    )
    application.extensions["siteforge_rate_limiter"] = rate_limiter

    _register_blueprints(application)
    plugin_registry = load_plugins(application)
    register_core_routes(
        application,
        base_path,
        rate_limiter,
        get_client_ip,
        cluster_redis_client,
        plugin_registry,
    )
    _start_background_services(application, rate_limiter)
    return application


app = create_app()
