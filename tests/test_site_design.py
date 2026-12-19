import json
from pathlib import Path

import pytest
from flask import Flask
from jinja2 import ChoiceLoader, FileSystemLoader

from lib.site_engine.design import (
    DEFAULT_DESIGN_ID,
    DesignError,
    build_public_context,
    design_bp,
    design_admin_stylesheet_url,
    list_designs,
    load_design,
    save_active_design,
)


def test_builtin_classic_design_manifest_is_valid():
    root = Path(__file__).resolve().parents[1]
    design = load_design(str(root), DEFAULT_DESIGN_ID)

    assert design.id == DEFAULT_DESIGN_ID
    assert design.template_path("home") == (
        "classic-2000s/templates/home.html"
    )
    assert design.public_context()["admin_stylesheet"] == "admin.css"
    assert design.template_path("profile") == (
        "classic-2000s/templates/profile.html"
    )
    assert design.template_path("post") == (
        "classic-2000s/templates/post.html"
    )


def test_newspaper_design_manifest_uses_custom_paths():
    root = Path(__file__).resolve().parents[1]
    design = load_design(str(root), "newspaper")

    assert design.template_path("home") == (
        "newspaper/pages/front-page.html"
    )
    assert design.template_path("search") == (
        "newspaper/pages/results.html"
    )
    assert design.static_directory == "assets"
    assert design.admin_stylesheet == "cms.css"
    assert design.template_path("post") == "newspaper/pages/post.html"
    assert design_admin_stylesheet_url(str(root), "newspaper") == (
        "/designs/newspaper/static/cms.css"
    )


def test_load_design_rejects_unknown_or_unsafe_id(tmp_path):
    with pytest.raises(DesignError, match="Invalid design id"):
        load_design(str(tmp_path), "../outside")

    with pytest.raises(DesignError, match="has no design.json"):
        load_design(str(tmp_path), "missing")


def test_load_design_rejects_missing_template(tmp_path):
    design_root = tmp_path / "designs" / "broken"
    design_root.mkdir(parents=True)
    (design_root / "design.json").write_text(
        json.dumps({
            "id": "broken",
            "name": "Broken",
            "version": "1",
            "templates": {"home": "templates/missing.html"},
            "static_directory": "static",
            "admin_stylesheet": "admin.css",
            "variables": {},
        }),
        encoding="utf-8",
    )
    (design_root / "static").mkdir()
    (design_root / "static" / "admin.css").write_text(
        "body{}",
        encoding="utf-8",
    )

    with pytest.raises(DesignError, match="template"):
        load_design(str(tmp_path), "broken")


def test_load_design_requires_manifest_admin_stylesheet(tmp_path):
    design_root = tmp_path / "designs" / "broken-admin"
    (design_root / "templates").mkdir(parents=True)
    (design_root / "static").mkdir()
    (design_root / "design.json").write_text(
        json.dumps({
            "id": "broken-admin",
            "name": "Broken admin",
            "version": "1",
            "templates": {"home": "templates/home.html"},
            "static_directory": "static",
            "variables": {},
        }),
        encoding="utf-8",
    )
    (design_root / "templates" / "home.html").write_text(
        "home",
        encoding="utf-8",
    )

    with pytest.raises(DesignError, match="manifest has invalid fields"):
        load_design(str(tmp_path), "broken-admin")


def test_list_designs_and_save_active_design(tmp_path):
    root = Path(__file__).resolve().parents[1]
    designs = list_designs(str(root))
    assert [design.id for design in designs] == [
        DEFAULT_DESIGN_ID,
        "newspaper",
        "terminal",
    ]
    assert {
        design.id: design.public_context()["admin_stylesheet"]
        for design in designs
    } == {
        "classic-2000s": "admin.css",
        "newspaper": "cms.css",
        "terminal": "admin.css",
    }

    with pytest.MonkeyPatch.context() as monkeypatch:
        saved = {}

        def fake_load(base_path):
            return {"active_design": "old", "setup_completed": True}

        def fake_save(base_path, values):
            saved.update(values)
            return values

        monkeypatch.setattr(
            "lib.site_engine.design.load_engine_config",
            fake_load,
        )
        monkeypatch.setattr(
            "lib.site_engine.design.save_engine_config",
            fake_save,
        )
        result = save_active_design(str(root), DEFAULT_DESIGN_ID)

    assert result["active_design"] == DEFAULT_DESIGN_ID
    assert saved["active_design"] == DEFAULT_DESIGN_ID


def test_public_context_contains_only_page_contract():
    settings = {
        "site_title": "Example",
        "site_description": "Description",
        "site_language": "en",
        "newsletter_enabled": True,
    }
    context = build_public_context(
        settings,
        [{"slug": "post"}],
        ["news"],
        design_id=DEFAULT_DESIGN_ID,
        user="admin",
        is_admin=True,
    )

    assert context["site"]["title"] == "Example"
    assert context["page"]["kind"] == "home"
    assert context["posts"] == [{"slug": "post"}]
    assert context["modules"]["newsletter"] is True
    assert context["user"] == {"name": "admin", "is_admin": True}
    assert "settings" not in context


def test_public_context_supports_profile_and_search_pages():
    profile = {
        "email": "test@example.com",
        "role": "administrator",
        "activities": [],
        "allow_password_change": True,
    }
    profile_context = build_public_context(
        {"site_title": "Example"},
        [],
        [],
        design_id=DEFAULT_DESIGN_ID,
        page_kind="profile",
        profile=profile,
    )
    search_context = build_public_context(
        {"site_title": "Example"},
        [{"title": "Result"}],
        [],
        design_id=DEFAULT_DESIGN_ID,
        page_kind="search",
        query="result",
    )

    assert profile_context["page"]["kind"] == "profile"
    assert profile_context["profile"]["email"] == "test@example.com"
    assert search_context["page"]["kind"] == "search"
    assert search_context["page"]["query"] == "result"
    assert search_context["posts"][0]["title"] == "Result"


def test_public_context_uses_custom_navigation_and_module_order():
    settings = {
        "site_title": "Example",
        "website": {
            "navigation": [
                {"label": "Home", "url": "/"},
                {"label": "About", "url": "/page/about"},
            ],
            "homepage_modules": ["posts", "search"],
            "features": {
                "search": True,
                "profile": False,
                "registration": False,
                "comments": True,
                "newsletter": False,
            },
            "seo": {"robots": "*", "sitemap": True},
            "analytics": {"provider": "builtin", "tracking_id": ""},
            "metadata": {},
            "footer_text": "",
        },
    }
    context = build_public_context(
        settings,
        [],
        [],
        design_id=DEFAULT_DESIGN_ID,
    )

    assert context["navigation"][1]["label"] == "About"
    assert context["modules"]["order"] == ["posts", "search"]
    assert context["modules"]["search"] is True
    assert context["website"]["features"]["profile"] is False


def test_terminal_design_handles_special_custom_context():
    root = Path(__file__).resolve().parents[1]
    app = Flask(__name__)
    app.root_path = str(root)
    app.jinja_env.globals["t"] = lambda key: key
    app.jinja_loader = ChoiceLoader([
        app.jinja_loader,
        FileSystemLoader(str(root / "designs")),
    ])

    context = build_public_context(
        {
            "site_title": "Special Site",
            "site_description": "A nonstandard request",
            "website": {
                "navigation": [
                    {"label": "Index", "url": "/"},
                    {"label": "Secret Lab", "url": "/page/lab"},
                ],
                "homepage_modules": ["posts", "search", "newsletter"],
                "features": {
                    "search": True,
                    "profile": False,
                    "registration": False,
                    "comments": True,
                    "newsletter": True,
                },
                "seo": {"robots": "NoBot", "sitemap": False},
                "analytics": {"provider": "google", "tracking_id": "G-SPECIAL"},
                "metadata": {"og:type": "article"},
                "footer_text": "Special footer",
            },
        },
        [{"slug": "special", "title": "Special post",
          "author": "User", "created_at": "2026-01-01",
          "content": "Special content", "categories": [], "tags": []}],
        [],
        design_id="terminal",
    )

    with app.test_request_context("/"):
        from lib.site_engine.design import render_design_page

        html = render_design_page("terminal", "home", context)

    assert "Special Site" in html
    assert "Secret Lab" in html
    assert "Special post" in html
    assert "Special footer" in html
    assert 'property="og:type"' in html
    assert "/designs/terminal/static/style.css" in html


def test_newspaper_design_handles_manifest_custom_paths():
    root = Path(__file__).resolve().parents[1]
    app = Flask(__name__)
    app.root_path = str(root)
    app.jinja_env.globals["t"] = lambda key: key
    app.jinja_loader = ChoiceLoader([
        app.jinja_loader,
        FileSystemLoader(str(root / "designs")),
    ])

    context = build_public_context(
        {
            "site_title": "The Daily Example",
            "site_description": "A newspaper-shaped request",
            "website": {
                "navigation": [
                    {"label": "Front Page", "url": "/"},
                    {"label": "Archive", "url": "/archive"},
                ],
                "homepage_modules": ["posts", "search"],
                "features": {
                    "search": True,
                    "profile": True,
                    "registration": True,
                    "comments": True,
                    "newsletter": False,
                },
                "seo": {"robots": "*", "sitemap": True},
                "analytics": {"provider": "builtin", "tracking_id": ""},
                "metadata": {"og:type": "article"},
                "footer_text": "The Daily Example",
            },
        },
        [{"slug": "front-story", "title": "Front Story",
          "author": "Reporter", "created_at": "2026-01-01",
          "content": "Newspaper content", "categories": [], "tags": []}],
        [],
        design_id="newspaper",
    )

    with app.test_request_context("/"):
        from lib.site_engine.design import render_design_page

        html = render_design_page("newspaper", "home", context)

    assert "The Daily Example" in html
    assert "Front Story" in html
    assert "Archive" in html
    assert 'property="og:type"' in html
    assert "/designs/newspaper/static/style.css" in html


def test_classic_design_renders_with_public_context(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = Flask(__name__)
    app.root_path = str(root)
    app.jinja_env.globals["t"] = lambda key: key
    app.jinja_loader = ChoiceLoader([
        app.jinja_loader,
        FileSystemLoader(str(root / "designs")),
    ])

    context = build_public_context(
        {"site_title": "Example", "site_description": "Description"},
        [],
        [],
        design_id=DEFAULT_DESIGN_ID,
    )

    with app.test_request_context("/"):
        from lib.site_engine.design import render_design_page

        html = render_design_page(DEFAULT_DESIGN_ID, "home", context)

    assert "Example" in html
    assert "/designs/classic-2000s/static/style.css" in html
    assert "class=\"page\"" in html


def test_classic_design_renders_profile_and_search():
    root = Path(__file__).resolve().parents[1]
    app = Flask(__name__)
    app.root_path = str(root)
    app.jinja_env.globals["t"] = lambda key: key
    app.jinja_loader = ChoiceLoader([
        app.jinja_loader,
        FileSystemLoader(str(root / "designs")),
    ])

    profile_context = build_public_context(
        {"site_title": "Example"},
        [],
        [],
        design_id=DEFAULT_DESIGN_ID,
        page_kind="profile",
        profile={
            "email": "test@example.com",
            "role": "administrator",
            "activities": [],
            "allow_password_change": True,
        },
    )
    search_context = build_public_context(
        {"site_title": "Example"},
        [{"slug": "result", "title": "Result", "author": "Author",
          "created_at": "2026-01-01", "categories": [], "tags": []}],
        [],
        design_id=DEFAULT_DESIGN_ID,
        page_kind="search",
        query="result",
    )

    with app.test_request_context("/"):
        from lib.site_engine.design import render_design_page

        profile_html = render_design_page(
            DEFAULT_DESIGN_ID,
            "profile",
            profile_context,
        )
        search_html = render_design_page(
            DEFAULT_DESIGN_ID,
            "search",
            search_context,
        )

    assert "test@example.com" in profile_html
    assert "Result" in search_html
    assert "class=\"page\"" in profile_html
    assert "class=\"page\"" in search_html


def test_design_static_route_is_scoped_to_manifest(tmp_path):
    design_root = tmp_path / "designs" / "test-design"
    (design_root / "templates").mkdir(parents=True)
    (design_root / "static").mkdir()
    (design_root / "design.json").write_text(
        json.dumps({
            "id": "test-design",
            "name": "Test",
            "version": "1",
            "templates": {"home": "templates/home.html"},
            "static_directory": "static",
            "admin_stylesheet": "admin.css",
            "variables": {},
        }),
        encoding="utf-8",
    )
    (design_root / "templates" / "home.html").write_text(
        "home",
        encoding="utf-8",
    )
    (design_root / "static" / "style.css").write_text(
        "body{}",
        encoding="utf-8",
    )
    (design_root / "static" / "admin.css").write_text(
        "body{}",
        encoding="utf-8",
    )

    app = Flask(__name__)
    app.root_path = str(tmp_path)
    app.register_blueprint(design_bp)

    response = app.test_client().get(
        "/designs/test-design/static/style.css"
    )
    assert response.status_code == 200
    assert response.data == b"body{}"
