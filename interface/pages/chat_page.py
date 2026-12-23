"""Chat page: wires the conversation list, message view and composer to the assistant.

The heavy lifting lives in components: HistoryPanel (conversation list), Composer
(input + "Pensar" + send/stop), ReplyStatsTracker (per-reply metrics), ChatMessageWidget
(one message) and build_welcome (empty state). Whole subjects have their own file too:
chat_voice, chat_files, chat_tools (permissions), chat_project (BardoCode), chat_history and
chat_aside (questions from other pages).
This page coordinates them with the orchestrator and the background ChatStreamWorker.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import cast

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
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

from ai.schemas import ChatMessage, GenerationStats
from core.assistant import GenerationResult
from core.orchestrator import BardoOrchestrator
from core.states import BardoState
from core.topics import detect_topic
from interface.attachments import (
    is_document_file,
    is_image_file,
)
from interface.components.chat_message import ChatMessageWidget
from interface.components.chat_welcome import build_welcome
from interface.components.composer import Composer
from interface.components.context_meter import ContextMeter
from interface.components.history_panel import HistoryPanel
from interface.components.icons import icon_size, make_icon, set_label_icon
from interface.components.layout import band, divider, on_desk
from interface.components.live_stats import ReplyStatsTracker
from interface.components.markdown_renderer import MarkdownRenderer
from interface.components.pane import Pane
from interface.components.project_bar import ProjectBar
from interface.components.stage import STAGE_W, StageWidget, scene_for_tool
from interface.dates import day_label
from interface.motion import animate_width, fade_in, fade_out, reduced_motion, slide_in, slide_out, smooth_scroll
from interface.pages.chat_aside import ChatAside
from interface.pages.chat_files import ChatFiles
from interface.pages.chat_history import ChatHistory
from interface.pages.chat_project import ChatProject
from interface.pages.chat_tools import ChatTools
from interface.pages.chat_voice import ChatVoice
from interface.styles.theme import PALETTE, px, set_tone
from interface.undo import pending_deletes
from interface.workers import ChatStreamWorker, SummaryWorker
from memory.long_term import MemoryCategory
from tools.image_metadata import DOCUMENT_SUFFIXES, HEIC_SUFFIXES, wants_metadata_clean
from tools.registry import ToolResult


class ChatPage(QWidget):
    """Main interactive chat workspace with streaming, Markdown, and conversation history."""

    retry_connection_requested = Signal()
    memory_updated = Signal()
    tools_updated = Signal()
    attention_requested = Signal(str, str)  # title, body: Bardo is waiting for a decision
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
        self.voice = ChatVoice(self)
        self.files = ChatFiles(self)
        self.tools = ChatTools(self)
        self.project = ChatProject(self)
        self.history = ChatHistory(self)
        self.aside = ChatAside(self)
        self._renderer = MarkdownRenderer()
        self._worker: ChatStreamWorker | None = None
        self._summary_worker: SummaryWorker | None = None
        self._active_assistant_bubble: ChatMessageWidget | None = None
        self._message_widgets: list[ChatMessageWidget] = []
        self._received_any_chunk = False
        self._mood: tuple[str | None, str] = (None, "")
        self._history_forced: bool | None = None  # user's explicit show/hide, if any
        self._history_auto_visible = True
        self._history_shown = True  # where the panel is heading (it may still be sliding)
        self._band: str | None = None
        self._last_day: date | None = None  # day of the last message shown (day separators)
        self._drawer = False  # compact band: the history floats over the chat

        self._idle_reset_timer = QTimer(self)
        self._idle_reset_timer.setSingleShot(True)
        self._idle_reset_timer.setInterval(2600)
        self._idle_reset_timer.timeout.connect(self._return_to_idle_if_success)

        self._stats = ReplyStatsTracker(self._i18n, self)
        self._stats.tick.connect(self._update_live_stats)

        root_layout = on_desk(self)

        self._history_panel = HistoryPanel(self)
        self._history_panel.new_requested.connect(self._create_new_conversation)
        self._history_panel.strip.close_requested.connect(self.toggle_history)
        self._history_panel.conversation_selected.connect(self._on_conversation_selected)
        self._history_panel.search_changed.connect(self.history.search)
        self._history_panel.rename_requested.connect(self.history.rename)
        self._history_panel.pin_requested.connect(self.history.pin)
        self._history_panel.export_requested.connect(self.history.export)
        self._history_panel.delete_one_requested.connect(self.history.delete)
        root_layout.addWidget(self._history_panel)
        self._root_layout = root_layout
        # Behind the history drawer: dims the chat; a click closes the drawer.
        self._scrim = QPushButton(self)
        self._scrim.setObjectName("Scrim")
        self._scrim.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scrim.clicked.connect(self._close_drawer)
        self._scrim.hide()

        self._chat_pane = Pane(parent=self)
        self._chat_pane.strip.title_clicked.connect(self._rename_active_conversation)
        self._chat_pane.body.addWidget(self._build_header())
        chat_col = QVBoxLayout()
        self._chat_col = chat_col
        chat_col.setContentsMargins(16, 4, 16, 8)
        chat_col.setSpacing(8)
        self._chat_pane.body.addLayout(chat_col, stretch=1)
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
        # The mascot's stage floats in the empty margin left of the reading column.
        self._stage = StageWidget(self._scroll_area, reduce_motion=reduced_motion())
        self._stage.hide()
        self.topic_changed.connect(self._stage.set_accessory)
        self._stage.files_dropped.connect(self.files.clean_dropped_files)
        self._stage.setToolTip(self._i18n.t("stage.tooltip"))
        self._messages_outer.installEventFilter(self)
        # The visible area shrinks when a notice ("Usando: …") shows below it: follow it.
        # Timers owned by the page: they die with it (no callbacks into a closed window).
        self._stage_timer = QTimer(self)
        self._stage_timer.setSingleShot(True)
        self._stage_timer.setInterval(0)
        self._stage_timer.timeout.connect(self._place_stage)
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.setInterval(0)
        self._scroll_timer.timeout.connect(self._glide_to_bottom)
        self._viewport = self._scroll_area.viewport()
        self._viewport.installEventFilter(self)
        self._scroll_area.verticalScrollBar().valueChanged.connect(self._schedule_place_stage)
        self._scroll_area.verticalScrollBar().rangeChanged.connect(self._schedule_place_stage)
        # The margin is where the reading column sits: re-check when it moves or resizes.
        self._messages_container.installEventFilter(self)

        # Tool progress and "saved to memory" notices.
        self._stream_status = QLabel("", self)
        self._stream_status.setObjectName("Feedback")
        set_tone(self._stream_status, "info")
        self._stream_status.setVisible(False)
        chat_col.addLayout(self._centered(self._stream_status))  # aligned with the messages
        self._memory_notice = QLabel("", self)
        self._memory_notice.setObjectName("Feedback")
        set_tone(self._memory_notice, "success")
        self._memory_notice.setVisible(False)
        chat_col.addLayout(self._centered(self._memory_notice))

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
        self._composer.attach_requested.connect(self.files.on_attach_clicked)
        self._composer.input.image_pasted.connect(self.files.attach_image)
        self._composer.input.page_requested.connect(self.scroll_messages)
        self.voice.setup()
        self.setAcceptDrops(True)
        # "Perguntando só sobre <documento>" — shown while the chat is focused on one document.
        self._scope_bar = QFrame(self)
        self._scope_bar.setObjectName("SuggestionBar")
        scope_layout = QHBoxLayout(self._scope_bar)
        scope_layout.setContentsMargins(12, 4, 4, 4)
        self._scope_label = QLabel(self._scope_bar)
        self._scope_label.setWordWrap(True)
        self._scope_label.setTextFormat(Qt.TextFormat.MarkdownText)
        scope_layout.addWidget(self._scope_label, stretch=1)
        self._scope_close = QPushButton(self._scope_bar)
        self._scope_close.setObjectName("IconButton")
        self._scope_close.setIcon(make_icon("close", PALETTE["text_secondary"], 14))
        self._scope_close.setIconSize(icon_size(14))
        self._scope_close.setFixedSize(26, 26)
        self._scope_close.clicked.connect(lambda: self.set_document_scope(None))
        scope_layout.addWidget(self._scope_close)
        self._scope_bar.hide()
        chat_col.addLayout(self._centered(self._scope_bar))
        self._project_bar = ProjectBar(self._i18n, self)
        self._project_bar.open_requested.connect(self.project.open_in_vscode)
        self._project_bar.undo_requested.connect(self.project.undo_round)
        self._project_bar.leave_requested.connect(lambda: self.project.set_folder(""))
        chat_col.addLayout(self._centered(self._project_bar))
        # The strip at the foot of the pane: the message and what goes with it.
        foot = QFrame(self._chat_pane)
        foot.setObjectName("PaneFooter")
        foot_col = QVBoxLayout(foot)
        foot_col.setContentsMargins(16, 12, 16, 8)
        foot_col.setSpacing(8)
        foot_col.addLayout(self._centered(self._composer))  # aligned with the message column
        self._chat_pane.body.addWidget(foot)
        # Short aliases used across the page (and by tests).
        self._input_edit = self._composer.input
        self._think_btn = self._composer.think_button
        self._code_btn = self._composer.code_button
        self._code_btn.toggled.connect(lambda _on: self._refresh_code_button())
        self._composer.folder_button.clicked.connect(self.project.pick_folder)

        self._composer_hint = QLabel(self)
        self._composer_hint.setObjectName("ComposerHint")
        self._composer_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        foot_col.addWidget(self._composer_hint)

        root_layout.addWidget(self._chat_pane, stretch=1)

        self.retranslate()
        self.history.refresh()
        self._render_active_conversation()
        pending_deletes().changed.connect(self._on_pending_changed)

    # ----- layout pieces ---------------------------------------------------------

    def _build_header(self) -> QWidget:
        """Under the title: the conversation list, the model, the room left and the "⋯" menu."""
        self._header_bar = QFrame(self)
        self._header_bar.setObjectName("PaneHeader")
        self._header_bar.installEventFilter(self)  # refit whenever its width changes
        bar = QHBoxLayout(self._header_bar)
        bar.setContentsMargins(8, 4, 8, 4)
        bar.setSpacing(8)
        self._header_layout = bar
        self._history_toggle = QPushButton(self._header_bar)
        self._history_toggle.setObjectName("IconButton")
        self._history_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._history_toggle.setFixedSize(px(30), px(28))
        self._history_toggle.setIcon(make_icon("sidebar", PALETTE["text_secondary"], 17))
        self._history_toggle.setIconSize(icon_size(17))
        self._history_toggle.clicked.connect(self._toggle_history)
        bar.addWidget(self._history_toggle)
        self._model_badge = QLabel(self._header_bar)
        self._model_badge.setObjectName("StatusDesc")
        bar.addWidget(self._model_badge)
        bar.addStretch(1)
        self._context_meter = ContextMeter(self._i18n, self._header_bar)
        bar.addWidget(self._context_meter)

        self._more_btn = QPushButton(self._header_bar)
        self._more_btn.setObjectName("IconButton")
        self._more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._more_btn.setFixedSize(px(30), px(28))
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
        self._clear_action = self._more_menu.addAction("", self.history.clear_current)
        self._delete_action = self._more_menu.addAction("", self.history.delete_active)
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
        self.history.export(self._orchestrator.context.active_conversation.id, fmt)

    def _rename_active_conversation(self) -> None:
        conv = self._orchestrator.context.active_conversation
        if conv.messages and not self._is_generating():
            self.history.rename(conv.id)
            self._refresh_header_title()

    def _refresh_header_title(self) -> None:
        conv = self._orchestrator.context.active_conversation
        has_title = bool(conv.messages and conv.title)
        strip = self._chat_pane.strip
        strip.setText(conv.title if has_title else self._i18n.t("chat.title"))
        strip.title_enabled = has_title
        strip.setToolTip(self._i18n.t("chat.rename_hint") if has_title else "")

    def _fit_header(self) -> None:
        """In a narrow pane the context meter gives way first."""
        bar = self._header_bar
        if not bar.isVisible():  # not laid out yet: nothing to measure, so drop nothing
            self._context_meter.set_fits(True)
            return
        fixed = self._history_toggle.width() + self._more_btn.width() + self._header_layout.spacing() * 5 + 16
        meter = self._context_meter.sizeHint().width() if self._context_meter.has_usage else 0
        room = bar.width() - fixed - self._model_badge.sizeHint().width()
        self._context_meter.set_fits(meter > 0 and room >= meter)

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
        kind = event.type()
        if (
            kind == QEvent.Type.Resize
            and watched in (getattr(self, "_messages_outer", None), getattr(self, "_viewport", None))
        ) or (kind in (QEvent.Type.Resize, QEvent.Type.Move) and watched is getattr(self, "_messages_container", None)):
            self._schedule_place_stage()
        return super().eventFilter(watched, event)

    # Gap kept between the stage and the window edge / the messages.
    STAGE_MARGIN = 6
    STAGE_SCALES = (6, 4, 3)  # screen pixels per stage unit, the largest that fits

    def _schedule_place_stage(self, *_scroll: int) -> None:
        """Place the stage once the current burst of layout changes is over."""
        timer = getattr(self, "_stage_timer", None)
        if timer is not None and not timer.isActive():  # restarting could postpone it forever
            timer.start()

    def _glide_to_bottom(self) -> None:
        bar = self._scroll_area.verticalScrollBar()
        smooth_scroll(bar, bar.maximum())

    def _place_stage(self) -> None:
        """Bardo's stage goes in the left margin; without one, on top of the message box."""
        stage = getattr(self, "_stage", None)
        if stage is None:
            return
        asking = self.tools.card is not None  # he is in the question's card, not in two places
        if asking or not (self._orchestrator.settings.mascot_stage and self._message_widgets):
            stage.hide()
            self._reserve_for_stage(0)
            return
        viewport = self._scroll_area.viewport().geometry()
        gutter = self._messages_container.x()
        scale = next((s for s in self.STAGE_SCALES if gutter >= STAGE_W * s + 2 * self.STAGE_MARGIN), 0)
        if scale == 6 and viewport.height() < 640:
            scale = 4
        if scale:
            width, height = stage.size_for(scale, compact=False)
            x = viewport.x() + max(self.STAGE_MARGIN, (gutter - width) // 2)
            self._reserve_for_stage(0)
            in_view = True
        else:
            # No margin to stand in: he stands on the message box, at the end of the chat.
            scale = 3
            width, height = stage.size_for(scale, compact=True)
            x = viewport.x() + self._messages_container.geometry().right() - width - 8
            if viewport.height() < height * 3:
                stage.hide()
                self._reserve_for_stage(0)
                return
            self._reserve_for_stage(height)
            bar = self._scroll_area.verticalScrollBar()
            in_view = bar.maximum() - bar.value() <= height // 2  # reading further up: out of the way
        compact = width != stage.size_for(scale, compact=False)[0]
        if (scale, compact) != (stage.scale, stage.compact):
            stage.set_scale(scale, compact)
        margin = 0 if compact else self.STAGE_MARGIN
        stage.move(x, viewport.y() + viewport.height() - height - margin)
        if in_view:
            stage.step_in()
            stage.raise_()
        else:
            stage.step_out()

    def _reserve_for_stage(self, height: int) -> None:
        """Blank space under the last message, so the bard never covers any text."""
        margins = self._messages_layout.contentsMargins()
        if margins.bottom() == 8 + height:
            return
        bar = self._scroll_area.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 4
        self._messages_layout.setContentsMargins(margins.left(), margins.top(), margins.right(), 8 + height)
        if at_end:
            self._scroll_timer.start()

    @property
    def stage(self) -> StageWidget:
        return self._stage

    def resizeEvent(self, event) -> None:
        """Wide: history beside the chat · medium: closed, opens beside · compact: a drawer."""
        super().resizeEvent(event)
        self._schedule_place_stage()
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
        animate_width(panel, panel.WIDTH, duration=0)  # end any slide of the docked panel
        if drawer:
            self._root_layout.removeWidget(panel)
        else:
            self._root_layout.insertWidget(0, panel)
            self._scrim.hide()

    def _close_drawer(self) -> None:
        self._history_forced = False
        self._apply_history_visibility(animate=True)

    @property
    def history_visible(self) -> bool:
        return self._history_shown

    def toggle_history(self) -> None:
        self._toggle_history()

    def _toggle_history(self) -> None:
        self._history_forced = not self._history_shown
        self._apply_history_visibility(animate=True)

    def _apply_history_visibility(self, animate: bool = False) -> None:
        visible = self._history_forced if self._history_forced is not None else self._history_auto_visible
        changed = visible != self._history_shown
        self._history_shown = visible
        panel = self._history_panel
        if self._drawer:
            if visible:
                self._scrim.setGeometry(self.rect())
                panel.setGeometry(4, 4, panel.WIDTH, self.height() - 8)
                self._scrim.show()
                self._scrim.raise_()
                panel.show()
                panel.raise_()
                if changed:
                    slide_in(panel, panel.WIDTH)
            elif not panel.isHidden():  # not isVisible(): the page itself may not be showing yet
                self._scrim.hide()
                slide_out(panel, panel.WIDTH) if animate else panel.hide()
            return
        # Docked beside the chat: the edge slides and the chat follows it.
        if visible:
            if not panel.isVisible():
                panel.setFixedWidth(0 if animate else panel.WIDTH)
                panel.show()
            animate_width(panel, panel.WIDTH, content_width=panel.WIDTH, duration=None if animate else 0)
        elif not panel.isHidden():
            if not animate:
                panel.hide()
                animate_width(panel, panel.WIDTH, duration=0)
                return

            def hidden() -> None:
                if not self._history_shown:
                    panel.hide()
                    panel.setFixedWidth(panel.WIDTH)

            animate_width(panel, 0, content_width=panel.WIDTH, on_done=hidden)

    # ----- "Pensar" (reasoning) toggle -----------------------------------------

    def _on_think_toggled(self, checked: bool) -> None:
        if self._think_btn.isEnabled():
            self._orchestrator.set_think_enabled(checked)
        self._refresh_think_button()

    def sync_thinking_support(self) -> None:
        self._refresh_code_button()
        self._sync_thinking_support()

    def _sync_thinking_support(self) -> None:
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
        self.files.refresh_attach_button()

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
        self._composer.set_label(btn, self._i18n.t("chat.think.label"))
        btn.setToolTip(tooltip)

    def _refresh_code_button(self) -> None:
        """ "Programador" shows only when a programming model is set up and installed."""
        coder = self._orchestrator.heavy_coding_model_ready()
        btn = self._code_btn
        btn.setVisible(bool(coder))
        if not coder:
            btn.setChecked(False)
            return
        color = PALETTE["accent_text"] if btn.isChecked() else PALETTE["text_secondary"]
        btn.setIcon(make_icon("code", color, 15))
        self._composer.set_label(btn, self._i18n.t("chat.coding.label"))
        btn.setToolTip(
            self._i18n.t("chat.coding.tooltip_on" if btn.isChecked() else "chat.coding.tooltip_off", model=coder)
        )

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
        self.history.refresh()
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

    NOTICE_SECONDS = 8

    def _reveal_notice(self) -> None:
        """Show the notice strip; it hides itself after a few seconds."""
        if not self._memory_notice.isVisible():
            self._memory_notice.setVisible(True)
            fade_in(self._memory_notice)
        if not hasattr(self, "_notice_timer"):
            self._notice_timer = QTimer(self)
            self._notice_timer.setSingleShot(True)
            self._notice_timer.timeout.connect(lambda: fade_out(self._memory_notice))
        self._notice_timer.start(self.NOTICE_SECONDS * 1000)

    def _show_notice(self, text: str, tone: str) -> None:
        self._memory_notice.setText(text)
        set_tone(self._memory_notice, tone)
        self._reveal_notice()

    # ----- files dropped on the chat -------------------------------------------------

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if mime.hasImage() or any(
            is_image_file(url.toLocalFile())
            or is_document_file(url.toLocalFile())
            or Path(url.toLocalFile()).suffix.lower() in HEIC_SUFFIXES
            for url in mime.urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        mime = event.mimeData()
        if mime.hasImage() and not mime.urls():
            self.files.attach_image(mime.imageData())
        for url in mime.urls():
            if url.isLocalFile():
                self.files.attach_file(url.toLocalFile())
        event.acceptProposedAction()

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
        self._stage.set_listening(bool(self._composer.text().strip()))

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
        self.history.refresh()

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

    def draft(self, text: str) -> None:
        """Put words in the message field for the user to finish and send."""
        self._input_edit.setPlainText(text)
        self._input_edit.moveCursor(self._input_edit.textCursor().MoveOperation.End)
        self.focus_composer()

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

    def ask_directly(self, text: str) -> None:
        """Send ``text`` as it is, without going through the message field."""
        write = self._orchestrator.write_in_notebook(text, self.tools.notebook_reply)
        if write is not None:
            self.answer_here(text, write)
        else:
            self._start_turn(text, [], coding=False)

    @contextmanager
    def composer_kept(self) -> Iterator[None]:
        """What was being written stays there, whatever is sent meanwhile."""
        words, attached = self._composer.text(), self._composer.attachments()
        try:
            yield
        finally:
            if words:
                self._input_edit.blockSignals(True)
                self._input_edit.setPlainText(words)
                self._input_edit.moveCursor(self._input_edit.textCursor().MoveOperation.End)
                self._input_edit.blockSignals(False)
            for path in attached:
                self._composer.add_attachment(path)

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
        self.voice.stop_speaking()
        if self.voice.speaker is not None:
            self.voice.speaker.wait(timeout_ms)
        if self.voice.recorder is not None and self.voice.recorder.recording:
            self.voice.recorder.stop()
        if self.voice.transcriber is not None:
            self.voice.transcriber.wait(timeout_ms)

    def sync_settings(self) -> None:
        """Reflect updated settings such as active model or auto-scroll preference."""
        self.sync_thinking_support()
        self.voice.sync_settings()
        self._model_badge.setText(self._orchestrator.model_manager.active_model)
        self._refresh_context_meter()
        self._auto_scroll_action.setChecked(self._orchestrator.settings.auto_scroll)
        self._stage.set_reduce_motion(reduced_motion())
        self._place_stage()
        if not self._orchestrator.context.active_conversation.messages:
            self._render_active_conversation()

    # ----- sending and streaming -------------------------------------------------

    def _on_send_clicked(self) -> None:
        if self._is_generating():
            return
        text = self._composer.text().strip()
        attached = self._composer.image_attachments()
        files = self._composer.file_attachments()
        mentioned, missing = self.files.attach_mentions(text)
        files = [*files, *mentioned]
        if missing:
            self._show_notice(
                self._i18n.t("chat.mention_missing", names=", ".join(f"@{m}" for m in missing)), "warning"
            )
        cleanable = [f for f in files if Path(f).suffix.lower() in DOCUMENT_SUFFIXES | HEIC_SUFFIXES]
        if (attached or cleanable) and wants_metadata_clean(text):
            self.files.clean_images_turn(text, attached, cleanable)
            return
        if text and not attached and not files:
            write = self._orchestrator.write_in_notebook(text, self.tools.notebook_reply)
            if write is not None:
                self.answer_here(text, write)
                return
        images = attached if self.files.vision_allowed() else []
        if attached and not images:
            self._show_notice(
                self._i18n.t("chat.attach_no_vision", model=self._orchestrator.model_manager.active_model), "warning"
            )
        if not text and not images and not files:
            return
        if not text:
            text = self._i18n.t("chat.describe_file" if files else "chat.describe_image")
        self._start_turn(text, images, files)

    def answer_here(
        self,
        text: str,
        run: Callable[[], tuple[ToolResult, ChatMessage]],
        scene: str = "",  # "" = the one of the tool
        images: list[str] | None = None,
        files: list[str] | None = None,
    ) -> None:
        """A request Bardo carries out himself, at once and without the model."""
        self.history.commit_pending_clear()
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
        self._insert_bubble(self._make_bubble("user", text, images=images, files=files or []))

        result, answer = run()
        self._stage.flash_scene((scene or scene_for_tool(result.tool_name) or "quill") if result.success else "error")
        bubble = self._make_bubble("assistant", answer.content, message=answer)
        self._insert_bubble(bubble)
        bubble.set_sources(answer.sources, self._i18n.t("chat.sources"))
        self._orchestrator.activity_log.record(
            "home.activity.tool_executed",
            BardoState.SUCCESS if result.success else BardoState.ERROR,
            tool=self.tools.tool_label(result.tool_name),
            status=self._i18n.t(f"tools.audit.status.{'success' if result.success else 'error'}"),
        )
        self._set_mood(None)
        self._orchestrator.set_state(BardoState.SUCCESS if result.success else BardoState.IDLE)
        self._idle_reset_timer.start()
        self.history.refresh()
        self._refresh_context_meter()
        self._scroll_to_bottom()
        self.tools_updated.emit()
        self.reply_completed.emit(answer.content)  # the quick-ask box may be waiting

    def _start_turn(
        self, text: str, images: list[str], files: list[str] | None = None, coding: bool | None = None
    ) -> None:
        """Show the user's message and stream Bardo's reply to it."""
        self.history.commit_pending_clear()  # the new message must not be cleared with the old ones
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

        self._stage.set_reduce_motion(reduced_motion())
        self._stage.request_started(text)
        forced = self._code_btn.isChecked() if coding is None else coding
        route = self._orchestrator.route(text, has_images=bool(images), has_documents=bool(files), force_coding=forced)
        if route.reason == "coding_heavy":
            self._show_notice(self._i18n.t("chat.coding.notice_heavy", model=route.model), "info")
        elif route.reason == "coding" and route.model != self._orchestrator.model_manager.active_model:
            self._show_notice(self._i18n.t("chat.coding.notice", model=route.model), "info")
        options = self._orchestrator.chat_options_for(route.model, text, reason=route.reason)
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
            ensure=self._orchestrator.ensure_ollama,
        )
        self._worker.opening_ollama.connect(self._on_opening_ollama)
        self._worker.chunk_received.connect(self._on_chunk_received)
        self._worker.thinking_received.connect(self._on_thinking_received)
        self._worker.tool_started.connect(self.tools.on_tool_started)
        self._worker.tool_finished.connect(self.tools.on_tool_finished)
        self._worker.confirmation_requested.connect(self.tools.on_confirmation_requested)
        self._worker.finished_reply.connect(self._on_generation_finished)
        self._worker.failed.connect(self._on_generation_failed)
        self._worker.finished.connect(self._on_worker_thread_done)
        self._worker.start()

    def _on_opening_ollama(self) -> None:
        self._show_notice(self._i18n.t("connection.opening_long"), "info")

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
            self._stage.answer_started()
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
        self.project.show_latest_changes()
        self.history.refresh()
        self._scroll_to_bottom()

        if result.saved_memories:
            self._stage.memory_saved()
        else:
            self._stage.finished(success=True, celebrate=not result.cancelled)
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
            and self.voice.tts is not None
            and self._orchestrator.settings.auto_speak_replies
        ):
            self.voice.toggle_speak(bubble)

        if result.cancelled:
            self._orchestrator.set_state(BardoState.IDLE)
            self._orchestrator.activity_log.record("home.activity.chat_cancelled", BardoState.IDLE)
        else:
            self._orchestrator.set_state(BardoState.SUCCESS)
            self._orchestrator.activity_log.record("home.activity.chat_completed", BardoState.SUCCESS)
            self._idle_reset_timer.start()

    def _on_generation_failed(self, error_message: str) -> None:
        self._stage.finished(success=False)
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
        self.project.show_latest_changes()
        self.history.refresh()

        self._error_label.setText(f"{self._i18n.t('chat.error_prefix')} {error_message}")
        self.reply_failed.emit(error_message)
        self._error_banner.setVisible(True)
        self._orchestrator.set_state(BardoState.ERROR)
        self._orchestrator.activity_log.record("home.activity.chat_error", BardoState.ERROR, error=error_message[:90])

    def _on_worker_thread_done(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        self.aside.settle()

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

    # ----- conversations -------------------------------------------------------------

    def _return_to_idle_if_success(self) -> None:
        if self._orchestrator.state == BardoState.SUCCESS:
            self._orchestrator.set_state(BardoState.IDLE)

    def _set_generating_ui(self, generating: bool) -> None:
        self._composer.set_generating(generating)
        self._refresh_message_actions(generating)
        self._history_panel.set_busy(generating)
        if not generating:  # finished or stopped with the question still open
            self.tools.settle_confirmation("cancelled")
        self.project.refresh_bar()
        if generating:
            self._project_bar.set_busy(True)
            self._composer.folder_button.setEnabled(False)
        # Progress lives in the reply's own stats line.
        self._stream_status.setVisible(False)

    # ----- asking about one document ---------------------------------------------------

    def ask_about_document(self, title: str) -> None:
        """Start a chat that only searches ``title`` (from the Conhecimento page)."""
        if self._is_generating():
            return
        self._create_new_conversation()
        self.set_document_scope(title)
        self._composer.input.setPlainText(self._i18n.t("chat.scope.prompt", name=title))
        self.focus_composer()
        self._composer.input.selectAll()

    def set_document_scope(self, title: str | None) -> None:
        self._orchestrator.assistant.knowledge_scope = title
        if title and not self._scope_bar.isVisible():
            self._scope_bar.show()
            fade_in(self._scope_bar)
        elif not title:
            self._scope_bar.hide()
        if title:
            self._scope_label.setText(self._i18n.t("chat.scope.bar", name=title))
            self._scope_close.setToolTip(self._i18n.t("chat.scope.clear"))

    def _create_new_conversation(self) -> None:
        self.set_document_scope(None)
        if self._drawer:
            self._close_drawer()
        self.history.commit_pending_clear()
        self._orchestrator.context.create_conversation(persist=False)
        self._error_banner.setVisible(False)
        self.history.refresh()
        self._render_active_conversation()

    def _on_conversation_selected(self, conversation_id: str) -> None:
        self.set_document_scope(None)
        if self._drawer:
            self._close_drawer()  # the drawer did its job
        self.history.commit_pending_clear()
        try:
            self._orchestrator.context.select_conversation(conversation_id)
        except KeyError:
            return
        self._error_banner.setVisible(False)
        self._render_active_conversation()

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
            bubble.copy_button.setText(t("message.copy"))
            bubble.copy_button.setToolTip(t("chat.copy_reply"))
        if bubble.regenerate_button is not None:
            bubble.regenerate_button.setText(t("message.regenerate"))
            bubble.regenerate_button.setToolTip(t("chat.regenerate"))
            bubble.regenerate_button.clicked.connect(self._regenerate)
        if bubble.edit_button is not None:
            bubble.edit_button.setText(t("message.edit"))
            bubble.edit_button.setToolTip(t("chat.edit_message"))
            bubble.edit_button.clicked.connect(lambda _c=False, b=bubble: self._edit_message(b))
        if bubble.speak_button is not None and self.voice.tts is not None:
            bubble.speak_button.setVisible(True)
            bubble.speak_button.setText(t("message.speak"))
            bubble.speak_button.setToolTip(self._i18n.t("voice.speak_tooltip"))
            bubble.speak_button.clicked.connect(lambda _c=False, b=bubble: self.voice.toggle_speak(b))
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
        self.project.changes_cards.clear()
        self._schedule_place_stage()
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
        if len(self._message_widgets) == 1:
            self._schedule_place_stage()

    def _remove_bubble(self, widget: ChatMessageWidget) -> None:
        if widget in self._message_widgets:
            self._message_widgets.remove(widget)
        self._messages_layout.removeWidget(widget)
        widget.hide()
        widget.deleteLater()

    def _on_pending_changed(self) -> None:
        self.history.refresh()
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
        self.project.refresh_bar()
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
        workspace = self._orchestrator.workspace_for(conv)
        rounds = workspace.history() if workspace is not None else []
        for msg in conv.messages:
            # Each round goes back under the reply that made it: before the next question.
            while msg.role == "user" and rounds and rounds[0].when < msg.timestamp:
                self.project.show_changes(rounds.pop(0))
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

        for changes in rounds:
            self.project.show_changes(changes)
        self._refresh_message_actions()
        self._refresh_context_meter()
        self._refresh_topic()
        self._refresh_header_title()
        QTimer.singleShot(25, self._scroll_to_bottom)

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
                label = QLabel(day_label(self._i18n, day), row)
                label.setObjectName("DaySeparator")
                line.addWidget(label)
        self._messages_layout.insertWidget(self._messages_layout.count() - 1, row)

    def _scroll_to_bottom(self) -> None:
        if not self._auto_scroll_action.isChecked():
            return
        # Let the new content lay out first, then glide to it.
        self._scroll_timer.start()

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
        self._history_panel.retranslate(t("chat.new_conversation"), t("history.title"))
        self._history_panel.strip.setToolTip(t("menu.history") + "  Ctrl+B")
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
        self._orchestrator.assistant.nothing_written_note = t("notebook.reply.nothing")
        self._renderer.copy_label = t("chat.copy_code")
        self._suggestion_accept.setText(t("chat.suggest_accept"))
        self._suggestion_dismiss.setText(t("chat.suggest_dismiss"))
        if self._pending_suggestion is not None:
            self._suggestion_text.setText(t("chat.suggest_memory", text=self._pending_suggestion[0]))
        self.voice.mic_btn.setToolTip(t("voice.mic_tooltip"))
        self._composer.folder_button.setToolTip(t("project.pick_tooltip"))
        composer = self._composer
        composer.set_label(composer.folder_button, t("composer.folder"))
        composer.set_label(composer.attach_button, t("composer.attach"))
        composer.set_label(composer.mic_button, t("composer.dictate"))
        composer.send_button.setText(t("composer.send"))
        composer.stop_button.setText(t("composer.stop"))
        self.project.refresh_bar()
        self.files.refresh_attach_button()
        self._history_toggle.setToolTip(t("chat.toggle_history"))
        self._composer.send_button.setToolTip(t("chat.send"))
        self._composer.stop_button.setToolTip(t("chat.stop"))
        self._composer_hint.setText(t("chat.composer_hint"))

        for bubble in self._message_widgets:
            bubble.set_role_label(t("chat.role.user" if bubble.role == "user" else "chat.role.assistant"))
            self._setup_thinking_labels(bubble)
            if bubble.stats is not None:
                self._apply_stats(bubble, bubble.stats)

        self.history.refresh()
        if not self._orchestrator.context.active_conversation.messages:
            self._render_active_conversation()
