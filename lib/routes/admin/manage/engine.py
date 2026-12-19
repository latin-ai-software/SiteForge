import os
import json

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session

from ....netdefense.auth.identitas_auth import IdentitasAuthManager
from ....security import CSRFProtection, SecurityLogger
from ....site_engine.config import load_engine_config, save_engine_config
from ....site_engine.design import list_designs


admin_engine_bp = Blueprint("admin_engine", __name__, url_prefix="/admin/engine")

BASE_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.."))
auth = IdentitasAuthManager(BASE_PATH)


@admin_engine_bp.route("/", methods=["GET"])
@auth.require_admin
def engine_index():
    config = load_engine_config(current_app.root_path)
    designs = list_designs(current_app.root_path)
    return render_template(
        "admin/engine/index.html",
        active_design=config.get("active_design", "classic-2000s"),
        designs=[design.public_context() for design in designs],
        website_json=json.dumps(
            config.get("website", {}),
            indent=2,
            ensure_ascii=False,
        ),
    )


@admin_engine_bp.route("/", methods=["POST"])
@auth.require_admin
def save_engine():
    csrf_token = request.form.get("_csrf_token")
    if not csrf_token or not CSRFProtection.validate_token(csrf_token):
        SecurityLogger.log_unauthorized_access(
            session.get("user", "unknown"),
            "/admin/engine",
            request.remote_addr,
        )
        return jsonify({"success": False, "message": "Invalid security token"}), 403

    design_id = request.form.get("active_design", "").strip()
    raw_website = request.form.get("website_json", "{}").strip()
    try:
        website = json.loads(raw_website)
    except json.JSONDecodeError:
        return jsonify({
            "success": False,
            "message": "Website configuration is not valid JSON.",
        }), 400
    if not isinstance(website, dict):
        return jsonify({
            "success": False,
            "message": "Website configuration must be a JSON object.",
        }), 400

    current = load_engine_config(current_app.root_path)
    current["active_design"] = design_id
    current["website"] = website
    config = save_engine_config(current_app.root_path, current)
    if request.headers.get("Accept") == "application/json":
        return jsonify({"success": True, "config": config})
    return redirect("/admin/engine/")
