"""Tools: set_reminder, list_reminders, cancel_reminder (local notifications)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, Field, field_validator, model_validator

from core.permissions import PermissionLevel, PermissionManager
from core.when import parse_when, without_lead
from memory.reminders import ReminderStore
from tools.registry import BaseTool, ToolResult

_TIME = re.compile(r"^([01]?\d|2[0-3])[:hH]([0-5]\d)$")


class SetReminderArgs(BaseModel):
    message: str = Field(..., description="What to remind the user about.")
    minutes: int | None = Field(default=None, ge=1, le=60 * 24 * 30, description="Remind in this many minutes.")
    at: str | None = Field(default=None, description="Or a local clock time 'HH:MM' (today, or tomorrow if past).")
    when: str | None = Field(
        default=None,
        description="Or the time in the user's own words: 'amanhã às 9h', 'sexta às 15h', 'todo dia às 8'.",
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return cleaned

    @model_validator(mode="after")
    def one_time(self) -> SetReminderArgs:
        if self.at is not None and not _TIME.match(self.at.strip()) and self.when is None:
            self.at, self.when = None, self.at  # words in the wrong place
        if sum(value is not None for value in (self.minutes, self.at, self.when)) != 1:
            raise ValueError("Give one of 'minutes', 'at' (HH:MM) or 'when' (words).")
        if self.when is not None and parse_when(self.when) is None:
            raise ValueError("'when' was not understood. Use words like 'amanhã às 9h' or 'todo dia às 8'.")
        if self.at is not None and not _TIME.match(self.at.strip()):
            raise ValueError("'at' must be a time like 18:30.")
        return self

    def repeats(self) -> str:
        found = parse_when(self.when) if self.when else None
        return found.repeat if found is not None else ""

    def due_at(self, now: datetime) -> datetime:
        if self.when is not None:
            found = parse_when(self.when, now)
            assert found is not None
            return found.due.astimezone(UTC)
        if self.minutes is not None:
            return now + timedelta(minutes=self.minutes)
        match = _TIME.match((self.at or "").strip())
        assert match is not None
        local_now = now.astimezone()
        due = local_now.replace(hour=int(match.group(1)), minute=int(match.group(2)), second=0, microsecond=0)
        if due <= local_now:
            due += timedelta(days=1)
        return due.astimezone(UTC)


def _clock_of(due: datetime) -> tuple[int, int]:
    local = due.astimezone()
    return local.hour, local.minute


class SetReminderTool(BaseTool):
    name = "set_reminder"
    description = (
        "Schedules a local reminder that pops up as a desktop notification and stays in the user's "
        "notebook. Any day, also repeating. Use it for 'me lembra de…', timers and alarms."
    )
    args_schema = SetReminderArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, store: ReminderStore) -> None:
        self._store = store

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, SetReminderArgs)
        now = datetime.now(UTC)
        message, due, repeat = args.message, args.due_at(now), args.repeats()
        # Models tend to leave the time in the message, and to forget that it repeats.
        said = parse_when(message, now)
        if said is not None and said.rest and (said.due.hour, said.due.minute) == _clock_of(due):
            message, repeat = said.rest, repeat or said.repeat
            if said.repeat:
                due = said.due.astimezone(UTC)
        reminder = self._store.add(without_lead(message), due, repeat)
        local = reminder.due_at.astimezone()
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Reminder #{reminder.id} set for {local:%d/%m %H:%M}: {reminder.message}",
            data={
                "id": reminder.id,
                "message": reminder.message,
                "due_local": local.strftime("%Y-%m-%d %H:%M"),
                "repeats": reminder.repeat or "no",
            },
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
