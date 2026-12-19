"""Qt background workers bridging Bardo's pure-Python core to PySide6 signals."""

from __future__ import annotations

import logging
import threading
from typing import Any

from PySide6.QtCore import QThread, Signal

from ai.model_manager import ModelManager
from ai.ollama_client import OllamaError
from ai.schemas import ChatOptions, HealthStatus, StreamChunk
from core.assistant import BardoAssistant, GenerationResult
from core.permissions import ToolConfirmationRequest
from tools.registry import ToolResult

logger = logging.getLogger(__name__)


class HealthCheckWorker(QThread):
    """Checks Ollama connectivity and installed models off the UI thread."""

    completed = Signal(object)  # HealthStatus

    def __init__(self, model_manager: ModelManager, parent=None) -> None:
        super().__init__(parent)
        self._model_manager = model_manager

    def run(self) -> None:
        try:
            status: HealthStatus = self._model_manager.check_status()
        except Exception as exc:
            logger.exception("Unexpected error during Ollama health check: %s", exc)
            status = HealthStatus(
                available=False,
                base_url="",
                error=str(exc),
            )
        self.completed.emit(status)


class KnowledgeIndexWorker(QThread):
    """Indexes the knowledge folders off the UI thread, with progress and cancellation."""

    progress = Signal(int, int, str)  # done, total, file name
    completed = Signal(object)  # IndexReport
    failed = Signal(str)

    def __init__(self, index_function, parent=None) -> None:
        super().__init__(parent)
        self._index = index_function
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            report = self._index(progress=self.progress.emit, cancel=self._cancel)
            self.completed.emit(report)
        except Exception as exc:
            logger.exception("Knowledge indexing failed: %s", exc)
            self.failed.emit(str(exc))


class SummaryWorker(QThread):
    """Refreshes the conversation summary in the background after a reply."""

    def __init__(self, summarize, parent=None) -> None:
        super().__init__(parent)
        self._summarize = summarize

    def run(self) -> None:
        try:
            self._summarize()
        except Exception as exc:
            logger.warning("Conversation summary failed: %s", exc)


class ModelResidencyWorker(QThread):
    """Reads /api/ps off the UI thread to learn how much of the model is on the GPU."""

    completed = Signal(object)  # float | None

    def __init__(self, model_manager: ModelManager, parent=None) -> None:
        super().__init__(parent)
        self._model_manager = model_manager

    def run(self) -> None:
        self.completed.emit(self._model_manager.refresh_residency())


class ChatStreamWorker(QThread):
    """Streams an assistant turn (including controlled tool calls) in a background thread."""

    chunk_received = Signal(str)
    thinking_received = Signal(str)  # reasoning deltas (only when the model thinks)
    tool_started = Signal(str, object)  # tool_name, dict[str, Any]
    tool_finished = Signal(object)  # ToolResult
    confirmation_requested = Signal(object, object, object)  # ToolConfirmationRequest, Event, list[bool]
    finished_reply = Signal(object)  # GenerationResult
    failed = Signal(str)

    def __init__(
        self,
        assistant: BardoAssistant,
        user_text: str,
        options: ChatOptions | None = None,
        parent=None,
        images: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._assistant = assistant
        self._user_text = user_text
        self._options = options
        self._images = list(images or [])
        self._pending_confirm_event: threading.Event | None = None
        self._stop_requested = False

    def run(self) -> None:
        def _handle_chunk(chunk: StreamChunk) -> None:
            if chunk.thinking:
                self.thinking_received.emit(chunk.thinking)
            if chunk.content:
                self.chunk_received.emit(chunk.content)

        def _handle_tool_start(tool_name: str, args: dict[str, Any]) -> None:
            self.tool_started.emit(tool_name, args)

        def _handle_tool_result(result: ToolResult) -> None:
            self.tool_finished.emit(result)

        def _request_confirmation(req: ToolConfirmationRequest) -> bool:
            if self._stop_requested:
                return False
            wait_event = threading.Event()
            decision: list[bool] = [False]
            self._pending_confirm_event = wait_event
            self.confirmation_requested.emit(req, wait_event, decision)
            wait_event.wait()
            self._pending_confirm_event = None
            return bool(decision[0]) and not self._stop_requested

        try:
            result: GenerationResult = self._assistant.generate_reply(
                user_text=self._user_text,
                options=self._options,
                on_chunk=_handle_chunk,
                on_tool_start=_handle_tool_start,
                on_tool_result=_handle_tool_result,
                confirmation_callback=_request_confirmation,
                images=self._images,
            )
            self.finished_reply.emit(result)
        except OllamaError as exc:
            logger.warning("Ollama error during chat stream: %s", exc)
            self.failed.emit(str(exc))
        except Exception as exc:
            logger.exception("Unexpected error during chat stream: %s", exc)
            self.failed.emit(str(exc))

    def request_stop(self) -> None:
        """Politely and promptly abort generation and any pending confirmation wait."""
        self._stop_requested = True
        if self._pending_confirm_event is not None:
            self._pending_confirm_event.set()
        self._assistant.stop_generation()
