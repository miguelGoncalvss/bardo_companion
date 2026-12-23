"""Tool: read_file — returns a file's text (authorized folders only) for summaries and Q&A."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from core.permissions import PermissionLevel, PermissionManager
from knowledge.documents import SUPPORTED_EXTENSIONS, read_text
from tools.known_places import user_path
from tools.registry import BaseTool, ToolResult

# ~3k tokens of text: leaves room for the question and the answer in an 8k context.
MAX_CHARS = 12_000


class ReadFileArgs(BaseModel):
    path: str = Field(..., description="Full path of the file (Markdown, text, code, PDF or Word).")
    max_chars: int = Field(default=MAX_CHARS, ge=500, le=MAX_CHARS, description="Maximum characters to return.")

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        cleaned = value.strip().strip("\"'")
        if not cleaned:
            raise ValueError("Path cannot be empty.")
        return cleaned


class ReadFileTool(BaseTool):
    name = "read_file"
    description = (
        "Reads the text of a file inside the user's authorized folders (Markdown, text, code, PDF, "
        "Word) so you can summarize it or answer questions about it. Use search_files first if you "
        "only know part of the name. Long files are cut; say so when summarizing."
    )
    args_schema = ReadFileArgs
    permission_level = PermissionLevel.FS_READ
    requires_confirmation = False

    def folder_needed(self, args: BaseModel) -> Path | None:
        assert isinstance(args, ReadFileArgs)
        path = user_path(args.path)
        return path.parent if path.is_file() else None

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, ReadFileArgs)
        path = user_path(args.path)
        if not permissions.is_path_authorized(path):
            msg = f"Access denied: '{args.path}' is outside the user's authorized directories."
            return ToolResult(tool_name=self.name, success=False, denied=True, summary=msg, error=msg)
        if not path.is_file():
            msg = f"File not found: {path}"
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            msg = f"Unsupported file type '{path.suffix}'. Supported: text, Markdown, code, PDF and Word."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        text = read_text(path).strip()
        if not text:
            msg = f"No readable text in {path.name} (it may be a scanned PDF or empty)."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        truncated = len(text) > args.max_chars
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Read {path.name} ({len(text)} characters{', truncated' if truncated else ''}).",
            data={
                "path": str(path),
                "name": path.name,
                "characters": len(text),
                "truncated": truncated,
                "text": text[: args.max_chars],
            },
        )
