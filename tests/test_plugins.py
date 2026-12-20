"""Tool plugins: opt-in loading, live load/unload, broken plugins and name clashes."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator

EXAMPLE = Path(__file__).resolve().parent.parent / "plugins" / "examples" / "roll_dice.py"


def _orch(tmp_path: Path) -> BardoOrchestrator:
    return BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "s.json"),
        db_path=tmp_path / "p.db",
        plugins_dir=tmp_path / "plugins",
    )


def test_plugins_load_only_when_enabled_and_persist(tmp_path: Path) -> None:
    (tmp_path / "plugins").mkdir()
    shutil.copy2(EXAMPLE, tmp_path / "plugins" / "roll_dice.py")
    orch = _orch(tmp_path)
    assert orch.tool_registry.get("roll_dice") is None  # present on disk, but not enabled
    assert [p.name for p in orch.plugins.discover()] == ["roll_dice"]

    orch.set_plugin_enabled("roll_dice", True)
    result = orch.tool_registry.execute_tool("roll_dice", {"count": 3, "sides": 6})
    assert result.success and len(result.data["rolls"]) == 3 and 3 <= result.data["total"] <= 18
    assert orch.plugins.is_plugin_tool("roll_dice") == "roll_dice"
    orch.shutdown()

    again = _orch(tmp_path)  # remembered across restarts
    assert again.tool_registry.get("roll_dice") is not None
    again.set_plugin_enabled("roll_dice", False)
    assert again.tool_registry.get("roll_dice") is None
    assert again.settings.enabled_plugins == []
    again.shutdown()


def test_broken_plugins_and_name_clashes_are_refused(tmp_path: Path) -> None:
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "quebrado.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    (plugins / "sem_ferramentas.py").write_text("x = 1\n", encoding="utf-8")
    (plugins / "conflito.py").write_text(
        "from tools.file_reader import ReadFileTool\n\ndef bardo_tools():\n    return [ReadFileTool()]\n",
        encoding="utf-8",
    )
    orch = _orch(tmp_path)
    for name, message in (("quebrado", "boom"), ("sem_ferramentas", "bardo_tools"), ("conflito", "already exists")):
        with pytest.raises(Exception, match=message):
            orch.set_plugin_enabled(name, True)
        assert name not in orch.settings.enabled_plugins
    errors = {p.name: p.error for p in orch.plugins.discover()}
    assert "boom" in errors["quebrado"]
    assert orch.tool_registry.get("read_file") is not None  # the built-in tool is untouched
    orch.shutdown()
