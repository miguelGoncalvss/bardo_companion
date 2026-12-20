"""Tool plugins: ``.py`` files in the plugins folder that add tools, enabled one by one.

A plugin defines ``bardo_tools() -> list[BaseTool]`` (see plugins/examples/roll_dice.py).
Plugins are ordinary Python code, so none is loaded unless the user enabled it; loading
and unloading happen live, without restarting Bardo.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path

from tools.registry import BaseTool, ToolRegistry

logger = logging.getLogger(__name__)


@dataclass
class PluginInfo:
    name: str  # file name without .py
    path: Path
    enabled: bool = False
    tools: list[str] = field(default_factory=list)
    error: str = ""


class PluginManager:
    def __init__(self, plugins_dir: Path, registry: ToolRegistry) -> None:
        self.plugins_dir = plugins_dir
        self._registry = registry
        self._loaded: dict[str, list[str]] = {}  # plugin → tool names it registered
        self._errors: dict[str, str] = {}

    def discover(self) -> list[PluginInfo]:
        files = sorted(self.plugins_dir.glob("*.py")) if self.plugins_dir.is_dir() else []
        return [
            PluginInfo(
                name=path.stem,
                path=path,
                enabled=path.stem in self._loaded,
                tools=list(self._loaded.get(path.stem, [])),
                error=self._errors.get(path.stem, ""),
            )
            for path in files
            if not path.name.startswith("_")
        ]

    def is_plugin_tool(self, tool_name: str) -> str | None:
        return next((name for name, tools in self._loaded.items() if tool_name in tools), None)

    def load(self, name: str) -> list[str]:
        """Import ``<name>.py`` and register its tools; returns their names (raises on error)."""
        if name in self._loaded:
            return self._loaded[name]
        path = self.plugins_dir / f"{name}.py"
        self._errors.pop(name, None)
        try:
            spec = importlib.util.spec_from_file_location(f"bardo_plugin_{name}", path)
            if spec is None or spec.loader is None:
                raise ImportError(f"cannot load {path}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            factory = getattr(module, "bardo_tools", None)
            if not callable(factory):
                raise TypeError("the plugin does not define bardo_tools()")
            tools = list(factory())
            for tool in tools:
                if not isinstance(tool, BaseTool):
                    raise TypeError(f"{tool!r} is not a BaseTool")
                if self._registry.get(tool.name) is not None:
                    raise ValueError(f"a tool named '{tool.name}' already exists")
        except Exception as exc:
            self._errors[name] = str(exc)
            logger.warning("Plugin '%s' failed to load: %s", name, exc)
            raise
        for tool in tools:
            self._registry.register(tool)
        self._loaded[name] = [tool.name for tool in tools]
        logger.info("Plugin '%s' loaded: %s", name, ", ".join(self._loaded[name]))
        return self._loaded[name]

    def unload(self, name: str) -> None:
        for tool_name in self._loaded.pop(name, []):
            self._registry.unregister(tool_name)
        sys.modules.pop(f"bardo_plugin_{name}", None)

    def load_enabled(self, names: list[str]) -> None:
        for name in names:
            try:
                self.load(name)
            except Exception:
                pass  # recorded in _errors and shown on the Tools page
