"""Backup and restore of Bardo's data (database + settings) as a single .zip.

Backups use SQLite's online backup API, so they are consistent even while Bardo runs.
Restoring cannot overwrite a database Windows holds open, so it is *staged*: the zip is
validated now, remembered in a marker file, and applied at the next start-up before the
database is opened (the current database is kept aside first).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

logger = logging.getLogger(__name__)

DB_NAME = "bardo.db"
SETTINGS_NAME = "settings.json"
MANIFEST_NAME = "bardo-backup.json"
PENDING_NAME = "pending_restore.json"
REQUIRED_TABLES = {"conversations", "messages", "long_term_memories"}


# Automatic backups: one a week, the last four kept.
AUTO_EVERY_DAYS = 7
AUTO_KEEP = 4
_AUTO_NAME = re.compile(r"bardo-auto-(\d{4}-\d{2}-\d{2})\.zip")


@dataclass(frozen=True)
class BackupInfo:
    created: str
    app_version: str
    conversations: int
    memories: int


def create_backup(db_path: Path, settings_path: Path | None, target: Path, app_version: str) -> BackupInfo:
    """Write ``target`` (.zip) with a consistent copy of the database and the settings."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / DB_NAME
        source = sqlite3.connect(str(db_path))
        try:
            destination = sqlite3.connect(str(snapshot))
            with destination:
                source.backup(destination)
            destination.close()
        finally:
            source.close()
        info = BackupInfo(
            created=datetime.now().isoformat(timespec="seconds"),
            app_version=app_version,
            conversations=_count(snapshot, "conversations"),
            memories=_count(snapshot, "long_term_memories"),
        )
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, DB_NAME)
            if settings_path is not None and settings_path.exists():
                archive.write(settings_path, SETTINGS_NAME)
            archive.writestr(MANIFEST_NAME, json.dumps(info.__dict__, ensure_ascii=False, indent=2))
    logger.info("Backup written to %s", target)
    return info


def auto_backups(folder: Path) -> list[tuple[date, Path]]:
    """The automatic backups in ``folder``, oldest first (nothing else there is looked at)."""
    found: list[tuple[date, Path]] = []
    if folder.is_dir():
        for path in folder.iterdir():
            match = _AUTO_NAME.fullmatch(path.name)
            try:
                if match and path.is_file():
                    found.append((date.fromisoformat(match[1]), path))
            except ValueError:
                continue
    return sorted(found)


def auto_backup(
    db_path: Path, settings_path: Path | None, folder: Path, app_version: str, today: date | None = None
) -> Path | None:
    """Make this week's backup unless there is one already; returns the new file."""
    today = today or date.today()
    earlier = auto_backups(folder)
    if earlier and 0 <= (today - earlier[-1][0]).days < AUTO_EVERY_DAYS:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"bardo-auto-{today.isoformat()}.zip"
    temporary = folder / "bardo-auto.tmp"
    try:
        create_backup(db_path, settings_path, temporary, app_version)
        info = inspect_backup(temporary)  # only a backup that opens replaces an older one
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    # An empty database (a new one, or one that got lost) must not push the good copies out.
    if info.conversations or info.memories:
        for _day, path in auto_backups(folder)[:-AUTO_KEEP]:
            path.unlink(missing_ok=True)
    return target


def _count(db_file: Path, table: str) -> int:
    connection = sqlite3.connect(str(db_file))
    try:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    except sqlite3.Error:
        return 0
    finally:
        connection.close()


def inspect_backup(archive_path: Path) -> BackupInfo:
    """Validate a backup zip (raises ValueError with a readable reason when it is not one)."""
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = set(archive.namelist())
            if DB_NAME not in names:
                raise ValueError("this file is not a Bardo backup (no database inside)")
            with tempfile.TemporaryDirectory() as tmp:
                archive.extract(DB_NAME, tmp)
                db_file = Path(tmp) / DB_NAME
                connection = sqlite3.connect(str(db_file))
                try:
                    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise ValueError("the database inside the backup is damaged")
                    tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                finally:
                    connection.close()
                if not tables >= REQUIRED_TABLES:
                    raise ValueError("the database inside the backup is not a Bardo database")
                manifest = json.loads(archive.read(MANIFEST_NAME)) if MANIFEST_NAME in names else {}
                return BackupInfo(
                    created=str(manifest.get("created", "?")),
                    app_version=str(manifest.get("app_version", "?")),
                    conversations=_count(db_file, "conversations"),
                    memories=_count(db_file, "long_term_memories"),
                )
    except zipfile.BadZipFile as exc:
        raise ValueError("this file is not a valid .zip") from exc


def stage_restore(archive_path: Path, data_dir: Path) -> None:
    """Remember to restore ``archive_path`` at the next start-up (validated first)."""
    inspect_backup(archive_path)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / PENDING_NAME).write_text(json.dumps({"archive": str(archive_path)}), encoding="utf-8")


def apply_pending_restore(data_dir: Path, db_path: Path, settings_path: Path) -> bool:
    """Run at start-up, before the database is opened. Returns True if a restore happened.

    The current database (and its WAL files) are kept as ``bardo.before-restore-<time>.db``.
    Settings are restored too, except the database location, which stays as it is now.
    """
    marker = data_dir / PENDING_NAME
    if not marker.exists():
        return False
    try:
        archive_path = Path(json.loads(marker.read_text(encoding="utf-8"))["archive"])
        inspect_backup(archive_path)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        if db_path.exists():
            shutil.copy2(db_path, db_path.with_name(f"{db_path.stem}.before-restore-{stamp}{db_path.suffix}"))
        for suffix in ("-wal", "-shm"):
            side = db_path.with_name(db_path.name + suffix)
            if side.exists():
                side.unlink()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive_path) as archive:
            with archive.open(DB_NAME) as source, open(db_path, "wb") as target:
                shutil.copyfileobj(source, target)
            if SETTINGS_NAME in archive.namelist():
                restored = json.loads(archive.read(SETTINGS_NAME))
                current = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {}
                if "database_path" in current:
                    restored["database_path"] = current["database_path"]
                settings_path.write_text(json.dumps(restored, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("Restored backup %s", archive_path)
        return True
    except Exception as exc:
        logger.error("Could not restore the pending backup: %s", exc)
        return False
    finally:
        marker.unlink(missing_ok=True)
