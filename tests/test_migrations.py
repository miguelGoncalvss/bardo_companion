"""Schema migrations: old databases gain new columns, data survives, backups are made."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ai.schemas import ChatMessage, GenerationStats
from core.context import ContextManager
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager
from memory.migrations import LATEST_VERSION, column_names


def _create_v0_database(path: Path) -> None:
    """The schema as it was before migrations existed (no stats/thinking/images)."""
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE conversations (id VARCHAR(64) PRIMARY KEY, title VARCHAR(255) NOT NULL,
            created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL);
        CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id VARCHAR(64) NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            role VARCHAR(32) NOT NULL, content TEXT NOT NULL, tool_calls_json TEXT,
            tool_name VARCHAR(128), timestamp DATETIME NOT NULL);
        INSERT INTO conversations VALUES ('c1', 'Antiga', '2026-12-01 10:00:00', '2026-12-01 10:00:00');
        INSERT INTO messages (conversation_id, role, content, timestamp)
            VALUES ('c1', 'user', 'oi', '2026-12-01 10:00:00');
        """
    )
    con.commit()
    con.close()


def test_old_database_is_migrated_with_backup_and_data_kept(tmp_path: Path) -> None:
    db_file = tmp_path / "bardo.db"
    _create_v0_database(db_file)

    db = DatabaseManager(db_path=db_file)

    assert db.schema_version == LATEST_VERSION
    with db._engine.connect() as conn:  # noqa: SLF001 - inspecting schema in a test
        assert {"stats_json", "thinking", "images_json"} <= column_names(conn, "messages")
    assert (tmp_path / "bardo.backup-v0.db").exists()

    conversations = SQLiteConversationRepository(db).load_all()
    assert conversations[0].title == "Antiga"
    assert conversations[0].messages[0].content == "oi"


def test_new_database_starts_at_latest_version_without_backup(tmp_path: Path) -> None:
    db = DatabaseManager(db_path=tmp_path / "fresh.db")
    assert db.schema_version == LATEST_VERSION
    assert not list(tmp_path.glob("*.backup-*"))
    # Re-opening is a no-op.
    assert DatabaseManager(db_path=tmp_path / "fresh.db").schema_version == LATEST_VERSION


def test_reply_stats_and_reasoning_survive_a_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "bardo.db"
    context = ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))
    context.append_message(ChatMessage(role="user", content="8+8?"))
    stats = GenerationStats(first_token_seconds=1.5, total_seconds=2.0, output_tokens=10, used_thinking=True)
    context.append_message(ChatMessage(role="assistant", content="16", stats=stats, thinking="somar 8 e 8"))
    # The UI fills hardware figures after the reply and updates the stored message.
    stats.gpu_avg_percent = 87.0
    context.update_message(context.active_conversation.messages[-1])

    reloaded = ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))
    reply = reloaded.active_conversation.messages[-1]
    assert reply.thinking == "somar 8 e 8"
    assert reply.stats is not None
    assert reply.stats.output_tokens == 10
    assert reply.stats.gpu_avg_percent == 87.0
    assert reply.stats.used_thinking is True
