"""Tools that look at the desktop: capture_screen and read_clipboard.

Both can expose private information, so both require the user's confirmation every time.
The actual capture/read runs in the UI (Qt main thread) through injected callables, which
keeps this module free of any UI dependency.
"""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, Field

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


class ReadScreenTextTool(BaseTool):
    """Reads the text on the screen with OCR (works with models that cannot see images)."""

    name = "read_screen_text"
    description = (
        "Takes a screenshot and reads the TEXT on it with OCR (Tesseract). Use it when the user "
        "asks what is written on their screen, to translate, summarize or copy text they are "
        "looking at. The user must confirm each capture."
    )
    args_schema = _NoArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True
    MAX_CHARS = 6000

    def __init__(self, capture_png: Callable[[], bytes | None], ocr: Callable[[bytes], str] | None = None) -> None:
        self._capture_png = capture_png
        self._ocr = ocr

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        ocr = self._ocr or _default_ocr()
        if ocr is None:
            msg = "OCR is not available: install Tesseract (https://github.com/UB-Mannheim/tesseract/wiki)."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        png = self._capture_png()
        if not png:
            msg = "The screenshot could not be taken."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        text = ocr(png).strip()
        if not text:
            return ToolResult(tool_name=self.name, success=True, summary="No readable text on the screen.", data={})
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Read {len(text)} characters from the screen.",
            data={"text": text[: self.MAX_CHARS], "truncated": len(text) > self.MAX_CHARS},
        )


def _default_ocr() -> Callable[[bytes], str] | None:
    from knowledge.ocr import get_engine

    engine = get_engine()
    return engine._read_image if engine is not None else None


class ClipboardHistory:
    """The last texts the user copied, kept only in memory (never written to disk)."""

    def __init__(self, size: int = 20) -> None:
        self.size = size
        self._items: list[str] = []

    def add(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if text in self._items:
            self._items.remove(text)
        self._items.insert(0, text)
        del self._items[self.size :]

    def items(self) -> list[str]:
        return list(self._items)

    def clear(self) -> None:
        self._items.clear()


class _HistoryArgs(BaseModel):
    count: int = Field(default=10, ge=1, le=20, description="How many recent items to return (1-20).")


class ClipboardHistoryTool(BaseTool):
    name = "clipboard_history"
    description = (
        "Lists the texts the user copied recently (newest first, only while Bardo is open). Use it "
        "when the user asks for something they copied before, e.g. 'what did I copy earlier?'. "
        "The user must confirm, since copied text can be private."
    )
    args_schema = _HistoryArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def __init__(self, history: ClipboardHistory) -> None:
        self._history = history

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, _HistoryArgs)
        items = self._history.items()[: args.count]
        if not items:
            msg = "Nothing was copied since Bardo started."
            return ToolResult(tool_name=self.name, success=True, summary=msg, data={"items": []})
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"{len(items)} recent clipboard item(s), newest first.",
            data={"items": [{"position": i + 1, "text": text[:1500]} for i, text in enumerate(items)]},
        )
