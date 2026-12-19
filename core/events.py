"""Session activity logging and lightweight event notifications."""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from core.states import BardoState

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ActivityEntry:
    """Single recorded activity item formatted via localization keys."""

    message_key: str
    state: BardoState = BardoState.IDLE
    params: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)


ActivityListener = Callable[[ActivityEntry], None]


class ActivityStore(Protocol):
    """Persistence for the activity feed (implemented in memory/activity_store.py)."""

    def save(self, entry: ActivityEntry) -> None: ...
    def load_recent(self, limit: int) -> list[ActivityEntry]: ...


class ActivityLog:
    """Bounded in-memory feed of recent session events."""

    def __init__(self, max_entries: int = 40) -> None:
        self._entries: deque[ActivityEntry] = deque(maxlen=max_entries)
        self._listeners: list[ActivityListener] = []
        self._store: ActivityStore | None = None

    def attach_store(self, store: ActivityStore) -> None:
        """Persist new entries and pre-load the latest ones from earlier sessions."""
        self._store = store
        try:
            history = store.load_recent(self._entries.maxlen or 40)
        except Exception as exc:
            logger.warning("Could not load activity history: %s", exc)
            history = []
        known = {(e.message_key, e.timestamp) for e in self._entries}
        for entry in history:  # newest first
            if (entry.message_key, entry.timestamp) not in known:
                self._entries.append(entry)

    def record(
        self,
        message_key: str,
        state: BardoState = BardoState.IDLE,
        **params: Any,
    ) -> ActivityEntry:
        entry = ActivityEntry(message_key=message_key, state=state, params=dict(params))
        self._entries.appendleft(entry)
        if self._store is not None:
            try:
                self._store.save(entry)
            except Exception as exc:
                logger.warning("Could not persist activity entry: %s", exc)
        for listener in list(self._listeners):
            listener(entry)
        return entry

    @property
    def entries(self) -> list[ActivityEntry]:
        return list(self._entries)

    def subscribe(self, listener: ActivityListener) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def unsubscribe(self, listener: ActivityListener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)
