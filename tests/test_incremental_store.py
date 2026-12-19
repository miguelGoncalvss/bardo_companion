"""Incremental conversation persistence and lazy loading."""

from __future__ import annotations

from pathlib import Path

from ai.schemas import ChatMessage
from core.context import ContextManager
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager


def _context(db_file: Path) -> ContextManager:
    return ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))


def test_unopened_conversations_survive_save_and_shutdown(tmp_path: Path) -> None:
    db_file = tmp_path / "b.db"
    first = _context(db_file)
    first.append_message(ChatMessage(role="user", content="primeira"))
    first.create_conversation(persist=False)
    first.append_message(ChatMessage(role="user", content="segunda"))

    # Reopen: neither conversation's messages are loaded yet.
    second = _context(db_file)
    assert all(not c.messages_loaded for c in second.conversations[1:])
    second.save()  # what shutdown calls
    third = _context(db_file)
    assert len(third.conversations) == 2
    loaded = [len(third.select_conversation(c.id).messages) for c in third.conversations]
    assert loaded == [1, 1]


def test_append_assigns_record_ids_and_update_edits_in_place(tmp_path: Path) -> None:
    db_file = tmp_path / "b.db"
    context = _context(db_file)
    message = ChatMessage(role="assistant", content="rascunho")
    context.append_message(ChatMessage(role="user", content="oi"))
    context.append_message(message)
    assert message.record_id is not None

    message.content = "final"
    context.update_message(message)
    reopened = _context(db_file)
    assert [m.content for m in reopened.active_conversation.messages] == ["oi", "final"]


def test_clear_and_delete_remove_rows(tmp_path: Path) -> None:
    db_file = tmp_path / "b.db"
    context = _context(db_file)
    context.append_message(ChatMessage(role="user", content="apagar"))
    keep_id = context.active_conversation.id
    context.create_conversation(persist=False)
    context.append_message(ChatMessage(role="user", content="limpar"))
    context.clear_active_conversation()

    reopened = _context(db_file)
    assert [c.id for c in reopened.conversations] == [keep_id]
    reopened.delete_conversation(keep_id)
    assert SQLiteConversationRepository(DatabaseManager(db_path=db_file)).count_conversations() == 0
