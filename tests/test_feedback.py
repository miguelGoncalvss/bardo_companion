"""Undo instead of "Tem certeza?", the indexing queue and loading placeholders."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from tests.layout_audit import demo_window, pump
from tests.test_ui_smoke import _get_qapp


@pytest.fixture
def window(tmp_path: Path):
    _get_qapp()
    w = demo_window(tmp_path)
    yield w
    w.close()


def _memory_id(window, text: str) -> str:
    return next(m.id for m in window._orchestrator.long_term.list_memories() if m.content == text)


def test_deleting_a_memory_can_be_undone(window) -> None:
    from interface.undo import pending_deletes

    orch = window._orchestrator
    page = window._memory_page
    memory_id = _memory_id(window, "Sou alérgico a camarão")
    page._on_delete_memory(memory_id)
    pump(5)
    assert window._toast.isVisible() and "apagada" in window._toast._text.text()
    assert pending_deletes().is_pending(f"memory:{memory_id}")
    assert orch.long_term.count_memories() == 6  # not gone yet: only hidden
    window._toast._action.click()  # "Desfazer"
    assert not pending_deletes().is_pending(f"memory:{memory_id}")
    page._on_delete_memory(memory_id)
    pending_deletes().commit_now(f"memory:{memory_id}")  # the timer running out
    assert orch.long_term.count_memories() == 5


def test_clearing_a_chat_is_undoable_and_a_new_message_makes_it_final(window) -> None:
    from interface.undo import pending_deletes

    chat = window._chat_page
    conv = window._orchestrator.context.active_conversation
    assert conv.messages
    chat.history.clear_current()
    assert pending_deletes().is_pending(f"clear:{conv.id}") and conv.messages  # still there
    window._toast._action.click()
    assert conv.messages and not pending_deletes().is_pending(f"clear:{conv.id}")
    chat.history.clear_current()
    chat.history.commit_pending_clear()  # what sending a new message does first
    assert not window._orchestrator.context.active_conversation.messages


def test_deleting_a_chat_hides_it_until_committed(window) -> None:
    from interface.undo import pending_deletes

    chat = window._chat_page
    context = window._orchestrator.context
    conv_id = context.active_conversation.id
    chat.history.delete(conv_id)
    assert context.active_conversation.id != conv_id  # moved off the chat being deleted
    assert context.conversation(conv_id) is not None
    listed = [chat._history_panel.list.item(i).data(256) for i in range(chat._history_panel.list.count())]
    assert conv_id not in listed
    pending_deletes().commit_now(f"conversation:{conv_id}")
    assert context.conversation(conv_id) is None


def test_indexing_reports_each_file_to_the_queue(tmp_path: Path) -> None:
    from interface.components.index_queue import IndexQueue
    from knowledge.knowledge_base import KnowledgeBase
    from localization.i18n import TranslationManager
    from memory.database import DatabaseManager

    _get_qapp()
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.md").write_text("Primeiro documento sobre decorators em Python. " * 30, encoding="utf-8")
    (folder / "b.md").write_text("Segundo documento sobre receitas de bolo. " * 30, encoding="utf-8")
    events: list[tuple[str, str]] = []
    queue = IndexQueue(TranslationManager("pt_BR"))
    queue.start()

    def on_event(kind: str, name: str, detail: object) -> None:
        events.append((kind, name))
        queue.handle(kind, name, detail)

    kb = KnowledgeBase(DatabaseManager(db_path=tmp_path / "kb.db"), embedder=None)
    kb.index([str(folder)], events=on_event)
    queue.finish()
    assert events[0] == ("queue", "")
    assert ("start", "a.md") in events and ("done", "a.md") in events and ("done", "b.md") in events
    assert queue._files["a.md"]["badge"].text().startswith("Pronto")
    assert "2 de 2" in queue._summary.text()
    events.clear()
    kb.index([str(folder)], events=on_event)  # second run: nothing changed
    assert ("unchanged", "a.md") in events


def test_a_meter_waits_for_its_value() -> None:
    from interface.components.meter_row import MeterRow

    _get_qapp()
    meter = MeterRow()
    meter.set_value("91%", 91)
    assert meter._progress.property("level") == "critical"
    meter.set_loading(True)
    assert meter.loading and meter._value_label.text() == "…"
    meter.set_value("40%", 40)
    assert not meter.loading and meter._value_label.text() == "40%"
    assert meter._progress.value() == 40 and meter._progress.property("level") == "normal"


def test_reduce_motion_skips_transitions() -> None:
    from PySide6.QtWidgets import QWidget

    from interface.motion import fade_in, set_reduce_motion

    _get_qapp()
    widget = QWidget()
    set_reduce_motion(True)
    try:
        fade_in(widget)
        assert widget.graphicsEffect() is None
    finally:
        set_reduce_motion(False)
