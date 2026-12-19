from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask

import lib.routes.admin.manage.engine as engine_module
from lib.routes.admin.manage.engine import admin_engine_bp


@pytest.fixture
def app(tmp_path):
    application = Flask(__name__)
    application.config["TESTING"] = True
    application.config["SECRET_KEY"] = "test"
    application.root_path = str(tmp_path)
    application.register_blueprint(admin_engine_bp)
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def test_engine_auth_uses_application_root():
    expected_root = str(Path(__file__).resolve().parents[1])
    assert engine_module.BASE_PATH == expected_root


def test_engine_index_renders_configuration(client):
    config = {"active_design": "classic-2000s"}
    designs = [{
        "id": "classic-2000s",
        "name": "Classic 2000s",
        "version": "1",
        "description": "Simple",
        "static_url": "/designs/classic-2000s/static",
    }]
    with patch(
        "lib.routes.admin.manage.engine.load_engine_config",
        return_value=config,
    ), patch(
        "lib.routes.admin.manage.engine.list_designs",
        return_value=[type("Design", (), {
            "public_context": lambda self: designs[0],
        })()],
    ), patch(
        "lib.routes.admin.manage.engine.render_template",
        return_value="rendered",
    ), patch.object(
        engine_module.auth,
        "get_user_role",
        return_value="administrator",
    ):
        with client.session_transaction() as session:
            session["user"] = "admin"
        response = client.get("/admin/engine/")

    assert response.status_code == 200
    assert response.data == b"rendered"


def test_engine_save_returns_json(client):
    saved = {
        "active_design": "classic-2000s",
        "website": {"homepage_modules": ["posts"]},
        "setup_completed": True,
    }

    with patch(
        "lib.routes.admin.manage.engine.load_engine_config",
        return_value={"active_design": "classic-2000s"},
    ), patch(
        "lib.routes.admin.manage.engine.save_engine_config",
        return_value=saved,
    ) as save, patch(
        "lib.routes.admin.manage.engine.CSRFProtection.validate_token",
        return_value=True,
    ), patch.object(
        engine_module.auth,
        "get_user_role",
        return_value="administrator",
    ):
        with client.session_transaction() as session:
            session["user"] = "admin"
        response = client.post(
            "/admin/engine/",
            data={
                "_csrf_token": "token",
                "active_design": "classic-2000s",
                "website_json": '{"homepage_modules":["posts"]}',
            },
            headers={"Accept": "application/json"},
        )

    assert response.status_code == 200
    assert response.get_json()["config"] == saved
    save.assert_called_once()


def test_engine_save_rejects_invalid_website_json(client):
    with patch(
        "lib.routes.admin.manage.engine.CSRFProtection.validate_token",
        return_value=True,
    ), patch.object(
        engine_module.auth,
        "get_user_role",
        return_value="administrator",
    ):
        with client.session_transaction() as session:
            session["user"] = "admin"
        response = client.post(
            "/admin/engine/",
            data={
                "_csrf_token": "token",
                "active_design": "classic-2000s",
                "website_json": "{bad json",
            },
            headers={"Accept": "application/json"},
        )

    assert response.status_code == 400
    assert response.get_json()["success"] is False
