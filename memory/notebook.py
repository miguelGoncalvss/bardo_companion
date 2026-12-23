"""The notebook: sticky notes that may be a task, and may have a time to be reminded of."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select

from core.when import REPEATS, next_time
from memory.database import DatabaseManager, NotebookRecord

logger = logging.getLogger(__name__)

COLORS = ("yellow", "blue", "green", "pink")
MAX_TEXT = 4000


@dataclass(frozen=True)
class Sticky:
    id: int
    text: str
    task: bool = False
    done: bool = False
    due_at: datetime | None = None  # aware, UTC
    repeat: str = ""
    color: str = "yellow"
    notified: bool = False  # the reminder already rang

    def late(self, now: datetime | None = None) -> bool:
        return self.due_at is not None and not self.done and self.due_at <= (now or datetime.now(UTC))


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _sticky(r: NotebookRecord) -> Sticky:
    due = _aware(r.due_at) if r.due_at is not None else None
    return Sticky(r.id, r.text, r.task, r.done, due, r.repeat, r.color, r.notified)


class Notebook:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db
        # Told after every change, from whatever thread made it.
        self.listeners: list[Callable[[], None]] = []

    def _changed(self) -> None:
        for listener in list(self.listeners):
            try:
                listener()
            except Exception as exc:
                logger.warning("Notebook listener failed: %s", exc)

    # ----- reading -----------------------------------------------------------------------

    def get(self, sticky_id: int) -> Sticky | None:
        with self._db.session() as session:
            record = session.get(NotebookRecord, sticky_id)
            return _sticky(record) if record is not None else None

    def open(self) -> list[Sticky]:
        """Everything not done, in the order the user left them."""
        with self._db.session() as session:
            query = select(NotebookRecord).where(NotebookRecord.done.is_(False)).order_by(NotebookRecord.position)
            return [_sticky(r) for r in session.scalars(query)]

    def finished(self, limit: int = 100) -> list[Sticky]:
        with self._db.session() as session:
            query = select(NotebookRecord).where(NotebookRecord.done.is_(True))
            query = query.order_by(NotebookRecord.updated_at.desc()).limit(limit)
            return [_sticky(r) for r in session.scalars(query)]

    def today(self, now: datetime | None = None) -> list[Sticky]:
        """What is due today or late, the earliest first."""
        end = (now or datetime.now()).astimezone().replace(hour=23, minute=59, second=59)
        found = [s for s in self.open() if s.due_at is not None and s.due_at <= end]
        return sorted(found, key=lambda s: s.due_at or end)

    # ----- writing -------------------------------------------------------------------------

    def add(
        self, text: str, task: bool = False, due_at: datetime | None = None, repeat: str = "", color: str = ""
    ) -> Sticky:
        """A new note goes first, where it is seen."""
        cleaned = text.strip()[:MAX_TEXT]
        if not cleaned:
            raise ValueError("A note cannot be empty.")
        with self._db.session() as session:
            first = session.scalar(select(func.min(NotebookRecord.position)))
            record = NotebookRecord(
                text=cleaned,
                task=task,
                done=False,
                due_at=_aware(due_at) if due_at else None,
                repeat=repeat if repeat in REPEATS and due_at else "",
                color=color if color in COLORS else "blue" if due_at else "green" if task else "yellow",
                position=(first if first is not None else 0.0) - 1.0,
                notified=False,
            )
            session.add(record)
            session.flush()
            made = _sticky(record)
        self._changed()
        return made

    def _update(self, sticky_id: int, quiet: bool = False, **values: object) -> Sticky | None:
        with self._db.session() as session:
            record = session.get(NotebookRecord, sticky_id)
            if record is None:
                return None
            for name, value in values.items():
                setattr(record, name, value)
            session.flush()
            made = _sticky(record)
        if not quiet:
            self._changed()
        return made

    def write(self, sticky_id: int, text: str) -> Sticky | None:
        """Change the words (the page that shows them already knows)."""
        cleaned = text.strip()[:MAX_TEXT]
        return self._update(sticky_id, quiet=True, text=cleaned) if cleaned else None

    def set_task(self, sticky_id: int, task: bool) -> Sticky | None:
        return self._update(sticky_id, task=task)

    def set_color(self, sticky_id: int, color: str) -> Sticky | None:
        return self._update(sticky_id, color=color) if color in COLORS else None

    def remind(self, sticky_id: int, due_at: datetime | None, repeat: str = "") -> Sticky | None:
        """Set, move or (with None) take away the time."""
        if repeat not in REPEATS or due_at is None:
            repeat = ""
        return self._update(sticky_id, due_at=_aware(due_at) if due_at else None, repeat=repeat, notified=False)

    def set_done(self, sticky_id: int, done: bool = True, now: datetime | None = None) -> Sticky | None:
        """Done; something that repeats goes on to its next time instead."""
        sticky = self.get(sticky_id)
        if sticky is None:
            return None
        if done and sticky.repeat and sticky.due_at is not None:
            now = (now or datetime.now()).astimezone()
            after = max(now, sticky.due_at.astimezone(now.tzinfo))
            due = next_time(sticky.due_at, sticky.repeat, after)
            return self._update(sticky_id, due_at=_aware(due), notified=False)
        return self._update(sticky_id, done=done)

    def delete(self, sticky_id: int) -> bool:
        with self._db.session() as session:
            record = session.get(NotebookRecord, sticky_id)
            if record is None:
                return False
            session.delete(record)
        self._changed()
        return True

    def move(self, sticky_id: int, before: int | None) -> None:
        """Put a note right before another one (None = at the end)."""
        order = [s.id for s in self.open() if s.id != sticky_id]
        order.insert(order.index(before) if before in order else len(order), sticky_id)
        with self._db.session() as session:
            for place, item in enumerate(order):
                record = session.get(NotebookRecord, item)
                if record is not None:
                    record.position = float(place)
        self._changed()

    # ----- reminders ---------------------------------------------------------------------------

    def ringing(self, now: datetime | None = None) -> list[Sticky]:
        """Reminders whose time has come and that did not ring yet."""
        moment = _aware(now or datetime.now(UTC))
        for sticky in self.open():  # what repeats rings again next time, ticked or not
            if sticky.notified and sticky.repeat and sticky.due_at is not None:
                due = sticky.due_at.astimezone()
                while (coming := next_time(due, sticky.repeat, due)) <= moment:
                    due = coming
                if _aware(due) != sticky.due_at:
                    self._update(sticky.id, quiet=True, due_at=_aware(due), notified=False)
        found = [s for s in self.open() if s.due_at is not None and not s.notified and s.due_at <= moment]
        return sorted(found, key=lambda s: s.due_at or moment)

    def rang(self, sticky_id: int) -> None:
        """It stays in the notebook, late, until the user says it is done."""
        self._update(sticky_id, notified=True)
