"""Database encryption while Bardo is closed (Windows DPAPI + AES-GCM)."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

from core import db_crypto

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")


def _database(path: Path) -> None:
    conn = sqlite3.connect(path)  # "with" would commit but not close (Windows locks open files)
    conn.execute("create table if not exists notas (texto text)")
    conn.execute("insert into notas values ('meu segredo: senha do wifi é bardo123')")
    conn.commit()
    conn.close()


def test_round_trip_keeps_the_data_and_hides_it_on_disk(tmp_path: Path) -> None:
    db = tmp_path / "bardo.db"
    _database(db)
    key = db_crypto.load_or_create_key(tmp_path / "data")
    assert db_crypto.load_or_create_key(tmp_path / "data") == key  # same key next time
    assert key not in (tmp_path / "data" / db_crypto.KEY_FILE).read_bytes()  # stored wrapped by Windows

    assert db_crypto.encrypt_database(db, key)
    sealed = db_crypto.encrypted_path(db)
    assert not db.exists() and sealed.is_file()
    assert b"senha do wifi" not in sealed.read_bytes()

    assert db_crypto.decrypt_database(db, key)
    conn = sqlite3.connect(db)
    assert conn.execute("select texto from notas").fetchone()[0].endswith("bardo123")
    conn.close()


def test_after_a_crash_the_newer_plain_file_wins_and_tampering_is_caught(tmp_path: Path) -> None:
    db = tmp_path / "bardo.db"
    _database(db)
    key = db_crypto.load_or_create_key(tmp_path)
    db_crypto.encrypt_database(db, key)
    _database(db)  # Bardo ran and crashed before encrypting again
    assert not db_crypto.decrypt_database(db, key)  # keeps the plain (newer) file

    db.unlink()
    sealed = db_crypto.encrypted_path(db)
    data = bytearray(sealed.read_bytes())
    data[-5] ^= 0xFF
    sealed.write_bytes(bytes(data))
    with pytest.raises(Exception):  # noqa: B017 - any failure is fine, silent corruption is not
        db_crypto.decrypt_database(db, key)
    assert not db.exists()


def test_main_turns_encryption_off_cleanly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import main

    monkeypatch.setattr(main, "get_default_data_dir", lambda: tmp_path)
    db = tmp_path / "bardo.db"
    _database(db)
    main.lock_database(db, wanted=True)
    assert not db.exists()
    main.unlock_database(db, wanted=True)
    assert db.exists()
    main.lock_database(db, wanted=False)  # option turned off: the stale encrypted copy goes
    assert db.exists() and not db_crypto.encrypted_path(db).exists()
