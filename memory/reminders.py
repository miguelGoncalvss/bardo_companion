"""Reminders as the conversation tools see them: notes of the notebook that have a time."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from memory.database import DatabaseManager
from memory.notebook import Notebook, Sticky


@dataclass(frozen=True)
class Reminder:
    id: int
    message: str
    due_at: datetime  # aware, UTC
    repeat: str = ""


def _reminder(sticky: Sticky) -> Reminder:
    assert sticky.due_at is not None
    return Reminder(sticky.id, sticky.text, sticky.due_at, sticky.repeat)


class ReminderStore:
    def __init__(self, db: DatabaseManager, notebook: Notebook | None = None) -> None:
        self.notebook = notebook or Notebook(db)

    def add(self, message: str, due_at: datetime, repeat: str = "") -> Reminder:
        return _reminder(self.notebook.add(message.strip()[:300], task=True, due_at=due_at, repeat=repeat))

    def pending(self) -> list[Reminder]:
        waiting = [s for s in self.notebook.open() if s.due_at is not None and not s.notified]
        return sorted(map(_reminder, waiting), key=lambda r: r.due_at)

    def due(self, now: datetime | None = None) -> list[Reminder]:
        return [_reminder(s) for s in self.notebook.ringing(now or datetime.now(UTC))]

    def mark_done(self, reminder_id: int) -> None:
        self.notebook.set_done(reminder_id)

    def cancel(self, reminder_id: int) -> bool:
        """Drop the time; the words stay in the notebook as a task."""
        sticky = self.notebook.get(reminder_id)
        if sticky is None or sticky.done or sticky.due_at is None:
            return False
        self.notebook.remind(reminder_id, None)
        return True
