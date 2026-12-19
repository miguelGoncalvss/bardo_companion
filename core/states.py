"""Operational states for Bardo's status indicator and orchestrator."""

from __future__ import annotations

from enum import Enum


class BardoState(str, Enum):
    """Distinct operational states of Bardo."""

    IDLE = "idle"
    THINKING = "thinking"
    EXECUTING = "executing"
    SUCCESS = "success"
    ERROR = "error"

    @property
    def label_key(self) -> str:
        return f"state.{self.value}"

    @property
    def description_key(self) -> str:
        return f"state.{self.value}.desc"
