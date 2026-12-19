import json
import os
import re

from lib.data.sophia_db import load_json_document, save_json_document


ENGINE_DEFAULTS = {
    "schema_version": 1,
    "setup_completed": False,
    "site_title": "My Website",
    "site_description": "A website built with SiteForge.",
    "site_keywords": "",
    "site_language": "de",
    "active_design": "classic-2000s",
    "domain": "",
    "posts_per_page": 10,
    "allow_registration": True,
    "require_comment_approval": True,
    "newsletter_enabled": False,
    "youtube_channel_id": "",
    "require_cookie_consent": True,
    "cookie_consent_message": "<p>Please accept cookies to use this site.</p>",
    "enable_analytics": False,
    "analytics_provider": "builtin",
    "analytics_tracking_id": "",
    "allow_robot_indexing": False,
    "robot_user_agents": "*",
    "show_social_links": False,
    "twitter_handle": "",
    "facebook_page": "",
    "site_rating": "G",
    "age_restriction_enabled": False,
    "website": {
        "navigation": [],
        "homepage_modules": [
            "index_text",
            "search",
            "categories",
            "posts",
            "newsletter",
        ],
        "features": {
            "search": True,
            "profile": True,
            "registration": True,
            "comments": True,
            "newsletter": False,
        },
        "seo": {
            "robots": "*",
            "sitemap": True,
        },
        "analytics": {
            "provider": "builtin",
            "tracking_id": "",
        },
        "metadata": {},
        "footer_text": "",
    },
}


LEGACY_VISUAL_KEYS = {
    "site_preset",
    "theme_preset",
    "accent_color",
    "header_style",
    "show_logo",
    "header_background_enabled",
    "slideshow_enabled",
    "slideshow_interval",
    "slideshow_header",
    "slideshow_subtitle",
    "slideshow_images",
    "slideshow_background_image",
    "homepage_layout",
    "show_categories",
    "show_tags",
    "embed_favicon_in_html",
    "favicon_filename",
    "favicon_original_name",
    "header_background_filename",
    "header_background_original_name",
}


def engine_config_path(base_path):
    return os.path.join(base_path, "data", "site_engine.json")


def settings_path(base_path):
    return os.path.join(base_path, "data", "settings.json")


def engine_config_defaults():
    return ENGINE_DEFAULTS.copy()


def load_engine_config(base_path):
    config_file = engine_config_path(base_path)
    try:
        config = load_json_document(config_file, None)
    except (json.JSONDecodeError, RuntimeError):
        config = None
    legacy_config = not isinstance(config, dict)
    if legacy_config:
        try:
            config = load_json_document(settings_path(base_path), {})
        except (json.JSONDecodeError, RuntimeError):
            config = {}
    if not isinstance(config, dict):
        config = {}
    defaults = engine_config_defaults()
    defaults.update(config)
    return normalize_engine_config(defaults)


def normalize_engine_config(values):
    normalized = engine_config_defaults()
    if isinstance(values, dict):
        normalized.update(values)

    normalized["schema_version"] = 1
    normalized["setup_completed"] = bool(normalized.get("setup_completed", False))
    normalized["site_title"] = str(normalized.get("site_title") or "My Website").strip()
    normalized["site_description"] = str(normalized.get("site_description") or "").strip()
    normalized["site_keywords"] = str(normalized.get("site_keywords") or "").strip()
    normalized["site_language"] = _choice(
        normalized.get("site_language"), ["de", "en", "fr", "es", "it", "pt", "nl", "ru", "ja", "zh"], "de"
    )
    normalized["active_design"] = _design_id(
        normalized.get("active_design")
    )
    normalized["domain"] = str(normalized.get("domain") or "").strip()
    normalized["analytics_provider"] = _choice(
        normalized.get("analytics_provider"), ["builtin", "google"], "builtin"
    )
    normalized["site_rating"] = _choice(
        normalized.get("site_rating"), ["G", "PG-13", "R", "18+"], "G"
    )

    for key in (
        "allow_registration",
        "require_comment_approval", "newsletter_enabled",
        "require_cookie_consent", "enable_analytics",
        "allow_robot_indexing", "show_social_links",
        "age_restriction_enabled",
    ):
        normalized[key] = _bool(normalized.get(key))

    normalized["posts_per_page"] = _integer(
        normalized.get("posts_per_page"),
        ENGINE_DEFAULTS["posts_per_page"],
        1,
        100,
    )

    normalized["website"] = normalize_website_config(
        normalized.get("website")
    )

    for key in (
        "cookie_consent_message", "analytics_tracking_id",
        "robot_user_agents", "twitter_handle", "facebook_page",
        "youtube_channel_id",
    ):
        normalized[key] = str(normalized.get(key) or "").strip()

    for key in LEGACY_VISUAL_KEYS:
        normalized.pop(key, None)

    return normalized


def normalize_website_config(values):
    defaults = ENGINE_DEFAULTS["website"].copy()
    if not isinstance(values, dict):
        return defaults

    normalized = defaults.copy()
    normalized.update(values)

    navigation = normalized.get("navigation")
    if not isinstance(navigation, list):
        navigation = []
    normalized["navigation"] = [
        item
        for item in navigation
        if isinstance(item, dict)
        and isinstance(item.get("label"), str)
        and isinstance(item.get("url"), str)
    ]

    modules = normalized.get("homepage_modules")
    allowed_modules = {
        "index_text",
        "search",
        "categories",
        "posts",
        "newsletter",
    }
    if not isinstance(modules, list):
        modules = defaults["homepage_modules"]
    normalized["homepage_modules"] = [
        module
        for module in modules
        if isinstance(module, str) and module in allowed_modules
    ]

    features = normalized.get("features")
    if not isinstance(features, dict):
        features = {}
    normalized["features"] = {
        key: _bool(features.get(key, defaults["features"].get(key, False)))
        for key in ("search", "profile", "registration", "comments", "newsletter")
    }

    seo = normalized.get("seo")
    if not isinstance(seo, dict):
        seo = {}
    normalized["seo"] = {
        "robots": str(seo.get("robots") or "*").strip(),
        "sitemap": _bool(seo.get("sitemap", True)),
    }

    analytics = normalized.get("analytics")
    if not isinstance(analytics, dict):
        analytics = {}
    normalized["analytics"] = {
        "provider": _choice(
            analytics.get("provider"),
            ["builtin", "google"],
            "builtin",
        ),
        "tracking_id": str(analytics.get("tracking_id") or "").strip(),
    }

    metadata = normalized.get("metadata")
    normalized["metadata"] = (
        {
            str(key): str(value)
            for key, value in metadata.items()
            if isinstance(key, str)
        }
        if isinstance(metadata, dict)
        else {}
    )
    normalized["footer_text"] = str(
        normalized.get("footer_text") or ""
    ).strip()
    return normalized


def save_engine_config(base_path, values):
    values = values.copy()
    config = normalize_engine_config(values)
    save_json_document(engine_config_path(base_path), config)

    legacy = load_json_document(settings_path(base_path), {})
    if not isinstance(legacy, dict):
        legacy = {}
    for key in LEGACY_VISUAL_KEYS:
        legacy.pop(key, None)
    legacy.update(config)
    save_json_document(settings_path(base_path), legacy)
    return config


def _choice(value, options, fallback):
    return value if value in options else fallback


def _bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _integer(value, fallback, minimum, maximum):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = int(fallback)
    return max(minimum, min(maximum, parsed))


def _design_id(value):
    value = str(value or "").strip()
    return value if re.fullmatch(
        r"[a-z0-9]+(?:-[a-z0-9]+)*",
        value,
    ) else "classic-2000s"
