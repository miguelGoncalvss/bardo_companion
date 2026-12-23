"""Lightweight, dependency-free schema migrations for Bardo's SQLite database.

``Base.metadata.create_all`` only creates *missing tables*; it never adds columns to an
existing table. Each migration below brings an older database up to date and the
schema version is tracked in SQLite's built-in ``PRAGMA user_version``.

Migrations must be idempotent (a brand-new database already has every column from
``create_all``), so column additions go through :func:`add_column_if_missing`.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Connection, Engine

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Migration:
    version: int
    description: str
    apply: Callable[[Connection], None]


def column_names(conn: Connection, table: str) -> set[str]:
    rows = conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
    return {row[1] for row in rows}


def add_column_if_missing(conn: Connection, table: str, column: str, ddl_type: str) -> None:
    if column not in column_names(conn, table):
        conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}")
        logger.info("Migration: added %s.%s", table, column)


def _v1_message_stats_and_thinking(conn: Connection) -> None:
    add_column_if_missing(conn, "messages", "stats_json", "TEXT")
    add_column_if_missing(conn, "messages", "thinking", "TEXT")


def _v2_message_images(conn: Connection) -> None:
    add_column_if_missing(conn, "messages", "images_json", "TEXT")


def _v3_conversation_summary(conn: Connection) -> None:
    add_column_if_missing(conn, "conversations", "summary", "TEXT")
    add_column_if_missing(conn, "conversations", "summary_upto", "INTEGER NOT NULL DEFAULT 0")


def _v4_message_sources(conn: Connection) -> None:
    add_column_if_missing(conn, "messages", "sources_json", "TEXT")


def _v5_conversation_pinned(conn: Connection) -> None:
    add_column_if_missing(conn, "conversations", "pinned", "INTEGER NOT NULL DEFAULT 0")


def _v6_message_files(conn: Connection) -> None:
    add_column_if_missing(conn, "messages", "files_json", "TEXT")


def _v7_conversation_workspace(conn: Connection) -> None:
    add_column_if_missing(conn, "conversations", "workspace", "TEXT")


def _v8_reminders_into_the_notebook(conn: Connection) -> None:
    """Pending reminders become notes with a time. The old table is left as it was."""
    if not column_names(conn, "reminders"):
        return
    conn.exec_driver_sql(
        "INSERT INTO notebook (text, task, done, due_at, repeat, color, position, notified, created_at, updated_at) "
        "SELECT message, 1, 0, due_at, '', 'blue', id, 0, created_at, created_at FROM reminders WHERE done = 0"
    )


def _v9_print_job_picture(conn: Connection) -> None:
    add_column_if_missing(conn, "print_jobs", "picture", "BLOB")


def _v10_print_job_history(conn: Connection) -> None:
    add_column_if_missing(conn, "print_jobs", "delivered_at", "DATETIME")
    add_column_if_missing(conn, "print_jobs", "failures", "INTEGER NOT NULL DEFAULT 0")
    # Until now the last change of a delivered order was its delivery.
    conn.exec_driver_sql(
        "UPDATE print_jobs SET delivered_at = updated_at WHERE stage = 'delivered' AND delivered_at IS NULL"
    )


MIGRATIONS: list[Migration] = [
    Migration(1, "messages: per-reply stats and visible reasoning", _v1_message_stats_and_thinking),
    Migration(2, "messages: attached images", _v2_message_images),
    Migration(3, "conversations: rolling summary of messages beyond the context window", _v3_conversation_summary),
    Migration(4, "messages: sources a reply was based on", _v4_message_sources),
    Migration(5, "conversations: pinned flag", _v5_conversation_pinned),
    Migration(6, "messages: attached documents", _v6_message_files),
    Migration(7, "conversations: project folder BardoCode works in", _v7_conversation_workspace),
    Migration(8, "notebook: pending reminders move into it", _v8_reminders_into_the_notebook),
    Migration(9, "print_jobs: the picture of the piece", _v9_print_job_picture),
    Migration(10, "print_jobs: when each was delivered and how often it failed", _v10_print_job_history),
]

LATEST_VERSION = MIGRATIONS[-1].version if MIGRATIONS else 0


def current_version(conn: Connection) -> int:
    return int(conn.exec_driver_sql("PRAGMA user_version").scalar() or 0)


def backup_database(db_path: Path, from_version: int) -> Path | None:
    """Copy the database file aside before changing its schema."""
    if not db_path.exists() or db_path.stat().st_size == 0:
        return None
    target = db_path.with_name(f"{db_path.stem}.backup-v{from_version}{db_path.suffix}")
    if not target.exists():
        shutil.copy2(db_path, target)
        logger.info("Database backed up to %s before migrating", target)
    return target


def apply_migrations(engine: Engine, db_path: Path | None, fresh: bool = False) -> int:
    """Bring the schema to ``LATEST_VERSION``; returns the resulting version.

    ``fresh`` means the tables were just created by ``create_all`` (already current),
    so the version is simply stamped without running migrations or backing up.
    """
    if fresh:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"PRAGMA user_version = {LATEST_VERSION}")
        return LATEST_VERSION
    with engine.connect() as conn:
        version = current_version(conn)
    pending = [m for m in MIGRATIONS if m.version > version]
    if not pending:
        return version
    if db_path is not None:
        # Fold the WAL into the main file so the backup copy is complete.
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        backup_database(db_path, version)
    with engine.begin() as conn:
        for migration in pending:
            migration.apply(conn)
            conn.exec_driver_sql(f"PRAGMA user_version = {migration.version}")
            logger.info("Database migrated to v%d (%s)", migration.version, migration.description)
            version = migration.version
    return version
