"""Tools: set_reminder, list_reminders, cancel_reminder (local notifications)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, Field, field_validator, model_validator

from core.permissions import PermissionLevel, PermissionManager
from memory.reminders import ReminderStore
from tools.registry import BaseTool, ToolResult

_TIME = re.compile(r"^([01]?\d|2[0-3])[:hH]([0-5]\d)$")


class SetReminderArgs(BaseModel):
    message: str = Field(..., description="What to remind the user about.")
    minutes: int | None = Field(default=None, ge=1, le=60 * 24 * 30, description="Remind in this many minutes.")
    at: str | None = Field(default=None, description="Or a local clock time 'HH:MM' (today, or tomorrow if past).")

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return cleaned

    @model_validator(mode="after")
    def one_time(self) -> SetReminderArgs:
        if (self.minutes is None) == (self.at is None):
            raise ValueError("Give either 'minutes' or 'at' (HH:MM).")
        if self.at is not None and not _TIME.match(self.at.strip()):
            raise ValueError("'at' must be a time like 18:30.")
        return self

    def due_at(self, now: datetime) -> datetime:
        if self.minutes is not None:
            return now + timedelta(minutes=self.minutes)
        match = _TIME.match((self.at or "").strip())
        assert match is not None
        local_now = now.astimezone()
        due = local_now.replace(hour=int(match.group(1)), minute=int(match.group(2)), second=0, microsecond=0)
        if due <= local_now:
            due += timedelta(days=1)
        return due.astimezone(UTC)


class SetReminderTool(BaseTool):
    name = "set_reminder"
    description = (
        "Schedules a local reminder that pops up as a desktop notification, in N minutes or at a "
        "clock time (HH:MM). Use it for 'me lembra de…', timers and alarms."
    )
    args_schema = SetReminderArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, store: ReminderStore) -> None:
        self._store = store

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, SetReminderArgs)
        reminder = self._store.add(args.message, args.due_at(datetime.now(UTC)))
        local = reminder.due_at.astimezone()
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Reminder #{reminder.id} set for {local:%d/%m %H:%M}: {reminder.message}",
            data={"id": reminder.id, "message": reminder.message, "due_local": local.strftime("%Y-%m-%d %H:%M")},
        )


class _NoArgs(BaseModel):
    pass


class ListRemindersTool(BaseTool):
    name = "list_reminders"
    description = "Lists the user's pending reminders (id, time, message)."
    args_schema = _NoArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, store: ReminderStore) -> None:
        self._store = store

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        items = [
            {"id": r.id, "due_local": r.due_at.astimezone().strftime("%Y-%m-%d %H:%M"), "message": r.message}
            for r in self._store.pending()
        ]
        return ToolResult(
            tool_name=self.name, success=True, summary=f"{len(items)} pending reminder(s).", data={"reminders": items}
        )


class CancelReminderArgs(BaseModel):
    id: int = Field(..., ge=1, description="Reminder id (from list_reminders).")


class CancelReminderTool(BaseTool):
    name = "cancel_reminder"
    description = "Cancels a pending reminder by id."
    args_schema = CancelReminderArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, store: ReminderStore) -> None:
        self._store = store

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, CancelReminderArgs)
        if self._store.cancel(args.id):
            return ToolResult(tool_name=self.name, success=True, summary=f"Reminder #{args.id} cancelled.")
        msg = f"No pending reminder #{args.id}."
        return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
