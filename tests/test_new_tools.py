"""read_file, reminders, save_note, screen/clipboard (with confirmation) and the GUI bridge."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from core.permissions import PermissionManager
from memory.database import DatabaseManager
from memory.reminders import ReminderStore
from tools.file_reader import ReadFileArgs, ReadFileTool
from tools.reminders import SetReminderArgs


def test_read_file_respects_authorized_folders_and_truncates(tmp_path: Path) -> None:
    allowed, other = tmp_path / "ok", tmp_path / "no"
    allowed.mkdir()
    other.mkdir()
    (allowed / "notas.md").write_text("# Plano\n\n" + "linha de texto. " * 2000, encoding="utf-8")
    (other / "segredo.txt").write_text("x", encoding="utf-8")
    perms = PermissionManager(db=None, authorized_directories=[str(allowed)])
    tool = ReadFileTool()

    ok = tool.execute(ReadFileArgs(path=str(allowed / "notas.md"), max_chars=1000), perms)
    assert ok.success and ok.data["truncated"] and len(ok.data["text"]) == 1000
    denied = tool.execute(ReadFileArgs(path=str(other / "segredo.txt")), perms)
    assert denied.denied and not denied.success
    missing = tool.execute(ReadFileArgs(path=str(allowed / "nada.md")), perms)
    assert not missing.success


def test_reminder_times_and_store(tmp_path: Path) -> None:
    now = datetime(2026, 12, 19, 15, 0, tzinfo=UTC)
    assert SetReminderArgs(message="água", minutes=30).due_at(now) == now + timedelta(minutes=30)
    local_now = now.astimezone()
    earlier = (local_now - timedelta(hours=1)).strftime("%H:%M")
    assert SetReminderArgs(message="x", at=earlier).due_at(now) > now  # past time → tomorrow
    with pytest.raises(ValueError):
        SetReminderArgs(message="x")  # neither minutes nor at
    with pytest.raises(ValueError):
        SetReminderArgs(message="x", at="25:99")

    db_file = tmp_path / "r.db"
    store = ReminderStore(DatabaseManager(db_path=db_file))
    soon = store.add("reunião", now - timedelta(minutes=1))
    later = store.add("almoço", now + timedelta(hours=2))
    assert [r.id for r in store.due(now)] == [soon.id]
    store.mark_done(soon.id)
    assert store.cancel(later.id) and not store.cancel(later.id)
    assert ReminderStore(DatabaseManager(db_path=db_file)).pending() == []


def test_save_note_needs_confirmation_never_overwrites_and_is_searchable(tmp_path: Path) -> None:
    from tools.notes import SaveNoteTool

    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    notes_dir = tmp_path / "Notas"  # the default would be the user's real Documents folder
    orch.tool_registry._tools["save_note"] = SaveNoteTool(notes_dir, orch._on_note_saved)
    orch.knowledge.set_embedder(None)  # keyword search is enough here
    args = {"title": "Deploy do Bardo", "content": "Rodar python packaging/build.py"}

    refused = orch.tool_registry.execute_tool("save_note", args, confirmation_callback=lambda _req: False)
    assert refused.denied
    assert not notes_dir.exists() or not list(notes_dir.glob("*.md"))

    first = orch.tool_registry.execute_tool("save_note", args, confirmation_callback=lambda _req: True)
    second = orch.tool_registry.execute_tool("save_note", args, confirmation_callback=lambda _req: True)
    assert first.success and second.success and first.data["path"] != second.data["path"]
    assert str(notes_dir) in orch.settings.knowledge_directories
    assert orch.knowledge.search("packaging build")[0].title.endswith(".md")
    orch.shutdown()


def test_screen_and_clipboard_require_confirmation(tmp_path: Path) -> None:
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    image = tmp_path / "shot.jpg"
    image.write_bytes(b"\xff\xd8fake")
    orch.register_desktop_tools(capture_screen=lambda: str(image), read_clipboard=lambda: "hello world")
    registry = orch.tool_registry

    assert registry.execute_tool("read_clipboard", {}, confirmation_callback=lambda _r: False).denied
    clip = registry.execute_tool("read_clipboard", {}, confirmation_callback=lambda _r: True)
    assert clip.data["text"] == "hello world"
    shot = registry.execute_tool("capture_screen", {}, confirmation_callback=lambda _r: True)
    assert shot.data["image_path"] == str(image)
    orch.shutdown()


def test_gui_bridge_runs_on_the_main_thread() -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QThread

    from interface.gui_bridge import GuiBridge
    from tests.test_ui_smoke import _get_qapp

    app = _get_qapp()
    bridge = GuiBridge()
    main_thread = QThread.currentThread()
    seen: list[object] = []

    def worker() -> None:
        seen.append(bridge.call(lambda: QThread.currentThread() is main_thread))

    thread = threading.Thread(target=worker)
    thread.start()
    while thread.is_alive():
        app.processEvents()
    assert seen == [True]


def test_due_reminder_notifies(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    window = MainWindow(orch)
    notes: list[tuple[str, str]] = []
    window.notify = lambda title, body: notes.append((title, body))  # type: ignore[method-assign]
    orch.reminders.add("beber água", datetime.now(UTC) - timedelta(seconds=1))
    window._check_reminders()
    window._check_reminders()  # fires once
    assert notes == [("Lembrete do Bardo", "beber água")]
    window.close()
