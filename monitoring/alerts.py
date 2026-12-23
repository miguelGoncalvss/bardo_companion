"""Resource alerts with persistence and hysteresis, so they neither miss nor flicker."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from monitoring.system_monitor import SystemSnapshot


@dataclass(frozen=True)
class Alert:
    key: str  # "disk" | "ram"
    value: float


class SystemAlerts:
    """Raises an alert when a resource stays above its threshold for ``sustain`` polls.

    It clears only once the value drops ``hysteresis`` points below the threshold.
    ``evaluate`` returns the active alerts; ``newly_raised`` those that just started
    (used for one-off notifications).
    """

    def __init__(
        self, disk_threshold: float = 90.0, ram_threshold: float = 90.0, sustain: int = 3, hysteresis: float = 3.0
    ) -> None:
        self._thresholds = {"disk": disk_threshold, "ram": ram_threshold}
        self._sustain = {"disk": 1, "ram": sustain}  # disk usage does not spike; RAM does
        self._hysteresis = hysteresis
        self._streak = {"disk": 0, "ram": 0}
        self._active: dict[str, float] = {}
        self.newly_raised: list[Alert] = []

    def evaluate(self, snapshot: SystemSnapshot) -> list[Alert]:
        self.newly_raised = []
        for key, value in (("disk", snapshot.disk_percent), ("ram", snapshot.ram_percent)):
            threshold = self._thresholds[key]
            if key in self._active:
                if value < threshold - self._hysteresis:
                    del self._active[key]
                    self._streak[key] = 0
                else:
                    self._active[key] = value
                continue
            self._streak[key] = self._streak[key] + 1 if value >= threshold else 0
            if self._streak[key] >= self._sustain[key]:
                self._active[key] = value
                self.newly_raised.append(Alert(key, value))
        return [Alert(k, v) for k, v in self._active.items()]


# How long a resource must stay full before a notification, and the time between two of them.
NOTICE_AFTER = {"disk": timedelta(0), "ram": timedelta(minutes=5)}
NOTICE_REST = {"disk": timedelta(days=7), "ram": timedelta(days=1)}


class AlertNotices:
    """Which active alerts deserve a notification: the page shows them all, the desktop few.

    A disk stays full for weeks and memory fills up many times a day; saying it again each
    time teaches the user to ignore it. Memory must also stay full for a few minutes.
    """

    def __init__(self, notified: dict[str, str] | None = None) -> None:
        self.notified = dict(notified or {})  # key -> ISO time of the last notification
        self._since: dict[str, datetime] = {}

    def due(self, active: list[Alert], now: datetime) -> list[Alert]:
        keys = {alert.key for alert in active}
        self._since = {key: self._since.get(key, now) for key in keys}
        ready = []
        for alert in active:
            if now - self._since[alert.key] < NOTICE_AFTER[alert.key] or not self._rested(alert.key, now):
                continue
            self.notified[alert.key] = now.isoformat(timespec="seconds")
            ready.append(alert)
        return ready

    def _rested(self, key: str, now: datetime) -> bool:
        try:
            last = datetime.fromisoformat(self.notified[key])
        except (KeyError, ValueError):
            return True
        return not timedelta(0) <= now - last < NOTICE_REST[key]
