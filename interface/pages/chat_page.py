"""Streaming conversational interface with Markdown, history, and cancellation."""

from __future__ import annotations

import json
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ai.schemas import GenerationStats
from core.assistant import GenerationResult
from core.orchestrator import BardoOrchestrator
from core.permissions import ToolConfirmationRequest
from core.states import BardoState
from interface.components.chat_message import ChatMessageWidget
from interface.components.icons import icon_pixmap, icon_size, make_icon
from interface.components.layout import divider
from interface.components.markdown_renderer import MarkdownRenderer
from interface.components.mascot import MascotWidget
from interface.styles.theme import PALETTE, repolish, set_tone
from interface.workers import ChatStreamWorker, SummaryWorker
from monitoring.gpu_monitor import GpuUsageSampler
from monitoring.system_monitor import CpuUsageSampler
from tools.registry import ToolResult


class _ChatInputEdit(QPlainTextEdit):
    """Multi-line chat input where Enter submits and Shift+Enter inserts a newline."""

    submit_requested = Signal()
    focus_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ComposerInput")
        self.setFixedHeight(48)
        self.setTabChangesFocus(True)

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                event.accept()
                self.submit_requested.emit()
                return
        super().keyPressEvent(event)


class ChatPage(QWidget):
    """Main interactive chat workspace with streaming, Markdown, and conversation history."""

    retry_connection_requested = Signal()
    memory_updated = Signal()
    tools_updated = Signal()
    # What Bardo is doing in the chat (listening/thinking/writing/coding/tool, or None).
    mood_changed = Signal(object, str)

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        self._renderer = MarkdownRenderer()
        self._worker: ChatStreamWorker | None = None
        self._summary_worker: SummaryWorker | None = None
        self._active_assistant_bubble: ChatMessageWidget | None = None
        self._message_widgets: list[ChatMessageWidget] = []
        self._updating_history_list = False
        self._mood: tuple[str | None, str] = (None, "")

        self._idle_reset_timer = QTimer(self)
        self._idle_reset_timer.setSingleShot(True)
        self._idle_reset_timer.setInterval(2600)
        self._idle_reset_timer.timeout.connect(self._return_to_idle_if_success)

        # Live per-reply metrics while a response is streaming
        # Ollama runs inference on the GPU, so GPU load is the headline figure;
        # CPU is still sampled (tooltip, or headline when no NVIDIA GPU is present).
        self._cpu_sampler = CpuUsageSampler()
        self._gpu_sampler = GpuUsageSampler()
        self._gen_started_at = 0.0
        self._first_chunk_at: float | None = None
        self._chunk_count = 0
        self._expect_thinking = True
        self._live_stats_timer = QTimer(self)
        self._live_stats_timer.setInterval(500)
        self._live_stats_timer.timeout.connect(self._update_live_stats)

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Left conversation history panel
        history_panel = QFrame(self)
        self._history_panel = history_panel
        self._history_forced: bool | None = None  # user's explicit show/hide, if any
        self._history_auto_visible = True
        history_panel.setObjectName("HistoryPanel")
        history_panel.setFixedWidth(248)
        history_panel.setStyleSheet(
            f"QFrame#HistoryPanel {{ border-right: 1px solid {PALETTE['border']}; }}"
        )
        history_layout = QVBoxLayout(history_panel)
        history_layout.setContentsMargins(12, 20, 12, 12)
        history_layout.setSpacing(10)

        self._new_chat_btn = QPushButton(history_panel)
        self._new_chat_btn.setObjectName("SecondaryButton")
        self._new_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_chat_btn.setIcon(make_icon("plus", PALETTE["text_primary"], 16))
        self._new_chat_btn.setIconSize(icon_size(16))
        self._new_chat_btn.clicked.connect(self._create_new_conversation)
        history_layout.addWidget(self._new_chat_btn)

        history_layout.addSpacing(6)
        self._history_header = QLabel(history_panel)
        self._history_header.setObjectName("SidebarCaption")
        history_layout.addWidget(self._history_header)

        self._history_list = QListWidget(history_panel)
        self._history_list.setObjectName("ConversationList")
        self._history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._history_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._history_list.setWordWrap(False)
        self._history_list.currentItemChanged.connect(self._on_conversation_selected)
        history_layout.addWidget(self._history_list, stretch=1)

        self._delete_chat_btn = QPushButton(history_panel)
        self._delete_chat_btn.setObjectName("GhostButton")
        self._delete_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._delete_chat_btn.setIcon(make_icon("trash", PALETTE["text_muted"], 16))
        self._delete_chat_btn.setIconSize(icon_size(16))
        self._delete_chat_btn.clicked.connect(self._delete_active_conversation)
        history_layout.addWidget(self._delete_chat_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        root_layout.addWidget(history_panel)

        # Right main chat column
        chat_col = QVBoxLayout()
        chat_col.setContentsMargins(28, 18, 28, 20)
        chat_col.setSpacing(10)

        # Header bar
        header_bar = QHBoxLayout()
        header_bar.setSpacing(10)
        self._history_toggle = QPushButton(self)
        self._history_toggle.setObjectName("IconButton")
        self._history_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._history_toggle.setFixedSize(30, 30)
        self._history_toggle.setIcon(make_icon("sidebar", PALETTE["text_secondary"], 17))
        self._history_toggle.setIconSize(icon_size(17))
        self._history_toggle.clicked.connect(self._toggle_history)
        header_bar.addWidget(self._history_toggle)
        self._title_label = QLabel(self)
        self._title_label.setObjectName("SectionTitle")
        self._title_label.setStyleSheet("font-size: 15px; padding-top: 0px;")
        header_bar.addWidget(self._title_label)

        self._model_badge = QLabel(self)
        self._model_badge.setObjectName("Badge")
        header_bar.addWidget(self._model_badge)

        header_bar.addStretch(1)

        self._auto_scroll_check = QCheckBox(self)
        self._auto_scroll_check.setChecked(self._orchestrator.settings.auto_scroll)
        header_bar.addWidget(self._auto_scroll_check)
        header_bar.addSpacing(6)

        self._clear_btn = QPushButton(self)
        self._clear_btn.setObjectName("GhostButton")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.setIcon(make_icon("erase", PALETTE["text_secondary"], 16))
        self._clear_btn.setIconSize(icon_size(16))
        self._clear_btn.clicked.connect(self._clear_current_conversation)
        header_bar.addWidget(self._clear_btn)
        chat_col.addLayout(header_bar)
        chat_col.addWidget(divider(self))

        # Inline error banner
        self._error_banner = QFrame(self)
        self._error_banner.setObjectName("AlertBanner")
        error_layout = QHBoxLayout(self._error_banner)
        error_layout.setContentsMargins(14, 10, 10, 10)
        error_layout.setSpacing(10)
        error_icon = QLabel(self._error_banner)
        error_icon.setPixmap(icon_pixmap("alert", PALETTE["danger_text"], 18))
        error_layout.addWidget(error_icon, alignment=Qt.AlignmentFlag.AlignTop)
        self._error_label = QLabel(self._error_banner)
        self._error_label.setObjectName("AlertBody")
        self._error_label.setWordWrap(True)
        error_layout.addWidget(self._error_label, stretch=1)

        self._error_retry_btn = QPushButton(self._error_banner)
        self._error_retry_btn.setObjectName("SecondaryButton")
        self._error_retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._error_retry_btn.clicked.connect(self.retry_connection_requested.emit)
        error_layout.addWidget(self._error_retry_btn)

        self._error_banner.setVisible(False)
        chat_col.addWidget(self._error_banner)

        # Message scroll area
        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._messages_container = QWidget()
        self._messages_layout = QVBoxLayout(self._messages_container)
        self._messages_layout.setContentsMargins(0, 8, 14, 8)
        self._messages_layout.setSpacing(6)
        self._messages_layout.addStretch(1)
        self._scroll_area.setWidget(self._messages_container)
        chat_col.addWidget(self._scroll_area, stretch=1)

        # Streaming status & memory notice strip
        self._stream_status = QLabel("", self)
        self._stream_status.setObjectName("Feedback")
        set_tone(self._stream_status, "info")
        self._stream_status.setVisible(False)
        chat_col.addWidget(self._stream_status)

        self._memory_notice = QLabel("", self)
        self._memory_notice.setObjectName("Feedback")
        set_tone(self._memory_notice, "success")
        self._memory_notice.setVisible(False)
        chat_col.addWidget(self._memory_notice)

        # Input composer
        self._composer = QFrame(self)
        self._composer.setObjectName("Composer")
        composer_outer = QVBoxLayout(self._composer)
        composer_outer.setContentsMargins(14, 8, 8, 8)
        composer_outer.setSpacing(4)

        self._input_edit = _ChatInputEdit(self._composer)
        self._input_edit.submit_requested.connect(self._on_send_clicked)
        self._input_edit.focus_changed.connect(self._on_composer_focus)
        self._input_edit.textChanged.connect(self._on_input_text_changed)
        composer_outer.addWidget(self._input_edit)

        # Bottom bar: "Pensar" toggle on the left, send/stop on the right.
        composer_layout = QHBoxLayout()
        composer_layout.setContentsMargins(0, 0, 0, 0)
        composer_layout.setSpacing(8)
        composer_outer.addLayout(composer_layout)

        self._think_btn = QPushButton(self._composer)
        self._think_btn.setObjectName("ToggleChip")
        self._think_btn.setCheckable(True)
        self._think_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._think_btn.setIconSize(icon_size(15))
        self._think_btn.setFixedHeight(28)
        self._think_btn.setChecked(self._orchestrator.settings.think_enabled)
        self._think_btn.toggled.connect(self._on_think_toggled)
        composer_layout.addWidget(self._think_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        composer_layout.addStretch(1)

        self._send_btn = QPushButton(self._composer)
        self._send_btn.setObjectName("SendButton")
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.setFixedSize(36, 36)
        self._send_btn.setIcon(make_icon("send", "#FFFFFF", 18, 2.0))
        self._send_btn.setIconSize(icon_size(18))
        self._send_btn.clicked.connect(self._on_send_clicked)
        composer_layout.addWidget(self._send_btn, alignment=Qt.AlignmentFlag.AlignBottom)

        self._stop_btn = QPushButton(self._composer)
        self._stop_btn.setObjectName("StopButton")
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setFixedSize(36, 36)
        self._stop_btn.setIcon(make_icon("stop", PALETTE["text_primary"], 18))
        self._stop_btn.setIconSize(icon_size(18))
        self._stop_btn.setVisible(False)
        self._stop_btn.clicked.connect(self.stop_generation)
        composer_layout.addWidget(self._stop_btn, alignment=Qt.AlignmentFlag.AlignBottom)

        chat_col.addWidget(self._composer)

        self._composer_hint = QLabel(self)
        self._composer_hint.setObjectName("MutedText")
        self._composer_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._composer_hint.setStyleSheet("font-size: 11px;")
        chat_col.addWidget(self._composer_hint)

        root_layout.addLayout(chat_col, stretch=1)

        self.retranslate()
        self._refresh_history_list()
        self._render_active_conversation()

    # ----- responsive history panel ----------------------------------------

    # Below this page width the conversation list hides unless the user opens it.
    HISTORY_AUTO_HIDE_BELOW = 760

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        auto_visible = self.width() >= self.HISTORY_AUTO_HIDE_BELOW
        if auto_visible != self._history_auto_visible:
            # Crossing the breakpoint resets any manual choice.
            self._history_auto_visible = auto_visible
            self._history_forced = None
        self._apply_history_visibility()

    def _toggle_history(self) -> None:
        self._history_forced = not self._history_panel.isVisible()
        self._apply_history_visibility()

    def _apply_history_visibility(self) -> None:
        visible = self._history_forced if self._history_forced is not None else self._history_auto_visible
        self._history_panel.setVisible(visible)

    # ----- "Pensar" (reasoning) toggle -------------------------------------

    def _on_think_toggled(self, checked: bool) -> None:
        if self._think_btn.isEnabled():
            self._orchestrator.set_think_enabled(checked)
        self._refresh_think_button()

    def sync_thinking_support(self) -> None:
        """Adapt the toggle to what the active model allows (call after a health check)."""
        support = self._orchestrator.model_manager.thinking_support()
        btn = self._think_btn
        btn.blockSignals(True)
        try:
            if support is not None and not support.capable:
                btn.setVisible(False)
            elif support is not None and not support.can_disable:
                # Reasoning-only model: always thinks, the toggle cannot change it.
                btn.setVisible(True)
                btn.setEnabled(False)
                btn.setChecked(True)
            else:
                btn.setVisible(True)
                btn.setEnabled(True)
                btn.setChecked(self._orchestrator.settings.think_enabled)
        finally:
            btn.blockSignals(False)
        self._refresh_think_button()

    def _refresh_think_button(self) -> None:
        btn = self._think_btn
        model = self._orchestrator.model_manager.active_model
        checked = btn.isChecked()
        if not btn.isEnabled():
            color = PALETTE["text_muted"]
            tooltip = self._i18n.t("chat.think.tooltip_always", model=model)
        elif checked:
            color = PALETTE["accent_text"]
            tooltip = self._i18n.t("chat.think.tooltip_on")
        else:
            color = PALETTE["text_secondary"]
            tooltip = self._i18n.t("chat.think.tooltip_off")
        btn.setIcon(make_icon("think", color, 15))
        btn.setText(self._i18n.t("chat.think.label"))
        btn.setToolTip(tooltip)

    # ----- mascot mood ------------------------------------------------------

    def _set_mood(self, mood: str | None, detail: str = "") -> None:
        if (mood, detail) == self._mood:
            return
        self._mood = (mood, detail)
        self.mood_changed.emit(mood, detail)

    def _is_generating(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _on_input_text_changed(self) -> None:
        if self._is_generating():
            return
        self._set_mood("listening" if self._input_edit.toPlainText().strip() else None)

    def _on_composer_focus(self, focused: bool) -> None:
        self._composer.setProperty("focused", focused)
        repolish(self._composer)

    def send_prompt(self, text: str) -> None:
        """Programmatically submit a user prompt (e.g. from Home quick command)."""
        cleaned = text.strip()
        if not cleaned:
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._input_edit.setPlainText(cleaned)
        self._on_send_clicked()

    def stop_generation(self) -> None:
        """Abort the active streaming request."""
        if self._worker is not None and self._worker.isRunning():
            self._stop_btn.setEnabled(False)
            self._worker.request_stop()

    def shutdown_worker(self, timeout_ms: int = 3000) -> None:
        """Stop any running chat worker and wait cleanly for thread exit."""
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self._worker.wait(timeout_ms)
        if self._summary_worker is not None and self._summary_worker.isRunning():
            self._summary_worker.wait(timeout_ms)

    def sync_settings(self) -> None:
        self.sync_thinking_support()
        self._sync_settings_rest()

    def _sync_settings_rest(self) -> None:
        """Reflect updated settings such as active model or auto-scroll preference."""
        self._model_badge.setText(self._orchestrator.model_manager.active_model)
        self._auto_scroll_check.setChecked(self._orchestrator.settings.auto_scroll)
        if not self._orchestrator.context.active_conversation.messages:
            self._render_active_conversation()

    def _on_send_clicked(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        text = self._input_edit.toPlainText().strip()
        if not text:
            return

        self._idle_reset_timer.stop()
        self._error_banner.setVisible(False)
        self._memory_notice.setVisible(False)
        # Clearing must not flash the mascot back to "ready" before it starts thinking.
        self._input_edit.blockSignals(True)
        self._input_edit.clear()
        self._input_edit.blockSignals(False)

        # Remove welcome card if this is the first message
        if not self._message_widgets:
            self._clear_message_widgets()

        user_bubble = ChatMessageWidget(
            role="user",
            role_label=self._i18n.t("chat.role.user"),
            content=text,
            renderer=self._renderer,
            parent=self._messages_container,
        )
        self._insert_bubble(user_bubble)

        assistant_bubble = ChatMessageWidget(
            role="assistant",
            role_label=self._i18n.t("chat.role.assistant"),
            content="...",
            renderer=self._renderer,
            parent=self._messages_container,
        )
        self._setup_thinking_labels(assistant_bubble)
        self._active_assistant_bubble = assistant_bubble
        self._received_any_chunk = False
        self._insert_bubble(assistant_bubble)
        self._start_live_stats()
        self._scroll_to_bottom()

        self._set_generating_ui(True)
        self._set_mood("thinking")
        self._orchestrator.set_state(BardoState.THINKING)
        self._orchestrator.activity_log.record(
            "home.activity.chat_started",
            BardoState.THINKING,
            model=self._orchestrator.model_manager.active_model,
        )

        self._worker = ChatStreamWorker(
            assistant=self._orchestrator.assistant,
            user_text=text,
            options=self._orchestrator.current_chat_options(),
            parent=self,
        )
        self._worker.chunk_received.connect(self._on_chunk_received)
        self._worker.thinking_received.connect(self._on_thinking_received)
        self._worker.tool_started.connect(self._on_tool_started)
        self._worker.tool_finished.connect(self._on_tool_finished)
        self._worker.confirmation_requested.connect(self._on_tool_confirmation_requested)
        self._worker.finished_reply.connect(self._on_generation_finished)
        self._worker.failed.connect(self._on_generation_failed)
        self._worker.finished.connect(self._on_worker_thread_done)
        self._worker.start()

    def _on_tool_started(self, tool_name: str, _args: object) -> None:
        self._set_mood("tool", tool_name)
        self._orchestrator.set_state(BardoState.EXECUTING)
        self._stream_status.setText(self._i18n.t("chat.tool_executing", tool=tool_name))
        self._stream_status.setVisible(True)

    def _on_tool_finished(self, result: ToolResult) -> None:
        status_key = "denied" if result.denied else ("success" if result.success else "error")
        self._orchestrator.activity_log.record(
            "home.activity.tool_executed",
            BardoState.SUCCESS if result.success else BardoState.ERROR,
            tool=result.tool_name,
            status=self._i18n.t(f"tools.audit.status.{status_key}"),
        )
        self._memory_notice.setText(
            self._i18n.t(
                "chat.tool_completed_notice",
                tool=result.tool_name,
                summary=result.summary[:95],
            )
        )
        set_tone(self._memory_notice, "success" if result.success else "warning")
        self._memory_notice.setVisible(True)
        self._orchestrator.set_state(BardoState.THINKING)
        self._set_mood("thinking")
        self._stream_status.setVisible(False)
        self.tools_updated.emit()

    def _on_tool_confirmation_requested(
        self,
        req: ToolConfirmationRequest,
        wait_event: threading.Event,
        decision_box: list[bool],
    ) -> None:
        formatted_args = json.dumps(req.arguments, indent=2, ensure_ascii=False)
        reply = QMessageBox.question(
            self,
            self._i18n.t("chat.tool_confirm_title"),
            self._i18n.t("chat.tool_confirm_body", tool=req.tool_name, args=formatted_args),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        decision_box[0] = reply == QMessageBox.StandardButton.Yes
        wait_event.set()

    def _setup_thinking_labels(self, bubble: ChatMessageWidget) -> None:
        if bubble.thinking is not None:
            bubble.thinking.set_labels(
                self._i18n.t("chat.thinking.live"),
                self._i18n.t("chat.thinking.show"),
                self._i18n.t("chat.thinking.hide"),
            )

    def _on_thinking_received(self, delta: str) -> None:
        bubble = self._active_assistant_bubble
        if bubble is None or bubble.thinking is None:
            return
        if not bubble.thinking.has_text() and not self._received_any_chunk:
            bubble.set_text("")  # drop the "..." placeholder; reasoning shows instead
        bubble.thinking.append(delta)
        self._set_mood("thinking")
        self._scroll_to_bottom()

    def _on_chunk_received(self, delta: str) -> None:
        if self._active_assistant_bubble is None:
            return
        if self._active_assistant_bubble.thinking is not None and self._chunk_count == 0:
            self._active_assistant_bubble.thinking.finish()  # answer started: fold reasoning
        self._chunk_count += 1
        if self._first_chunk_at is None:
            self._first_chunk_at = time.perf_counter()
            self._update_live_stats(sample_cpu=False)
        if not self._received_any_chunk:
            self._received_any_chunk = True
            self._active_assistant_bubble.set_text(delta)
        else:
            self._active_assistant_bubble.append_text(delta)
        # Inside an open ``` fence → he's writing code (nerd glasses on).
        in_code = self._active_assistant_bubble.content.count("```") % 2 == 1
        self._set_mood("coding" if in_code else "writing")
        self._scroll_to_bottom()

    def _on_generation_finished(self, result: GenerationResult) -> None:
        self._set_mood(None)
        bubble = self._active_assistant_bubble
        self._stop_live_stats()
        stats = getattr(result, "stats", None)  # absent if the core does not report stats
        if bubble is not None and stats is not None:
            result.stats.cpu_avg_percent = self._cpu_sampler.average
            result.stats.cpu_peak_percent = self._cpu_sampler.peak
            if self._gpu_sampler.available:
                result.stats.gpu_avg_percent = self._gpu_sampler.average
                result.stats.gpu_peak_percent = self._gpu_sampler.peak
                result.stats.gpu_name = self._gpu_sampler.name
                result.stats.vram_peak_mb = self._gpu_sampler.vram_peak_mb
                result.stats.vram_total_mb = self._gpu_sampler.vram_total_mb
            self._apply_stats(bubble, result.stats)
            # The stored reply shares this stats object; persist the hardware figures too.
            context = self._orchestrator.context
            for message in reversed(context.active_conversation.messages):
                if message.stats is result.stats:
                    context.update_message(message)
                    break
        if bubble is not None and bubble.thinking is not None:
            bubble.thinking.finish()
        if bubble is not None:
            if result.cancelled:
                notice = self._i18n.t("chat.cancelled_notice")
                if result.content:
                    bubble.set_text(f"{result.content}\n\n*{notice}*")
                else:
                    bubble.set_text(f"*{notice}*")
            else:
                bubble.set_text(result.content or "")
            bubble.finalize_stream()

        self._active_assistant_bubble = None
        self._set_generating_ui(False)
        self._refresh_history_list()
        self._scroll_to_bottom()

        if result.saved_memories:
            latest = result.saved_memories[-1]
            preview = latest.content[:65] + ("..." if len(latest.content) > 65 else "")
            self._memory_notice.setText(
                self._i18n.t("chat.memory_saved_notice", text=preview)
            )
            self._memory_notice.setVisible(True)
            self._orchestrator.activity_log.record(
                "home.activity.memory_saved",
                BardoState.SUCCESS,
                text=preview,
            )
        self.memory_updated.emit()
        self._start_summary_if_needed()

        if result.cancelled:
            self._orchestrator.set_state(BardoState.IDLE)
            self._orchestrator.activity_log.record(
                "home.activity.chat_cancelled",
                BardoState.IDLE,
            )
        else:
            self._orchestrator.set_state(BardoState.SUCCESS)
            self._orchestrator.activity_log.record(
                "home.activity.chat_completed",
                BardoState.SUCCESS,
            )
            self._idle_reset_timer.start()

    def _start_summary_if_needed(self) -> None:
        """Old messages fell out of the context window → refresh the summary off-thread."""
        if not self._orchestrator.context.needs_summary():
            return
        if self._summary_worker is not None:
            return  # one at a time; the next reply will catch up
        worker = SummaryWorker(self._orchestrator.summarize_if_needed, parent=self)
        worker.finished.connect(self._on_summary_done)
        self._summary_worker = worker
        worker.start()

    def _on_summary_done(self) -> None:
        if self._summary_worker is not None:
            self._summary_worker.deleteLater()
            self._summary_worker = None

    def _on_generation_failed(self, error_message: str) -> None:
        self._set_mood(None)
        self._stop_live_stats()
        bubble = self._active_assistant_bubble
        if bubble is not None and not self._received_any_chunk:
            self._remove_bubble(bubble)
        elif bubble is not None:
            bubble.set_stats_text("")
            if bubble.thinking is not None:
                bubble.thinking.finish()
            bubble.finalize_stream()

        self._active_assistant_bubble = None
        self._set_generating_ui(False)
        self._refresh_history_list()

        prefix = self._i18n.t("chat.error_prefix")
        self._error_label.setText(f"{prefix} {error_message}")
        self._error_banner.setVisible(True)

        self._orchestrator.set_state(BardoState.ERROR)
        self._orchestrator.activity_log.record(
            "home.activity.chat_error",
            BardoState.ERROR,
            error=error_message[:90],
        )

    def _on_worker_thread_done(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    # ----- per-reply metrics -------------------------------------------------

    def _num(self, value: float, decimals: int = 1) -> str:
        text = f"{value:.{decimals}f}"
        return text.replace(".", ",") if self._i18n.language.startswith("pt") else text

    def _start_live_stats(self) -> None:
        # None = model default (reasoning models think), False = answers directly.
        self._expect_thinking = self._orchestrator.current_chat_options().think is not False
        self._gen_started_at = time.perf_counter()
        self._first_chunk_at = None
        self._chunk_count = 0
        self._cpu_sampler.reset()
        self._gpu_sampler.reset()
        self._update_live_stats(sample_cpu=False)
        self._live_stats_timer.start()

    def _stop_live_stats(self) -> None:
        if self._live_stats_timer.isActive():
            self._live_stats_timer.stop()
            self._cpu_sampler.sample()
            self._gpu_sampler.sample()

    def _update_live_stats(self, sample_cpu: bool = True) -> None:
        bubble = self._active_assistant_bubble
        if bubble is None:
            return
        # Live view shows the latest reading; the final line shows the average.
        cpu = self._cpu_sampler.sample() if sample_cpu else None
        gpu = self._gpu_sampler.sample() if sample_cpu else None
        if cpu is None:
            cpu = self._cpu_sampler.average
        if gpu is None:
            gpu = self._gpu_sampler.average
        now = time.perf_counter()
        parts: list[str] = []
        if self._first_chunk_at is None:
            elapsed = self._num(now - self._gen_started_at)
            if bubble.thinking is not None and bubble.thinking.has_text():
                # The reasoning block already says "Pensando…"; just show the clock.
                parts.append(f"{elapsed} s")
            else:
                key = "chat.stats.thinking_live" if self._expect_thinking else "chat.stats.preparing_live"
                parts.append(self._i18n.t(key, seconds=elapsed))
        else:
            if self._expect_thinking:
                parts.append(
                    self._i18n.t(
                        "chat.stats.thought", seconds=self._num(self._first_chunk_at - self._gen_started_at)
                    )
                )
            parts.append(self._i18n.t("chat.stats.tokens", count=self._chunk_count))
            generating_for = now - self._first_chunk_at
            if generating_for > 0.3:
                parts.append(
                    self._i18n.t("chat.stats.rate", rate=self._num(self._chunk_count / generating_for))
                )
        if self._gpu_sampler.available:
            if gpu is not None:
                parts.append(self._i18n.t("chat.stats.gpu", percent=f"{gpu:.0f}"))
        elif cpu is not None:
            parts.append(self._i18n.t("chat.stats.cpu", percent=f"{cpu:.0f}"))
        bubble.set_stats_text("  ·  ".join(parts))

    def _apply_stats(self, bubble: ChatMessageWidget, stats: GenerationStats) -> None:
        bubble.stats = stats
        parts: list[str] = []
        if stats.used_thinking and stats.first_token_seconds is not None:
            parts.append(self._i18n.t("chat.stats.thought", seconds=self._num(stats.first_token_seconds)))
        elif stats.total_seconds:
            parts.append(self._i18n.t("chat.stats.answered", seconds=self._num(stats.total_seconds)))
        if stats.output_tokens:
            parts.append(self._i18n.t("chat.stats.tokens", count=stats.output_tokens))
        if stats.tokens_per_second:
            parts.append(self._i18n.t("chat.stats.rate", rate=self._num(stats.tokens_per_second)))
        if stats.gpu_avg_percent is not None:
            parts.append(self._i18n.t("chat.stats.gpu", percent=f"{stats.gpu_avg_percent:.0f}"))
        elif stats.cpu_avg_percent is not None:
            parts.append(self._i18n.t("chat.stats.cpu", percent=f"{stats.cpu_avg_percent:.0f}"))

        tooltip = [self._i18n.t("chat.stats.tooltip_total", seconds=self._num(stats.total_seconds))]
        if stats.prompt_tokens:
            tooltip.append(self._i18n.t("chat.stats.tooltip_prompt", count=stats.prompt_tokens))
        if stats.gpu_avg_percent is not None:
            if stats.gpu_name:
                tooltip.append(stats.gpu_name)
            if stats.gpu_peak_percent is not None:
                tooltip.append(
                    self._i18n.t("chat.stats.tooltip_gpu_peak", percent=f"{stats.gpu_peak_percent:.0f}")
                )
            if stats.vram_peak_mb is not None and stats.vram_total_mb:
                tooltip.append(
                    self._i18n.t(
                        "chat.stats.tooltip_vram",
                        used=self._num(stats.vram_peak_mb / 1024),
                        total=self._num(stats.vram_total_mb / 1024),
                    )
                )
            if stats.cpu_avg_percent is not None:
                tooltip.append(
                    self._i18n.t("chat.stats.tooltip_cpu_avg", percent=f"{stats.cpu_avg_percent:.0f}")
                )
        elif stats.cpu_peak_percent is not None:
            tooltip.append(
                self._i18n.t("chat.stats.tooltip_cpu_peak", percent=f"{stats.cpu_peak_percent:.0f}")
            )
        bubble.set_stats_text("  ·  ".join(parts), "\n".join(tooltip))

    def _return_to_idle_if_success(self) -> None:
        if self._orchestrator.state == BardoState.SUCCESS:
            self._orchestrator.set_state(BardoState.IDLE)

    def _set_generating_ui(self, generating: bool) -> None:
        self._send_btn.setVisible(not generating)
        self._stop_btn.setVisible(generating)
        self._stop_btn.setEnabled(generating)
        self._input_edit.setReadOnly(generating)
        self._new_chat_btn.setEnabled(not generating)
        self._clear_btn.setEnabled(not generating)
        self._delete_chat_btn.setEnabled(not generating)
        self._history_list.setEnabled(not generating)
        # Progress now lives in the reply's own stats line.
        self._stream_status.setVisible(False)

    def _create_new_conversation(self) -> None:
        self._orchestrator.context.create_conversation(persist=False)
        self._error_banner.setVisible(False)
        self._refresh_history_list()
        self._render_active_conversation()

    def _clear_current_conversation(self) -> None:
        if not self._orchestrator.context.active_conversation.messages:
            return
        reply = QMessageBox.question(
            self,
            self._i18n.t("chat.confirm_clear_title"),
            self._i18n.t("chat.confirm_clear_body"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._orchestrator.context.clear_active_conversation()
            self._error_banner.setVisible(False)
            self._refresh_history_list()
            self._render_active_conversation()

    def _delete_active_conversation(self) -> None:
        active = self._orchestrator.context.active_conversation
        self._orchestrator.context.delete_conversation(active.id)
        self._error_banner.setVisible(False)
        self._refresh_history_list()
        self._render_active_conversation()

    def _on_conversation_selected(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        if self._updating_history_list or current is None:
            return
        conv_id = current.data(Qt.ItemDataRole.UserRole)
        if not conv_id:
            return
        try:
            self._orchestrator.context.select_conversation(conv_id)
        except KeyError:
            return
        self._error_banner.setVisible(False)
        self._render_active_conversation()

    def _refresh_history_list(self) -> None:
        self._updating_history_list = True
        try:
            self._history_list.clear()
            active_id = self._orchestrator.context.active_conversation.id
            selected_row = 0
            for idx, conv in enumerate(self._orchestrator.context.conversations):
                title = conv.title or self._i18n.t("chat.untitled")
                item = QListWidgetItem(title)
                item.setData(Qt.ItemDataRole.UserRole, conv.id)
                self._history_list.addItem(item)
                if conv.id == active_id:
                    selected_row = idx
            if self._history_list.count() > 0:
                self._history_list.setCurrentRow(selected_row)
        finally:
            self._updating_history_list = False

    def _clear_message_widgets(self) -> None:
        self._message_widgets.clear()
        while self._messages_layout.count() > 1:
            item = self._messages_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _insert_bubble(self, widget: ChatMessageWidget) -> None:
        insert_pos = max(0, self._messages_layout.count() - 1)
        self._messages_layout.insertWidget(insert_pos, widget)
        self._message_widgets.append(widget)

    def _remove_bubble(self, widget: ChatMessageWidget) -> None:
        if widget in self._message_widgets:
            self._message_widgets.remove(widget)
        self._messages_layout.removeWidget(widget)
        widget.hide()
        widget.deleteLater()

    def _render_active_conversation(self) -> None:
        self._clear_message_widgets()
        conv = self._orchestrator.context.active_conversation
        if not conv.messages:
            welcome = QWidget(self._messages_container)
            # Fill the chat area and centre the content: QScrollArea ignores the
            # height-for-width of wrapped labels, so a size-hint-based welcome could
            # be squeezed and overlap on some DPI/font setups.
            welcome.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
            w_layout = QVBoxLayout(welcome)
            w_layout.setContentsMargins(24, 24, 24, 24)
            w_layout.setSpacing(0)
            w_layout.addStretch(2)

            mark = MascotWidget(height=100, parent=welcome)  # multiple of 20 rows = crisp pixels
            w_layout.addWidget(mark, alignment=Qt.AlignmentFlag.AlignHCenter)
            w_layout.addSpacing(18)

            w_title = QLabel(self._i18n.t("chat.welcome_title"), welcome)
            w_title.setObjectName("WelcomeTitle")
            w_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            w_layout.addWidget(w_title)
            w_layout.addSpacing(8)

            w_body = QLabel(
                self._i18n.t(
                    "chat.welcome_body",
                    model=self._orchestrator.model_manager.active_model,
                ),
                welcome,
            )
            w_body.setObjectName("EmptyBody")
            w_body.setWordWrap(True)
            w_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
            # Fixed width + explicit height-for-width so the wrapped text is never clipped.
            body_width = 480
            w_body.setFixedWidth(body_width)
            w_body.setMinimumHeight(w_body.heightForWidth(body_width))
            w_layout.addWidget(w_body, alignment=Qt.AlignmentFlag.AlignHCenter)
            w_layout.addStretch(3)
            self._messages_layout.insertWidget(0, welcome, 10)
            return

        for msg in conv.messages:
            if msg.role == "tool":
                continue
            if msg.role == "assistant" and not msg.content.strip():
                continue
            role_label = (
                self._i18n.t("chat.role.user")
                if msg.role == "user"
                else self._i18n.t("chat.role.assistant")
            )
            bubble = ChatMessageWidget(
                role=msg.role,
                role_label=role_label,
                content=msg.content,
                renderer=self._renderer,
                timestamp=msg.timestamp,
                parent=self._messages_container,
            )
            self._setup_thinking_labels(bubble)
            if msg.thinking and bubble.thinking is not None:
                bubble.thinking.set_text(msg.thinking)
            if msg.stats is not None:
                self._apply_stats(bubble, msg.stats)
            self._insert_bubble(bubble)

        QTimer.singleShot(25, self._scroll_to_bottom)

    def _scroll_to_bottom(self) -> None:
        if not self._auto_scroll_check.isChecked():
            return
        scrollbar = self._scroll_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def retranslate(self) -> None:
        self._refresh_think_button()
        self._history_header.setText(self._i18n.t("chat.history_header"))
        self._new_chat_btn.setText(f"  {self._i18n.t('chat.new_conversation')}")
        self._delete_chat_btn.setText(f" {self._i18n.t('chat.delete_conversation')}")
        self._title_label.setText(self._i18n.t("chat.title"))
        self._model_badge.setText(self._orchestrator.model_manager.active_model)
        self._auto_scroll_check.setText(self._i18n.t("chat.auto_scroll"))
        self._clear_btn.setText(f" {self._i18n.t('chat.clear_conversation')}")
        self._error_retry_btn.setText(self._i18n.t("connection.retry"))
        self._stream_status.setText(self._i18n.t("chat.streaming_indicator"))
        self._input_edit.setPlaceholderText(self._i18n.t("chat.input_placeholder"))
        self._history_toggle.setToolTip(self._i18n.t("chat.toggle_history"))
        self._send_btn.setToolTip(self._i18n.t("chat.send"))
        self._stop_btn.setToolTip(self._i18n.t("chat.stop"))
        self._composer_hint.setText(self._i18n.t("chat.composer_hint"))

        for bubble in self._message_widgets:
            key = "chat.role.user" if bubble.role == "user" else "chat.role.assistant"
            bubble.set_role_label(self._i18n.t(key))
            self._setup_thinking_labels(bubble)
            if bubble.stats is not None:
                self._apply_stats(bubble, bubble.stats)

        self._refresh_history_list()
        if not self._orchestrator.context.active_conversation.messages:
            self._render_active_conversation()
