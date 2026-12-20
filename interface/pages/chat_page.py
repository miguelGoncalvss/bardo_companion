"""Chat page: wires the conversation list, message view and composer to the assistant.

The heavy lifting lives in components: HistoryPanel (conversation list), Composer
(input + "Pensar" + send/stop), ReplyStatsTracker (per-reply metrics), ChatMessageWidget
(one message) and build_welcome (empty state). This page coordinates them with the
orchestrator and the background ChatStreamWorker.
"""

from __future__ import annotations

import json
import threading
from datetime import date
from pathlib import Path
from typing import cast

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ai.schemas import GenerationStats
from config.settings import get_user_data_dir
from core.assistant import GenerationResult
from core.export import conversation_to_markdown, safe_filename
from core.orchestrator import BardoOrchestrator
from core.permissions import ToolConfirmationRequest
from core.states import BardoState
from core.topics import detect_topic
from interface.attachments import (
    IMAGE_EXTENSIONS,
    is_document_file,
    is_image_file,
    save_attachment,
    save_document,
)
from interface.components.chat_message import ChatMessageWidget
from interface.components.chat_welcome import build_welcome
from interface.components.composer import Composer
from interface.components.context_meter import ContextMeter
from interface.components.history_panel import HistoryPanel
from interface.components.icons import icon_size, make_icon, set_label_icon
from interface.components.layout import band, divider
from interface.components.live_stats import ReplyStatsTracker
from interface.components.markdown_renderer import MarkdownRenderer
from interface.export_pdf import markdown_to_pdf
from interface.motion import slide_in
from interface.styles.theme import PALETTE, px, repolish, set_tone
from interface.undo import pending_deletes
from interface.workers import ChatStreamWorker, SpeakWorker, SummaryWorker, TranscribeWorker
from knowledge.documents import SUPPORTED_EXTENSIONS
from memory.long_term import MemoryCategory
from tools.image_metadata import CATEGORIES, wants_metadata_clean
from tools.registry import ToolResult
from voice.recorder import MicRecorder
from voice.stt import SpeechToText, stt_available
from voice.text_cleanup import speakable_text
from voice.tts import TextToSpeech, tts_available


class ChatPage(QWidget):
    """Main interactive chat workspace with streaming, Markdown, and conversation history."""

    retry_connection_requested = Signal()
    memory_updated = Signal()
    tools_updated = Signal()
    # What Bardo is doing in the chat (listening/thinking/writing/coding/tool, or None).
    mood_changed = Signal(object, str)
    # Topic accessory for the mascot (chef_hat, sunglasses, headphones, grad_cap) or None.
    topic_changed = Signal(object)
    # Reply lifecycle for the quick-ask window and notifications.
    reply_progress = Signal(str)  # answer text so far
    reply_completed = Signal(str)  # final answer text
    reply_failed = Signal(str)  # error message

    # Maximum width of the message column (comfortable line length on wide windows).
    READING_WIDTH = 760

    def _centered(self, widget: QWidget) -> QHBoxLayout:
        """Row that lets ``widget`` grow up to the reading width, centred."""
        widget.setMaximumWidth(self.READING_WIDTH + 40)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, widget.sizePolicy().verticalPolicy())
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(widget, stretch=100)
        row.addStretch(1)
        return row

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        self._renderer = MarkdownRenderer()
        self._worker: ChatStreamWorker | None = None
        self._summary_worker: SummaryWorker | None = None
        self._active_assistant_bubble: ChatMessageWidget | None = None
        self._message_widgets: list[ChatMessageWidget] = []
        self._received_any_chunk = False
        self._mood: tuple[str | None, str] = (None, "")
        self._history_forced: bool | None = None  # user's explicit show/hide, if any
        self._history_auto_visible = True
        self._band: str | None = None
        self._last_day: date | None = None  # day of the last message shown (day separators)
        self._drawer = False  # compact band: the history floats over the chat

        self._idle_reset_timer = QTimer(self)
        self._idle_reset_timer.setSingleShot(True)
        self._idle_reset_timer.setInterval(2600)
        self._idle_reset_timer.timeout.connect(self._return_to_idle_if_success)

        self._stats = ReplyStatsTracker(self._i18n, self)
        self._stats.tick.connect(self._update_live_stats)

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._history_panel = HistoryPanel(self)
        self._history_panel.new_requested.connect(self._create_new_conversation)
        self._history_panel.delete_requested.connect(self._delete_active_conversation)
        self._history_panel.conversation_selected.connect(self._on_conversation_selected)
        self._history_query = ""
        self._history_panel.search_changed.connect(self._on_history_search)
        self._history_panel.rename_requested.connect(self._rename_conversation)
        self._history_panel.pin_requested.connect(self._pin_conversation)
        self._history_panel.export_requested.connect(self._export_conversation)
        self._history_panel.delete_one_requested.connect(self._delete_conversation_by_id)
        root_layout.addWidget(self._history_panel)
        self._root_layout = root_layout
        # Behind the history drawer: dims the chat; a click closes the drawer.
        self._scrim = QPushButton(self)
        self._scrim.setObjectName("Scrim")
        self._scrim.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scrim.clicked.connect(self._close_drawer)
        self._scrim.hide()

        chat_col = QVBoxLayout()
        self._chat_col = chat_col
        chat_col.setContentsMargins(28, 20, 28, 20)
        chat_col.setSpacing(12)
        chat_col.addWidget(self._build_header())
        chat_col.addWidget(divider(self))
        chat_col.addWidget(self._build_error_banner())

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setObjectName("MessagesScroll")
        self._scroll_area.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # PageUp/PageDown/arrows scroll
        # Messages sit in a centred reading column (long lines are hard to read on wide
        # windows); the outer container never asks for more width than the viewport.
        self._messages_outer = QWidget()
        self._messages_outer.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        outer_row = QHBoxLayout(self._messages_outer)
        outer_row.setContentsMargins(0, 0, 0, 0)
        outer_row.addStretch(1)
        self._messages_container = QWidget(self._messages_outer)
        self._messages_container.setMaximumWidth(self.READING_WIDTH)
        self._messages_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        outer_row.addWidget(self._messages_container, stretch=100)
        outer_row.addStretch(1)
        self._messages_layout = QVBoxLayout(self._messages_container)
        self._messages_layout.setContentsMargins(0, 8, 16, 8)
        self._messages_layout.setSpacing(8)
        self._messages_layout.addStretch(1)
        self._scroll_area.setWidget(self._messages_outer)
        chat_col.addWidget(self._scroll_area, stretch=1)

        # Tool progress and "saved to memory" notices.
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

        # "Quer que eu lembre disso?" — offered after a reply when the user shared a preference.
        self._suggestion_bar = QFrame(self)
        self._suggestion_bar.setObjectName("SuggestionBar")
        suggestion_layout = QHBoxLayout(self._suggestion_bar)
        suggestion_layout.setContentsMargins(16, 8, 8, 8)
        suggestion_layout.setSpacing(8)
        suggestion_icon = QLabel(self._suggestion_bar)
        set_label_icon(suggestion_icon, "memory", "accent_text", 16)
        suggestion_layout.addWidget(suggestion_icon)
        self._suggestion_text = QLabel(self._suggestion_bar)
        self._suggestion_text.setObjectName("BodyText")
        self._suggestion_text.setWordWrap(True)
        suggestion_layout.addWidget(self._suggestion_text, stretch=1)
        self._suggestion_accept = QPushButton(self._suggestion_bar)
        self._suggestion_accept.setObjectName("PrimaryButton")
        self._suggestion_accept.setCursor(Qt.CursorShape.PointingHandCursor)
        self._suggestion_accept.clicked.connect(self._accept_suggestion)
        suggestion_layout.addWidget(self._suggestion_accept)
        self._suggestion_dismiss = QPushButton(self._suggestion_bar)
        self._suggestion_dismiss.setObjectName("GhostButton")
        self._suggestion_dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
        self._suggestion_dismiss.clicked.connect(self._dismiss_suggestion)
        suggestion_layout.addWidget(self._suggestion_dismiss)
        self._suggestion_bar.setVisible(False)
        self._pending_suggestion: tuple[str, str] | None = None
        self._dismissed_suggestions: set[str] = set()
        chat_col.addLayout(self._centered(self._suggestion_bar))  # aligned with the message column

        self._composer = Composer(self)
        self._composer.submit_requested.connect(self._on_send_clicked)
        self._composer.stop_requested.connect(self.stop_generation)
        self._composer.input.textChanged.connect(self._on_input_text_changed)
        self._composer.think_button.setChecked(self._orchestrator.settings.think_enabled)
        self._composer.think_button.toggled.connect(self._on_think_toggled)
        self._composer.attach_requested.connect(self._on_attach_clicked)
        self._composer.input.image_pasted.connect(self._attach_image)
        self._composer.input.page_requested.connect(self.scroll_messages)
        self._setup_voice()
        self.setAcceptDrops(True)
        chat_col.addLayout(self._centered(self._composer))  # aligned with the message column
        # Short aliases used across the page (and by tests).
        self._input_edit = self._composer.input
        self._think_btn = self._composer.think_button

        self._composer_hint = QLabel(self)
        self._composer_hint.setObjectName("ComposerHint")
        self._composer_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chat_col.addWidget(self._composer_hint)

        root_layout.addLayout(chat_col, stretch=1)

        self.retranslate()
        self._refresh_history_list()
        self._render_active_conversation()
        pending_deletes().changed.connect(self._on_pending_changed)

    # ----- layout pieces ---------------------------------------------------------

    def _build_header(self) -> QWidget:
        """History toggle, conversation title, model, context meter and the "⋯" menu.

        When the column is narrow the context meter goes first, then the model; the
        title is elided, never cut (``_fit_header``).
        """
        self._header_bar = QWidget(self)
        self._header_bar.installEventFilter(self)  # refit whenever its width changes
        bar = QHBoxLayout(self._header_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        self._header_layout = bar
        self._history_toggle = QPushButton(self._header_bar)
        self._history_toggle.setObjectName("IconButton")
        self._history_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._history_toggle.setFixedSize(px(32), px(32))
        self._history_toggle.setIcon(make_icon("sidebar", PALETTE["text_secondary"], 17))
        self._history_toggle.setIconSize(icon_size(17))
        self._history_toggle.clicked.connect(self._toggle_history)
        bar.addWidget(self._history_toggle)

        # The title is the conversation's own; a click renames it.
        self._title_label = QPushButton(self._header_bar)
        self._title_label.setObjectName("ChatTitleButton")
        self._title_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._title_label.clicked.connect(self._rename_active_conversation)
        self._title_full = ""
        bar.addWidget(self._title_label, stretch=1)
        self._model_badge = QLabel(self._header_bar)
        self._model_badge.setObjectName("Badge")
        bar.addWidget(self._model_badge)
        self._context_meter = ContextMeter(self._i18n, self._header_bar)
        bar.addWidget(self._context_meter)

        self._more_btn = QPushButton(self._header_bar)
        self._more_btn.setObjectName("IconButton")
        self._more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._more_btn.setFixedSize(px(32), px(32))
        self._more_btn.setIcon(make_icon("more", PALETTE["text_secondary"], 18))
        self._more_btn.setIconSize(icon_size(18))
        self._more_menu = QMenu(self._more_btn)
        self._auto_scroll_action = self._more_menu.addAction("")
        self._auto_scroll_action.setCheckable(True)
        self._auto_scroll_action.setChecked(self._orchestrator.settings.auto_scroll)
        self._auto_scroll_action.toggled.connect(self._on_auto_scroll_toggled)
        self._more_menu.addSeparator()
        self._export_md_action = self._more_menu.addAction("", lambda: self._export_active("md"))
        self._export_pdf_action = self._more_menu.addAction("", lambda: self._export_active("pdf"))
        self._more_menu.addSeparator()
        self._clear_action = self._more_menu.addAction("", self._clear_current_conversation)
        self._delete_action = self._more_menu.addAction("", self._delete_active_conversation)
        self._more_btn.clicked.connect(self._show_more_menu)
        bar.addWidget(self._more_btn)
        return self._header_bar

    def _show_more_menu(self) -> None:
        has_messages = bool(self._orchestrator.context.active_conversation.messages)
        for action in (self._export_md_action, self._export_pdf_action, self._clear_action, self._delete_action):
            action.setEnabled(has_messages and not self._is_generating())
        self._more_menu.popup(self._more_btn.mapToGlobal(self._more_btn.rect().bottomRight()) - QPoint(220, 0))

    def _on_auto_scroll_toggled(self, checked: bool) -> None:
        if checked != self._orchestrator.settings.auto_scroll:
            self._orchestrator.update_settings(auto_scroll=checked)

    def _export_active(self, fmt: str) -> None:
        self._export_conversation(self._orchestrator.context.active_conversation.id, fmt)

    def _rename_active_conversation(self) -> None:
        conv = self._orchestrator.context.active_conversation
        if conv.messages and not self._is_generating():
            self._rename_conversation(conv.id)
            self._refresh_header_title()

    def _refresh_header_title(self) -> None:
        conv = self._orchestrator.context.active_conversation
        has_title = bool(conv.messages and conv.title)
        self._title_full = conv.title if has_title else self._i18n.t("chat.title")
        self._title_label.setToolTip(self._i18n.t("chat.rename_hint") if has_title else "")
        self._fit_header()

    # Width the title keeps before the model and the meter are dropped.
    HEADER_MIN_TITLE = 120

    def _fit_header(self) -> None:
        """Drop the context meter, then the model, before anything is cut; elide the title."""
        bar = self._header_bar
        if not bar.isVisible():  # not laid out yet: nothing to measure, so drop nothing
            self._context_meter.set_fits(True)
            self._model_badge.setVisible(bool(self._model_badge.text()))
            self._title_label.setText(self._title_full)
            return
        spacing = self._header_layout.spacing()
        fixed = self._history_toggle.width() + self._more_btn.width() + spacing * 4
        badge_w = self._model_badge.sizeHint().width() if self._model_badge.text() else 0
        meter_w = self._context_meter.sizeHint().width() if self._context_meter.has_usage else 0
        metrics = self._title_label.fontMetrics()
        title_need = min(metrics.horizontalAdvance(self._title_full) + 24, self.HEADER_MIN_TITLE)
        room = bar.width() - fixed - title_need
        show_meter = meter_w > 0 and room - badge_w - meter_w >= 0
        show_badge = badge_w > 0 and room - badge_w - (meter_w if show_meter else 0) >= 0
        self._context_meter.set_fits(show_meter)
        self._model_badge.setVisible(show_badge)
        title_room = bar.width() - fixed - (badge_w if show_badge else 0) - (meter_w if show_meter else 0) - 24
        self._title_label.setText(
            metrics.elidedText(self._title_full, Qt.TextElideMode.ElideRight, max(40, title_room))
        )

    def _build_error_banner(self) -> QFrame:
        self._error_banner = QFrame(self)
        self._error_banner.setObjectName("AlertBanner")
        layout = QHBoxLayout(self._error_banner)
        layout.setContentsMargins(16, 12, 12, 12)
        layout.setSpacing(12)
        icon = QLabel(self._error_banner)
        set_label_icon(icon, "alert", "danger_text", 18)
        layout.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
        self._error_label = QLabel(self._error_banner)
        self._error_label.setObjectName("AlertBody")
        self._error_label.setWordWrap(True)
        layout.addWidget(self._error_label, stretch=1)
        self._error_retry_btn = QPushButton(self._error_banner)
        self._error_retry_btn.setObjectName("SecondaryButton")
        self._error_retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._error_retry_btn.clicked.connect(self.retry_connection_requested.emit)
        layout.addWidget(self._error_retry_btn)
        self._error_banner.setVisible(False)
        return self._error_banner

    # ----- responsive history panel ------------------------------------------

    def eventFilter(self, watched, event) -> bool:
        if watched is getattr(self, "_header_bar", None) and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._fit_header()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:
        """Wide: history beside the chat · medium: closed, opens beside · compact: a drawer."""
        super().resizeEvent(event)
        current = band(self.window().width() if self.window() is not self else self.width())
        if current != self._band:
            # Crossing a breakpoint resets any manual choice.
            self._band = current
            self._history_forced = None
            self._history_auto_visible = current == "wide"
            self._set_drawer(current == "compact")
            side = 16 if current == "compact" else 32
            self._chat_col.setContentsMargins(side, 20, side, 20)
        self._apply_history_visibility()

    def _set_drawer(self, drawer: bool) -> None:
        if drawer == self._drawer:
            return
        self._drawer = drawer
        panel = self._history_panel
        if drawer:
            self._root_layout.removeWidget(panel)
            shadow = QGraphicsDropShadowEffect(panel)
            shadow.setBlurRadius(32)
            shadow.setOffset(4, 0)
            shadow.setColor(QColor(0, 0, 0, 110))
            panel.setGraphicsEffect(shadow)
        else:
            panel.setGraphicsEffect(None)  # type: ignore[arg-type]
            self._root_layout.insertWidget(0, panel)
            self._scrim.hide()

    def _close_drawer(self) -> None:
        self._history_forced = False
        self._apply_history_visibility()

    def _toggle_history(self) -> None:
        self._history_forced = not self._history_panel.isVisible()
        self._apply_history_visibility()

    def _apply_history_visibility(self) -> None:
        visible = self._history_forced if self._history_forced is not None else self._history_auto_visible
        panel = self._history_panel
        if self._drawer:
            self._scrim.setVisible(visible)
            if visible:
                self._scrim.setGeometry(self.rect())
                panel.setGeometry(0, 0, panel.WIDTH, self.height())
                self._scrim.raise_()
                panel.raise_()
                slide_in(panel, panel.WIDTH)
        panel.setVisible(visible)

    # ----- "Pensar" (reasoning) toggle -----------------------------------------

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
        self._refresh_attach_button()

    def _refresh_think_button(self) -> None:
        btn = self._think_btn
        model = self._orchestrator.model_manager.active_model
        if not btn.isEnabled():
            color = PALETTE["text_muted"]
            tooltip = self._i18n.t("chat.think.tooltip_always", model=model)
        elif btn.isChecked():
            color = PALETTE["accent_text"]
            tooltip = self._i18n.t("chat.think.tooltip_on")
        else:
            color = PALETTE["text_secondary"]
            tooltip = self._i18n.t("chat.think.tooltip_off")
        btn.setIcon(make_icon("think", color, 15))
        btn.setText(self._i18n.t("chat.think.label"))
        btn.setToolTip(tooltip)

    # ----- message actions: copy, regenerate, edit and resend ---------------------------------

    def _on_copied(self) -> None:
        QToolTip.showText(QCursor.pos(), self._i18n.t("chat.copied"), self)

    def _refresh_message_actions(self, generating: bool | None = None) -> None:
        busy = self._is_generating() if generating is None else generating
        last_assistant = next((b for b in reversed(self._message_widgets) if b.role != "user"), None)
        for bubble in self._message_widgets:
            bubble.set_actions_pinned(bubble is last_assistant and not busy)
            if bubble.regenerate_button is not None:
                bubble.regenerate_button.setVisible(bubble is last_assistant and not busy)
            if bubble.edit_button is not None:
                bubble.edit_button.setEnabled(not busy)

    def _user_message_indices(self) -> list[int]:
        messages = self._orchestrator.context.active_conversation.messages
        return [i for i, m in enumerate(messages) if m.role == "user"]

    def _regenerate(self) -> None:
        """Ask the last question again (drops the previous answer)."""
        if self._is_generating():
            return
        indices = self._user_message_indices()
        if not indices:
            return
        message = self._orchestrator.context.active_conversation.messages[indices[-1]]
        text, images, files = message.content, list(message.images), list(message.files)
        self._orchestrator.context.truncate_from(indices[-1])
        self._render_active_conversation()
        self._start_turn(text, images, files)

    def _edit_message(self, bubble: ChatMessageWidget) -> None:
        """Put a sent message back in the composer and drop it and everything after it."""
        if self._is_generating():
            return
        user_bubbles = [b for b in self._message_widgets if b.role == "user"]
        indices = self._user_message_indices()
        if bubble not in user_bubbles or len(indices) != len(user_bubbles):
            return
        index = indices[user_bubbles.index(bubble)]
        messages = self._orchestrator.context.active_conversation.messages
        later_turns = sum(1 for m in messages[index + 1 :] if m.role == "user")
        if later_turns:
            reply = QMessageBox.question(
                self,
                self._i18n.t("chat.edit_confirm_title"),
                self._i18n.t("chat.edit_confirm_body", count=later_turns),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        message = messages[index]
        self._orchestrator.context.truncate_from(index)
        self._refresh_history_list()
        self._render_active_conversation()
        self._input_edit.setPlainText(message.content)
        self._input_edit.moveCursor(self._input_edit.textCursor().MoveOperation.End)
        for path in [*message.images, *message.files]:
            self._composer.add_attachment(path)
        self._input_edit.setFocus()

    # ----- memory suggestions ------------------------------------------------------------

    def _offer_suggestion(self, suggestion: tuple[str, str] | None) -> None:
        if not suggestion or suggestion[0].lower() in self._dismissed_suggestions:
            return
        self._pending_suggestion = suggestion
        self._suggestion_text.setText(self._i18n.t("chat.suggest_memory", text=suggestion[0]))
        self._suggestion_bar.setVisible(True)

    def _accept_suggestion(self) -> None:
        if self._pending_suggestion is None:
            return
        content, category = self._pending_suggestion
        self._orchestrator.save_memory_item(
            content=content,
            category=cast("MemoryCategory", category),
            importance=4,
            source="assistant_note",
        )
        self._orchestrator.drop_memory_suggestion(content)
        self._show_notice(self._i18n.t("chat.memory_saved_notice", text=content[:65]), "success")
        self.memory_updated.emit()
        self._hide_suggestion(answered=True)

    def _dismiss_suggestion(self) -> None:
        if self._pending_suggestion is not None:
            self._dismissed_suggestions.add(self._pending_suggestion[0].lower())
            self._orchestrator.drop_memory_suggestion(self._pending_suggestion[0])
        self._hide_suggestion(answered=True)

    def _hide_suggestion(self, answered: bool = False) -> None:
        """Hide the offer; one the user did not answer waits in Memória › Sugestões."""
        if self._pending_suggestion is not None and not answered:
            self._orchestrator.add_memory_suggestion(*self._pending_suggestion)
            self.memory_updated.emit()
        self._pending_suggestion = None
        self._suggestion_bar.setVisible(False)

    # ----- voice -------------------------------------------------------------------------

    def _setup_voice(self) -> None:
        settings = self._orchestrator.settings
        self._stt = SpeechToText(settings.stt_model) if stt_available() else None
        self._tts = TextToSpeech(get_user_data_dir() / "voices", settings.language) if tts_available() else None
        self._recorder = MicRecorder() if self._stt is not None else None
        self._transcriber: TranscribeWorker | None = None
        self._speaker: SpeakWorker | None = None
        self._speaking_bubble: ChatMessageWidget | None = None
        self._mic_btn = QPushButton(self._composer)
        self._mic_btn.setObjectName("IconButton")
        self._mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mic_btn.setIcon(make_icon("mic", PALETTE["text_secondary"], 17))
        self._mic_btn.setIconSize(icon_size(17))
        self._mic_btn.setFixedSize(px(30), px(30))
        self._mic_btn.pressed.connect(self._on_mic_pressed)
        self._mic_btn.released.connect(self._on_mic_released)
        self._mic_btn.setVisible(self._recorder is not None)
        self._composer.extra_left.addWidget(self._mic_btn)

    def sync_voice_settings(self) -> None:
        settings = self._orchestrator.settings
        if self._stt is not None and self._stt.model_size != settings.stt_model:
            self._stt = SpeechToText(settings.stt_model)
        if self._tts is not None:
            self._tts.language = settings.language

    def _on_mic_pressed(self) -> None:
        if self._recorder is None or self._transcriber is not None:
            return
        try:
            self._recorder.start()
        except Exception as exc:
            self._show_notice(self._i18n.t("voice.mic_error", error=str(exc)), "warning")
            return
        self._mic_btn.setProperty("recording", True)
        repolish(self._mic_btn)
        self._set_mood("listening")

    def _on_mic_released(self) -> None:
        if self._recorder is None or not self._recorder.recording:
            return
        audio = self._recorder.stop()
        self._mic_btn.setProperty("recording", False)
        repolish(self._mic_btn)
        self._show_notice(self._i18n.t("voice.transcribing"), "info")
        language = "pt" if self._i18n.language.startswith("pt") else "en"
        self._transcriber = TranscribeWorker(self._stt, audio, language, parent=self)
        self._transcriber.done.connect(self._on_transcribed)
        self._transcriber.failed.connect(self._on_stt_failed)
        self._transcriber.finished.connect(self._on_transcriber_finished)
        self._transcriber.start()

    def _on_transcribed(self, text: str) -> None:
        self._memory_notice.setVisible(False)
        if not text:
            self._show_notice(self._i18n.t("voice.nothing_heard"), "warning")
            self._set_mood(None)
            return
        current = self._composer.text().strip()
        self._input_edit.setPlainText(f"{current} {text}".strip())
        self._input_edit.moveCursor(self._input_edit.textCursor().MoveOperation.End)
        if self._orchestrator.settings.auto_send_dictation:
            self._on_send_clicked()

    def _on_stt_failed(self, error: str) -> None:
        self._show_notice(self._i18n.t("voice.stt_error", error=error), "warning")
        self._set_mood(None)

    def _on_tts_failed(self, error: str) -> None:
        self._show_notice(self._i18n.t("voice.tts_error", error=error), "warning")

    def _on_transcriber_finished(self) -> None:
        if self._transcriber is not None:
            self._transcriber.deleteLater()
            self._transcriber = None

    def _toggle_speak(self, bubble: ChatMessageWidget) -> None:
        stopping_same = self._speaker is not None and self._speaking_bubble is bubble
        self._stop_speaking()
        if stopping_same or self._tts is None:
            return
        text = speakable_text(bubble.content, self._i18n.t("voice.code_placeholder"))
        if not text:
            return
        if not self._tts.is_installed():
            self._show_notice(self._i18n.t("voice.downloading_voice"), "info")
        self._speaking_bubble = bubble
        self._set_speaking_ui(bubble, True)
        self._speaker = SpeakWorker(self._tts, text, parent=self)
        self._speaker.failed.connect(self._on_tts_failed)
        self._speaker.finished.connect(self._on_speaker_finished)
        self._set_mood("writing")
        self._speaker.start()

    def _stop_speaking(self) -> None:
        if self._speaker is not None:
            self._speaker.stop()

    def _on_speaker_finished(self) -> None:
        if self._speaking_bubble is not None:
            self._set_speaking_ui(self._speaking_bubble, False)
        self._speaking_bubble = None
        if self._speaker is not None:
            self._speaker.deleteLater()
            self._speaker = None
        if not self._is_generating():
            self._set_mood(None)

    @staticmethod
    def _set_speaking_ui(bubble: ChatMessageWidget, speaking: bool) -> None:
        if bubble.speak_button is not None:
            bubble.speak_button.setProperty("speaking", speaking)
            repolish(bubble.speak_button)

    NOTICE_SECONDS = 8

    def _reveal_notice(self) -> None:
        """Show the notice strip; it hides itself after a few seconds."""
        self._memory_notice.setVisible(True)
        if not hasattr(self, "_notice_timer"):
            self._notice_timer = QTimer(self)
            self._notice_timer.setSingleShot(True)
            self._notice_timer.timeout.connect(lambda: self._memory_notice.setVisible(False))
        self._notice_timer.start(self.NOTICE_SECONDS * 1000)

    def _show_notice(self, text: str, tone: str) -> None:
        self._memory_notice.setText(text)
        set_tone(self._memory_notice, tone)
        self._reveal_notice()

    # ----- image attachments --------------------------------------------------------

    def _vision_allowed(self) -> bool:
        return self._orchestrator.model_manager.supports_vision() is not False

    def _attach_image(self, source) -> None:
        if not self._vision_allowed():
            # The model can't see it, but Bardo can still strip its metadata.
            self._show_notice(
                self._i18n.t("chat.attach_no_vision_clean", model=self._orchestrator.model_manager.active_model),
                "warning",
            )
        path = save_attachment(source)
        if path:
            self._composer.add_attachment(path)

    def _attach_file(self, file: str) -> None:
        """Route a dropped/picked file: images to vision, documents to text extraction."""
        if is_image_file(file):
            self._attach_image(file)
        elif is_document_file(file):
            path = save_document(file)
            if path:
                self._composer.add_attachment(path)
            else:
                self._show_notice(self._i18n.t("chat.attach_no_text", name=Path(file).name), "warning")
        else:
            self._show_notice(self._i18n.t("chat.attach_unsupported", name=Path(file).name), "warning")

    def _on_attach_clicked(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted({*IMAGE_EXTENSIONS, *SUPPORTED_EXTENSIONS}))
        files, _ = QFileDialog.getOpenFileNames(
            self, self._i18n.t("chat.attach_title"), "", f"{self._i18n.t('chat.attach_filter')} ({patterns})"
        )
        for file in files:
            self._attach_file(file)

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if mime.hasImage() or any(
            is_image_file(url.toLocalFile()) or is_document_file(url.toLocalFile()) for url in mime.urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        mime = event.mimeData()
        if mime.hasImage() and not mime.urls():
            self._attach_image(mime.imageData())
        for url in mime.urls():
            if url.isLocalFile():
                self._attach_file(url.toLocalFile())
        event.acceptProposedAction()

    def _refresh_attach_button(self) -> None:
        vision = self._orchestrator.model_manager.supports_vision()
        button = self._composer.attach_button
        button.setEnabled(True)  # documents work with any model
        model = self._orchestrator.model_manager.active_model
        button.setToolTip(
            self._i18n.t("chat.attach_tooltip")
            if vision is not False
            else self._i18n.t("chat.attach_tooltip_docs_only", model=model)
        )

    # ----- mascot mood -----------------------------------------------------------

    def _refresh_topic(self, pending_text: str = "") -> None:
        """Recompute the conversation's topic from its latest user messages."""
        messages = [m.content for m in self._orchestrator.context.active_conversation.messages if m.role == "user"]
        if pending_text:
            messages.append(pending_text)
        topic = detect_topic(messages)
        if topic != getattr(self, "_topic", None):
            self._topic = topic
            self.topic_changed.emit(topic)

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
        self._set_mood("listening" if self._composer.text().strip() else None)

    # ----- keyboard shortcuts (wired by the main window) ----------------------------

    def new_conversation(self) -> None:
        if not self._is_generating():
            self._create_new_conversation()
        self.focus_composer()

    def open_conversation(self, conversation_id: str) -> None:
        """Select a conversation (e.g. from the daily briefing)."""
        if self._is_generating():
            return
        self._on_conversation_selected(conversation_id)
        self._refresh_history_list()

    def focus_regions(self) -> list[QWidget]:
        """Areas F6 cycles through, in reading order."""
        return [self._history_panel.list, self._scroll_area, self._input_edit]

    def scroll_messages(self, pages: int) -> None:
        bar = self._scroll_area.verticalScrollBar()
        bar.setValue(bar.value() + pages * bar.pageStep())

    def focus_composer(self) -> None:
        self._input_edit.setFocus()

    def focus_history_search(self) -> None:
        self._history_forced = True
        self._apply_history_visibility()
        self._history_panel.search.setFocus()
        self._history_panel.search.selectAll()

    def regenerate_last(self) -> None:
        self._regenerate()

    @property
    def is_generating(self) -> bool:
        return self._is_generating()

    # ----- public API --------------------------------------------------------------

    def send_prompt(self, text: str) -> bool:
        """Programmatically submit a prompt (Home quick command, quick-ask window).

        Returns False when it could not be sent (empty, or a reply is still running).
        """
        cleaned = text.strip()
        if not cleaned or self._is_generating():
            return False
        self._input_edit.setPlainText(cleaned)
        self._on_send_clicked()
        return True

    def stop_generation(self) -> None:
        """Abort the active streaming request."""
        if self._worker is not None and self._worker.isRunning():
            self._composer.stop_button.setEnabled(False)
            self._worker.request_stop()

    def shutdown_worker(self, timeout_ms: int = 3000) -> None:
        """Stop any running chat worker and wait cleanly for thread exit."""
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self._worker.wait(timeout_ms)
        if self._summary_worker is not None and self._summary_worker.isRunning():
            self._summary_worker.wait(timeout_ms)
        self._stop_speaking()
        if self._speaker is not None:
            self._speaker.wait(timeout_ms)
        if self._recorder is not None and self._recorder.recording:
            self._recorder.stop()
        if self._transcriber is not None:
            self._transcriber.wait(timeout_ms)

    def sync_settings(self) -> None:
        """Reflect updated settings such as active model or auto-scroll preference."""
        self.sync_thinking_support()
        self.sync_voice_settings()
        self._model_badge.setText(self._orchestrator.model_manager.active_model)
        self._refresh_context_meter()
        self._auto_scroll_action.setChecked(self._orchestrator.settings.auto_scroll)
        if not self._orchestrator.context.active_conversation.messages:
            self._render_active_conversation()

    # ----- sending and streaming -------------------------------------------------

    def _on_send_clicked(self) -> None:
        if self._is_generating():
            return
        text = self._composer.text().strip()
        attached = self._composer.image_attachments()
        files = self._composer.file_attachments()
        if attached and wants_metadata_clean(text):
            self._clean_images_turn(text, attached)
            return
        images = attached if self._vision_allowed() else []
        if attached and not images:
            self._show_notice(
                self._i18n.t("chat.attach_no_vision", model=self._orchestrator.model_manager.active_model), "warning"
            )
        if not text and not images and not files:
            return
        if not text:
            text = self._i18n.t("chat.describe_file" if files else "chat.describe_image")
        self._start_turn(text, images, files)

    def _start_turn(self, text: str, images: list[str], files: list[str] | None = None) -> None:
        """Show the user's message and stream Bardo's reply to it."""
        self._commit_pending_clear()  # the new message must not be cleared with the old ones
        self._refresh_topic(pending_text=text)
        self._idle_reset_timer.stop()
        self._hide_suggestion()
        self._error_banner.setVisible(False)
        self._memory_notice.setVisible(False)
        # Clearing must not flash the mascot back to "ready" before it starts thinking.
        self._composer.clear_silently()
        self._composer.clear_attachments()

        if not self._message_widgets:
            self._clear_message_widgets()  # remove the welcome view

        self._maybe_day_separator(None)  # "Hoje", when the chat had stopped on another day
        self._insert_bubble(self._make_bubble("user", text, images=images, files=files or []))
        assistant_bubble = self._make_bubble("assistant", "...")
        self._active_assistant_bubble = assistant_bubble
        self._received_any_chunk = False
        self._insert_bubble(assistant_bubble)

        route = self._orchestrator.route(text, has_images=bool(images), has_documents=bool(files))
        options = self._orchestrator.chat_options_for(route.model)
        # None = model default (reasoning models think), False = answers directly.
        self._stats.start(expect_thinking=options.think is not False)
        self._update_live_stats(sample=False)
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
            options=options,
            parent=self,
            images=images,
            files=files or [],
            model=route.model,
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

    # ----- "tira os metadados": answered here, without the model -----------------------

    def _clean_images_turn(self, text: str, images: list[str]) -> None:
        """Strip the metadata of the attached images and hand the clean copies back."""
        self._commit_pending_clear()
        self._refresh_topic(pending_text=text)
        self._idle_reset_timer.stop()
        self._hide_suggestion()
        self._error_banner.setVisible(False)
        self._memory_notice.setVisible(False)
        self._composer.clear_silently()
        self._composer.clear_attachments()
        if not self._message_widgets:
            self._clear_message_widgets()
        self._maybe_day_separator(None)
        self._insert_bubble(self._make_bubble("user", text, images=images))

        result, answer = self._orchestrator.clean_attached_images(text, images, self._clean_reply)
        bubble = self._make_bubble("assistant", answer.content, message=answer)
        self._insert_bubble(bubble)
        bubble.set_sources(answer.sources, self._i18n.t("chat.sources"))
        self._orchestrator.activity_log.record(
            "home.activity.tool_executed",
            BardoState.SUCCESS if result.success else BardoState.ERROR,
            tool=self._tool_label(result.tool_name),
            status=self._i18n.t(f"tools.audit.status.{'success' if result.success else 'error'}"),
        )
        self._set_mood(None)
        self._orchestrator.set_state(BardoState.SUCCESS if result.success else BardoState.IDLE)
        self._idle_reset_timer.start()
        self._refresh_history_list()
        self._refresh_context_meter()
        self._scroll_to_bottom()
        self.tools_updated.emit()

    def _clean_reply(self, result: ToolResult) -> str:
        """Bardo's answer after cleaning images (Markdown)."""
        t = self._i18n.t
        if result.denied:
            return t("clean.reply.disabled")
        data = result.data
        lines: list[str] = []
        cleaned = data.get("items", [])
        if cleaned:
            removed = [t(f"clean.cat.{cat}") for cat in CATEGORIES if cat in data.get("removed", [])]
            lines.append(
                t("clean.reply.done_one" if len(cleaned) == 1 else "clean.reply.done_many", count=len(cleaned))
            )
            lines.append(t("clean.reply.removed", items=", ".join(removed)) if removed else t("clean.reply.nothing"))
            lines.append(t("clean.reply.where", folder=data.get("folder", "")))
        for problem in data.get("problems", []):
            lines.append(t("clean.reply.problem", name=problem.get("name", ""), error=problem.get("error", "")))
        if not cleaned:
            lines.append(t("clean.reply.failed"))
        return "\n\n".join(lines)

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
        bubble = self._active_assistant_bubble
        if bubble is None:
            return
        if self._stats.on_content_chunk():
            if bubble.thinking is not None:
                bubble.thinking.finish()  # answer started: fold the reasoning away
            self._update_live_stats(sample=False)
        if not self._received_any_chunk:
            self._received_any_chunk = True
            bubble.set_text(delta)
        else:
            bubble.append_text(delta)
        # Inside an open ``` fence → he's writing code (nerd glasses on).
        in_code = bubble.content.count("```") % 2 == 1
        self._set_mood("coding" if in_code else "writing")
        self._scroll_to_bottom()
        self.reply_progress.emit(bubble.content)

    def _update_live_stats(self, sample: bool = True) -> None:
        bubble = self._active_assistant_bubble
        if bubble is None:
            return
        reasoning_visible = bubble.thinking is not None and bubble.thinking.has_text()
        bubble.set_stats_text(self._stats.live_text(reasoning_visible, sample=sample))

    def _apply_stats(self, bubble: ChatMessageWidget, stats: GenerationStats) -> None:
        bubble.stats = stats
        self._stats.default_model = self._orchestrator.model_manager.active_model
        text, tooltip = self._stats.final_text(stats)
        bubble.set_stats_text(text, tooltip)

    def _on_generation_finished(self, result: GenerationResult) -> None:
        self._set_mood(None)
        bubble = self._active_assistant_bubble
        self._stats.stop()
        stats = getattr(result, "stats", None)  # absent if the core does not report stats
        if bubble is not None and stats is not None:
            self._stats.fill_hardware(stats)
            self._apply_stats(bubble, stats)
            # The stored reply shares this stats object; persist the hardware figures too.
            context = self._orchestrator.context
            for message in reversed(context.active_conversation.messages):
                if message.stats is stats:
                    context.update_message(message)
                    break
        if bubble is not None:
            if bubble.thinking is not None:
                bubble.thinking.finish()
            if result.cancelled:
                notice = self._i18n.t("chat.cancelled_notice")
                bubble.set_text(f"{result.content}\n\n*{notice}*" if result.content else f"*{notice}*")
            else:
                bubble.set_text(result.content or "")
            bubble.finalize_stream()
            bubble.set_sources(getattr(result, "sources", []), self._i18n.t("chat.sources"))

        self._active_assistant_bubble = None
        self._set_generating_ui(False)
        self._refresh_history_list()
        self._scroll_to_bottom()

        if result.saved_memories:
            self._orchestrator.organize_memories()  # fold a repeated "lembre que…" into the old one
            latest = result.saved_memories[-1]
            preview = latest.content[:65] + ("..." if len(latest.content) > 65 else "")
            self._memory_notice.setText(self._i18n.t("chat.memory_saved_notice", text=preview))
            set_tone(self._memory_notice, "success")
            self._reveal_notice()
            self._orchestrator.activity_log.record("home.activity.memory_saved", BardoState.SUCCESS, text=preview)
        self.memory_updated.emit()
        self._start_summary_if_needed()
        self.reply_completed.emit(result.content or "")
        self._refresh_context_meter()
        if not result.cancelled:
            self._offer_suggestion(getattr(result, "suggested_memory", None))
        if (
            bubble is not None
            and not result.cancelled
            and self._tts is not None
            and self._orchestrator.settings.auto_speak_replies
        ):
            self._toggle_speak(bubble)

        if result.cancelled:
            self._orchestrator.set_state(BardoState.IDLE)
            self._orchestrator.activity_log.record("home.activity.chat_cancelled", BardoState.IDLE)
        else:
            self._orchestrator.set_state(BardoState.SUCCESS)
            self._orchestrator.activity_log.record("home.activity.chat_completed", BardoState.SUCCESS)
            self._idle_reset_timer.start()

    def _on_generation_failed(self, error_message: str) -> None:
        self._set_mood(None)
        self._stats.stop()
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

        self._error_label.setText(f"{self._i18n.t('chat.error_prefix')} {error_message}")
        self.reply_failed.emit(error_message)
        self._error_banner.setVisible(True)
        self._orchestrator.set_state(BardoState.ERROR)
        self._orchestrator.activity_log.record("home.activity.chat_error", BardoState.ERROR, error=error_message[:90])

    def _on_worker_thread_done(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    def _start_summary_if_needed(self) -> None:
        """Old messages fell out of the context window → refresh the summary off-thread."""
        if not self._orchestrator.context.needs_summary() or self._summary_worker is not None:
            return  # one at a time; the next reply will catch up
        worker = SummaryWorker(self._orchestrator.summarize_if_needed, parent=self)
        worker.finished.connect(self._on_summary_done)
        self._summary_worker = worker
        worker.start()

    def _refresh_context_meter(self) -> None:
        """Update the header meter (cheap: an estimate unless the latest reply measured it)."""
        if not self._orchestrator.context.active_conversation.messages:
            self._context_meter.set_usage(None)
            return
        try:
            self._context_meter.set_usage(self._orchestrator.context_usage())
        except Exception:  # the meter must never break the chat
            self._context_meter.set_usage(None)
        self._fit_header()

    def _on_summary_done(self) -> None:
        self._refresh_context_meter()
        if self._summary_worker is not None:
            self._summary_worker.deleteLater()
            self._summary_worker = None

    # ----- tools -------------------------------------------------------------------

    SEARCH_TOOLS = ("search_knowledge", "list_knowledge_documents", "search_conversations", "web_search")

    def _tool_label(self, tool_name: str) -> str:
        key = f"tools.name.{tool_name}"
        label = self._i18n.t(key)
        return tool_name if label == key else label

    def _on_tool_started(self, tool_name: str, _args: object) -> None:
        self._set_mood("searching" if tool_name in self.SEARCH_TOOLS else "tool", tool_name)
        self._orchestrator.set_state(BardoState.EXECUTING)
        self._stream_status.setText(self._i18n.t("chat.tool_executing", tool=self._tool_label(tool_name)))
        self._stream_status.setVisible(True)

    def _on_tool_finished(self, result: ToolResult) -> None:
        if result.success and self._active_assistant_bubble is not None:
            # Screenshots and clean copies of photos show in the reply as thumbnails.
            image = result.data.get("image_path")
            shown = ([str(image)] if image else []) + [str(p) for p in result.data.get("clean_images", [])]
            if shown:
                self._active_assistant_bubble.add_images(shown)
        status_key = "denied" if result.denied else ("success" if result.success else "error")
        self._orchestrator.activity_log.record(
            "home.activity.tool_executed",
            BardoState.SUCCESS if result.success else BardoState.ERROR,
            tool=result.tool_name,
            status=self._i18n.t(f"tools.audit.status.{status_key}"),
        )
        self._memory_notice.setText(
            self._i18n.t(
                "chat.tool_used" if result.success else ("chat.tool_denied" if result.denied else "chat.tool_failed"),
                tool=self._tool_label(result.tool_name),
            )
        )
        set_tone(self._memory_notice, "success" if result.success else "warning")
        self._reveal_notice()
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

    # ----- conversations -------------------------------------------------------------

    def _return_to_idle_if_success(self) -> None:
        if self._orchestrator.state == BardoState.SUCCESS:
            self._orchestrator.set_state(BardoState.IDLE)

    def _set_generating_ui(self, generating: bool) -> None:
        self._composer.set_generating(generating)
        self._refresh_message_actions(generating)
        self._history_panel.set_busy(generating)
        self._title_label.setEnabled(not generating)
        # Progress lives in the reply's own stats line.
        self._stream_status.setVisible(False)

    def _create_new_conversation(self) -> None:
        if self._drawer:
            self._close_drawer()
        self._commit_pending_clear()
        self._orchestrator.context.create_conversation(persist=False)
        self._error_banner.setVisible(False)
        self._refresh_history_list()
        self._render_active_conversation()

    def _clear_current_conversation(self) -> None:
        """The messages vanish at once; "Desfazer" brings them back for a few seconds."""
        conv = self._orchestrator.context.active_conversation
        if not conv.messages:
            return

        def commit() -> None:
            if self._orchestrator.context.active_conversation.id == conv.id:
                self._orchestrator.context.clear_active_conversation()
            self._refresh_history_list()

        self._error_banner.setVisible(False)
        pending_deletes().schedule(f"clear:{conv.id}", self._i18n.t("undo.chat_cleared"), commit)

    def _commit_pending_clear(self) -> None:
        """Sending, switching or leaving a chat makes a pending "Limpar" final first."""
        conv_id = self._orchestrator.context.active_conversation.id
        pending_deletes().commit_now(f"clear:{conv_id}")

    def _delete_active_conversation(self) -> None:
        active = self._orchestrator.context.active_conversation
        if active.messages:
            self._delete_conversation_by_id(active.id)
            return
        self._orchestrator.context.delete_conversation(active.id)
        self._error_banner.setVisible(False)
        self._refresh_history_list()
        self._render_active_conversation()

    def _on_conversation_selected(self, conversation_id: str) -> None:
        if self._drawer:
            self._close_drawer()  # the drawer did its job
        self._commit_pending_clear()
        try:
            self._orchestrator.context.select_conversation(conversation_id)
        except KeyError:
            return
        self._error_banner.setVisible(False)
        self._render_active_conversation()

    def _refresh_history_list(self) -> None:
        context = self._orchestrator.context
        untitled = self._i18n.t("chat.untitled")
        conversations = context.search(self._history_query) if self._history_query else context.conversations
        hidden = pending_deletes().pending_with_prefix("conversation:")
        items = [(conv.id, conv.title or untitled, conv.pinned) for conv in conversations if conv.id not in hidden]
        self._history_panel.set_conversations(items, context.active_conversation.id)
        self._refresh_header_title()  # the first message names the conversation

    # ----- history: search, rename, pin, export, delete -----------------------------------

    def _on_history_search(self, text: str) -> None:
        self._history_query = text.strip()
        self._refresh_history_list()

    def _rename_conversation(self, conversation_id: str) -> None:
        conv = self._orchestrator.context.conversation(conversation_id)
        if conv is None:
            return
        title, ok = QInputDialog.getText(
            self, self._i18n.t("chat.rename_title"), self._i18n.t("chat.rename_label"), text=conv.title
        )
        if ok and title.strip():
            self._orchestrator.context.rename_conversation(conversation_id, title)
            self._refresh_history_list()

    def _pin_conversation(self, conversation_id: str, pinned: bool) -> None:
        self._orchestrator.context.set_pinned(conversation_id, pinned)
        self._refresh_history_list()

    def _export_conversation(self, conversation_id: str, fmt: str) -> None:
        conv = self._orchestrator.context.conversation(conversation_id)
        if conv is None or not conv.messages:
            return
        t = self._i18n.t
        name = safe_filename(conv.title or t("chat.untitled"))
        file_filter = "Markdown (*.md)" if fmt == "md" else "PDF (*.pdf)"
        path, _ = QFileDialog.getSaveFileName(
            self, t("chat.export_title"), str(Path.home() / "Documents" / f"{name}.{fmt}"), file_filter
        )
        if not path:
            return
        markdown = conversation_to_markdown(conv, t("chat.role.user"), t("chat.role.assistant"), t("chat.untitled"))
        try:
            if fmt == "md":
                Path(path).write_text(markdown, encoding="utf-8")
            else:
                markdown_to_pdf(markdown, path)
        except OSError as exc:
            self._show_notice(t("chat.export_failed", error=str(exc)), "danger")
            return
        self._show_notice(t("chat.exported", path=path), "success")

    def _delete_conversation_by_id(self, conversation_id: str) -> None:
        """Out of the list at once, deleted a few seconds later unless "Desfazer"."""
        if self._is_generating() and conversation_id == self._orchestrator.context.active_conversation.id:
            return
        if conversation_id == self._orchestrator.context.active_conversation.id:
            self._create_new_conversation()  # never keep showing what is being deleted

        def commit() -> None:
            self._orchestrator.context.delete_conversation(conversation_id)
            self._refresh_history_list()

        self._error_banner.setVisible(False)
        pending_deletes().schedule(f"conversation:{conversation_id}", self._i18n.t("undo.chat_deleted"), commit)

    # ----- message view ---------------------------------------------------------------

    def _make_bubble(
        self,
        role: str,
        content: str,
        message=None,
        images: list[str] | None = None,
        files: list[str] | None = None,
    ) -> ChatMessageWidget:
        if images is None and message is not None:
            images = message.images
        if files is None and message is not None:
            files = message.files
        bubble = ChatMessageWidget(
            images=images,
            files=files,
            role=role,
            role_label=self._i18n.t("chat.role.user" if role == "user" else "chat.role.assistant"),
            content=content,
            renderer=self._renderer,
            timestamp=message.timestamp if message is not None else None,
            parent=self._messages_container,
        )
        self._setup_thinking_labels(bubble)
        if role == "assistant":
            bubble.image_menu_labels = {
                key: self._i18n.t(f"image.menu.{key}")
                for key in ("open", "save_as", "show_in_folder", "copy", "save_title")
            }
        bubble.copied.connect(self._on_copied)
        t = self._i18n.t
        if bubble.copy_button is not None:
            bubble.copy_button.setToolTip(t("chat.copy_reply"))
        if bubble.regenerate_button is not None:
            bubble.regenerate_button.setToolTip(t("chat.regenerate"))
            bubble.regenerate_button.clicked.connect(self._regenerate)
        if bubble.edit_button is not None:
            bubble.edit_button.setToolTip(t("chat.edit_message"))
            bubble.edit_button.clicked.connect(lambda _c=False, b=bubble: self._edit_message(b))
        if bubble.speak_button is not None and self._tts is not None:
            bubble.speak_button.setVisible(True)
            bubble.speak_button.setToolTip(self._i18n.t("voice.speak_tooltip"))
            bubble.speak_button.clicked.connect(lambda _c=False, b=bubble: self._toggle_speak(b))
        return bubble

    def _setup_thinking_labels(self, bubble: ChatMessageWidget) -> None:
        if bubble.thinking is not None:
            bubble.thinking.set_labels(
                self._i18n.t("chat.thinking.live"),
                self._i18n.t("chat.thinking.show"),
                self._i18n.t("chat.thinking.hide"),
            )

    def _clear_message_widgets(self) -> None:
        self._message_widgets.clear()
        self._last_day = None
        while self._messages_layout.count() > 1:
            item = self._messages_layout.takeAt(0)
            widget = item.widget() if item is not None else None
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

    def _on_pending_changed(self) -> None:
        self._refresh_history_list()
        if not self._is_generating():
            self._render_active_conversation()

    def refresh_theme(self) -> None:
        """Redraw the messages in the new theme (their HTML carries the colours)."""
        if not self._is_generating():
            self._render_active_conversation()

    def _hidden_by_pending_clear(self) -> bool:
        conv_id = self._orchestrator.context.active_conversation.id
        return pending_deletes().is_pending(f"clear:{conv_id}")

    def _render_active_conversation(self) -> None:
        self._clear_message_widgets()
        conv = self._orchestrator.context.active_conversation
        if not conv.messages or self._hidden_by_pending_clear():
            welcome = build_welcome(
                self._messages_container,
                self._i18n.t("chat.welcome_title"),
                self._i18n.t("chat.welcome_body", model=self._orchestrator.model_manager.active_model),
            )
            self._messages_layout.insertWidget(0, welcome, 10)
            self._context_meter.set_usage(None)
            self._refresh_topic()
            return

        tool_images: list[str] = []  # e.g. screenshots, shown in the reply that follows
        self._last_day = None
        for msg in conv.messages:
            if msg.role != "tool":
                self._maybe_day_separator(msg.timestamp)
            if msg.role == "tool":
                tool_images.extend(msg.images)
                continue
            if msg.role == "assistant" and not msg.content.strip():
                continue
            bubble = self._make_bubble(msg.role, msg.content, msg)
            if msg.role == "assistant" and tool_images:
                bubble.add_images(tool_images)
                tool_images = []
            if msg.thinking and bubble.thinking is not None:
                bubble.thinking.set_text(msg.thinking)
            if msg.stats is not None:
                self._apply_stats(bubble, msg.stats)
            if msg.sources:
                bubble.set_sources(msg.sources, self._i18n.t("chat.sources"))
            self._insert_bubble(bubble)

        self._refresh_message_actions()
        self._refresh_context_meter()
        self._refresh_topic()
        self._refresh_header_title()
        QTimer.singleShot(25, self._scroll_to_bottom)

    def _day_label(self, day) -> str:
        from datetime import date, timedelta

        today = date.today()
        if day == today:
            return self._i18n.t("chat.day.today")
        if day == today - timedelta(days=1):
            return self._i18n.t("chat.day.yesterday")
        month = self._i18n.t(f"chat.month.{day.month}")
        key = "chat.day.date" if day.year == today.year else "chat.day.date_year"
        return self._i18n.t(key, day=day.day, month=month, year=day.year)

    def _maybe_day_separator(self, timestamp) -> None:
        """ "Hoje" / "Ontem" / "12 de março" where the day changes (and on top, unless today)."""
        from datetime import date, datetime

        day = (timestamp or datetime.now()).astimezone().date()
        previous = getattr(self, "_last_day", None)
        self._last_day = day
        if day == previous or (previous is None and day == date.today()):
            return
        row = QWidget(self._messages_container)
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 12, 0, 4)
        line.setSpacing(12)
        for side in ("left", "right"):
            rule = divider(row)
            line.addWidget(rule, stretch=1)
            if side == "left":
                label = QLabel(self._day_label(day), row)
                label.setObjectName("DaySeparator")
                line.addWidget(label)
        self._messages_layout.insertWidget(self._messages_layout.count() - 1, row)

    def _scroll_to_bottom(self) -> None:
        if not self._auto_scroll_action.isChecked():
            return
        scrollbar = self._scroll_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def retranslate(self) -> None:
        t = self._i18n.t
        self._refresh_think_button()
        self._history_panel.set_menu_labels(
            rename=t("chat.menu.rename"),
            pin=t("chat.menu.pin"),
            unpin=t("chat.menu.unpin"),
            export_md=t("chat.menu.export_md"),
            export_pdf=t("chat.menu.export_pdf"),
            delete=t("chat.menu.delete"),
            search_placeholder=t("chat.search_placeholder"),
        )
        self._history_panel.retranslate(
            t("chat.new_conversation"), t("chat.history_header"), t("chat.delete_conversation")
        )
        self._model_badge.setText(self._orchestrator.model_manager.active_model)
        self._auto_scroll_action.setText(t("chat.auto_scroll"))
        self._export_md_action.setText(t("chat.menu.export_md"))
        self._export_pdf_action.setText(t("chat.menu.export_pdf"))
        self._clear_action.setText(t("chat.clear_conversation"))
        self._delete_action.setText(t("chat.delete_conversation"))
        self._more_btn.setToolTip(t("chat.more_actions"))
        self._more_btn.setAccessibleName(t("chat.more_actions"))
        self._refresh_header_title()
        self._error_retry_btn.setText(t("connection.retry"))
        self._stream_status.setText(t("chat.streaming_indicator"))
        self._input_edit.setPlaceholderText(t("chat.input_placeholder"))
        self._context_meter.retranslate()
        self._renderer.copy_label = t("chat.copy_code")
        self._suggestion_accept.setText(t("chat.suggest_accept"))
        self._suggestion_dismiss.setText(t("chat.suggest_dismiss"))
        if self._pending_suggestion is not None:
            self._suggestion_text.setText(t("chat.suggest_memory", text=self._pending_suggestion[0]))
        self._mic_btn.setToolTip(t("voice.mic_tooltip"))
        self._refresh_attach_button()
        self._history_toggle.setToolTip(t("chat.toggle_history"))
        self._composer.send_button.setToolTip(t("chat.send"))
        self._composer.stop_button.setToolTip(t("chat.stop"))
        self._composer_hint.setText(t("chat.composer_hint"))

        for bubble in self._message_widgets:
            bubble.set_role_label(t("chat.role.user" if bubble.role == "user" else "chat.role.assistant"))
            self._setup_thinking_labels(bubble)
            if bubble.stats is not None:
                self._apply_stats(bubble, bubble.stats)

        self._refresh_history_list()
        if not self._orchestrator.context.active_conversation.messages:
            self._render_active_conversation()
