from pathlib import Path
from unittest.mock import patch

from lib.site_engine.config import (
    load_engine_config,
    normalize_engine_config,
    save_engine_config,
)


def test_normalize_engine_config_applies_defaults_and_types():
    config = normalize_engine_config({
        "site_title": "  Example  ",
        "theme_preset": "modern",
        "accent_color": "invalid",
        "posts_per_page": "250",
        "allow_registration": "on",
    })

    assert config["site_title"] == "Example"
    assert config["active_design"] == "classic-2000s"
    assert "theme_preset" not in config
    assert "accent_color" not in config
    assert config["posts_per_page"] == 100
    assert config["allow_registration"] is True
    assert config["website"]["homepage_modules"] == [
        "index_text",
        "search",
        "categories",
        "posts",
        "newsletter",
    ]


def test_normalize_website_config_accepts_engine_customization():
    config = normalize_engine_config({
        "website": {
            "navigation": [
                {"label": "Home", "url": "/"},
                {"label": "About", "url": "/page/about"},
            ],
            "homepage_modules": ["search", "posts"],
            "features": {
                "search": True,
                "profile": False,
                "registration": False,
                "comments": True,
                "newsletter": True,
            },
            "seo": {"robots": "Googlebot", "sitemap": False},
            "analytics": {"provider": "google", "tracking_id": "G-TEST"},
            "metadata": {"og:type": "website"},
            "footer_text": "Example footer",
        },
    })

    assert config["website"]["navigation"][1]["url"] == "/page/about"
    assert config["website"]["homepage_modules"] == ["search", "posts"]
    assert config["website"]["features"]["profile"] is False
    assert config["website"]["seo"]["robots"] == "Googlebot"
    assert config["website"]["analytics"]["tracking_id"] == "G-TEST"
    assert config["website"]["metadata"]["og:type"] == "website"


def test_load_engine_config_migrates_legacy_settings(tmp_path):
    settings = {
        "site_title": "Legacy Site",
        "setup_completed": True,
        "embed_favicon_in_html": False,
        "slideshow_enabled": True,
    }

    with patch(
        "lib.site_engine.config.load_json_document",
        side_effect=[None, settings],
    ):
        config = load_engine_config(str(tmp_path))

    assert config["site_title"] == "Legacy Site"
    assert config["setup_completed"] is True
    assert "show_logo" not in config
    assert "header_style" not in config


def test_load_engine_config_recovers_from_wrapped_malformed_json(tmp_path):
    with patch(
        "lib.site_engine.config.load_json_document",
        side_effect=RuntimeError("Malformed JSON"),
    ):
        config = load_engine_config(str(tmp_path))

    assert config["site_title"] == "My Website"
    assert config["active_design"] == "classic-2000s"


def test_save_engine_config_writes_documents(tmp_path):
    saved = []

    def save_document(path, value):
        saved.append((Path(path).name, value))

    with patch(
        "lib.site_engine.config.load_json_document",
        return_value={"site_title": "Old title"},
    ), patch(
        "lib.site_engine.config.save_json_document",
        side_effect=save_document,
    ):
        config = save_engine_config(str(tmp_path), {
            "site_title": "Configured Site",
            "accent_color": "#123456",
            "theme_preset": "editorial",
        })

    assert [name for name, _ in saved] == ["site_engine.json", "settings.json"]
    assert config["site_title"] == "Configured Site"
