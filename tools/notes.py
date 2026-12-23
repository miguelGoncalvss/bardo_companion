"""Tool: save_note — writes a Markdown note into the notes folder of the knowledge base."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from core.export import safe_filename
from core.permissions import PermissionLevel, PermissionManager
from tools.registry import BaseTool, ToolResult


class SaveNoteArgs(BaseModel):
    title: str = Field(..., description="Short title of the note.")
    content: str = Field(..., description="The note in Markdown.")

    @field_validator("title", "content")
    @classmethod
    def not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Cannot be empty.")
        return value.strip()


class SaveNoteTool(BaseTool):
    name = "save_note"
    description = (
        "Writes a long Markdown document (summary, decision, how-to from this chat) into the user's notes "
        "folder, which is part of the knowledge base, so it can be found later with "
        "search_knowledge. For short notes, lists and to-dos use notebook_add. The user must confirm first."
    )
    args_schema = SaveNoteArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def __init__(self, notes_dir: Path, on_saved: Callable[[Path], None] | None = None) -> None:
        self._dir = notes_dir
        self._on_saved = on_saved

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, SaveNoteArgs)
        self._dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now()
        base = f"{stamp:%Y-%m-%d} {safe_filename(args.title, 'nota')}"
        path = self._dir / f"{base}.md"
        counter = 2
        while path.exists():  # never overwrite an existing note
            path = self._dir / f"{base} ({counter}).md"
            counter += 1
        path.write_text(f"# {args.title}\n\n*{stamp:%d/%m/%Y %H:%M}*\n\n{args.content}\n", encoding="utf-8")
        if self._on_saved is not None:
            self._on_saved(path)
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Note saved as {path.name} in the knowledge base.",
            data={"path": str(path), "name": path.name},
        )
