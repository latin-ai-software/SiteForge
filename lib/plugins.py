import importlib.util
from dataclasses import dataclass, field
from pathlib import Path

from lib.data.sophia_db import load_json_document


@dataclass
class PluginRegistry:
    loaded: set[str] = field(default_factory=set)
    available: set[str] = field(default_factory=set)

    def is_loaded(self, plugin_name: str) -> bool:
        return plugin_name in self.loaded

    def is_available(self, plugin_name: str) -> bool:
        return plugin_name in self.available


def load_plugins(application) -> PluginRegistry:
    registry = PluginRegistry()
    plugins_directory = Path(application.root_path) / "plugins"
    if not plugins_directory.is_dir():
        application.extensions["siteforge_plugins"] = registry
        return registry

    settings_file = Path(application.root_path) / "data" / "settings.json"
    settings = load_json_document(str(settings_file), {})
    enabled_plugins = settings.get("enabled_plugins", {})

    for plugin_directory in sorted(plugins_directory.iterdir()):
        if not plugin_directory.is_dir() or plugin_directory.name.startswith("_"):
            continue

        plugin_name = plugin_directory.name
        plugin_file = plugin_directory / f"{plugin_name}.py"
        if not plugin_file.is_file():
            continue

        registry.available.add(plugin_name)
        if not enabled_plugins.get(plugin_name, False):
            continue

        spec = importlib.util.spec_from_file_location(
            f"plugins.{plugin_name}.{plugin_name}",
            plugin_file,
        )
        if spec is None or spec.loader is None:
            application.logger.error("Could not load plugin %s.", plugin_name)
            continue

        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception:
            application.logger.exception("Plugin %s failed to load.", plugin_name)
            continue

        registry.loaded.add(plugin_name)
        if hasattr(module, "plugin_blueprint"):
            application.register_blueprint(module.plugin_blueprint)
        if hasattr(module, "git_http_blueprint"):
            application.register_blueprint(module.git_http_blueprint)
        if hasattr(module, "init_plugin"):
            try:
                module.init_plugin(application)
            except Exception:
                application.logger.exception(
                    "Plugin %s initialization failed.",
                    plugin_name,
                )

    application.available_plugins = registry.available
    application.extensions["siteforge_plugins"] = registry
    return registry
