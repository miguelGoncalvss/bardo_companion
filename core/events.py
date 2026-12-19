"""Session activity logging and lightweight event notifications."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from core.states import BardoState


@dataclass(frozen=True)
class ActivityEntry:
    """Single recorded activity item formatted via localization keys."""

    message_key: str
    state: BardoState = BardoState.IDLE
    params: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)


ActivityListener = Callable[[ActivityEntry], None]


class ActivityLog:
    """Bounded in-memory feed of recent session events."""

    def __init__(self, max_entries: int = 40) -> None:
        self._entries: deque[ActivityEntry] = deque(maxlen=max_entries)
        self._listeners: list[ActivityListener] = []

    def record(
        self,
        message_key: str,
        state: BardoState = BardoState.IDLE,
        **params: Any,
    ) -> ActivityEntry:
        entry = ActivityEntry(message_key=message_key, state=state, params=dict(params))
        self._entries.appendleft(entry)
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
