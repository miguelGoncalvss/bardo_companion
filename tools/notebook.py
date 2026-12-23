"""Tools: what the conversation can do with the user's notebook (sticky notes and tasks)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from core.permissions import PermissionLevel, PermissionManager
from core.when import parse_when
from memory.notebook import Notebook, Sticky
from tools.registry import BaseTool, ToolResult

MAX_ITEMS = 20


def describe(sticky: Sticky) -> dict[str, object]:
    """A note as the model reads it, times in the user's clock."""
    found: dict[str, object] = {"id": sticky.id, "kind": "task" if sticky.task else "note", "text": sticky.text[:300]}
    if sticky.due_at is not None:
        found["when"] = sticky.due_at.astimezone().strftime("%Y-%m-%d %H:%M")
        if sticky.repeat:
            found["repeats"] = sticky.repeat
        if sticky.late():
            found["late"] = True
    return found


class NotebookAddArgs(BaseModel):
    items: list[str] = Field(
        ...,
        description="One entry per note or task, in the user's words. Keep any time: 'dentista amanhã às 15h'.",
    )
    kind: Literal["task", "note"] = Field(default="task", description="'task' has a box to tick; 'note' is just text.")

    @field_validator("items", mode="before")
    @classmethod
    def one_is_fine(cls, value: object) -> object:
        return [value] if isinstance(value, str) else value

    @field_validator("items")
    @classmethod
    def not_empty(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item.strip()]
        if not cleaned:
            raise ValueError("Give at least one item.")
        return cleaned[:MAX_ITEMS]


class NotebookAddTool(BaseTool):
    name = "notebook_add"
    description = (
        "Puts sticky notes or tasks in the user's notebook: shopping lists, to-dos, quick notes "
        "('anota', 'adiciona na lista', 'preciso fazer'). An item that names a time also reminds the user."
    )
    args_schema = NotebookAddArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, notebook: Notebook) -> None:
        self._notebook = notebook

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, NotebookAddArgs)
        made: list[Sticky] = []
        for item in reversed(args.items):  # the newest goes first: this keeps the order they were said in
            when = parse_when(item)
            if when is not None and when.rest:
                made.append(self._notebook.add(when.rest, True, when.due, when.repeat))
            else:
                made.append(self._notebook.add(item, args.kind == "task"))
        made.reverse()
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Added {len(made)} to the notebook.",
            data={"added": [describe(s) for s in made]},
        )


class _NoArgs(BaseModel):
    pass


class NotebookListTool(BaseTool):
    name = "notebook_list"
    description = "Reads the user's notebook: open tasks, notes and reminders (id, text, time, late or not)."
    args_schema = _NoArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, notebook: Notebook) -> None:
        self._notebook = notebook

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        found = self._notebook.open()
        now = datetime.now(UTC).astimezone()
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"{len(found)} open in the notebook. Now it is {now:%Y-%m-%d %H:%M}.",
            data={"notebook": [describe(s) for s in found]},
        )


class NotebookDoneArgs(BaseModel):
    id: int = Field(..., ge=1, description="Id from notebook_list.")


class NotebookDoneTool(BaseTool):
    name = "notebook_done"
    description = "Ticks a task of the notebook as done, by id (get the id from notebook_list first)."
    args_schema = NotebookDoneArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, notebook: Notebook) -> None:
        self._notebook = notebook

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, NotebookDoneArgs)
        sticky = self._notebook.get(args.id)
        if sticky is None or sticky.done:
            msg = f"Nothing open with id {args.id}. Use notebook_list to see the ids."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        self._notebook.set_done(args.id)
        return ToolResult(tool_name=self.name, success=True, summary=f"Done: {sticky.text[:120]}", data={"id": args.id})
