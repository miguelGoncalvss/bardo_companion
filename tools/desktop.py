"""Tools that look at the desktop: capture_screen and read_clipboard.

Both can expose private information, so both require the user's confirmation every time.
The actual capture/read runs in the UI (Qt main thread) through injected callables, which
keeps this module free of any UI dependency.
"""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel

from core.permissions import PermissionLevel, PermissionManager
from tools.registry import BaseTool, ToolResult

MAX_CLIPBOARD_CHARS = 8000


class _NoArgs(BaseModel):
    pass


class CaptureScreenTool(BaseTool):
    name = "capture_screen"
    description = (
        "Takes a screenshot of the user's screen so you can see it (requires a vision model). Use it "
        "when the user asks what is on their screen or to look at something they are seeing. The "
        "user must confirm each capture."
    )
    args_schema = _NoArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def __init__(self, capture: Callable[[], str | None]) -> None:
        self._capture = capture

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        path = self._capture()
        if not path:
            msg = "The screenshot could not be taken."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        # The assistant attaches ``image_path`` to the tool message for the vision model.
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary="Screenshot taken and attached. Describe what you see.",
            data={"image_path": path},
        )


class ReadClipboardTool(BaseTool):
    name = "read_clipboard"
    description = (
        "Reads the text the user copied (clipboard), e.g. to translate, explain or rewrite it. The "
        "user must confirm each read."
    )
    args_schema = _NoArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def __init__(self, read: Callable[[], str]) -> None:
        self._read = read

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        text = (self._read() or "").strip()
        if not text:
            msg = "The clipboard has no text."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        truncated = len(text) > MAX_CLIPBOARD_CHARS
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Read {len(text)} characters from the clipboard.",
            data={"text": text[:MAX_CLIPBOARD_CHARS], "truncated": truncated},
        )
