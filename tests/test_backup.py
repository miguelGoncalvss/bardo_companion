"""Backup / staged restore of the database and settings, and the log viewer filter."""

from __future__ import annotations

import json
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from ai.schemas import ChatMessage
from core.backup import (
    PENDING_NAME,
    apply_pending_restore,
    auto_backup,
    auto_backups,
    create_backup,
    inspect_backup,
    stage_restore,
)
from core.context import ContextManager
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager
from memory.long_term import LongTermMemory


def _db_with(path: Path, text: str) -> DatabaseManager:
    db = DatabaseManager(db_path=path)
    context = ContextManager(repository=SQLiteConversationRepository(db))
    context.append_message(ChatMessage(role="user", content=text))
    LongTermMemory(db).add_memory(f"memória {text}", category="fact")
    return db


def test_backup_while_open_then_staged_restore(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    db_file = data / "bardo.db"
    settings = data / "settings.json"
    settings.write_text(json.dumps({"language": "pt_BR", "database_path": str(db_file)}), encoding="utf-8")
    db = _db_with(db_file, "versão antiga")  # still open, in WAL mode

    archive = tmp_path / "backup.zip"
    info = create_backup(db_file, settings, archive, "0.7.0")
    assert (info.conversations, info.memories) == (1, 1)
    assert inspect_backup(archive).conversations == 1

    # Things change after the backup…
    ContextManager(repository=SQLiteConversationRepository(db)).append_message(ChatMessage(role="user", content="nova"))
    settings.write_text(json.dumps({"language": "en_US", "database_path": "D:/novo/lugar.db"}), encoding="utf-8")
    db.close()

    stage_restore(archive, data)
    assert (data / PENDING_NAME).exists()
    assert apply_pending_restore(data, db_file, settings) is True
    assert not (data / PENDING_NAME).exists()
    assert list(data.glob("bardo.before-restore-*.db"))  # current data kept aside

    restored = ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))
    assert [m.content for m in restored.active_conversation.messages] == ["versão antiga"]
    restored_settings = json.loads(settings.read_text(encoding="utf-8"))
    assert restored_settings["language"] == "pt_BR"
    assert restored_settings["database_path"] == "D:/novo/lugar.db"  # location stays as it is now
    assert apply_pending_restore(data, db_file, settings) is False  # nothing pending any more


def test_invalid_backups_are_rejected(tmp_path: Path) -> None:
    not_zip = tmp_path / "a.zip"
    not_zip.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError):
        inspect_backup(not_zip)
    empty = tmp_path / "b.zip"
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("readme.txt", "x")
    with pytest.raises(ValueError):
        inspect_backup(empty)
    with pytest.raises(ValueError):
        stage_restore(empty, tmp_path)
    assert not (tmp_path / PENDING_NAME).exists()


def test_log_tail_filters_problems(tmp_path: Path) -> None:
    from interface.log_viewer import read_log_tail

    log = tmp_path / "bardo.log"
    log.write_text(
        "2026-12-19 10:00:00 | INFO    | x | started\n"
        "2026-12-19 10:00:01 | WARNING | x | slow\n"
        "2026-12-19 10:00:02 | ERROR   | x | boom\n"
        "Traceback (most recent call last):\n"
        '  File "a.py", line 1\n'
        "2026-12-19 10:00:03 | INFO    | x | fine again\n",
        encoding="utf-8",
    )
    assert len(read_log_tail(log)) == 6
    problems = read_log_tail(log, problems_only=True)
    assert [line.split("|")[-1].strip() for line in problems if "|" in line] == ["slow", "boom"]
    assert any("Traceback" in line for line in problems) and not any("fine again" in line for line in problems)
    assert read_log_tail(tmp_path / "missing.log") == []


def test_automatic_backup_is_weekly_and_keeps_the_last_four(tmp_path: Path) -> None:
    db_file, folder = tmp_path / "bardo.db", tmp_path / "copias"
    db = _db_with(db_file, "oi")
    start = date(2026, 12, 21)
    first = auto_backup(db_file, None, folder, "1", start)
    assert first is not None and inspect_backup(first).conversations == 1
    assert auto_backup(db_file, None, folder, "1", start + timedelta(days=6)) is None
    (folder / "meu backup.zip").write_bytes(b"do usuario")
    for week in range(1, 6):
        assert auto_backup(db_file, None, folder, "1", start + timedelta(weeks=week)) is not None
    assert [day for day, _path in auto_backups(folder)] == [start + timedelta(weeks=w) for w in range(2, 6)]
    assert (folder / "meu backup.zip").exists() and not (folder / "bardo-auto.tmp").exists()
    db.close()


def test_a_failed_or_empty_backup_never_removes_the_good_ones(tmp_path: Path) -> None:
    folder = tmp_path / "copias"
    folder.mkdir()
    start = date(2026, 12, 21)
    old = [folder / f"bardo-auto-{start - timedelta(weeks=w)}.zip" for w in range(1, 5)]
    for path in old:
        path.write_bytes(b"bom")
    broken = tmp_path / "quebrado.db"
    broken.write_bytes(b"isto nao e um banco" * 100)
    with pytest.raises(Exception):  # noqa: B017 - sqlite's own error, whatever it is
        auto_backup(broken, None, folder, "1", start)
    assert all(p.exists() for p in old) and len(list(folder.iterdir())) == 4
    empty = DatabaseManager(db_path=tmp_path / "vazio.db")
    assert auto_backup(tmp_path / "vazio.db", None, folder, "1", start) is not None
    assert all(p.exists() for p in old)
    empty.close()
