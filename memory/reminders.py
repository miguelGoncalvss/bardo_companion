"""Local reminders stored in SQLite; the UI checks for due ones and notifies."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select

from memory.database import DatabaseManager, ReminderRecord


@dataclass(frozen=True)
class Reminder:
    id: int
    message: str
    due_at: datetime  # aware, UTC


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class ReminderStore:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def add(self, message: str, due_at: datetime) -> Reminder:
        with self._db.session() as session:
            record = ReminderRecord(message=message.strip()[:300], due_at=_aware(due_at), done=False)
            session.add(record)
            session.flush()
            return Reminder(record.id, record.message, _aware(record.due_at))

    def pending(self) -> list[Reminder]:
        with self._db.session() as session:
            rows = session.scalars(
                select(ReminderRecord).where(ReminderRecord.done.is_(False)).order_by(ReminderRecord.due_at)
            ).all()
            return [Reminder(r.id, r.message, _aware(r.due_at)) for r in rows]

    def due(self, now: datetime | None = None) -> list[Reminder]:
        moment = _aware(now or datetime.now(UTC))
        return [r for r in self.pending() if r.due_at <= moment]

    def mark_done(self, reminder_id: int) -> None:
        with self._db.session() as session:
            record = session.get(ReminderRecord, reminder_id)
            if record is not None:
                record.done = True

    def cancel(self, reminder_id: int) -> bool:
        with self._db.session() as session:
            record = session.get(ReminderRecord, reminder_id)
            if record is None or record.done:
                return False
            record.done = True
            return True
