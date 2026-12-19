import json
import re
from dataclasses import dataclass
from pathlib import Path

from flask import Blueprint, current_app, render_template, send_from_directory

from lib.site_engine.config import load_engine_config, save_engine_config
from lib.site_engine.constants import DEFAULT_DESIGN_ID


DESIGN_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class DesignError(RuntimeError):
    pass


@dataclass(frozen=True)
class DesignPackage:
    id: str
    name: str
    version: str
    description: str
    root: Path
    templates: dict
    static_directory: str
    variables: dict
    admin_stylesheet: str

    def template_path(self, page_name):
        try:
            template = self.templates[page_name]
        except KeyError as exc:
            raise DesignError(
                f"Design '{self.id}' does not provide template '{page_name}'."
            ) from exc
        return f"{self.id}/{template}"

    def public_context(self):
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "static_url": f"/designs/{self.id}/static",
            "admin_stylesheet": self.admin_stylesheet,
        }


def load_design(base_path, design_id):
    if not isinstance(design_id, str) or not DESIGN_ID_RE.fullmatch(design_id):
        raise DesignError(f"Invalid design id: {design_id!r}")

    root = Path(base_path).resolve() / "designs" / design_id
    manifest_path = root / "design.json"
    if not manifest_path.is_file():
        raise DesignError(f"Design '{design_id}' has no design.json manifest.")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DesignError(f"Could not load design '{design_id}'.") from exc

    if not isinstance(manifest, dict):
        raise DesignError(f"Design '{design_id}' manifest must be an object.")
    if manifest.get("id") != design_id:
        raise DesignError(
            f"Design '{design_id}' manifest id does not match its directory."
        )

    templates = manifest.get("templates")
    if not isinstance(templates, dict) or not isinstance(
        templates.get("home"), str
    ):
        raise DesignError(f"Design '{design_id}' must provide a home template.")

    static_directory = manifest.get("static_directory")
    admin_stylesheet = manifest.get("admin_stylesheet")
    variables = manifest.get("variables", {})
    if (
        not isinstance(static_directory, str)
        or not isinstance(admin_stylesheet, str)
        or not isinstance(variables, dict)
    ):
        raise DesignError(f"Design '{design_id}' manifest has invalid fields.")

    for page_name, template in templates.items():
        if not isinstance(page_name, str) or not isinstance(template, str):
            raise DesignError(f"Design '{design_id}' has invalid template entries.")
        template_path = root / template
        if not _is_within(root, template_path) or not template_path.is_file():
            raise DesignError(
                f"Design '{design_id}' template '{template}' is missing or unsafe."
            )

    static_root = root / static_directory
    if not _is_within(root, static_root) or not static_root.is_dir():
        raise DesignError(f"Design '{design_id}' static directory is missing.")
    admin_stylesheet_path = static_root / admin_stylesheet
    if (
        not _is_within(static_root, admin_stylesheet_path)
        or not admin_stylesheet_path.is_file()
    ):
        raise DesignError(
            f"Design '{design_id}' admin stylesheet '{admin_stylesheet}' is missing."
        )

    name = manifest.get("name")
    version = manifest.get("version")
    description = manifest.get("description", "")
    if (
        not isinstance(name, str)
        or not isinstance(version, str)
        or not isinstance(description, str)
    ):
        raise DesignError(
            f"Design '{design_id}' must have name, version, and description."
        )

    return DesignPackage(
        id=design_id,
        name=name,
        version=version,
        description=description,
        root=root,
        templates=templates,
        static_directory=static_directory,
        variables=variables,
        admin_stylesheet=admin_stylesheet,
    )


def design_admin_stylesheet_url(base_path, design_id):
    design = load_design(base_path, design_id)
    return (
        f"{design.public_context()['static_url']}/"
        f"{design.admin_stylesheet}"
    )


def render_design_page(design_id, page_name, context):
    design = load_design(current_app.root_path, design_id)
    context = context.copy()
    context["design"] = design.public_context()
    return render_template(design.template_path(page_name), **context)


def list_designs(base_path):
    designs_root = Path(base_path).resolve() / "designs"
    if not designs_root.is_dir():
        return []

    designs = [
        load_design(base_path, path.name)
        for path in sorted(designs_root.iterdir())
        if path.is_dir()
    ]
    return sorted(designs, key=lambda design: design.id)


def save_active_design(base_path, design_id):
    load_design(base_path, design_id)
    config = load_engine_config(base_path)
    config["active_design"] = design_id
    return save_engine_config(base_path, config)


def build_public_context(
    settings,
    posts,
    categories,
    *,
    design_id,
    user=None,
    is_admin=False,
    index_text=None,
    active_text=None,
    active_text_id=None,
    page_kind="home",
    query="",
    profile=None,
):
    website = settings.get("website") or {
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
        "seo": {"robots": "*", "sitemap": True},
        "analytics": {"provider": "builtin", "tracking_id": ""},
        "metadata": {},
        "footer_text": "",
    }
    features = website.get("features") or {}
    configured_navigation = website.get("navigation")
    navigation = configured_navigation if configured_navigation else [
        {"label_key": "home", "url": "/"},
        {"label_key": "rss_feed", "url": "/feed"},
    ]
    if user:
        if features.get("profile", True):
            navigation.append({"label_key": "profile", "url": "/profile/me"})
        if is_admin:
            navigation.append({"label_key": "admin", "url": "/admin/posts"})
        navigation.append({"label_key": "logout", "url": "/logout"})
    elif features.get("registration", True):
        navigation.append({"label_key": "login", "url": "/login"})
        navigation.append({"label_key": "register", "url": "/register"})

    index_module = None
    if index_text:
        index_module = {
            "title": active_text.get("name") if active_text else "Current text",
            "content": index_text,
            "url": f"/index-text/{active_text_id}" if active_text_id else None,
        }

    return {
        "site": {
            "title": settings.get("site_title") or "SiteForge",
            "description": settings.get("site_description") or "",
            "language": settings.get("site_language") or "de",
            "domain": settings.get("domain") or "",
        },
        "navigation": navigation,
        "page": {
            "kind": page_kind,
            "title": settings.get("site_title") or "SiteForge",
            "query": query,
        },
        "posts": posts,
        "categories": categories,
        "modules": {
            "search": bool(features.get("search", True)),
            "newsletter": bool(settings.get("newsletter_enabled")),
            "youtube_channel_id": settings.get("youtube_channel_id") or "",
            "index_text": index_module,
            "order": website.get("homepage_modules", [
                "index_text",
                "search",
                "categories",
                "posts",
                "newsletter",
            ]),
        },
        "user": {
            "name": user,
            "is_admin": is_admin,
        },
        "profile": profile,
        "website": website,
        "design": {
            "id": design_id,
            "static_url": f"/designs/{design_id}/static",
        },
    }


def _is_within(root, candidate):
    try:
        candidate.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


design_bp = Blueprint("site_design", __name__)


@design_bp.route("/designs/<design_id>/static/<path:filename>")
def design_static(design_id, filename):
    design = load_design(current_app.root_path, design_id)
    return send_from_directory(
        design.root / design.static_directory,
        filename,
    )
