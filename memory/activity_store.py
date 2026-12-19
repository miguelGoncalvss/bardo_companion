"""SQLite persistence for the activity feed (v0.4: history survives restarts)."""

from __future__ import annotations

import json
import logging

from sqlalchemy import delete, func, select

from core.events import ActivityEntry
from core.states import BardoState
from memory.database import ActivityRecord, DatabaseManager

logger = logging.getLogger(__name__)


class SQLiteActivityStore:
    """Keeps the most recent ``max_rows`` activity entries."""

    def __init__(self, db: DatabaseManager, max_rows: int = 2000) -> None:
        self._db = db
        self._max_rows = max_rows

    def save(self, entry: ActivityEntry) -> None:
        with self._db.session() as session:
            session.add(
                ActivityRecord(
                    message_key=entry.message_key,
                    state=entry.state.value,
                    params_json=json.dumps(entry.params, ensure_ascii=False, default=str),
                    timestamp=entry.timestamp,
                )
            )
            session.flush()
            count = session.scalar(select(func.count(ActivityRecord.id))) or 0
            if count > self._max_rows:
                cutoff = session.scalar(
                    select(ActivityRecord.id).order_by(ActivityRecord.id.desc()).offset(self._max_rows).limit(1)
                )
                if cutoff is not None:
                    session.execute(delete(ActivityRecord).where(ActivityRecord.id <= cutoff))

    def load_recent(self, limit: int) -> list[ActivityEntry]:
        with self._db.session() as session:
            rows = session.scalars(select(ActivityRecord).order_by(ActivityRecord.id.desc()).limit(limit)).all()
            entries = []
            for row in rows:
                try:
                    params = json.loads(row.params_json or "{}")
                except json.JSONDecodeError:
                    params = {}
                try:
                    state = BardoState(row.state)
                except ValueError:
                    state = BardoState.IDLE
                entries.append(
                    ActivityEntry(message_key=row.message_key, state=state, params=params, timestamp=row.timestamp)
                )
            return entries
