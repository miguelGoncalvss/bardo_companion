"""Home: ask Bardo something, pick up a conversation, see the day and the computer."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import ClassVar

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ai.schemas import HealthStatus
from core.events import ActivityEntry
from core.orchestrator import BardoOrchestrator
from core.states import BardoState
from interface.components.icons import icon_size, make_icon, set_label_icon
from interface.components.layout import DESK_MARGIN, clear_layout, divider, scroll_area
from interface.components.list_row import ElidedLabel, ListRow, PixelIcon, list_head
from interface.components.meter_row import MeterRow
from interface.components.pane import Note, Pane
from interface.components.stage import StageWidget
from interface.dates import day_label
from interface.motion import reduced_motion
from interface.styles.theme import PALETTE, px, repolish
from interface.undo import pending_deletes
from monitoring.alerts import Alert
from monitoring.gpu_monitor import GpuSnapshot
from monitoring.system_monitor import SystemSnapshot


class HomePage(QWidget):
    """Main dashboard summarizing Bardo's local status and system awareness."""

    quick_command_submitted = Signal(str)
    retry_connection_requested = Signal()
    briefing_action = Signal(str)  # "open_chat:<id>" | "profile"

    def __init__(
        self,
        orchestrator: BardoOrchestrator,
        parent: QWidget | None = None,
        gpu_available: bool = False,
    ) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        self._last_health: HealthStatus | None = None
        self._last_snapshot: SystemSnapshot | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = scroll_area(self)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        # Side by side on a wide window, one under the other on a narrow one (resizeEvent).
        self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight, content)
        self._columns.setContentsMargins(DESK_MARGIN, DESK_MARGIN, DESK_MARGIN, DESK_MARGIN)
        self._columns.setSpacing(DESK_MARGIN)
        left, right = QWidget(content), QWidget(content)
        self._right = right
        self._columns.addWidget(left, stretch=1)
        self._columns.addWidget(right)
        main, side = QVBoxLayout(left), QVBoxLayout(right)
        for column in (main, side):
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(DESK_MARGIN)

        self._build_question(main)
        self._build_offline_notice(main)
        self._build_recent(main)
        self._build_activity(main)
        main.addStretch(1)
        side.addSpacing(DESK_MARGIN)
        self._build_note(side)
        self._build_computer(side, gpu_available)
        side.addStretch(1)
        self.retranslate()

    # ----- the panes -----------------------------------------------------------------------

    def _build_question(self, column: QVBoxLayout) -> None:
        """Bardo standing on the pane where you ask him something."""
        self.stage = StageWidget(self, reduce_motion=reduced_motion())
        self.stage.set_scale(4)
        self.stage.setToolTip(self._i18n.t("stage.tooltip"))
        self.stage.setVisible(self._orchestrator.settings.mascot_stage)
        stand = QHBoxLayout()
        stand.addStretch(1)
        stand.addWidget(self.stage)
        stand.addSpacing(24)
        column.addLayout(stand)
        column.addSpacing(-column.spacing() - self.stage.scale * 2)

        self._ask_pane = Pane(parent=self)
        inside = QVBoxLayout()
        inside.setContentsMargins(20, 16, 20, 20)
        inside.setSpacing(12)
        self._ask_pane.body.addLayout(inside)
        self._greeting_label = QLabel(self._ask_pane)
        self._greeting_label.setObjectName("PageTitle")
        self._greeting_label.setWordWrap(True)
        inside.addWidget(self._greeting_label)
        row = QHBoxLayout()
        row.setSpacing(12)
        self._quick_input = QLineEdit(self._ask_pane)
        self._quick_input.setObjectName("ComposerInput")
        self._quick_input.returnPressed.connect(self._submit_quick_command)
        self._quick_input.textChanged.connect(lambda text: self.stage.set_listening(bool(text.strip())))
        row.addWidget(self._quick_input, stretch=1)
        self._quick_btn = QPushButton(self._ask_pane)
        self._quick_btn.setObjectName("PrimaryButton")
        self._quick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quick_btn.clicked.connect(self._submit_quick_command)
        row.addWidget(self._quick_btn)
        inside.addLayout(row)
        column.addWidget(self._ask_pane)
        self.stage.raise_()

    def _build_offline_notice(self, column: QVBoxLayout) -> None:
        """Ollama is closed or the model is missing: what to do about it."""
        self._alert_banner = QFrame(self)
        self._alert_banner.setObjectName("AlertBanner")
        row = QHBoxLayout(self._alert_banner)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(12)
        self._alert_icon = QLabel(self._alert_banner)
        row.addWidget(self._alert_icon, alignment=Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        self._alert_title = QLabel(self._alert_banner)
        self._alert_title.setObjectName("AlertTitle")
        self._alert_title.setWordWrap(True)
        texts.addWidget(self._alert_title)
        self._alert_body = QLabel(self._alert_banner)
        self._alert_body.setObjectName("AlertBody")
        self._alert_body.setWordWrap(True)
        texts.addWidget(self._alert_body)
        row.addLayout(texts, stretch=1)
        self._retry_btn = QPushButton(self._alert_banner)
        self._retry_btn.setObjectName("SecondaryButton")
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.clicked.connect(self.retry_connection_requested.emit)
        row.addWidget(self._retry_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        self._alert_banner.setVisible(False)
        column.addWidget(self._alert_banner)

    def _build_recent(self, column: QVBoxLayout) -> None:
        self._recent_pane = Pane(parent=self)
        head, self._recent_heads = list_head(["", "", ""], self.RECENT_WIDTHS, self._recent_pane)
        self._recent_pane.body.addWidget(head)
        self._recent_rows = QVBoxLayout()
        self._recent_rows.setContentsMargins(0, 0, 0, 8)
        self._recent_rows.setSpacing(0)
        self._recent_pane.body.addLayout(self._recent_rows)
        column.addWidget(self._recent_pane)

    def _build_activity(self, column: QVBoxLayout) -> None:
        self._activity_pane = Pane(parent=self)
        self._activity_layout = QVBoxLayout()
        self._activity_layout.setContentsMargins(16, 4, 16, 4)
        self._activity_layout.setSpacing(0)
        self._activity_pane.body.addLayout(self._activity_layout)
        column.addWidget(self._activity_pane)

    def _build_note(self, column: QVBoxLayout) -> None:
        """The sticky note of the day."""
        self._briefing = Note(self)
        inside = QVBoxLayout(self._briefing)
        inside.setContentsMargins(16, 8, 8, 16)
        inside.setSpacing(8)
        head = QHBoxLayout()
        self._briefing_title = QLabel(self._briefing)
        self._briefing_title.setObjectName("CardHeading")
        head.addWidget(self._briefing_title, stretch=1)
        close = QPushButton(self._briefing)
        close.setObjectName("IconButton")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setIcon(make_icon("close", PALETTE["note_text"], 13))
        close.setIconSize(icon_size(13))
        close.setFixedSize(px(26), px(26))
        close.clicked.connect(self._dismiss_note)
        self._briefing_shown = self._dismissed = False
        self._briefing_close = close
        head.addWidget(close)
        inside.addLayout(head)
        self._today_rows = QVBoxLayout()  # what the notebook has for today
        self._today_rows.setSpacing(4)
        inside.addLayout(self._today_rows)
        self._briefing_rows = QVBoxLayout()
        self._briefing_rows.setSpacing(8)
        inside.addLayout(self._briefing_rows)
        self._briefing.setVisible(False)
        column.addWidget(self._briefing)

    def _build_computer(self, column: QVBoxLayout, gpu_available: bool) -> None:
        """ "Sobre este computador": Ollama, the model and what they have to share."""
        self._computer_pane = Pane(parent=self)
        inside = QVBoxLayout()
        inside.setContentsMargins(16, 16, 16, 16)
        inside.setSpacing(12)
        self._computer_pane.body.addLayout(inside)
        self._conn_card = MeterRow(bar=False, parent=self._computer_pane)
        self._model_card = MeterRow(bar=False, parent=self._computer_pane)
        self._ram_card = MeterRow(parent=self._computer_pane)
        self._gpu_card = MeterRow(parent=self._computer_pane)
        self._cpu_card = MeterRow(parent=self._computer_pane)
        self._disk_card = MeterRow(parent=self._computer_pane)
        self._gpu_card.setVisible(gpu_available)
        for row in (self._conn_card, self._model_card):
            inside.addWidget(row)
        inside.addWidget(divider(self._computer_pane))
        for row in (self._ram_card, self._gpu_card, self._cpu_card, self._disk_card):
            inside.addWidget(row)
        # Disk almost full, memory under pressure
        self._system_alert_text = QLabel(self._computer_pane)
        self._system_alert_text.setObjectName("Feedback")
        self._system_alert_text.setProperty("tone", "warning")
        self._system_alert_text.setWordWrap(True)
        self._system_alert_text.setVisible(False)
        self._alerts: list[Alert] = []
        inside.addWidget(self._system_alert_text)
        self._analyze_btn = QPushButton(self._computer_pane)
        self._analyze_btn.setObjectName("SecondaryButton")
        self._analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._analyze_btn.clicked.connect(self._on_analyze_clicked)
        inside.addWidget(self._analyze_btn, alignment=Qt.AlignmentFlag.AlignRight)
        column.addWidget(self._computer_pane)

    SIDE_WIDTH = 312
    STACK_BELOW = 780  # page width where the side column goes under the main one

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        stacked = self.width() < px(self.STACK_BELOW)
        way = QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight
        if way != self._columns.direction() or not self._right.maximumWidth():
            self._columns.setDirection(way)
        self._right.setMinimumWidth(0 if stacked else px(self.SIDE_WIDTH))
        self._right.setMaximumWidth(16777215 if stacked else px(self.SIDE_WIDTH))

    def _submit_quick_command(self) -> None:
        text = self._quick_input.text().strip()
        if not text:
            return
        self._quick_input.clear()
        self.quick_command_submitted.emit(text)

    def set_state(self, state: BardoState) -> None:
        # Live state is shown in the sidebar; nothing page-specific to update.
        del state

    def show_opening(self) -> None:
        """Ollama was closed: Bardo is opening it."""
        for card in (self._conn_card, self._model_card):
            card.set_loading(False)
        self._conn_card.set_value(self._i18n.t("connection.opening"))
        self._conn_card.set_detail(self._i18n.t("connection.opening_hint"))

    def update_health(self, status: HealthStatus | None) -> None:
        self._last_health = status
        model_name = self._orchestrator.model_manager.active_model
        url = self._orchestrator.settings.ollama_base_url

        if status is None:
            if self._orchestrator.last_health is None:  # first check: placeholders, not "—"
                self._conn_card.set_loading(True)
                self._model_card.set_loading(True)
            else:
                self._conn_card.set_value(self._i18n.t("connection.checking"))
                self._conn_card.set_detail(url)
            self._alert_banner.setVisible(False)
            return

        if not status.available:
            self._conn_card.set_value(self._i18n.t("connection.offline"))
            self._conn_card.set_detail(status.error or url)
            self._model_card.set_value(model_name)
            self._model_card.set_detail(url)

            self._set_alert_severity("error")
            self._alert_title.setText(self._i18n.t("connection.offline_help_title"))
            self._alert_body.setText(self._i18n.t("connection.offline_help_body", url=url, model=model_name))
            self._alert_banner.setVisible(True)
            return

        version_str = f"Ollama {status.version}" if status.version else "Ollama"
        self._conn_card.set_value(self._i18n.t("connection.online"))
        self._conn_card.set_detail(f"{version_str} · {status.base_url}")

        model_installed = self._orchestrator.model_manager.is_model_installed(model_name)
        self._model_card.set_value(model_name)
        if model_installed:
            detail = self._i18n.t("home.card.models_installed", count=len(status.models))
            fraction = self._orchestrator.model_manager.gpu_fraction
            if fraction is not None:
                gpu_pct = round(fraction * 100)
                key = "home.card.model_on_gpu" if gpu_pct >= 99 else "home.card.model_split"
                detail = self._i18n.t(key, gpu=gpu_pct, cpu=100 - gpu_pct)
            self._model_card.set_detail(detail)
            self._alert_banner.setVisible(False)
        else:
            self._model_card.set_detail(self._i18n.t("connection.model_missing", model=model_name))
            self._set_alert_severity("warning")
            self._alert_title.setText(self._i18n.t("connection.model_missing", model=model_name))
            self._alert_body.setText(self._i18n.t("connection.model_missing_help_body", url=url, model=model_name))
            self._alert_banner.setVisible(True)

    def _set_alert_severity(self, severity: str) -> None:
        set_label_icon(self._alert_icon, "alert", "warning_text" if severity == "warning" else "danger_text", 18)
        for widget in (self._alert_banner, self._alert_title):
            widget.setProperty("severity", severity)
            repolish(widget)

    def show_briefing(self, briefing) -> None:
        """Fill the note of the day (items may carry an action button)."""
        clear_layout(self._briefing_rows)
        for entry in briefing.items:
            if entry.kind in ("system", "reminders"):
                continue  # already said in "Sobre este computador", and in the lines of the notebook
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            text = QLabel(entry.text)
            text.setObjectName("BodyText")
            text.setWordWrap(True)
            row_layout.addWidget(text, stretch=1)
            if entry.action:
                button = QPushButton(self._i18n.t(f"briefing.action.{entry.action.split(':', 1)[0]}"))
                button.setObjectName("GhostButton")
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda _c=False, a=entry.action: self.briefing_action.emit(a))
                row_layout.addWidget(button)
            self._briefing_rows.addWidget(row)
        busy = self._orchestrator.notebook.today() or self._orchestrator.workshop.due_today()
        if not self._briefing_rows.count() and not busy:
            clear = QLabel(self._i18n.t("briefing.all_clear"))  # an empty note would look broken
            clear.setObjectName("BodyText")
            clear.setWordWrap(True)
            self._briefing_rows.addWidget(clear)
        # The greeting (with the user's name) goes in the page title, not twice on screen.
        self._briefing_greeting = briefing.greeting.rstrip("!").strip()
        self._greeting_label.setText(self._briefing_greeting)
        self._briefing_title.setText(self._i18n.t("briefing.title"))
        self._briefing_shown = bool(self._briefing_rows.count())
        self._dismissed = False
        self.refresh_today()

    TODAY = 4

    def refresh_today(self) -> None:
        """Tasks and reminders for today (or late), ready to tick."""
        clear_layout(self._today_rows)
        due = self._orchestrator.notebook.today()
        for sticky in due[: self.TODAY]:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 8, 0)
            line.setSpacing(8)
            box = QCheckBox(row)
            box.setToolTip(f"{self._i18n.t('notebook.done')}: {sticky.text}")  # also its name for screen readers
            box.clicked.connect(lambda _on, i=sticky.id: self._orchestrator.notebook.set_done(i))
            line.addWidget(box)
            text = ElidedLabel(" ".join(sticky.text.split()), row)
            text.setObjectName("BodyText")
            text.setToolTip(sticky.text)
            line.addWidget(text, stretch=1)
            assert sticky.due_at is not None
            local = sticky.due_at.astimezone()
            today = local.date() == datetime.now().date()
            when = QLabel(f"{local:%H:%M}" if today else day_label(self._i18n, local.date()), row)
            when.setObjectName("LateTime" if sticky.late() else "BodyText")
            line.addWidget(when)
            self._today_rows.addWidget(row)
        jobs = self._orchestrator.workshop.due_today()
        for job in jobs[: self.TODAY]:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 8, 0)
            line.setSpacing(12)
            line.addWidget(PixelIcon("sm-note", px(16), row))
            text = ElidedLabel(self._i18n.t("workshop.deliver_today", title=job.title), row)
            text.setObjectName("BodyText")
            text.setToolTip(" · ".join(part for part in (job.title, job.client) if part))
            line.addWidget(text, stretch=1)
            assert job.due_at is not None
            day = job.due_at.astimezone().date()
            when = QLabel(day_label(self._i18n, day), row)
            when.setObjectName("LateTime" if day < datetime.now().date() else "BodyText")
            line.addWidget(when)
            self._today_rows.addWidget(row)
        if jobs:
            board = QPushButton(self._i18n.t("workshop.see_board"))
            board.setObjectName("TextAction")
            board.setCursor(Qt.CursorShape.PointingHandCursor)
            board.clicked.connect(lambda: self.briefing_action.emit("production"))
            self._today_rows.addWidget(board, alignment=Qt.AlignmentFlag.AlignLeft)
        more = QPushButton(
            self._i18n.t("notebook.more_today", count=len(due) - self.TODAY)
            if len(due) > self.TODAY
            else self._i18n.t("notebook.open")
        )
        more.setObjectName("TextAction")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(lambda: self.briefing_action.emit("notebook"))
        more.setVisible(bool(due))
        self._today_rows.addWidget(more, alignment=Qt.AlignmentFlag.AlignLeft)
        self._briefing.setVisible(not self._dismissed and (bool(due or jobs) or self._briefing_shown))

    def _dismiss_note(self) -> None:
        self._dismissed = True
        self._briefing.setVisible(False)

    RECENT = 5
    RECENT_WIDTHS: ClassVar[list[int]] = [96, 104]

    def refresh_recent(self) -> None:
        """ "Continue de onde parou": the latest conversations, one click away."""
        hidden = pending_deletes().pending_with_prefix("conversation:")
        found = [
            conv
            for conv in self._orchestrator.context.conversations
            if conv.id not in hidden and (conv.message_count or conv.messages)
        ]
        found.sort(key=lambda conv: conv.updated_at, reverse=True)
        clear_layout(self._recent_rows)
        for conv in found[: self.RECENT]:
            when = conv.updated_at.astimezone()
            row = ListRow(
                "sm-folder" if conv.workspace else "sm-chat",
                conv.title or self._i18n.t("chat.untitled"),
                [
                    Path(conv.workspace).name if conv.workspace else self._i18n.t("nav.chat"),
                    f"{day_label(self._i18n, when.date())}, {when:%H:%M}",
                ],
                self.RECENT_WIDTHS,
                self._recent_pane,
            )
            row.clicked.connect(lambda _c=False, i=conv.id: self.briefing_action.emit(f"open_chat:{i}"))
            self._recent_rows.addWidget(row)
        self._recent_pane.setVisible(bool(found))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh_recent()
        self.refresh_today()
        self.stage.set_reduce_motion(reduced_motion())
        self.stage.setVisible(self._orchestrator.settings.mascot_stage)

    def greet(self) -> None:
        self.stage.flash_scene("wave")

    def focus_quick_input(self) -> None:
        self._quick_input.setFocus()

    def _on_analyze_clicked(self) -> None:
        self.quick_command_submitted.emit(self._i18n.t("home.analyze_prompt"))

    def update_gpu(self, snapshot: GpuSnapshot | None) -> None:
        if snapshot is None:
            return
        self._gpu_card.set_value(f"{snapshot.utilization_percent:.0f}%", snapshot.utilization_percent)
        detail = self._i18n.t(
            "home.card.gpu_detail",
            used=snapshot.vram_used_mb / 1024,
            total=snapshot.vram_total_mb / 1024,
        )
        if snapshot.temperature_c is not None:
            detail += f" · {snapshot.temperature_c:.0f} °C"
        self._gpu_card.set_detail(detail)
        self._gpu_card.setToolTip(snapshot.name)

    def update_gpu_sharing(self, message: str | None) -> None:
        self._gpu_sharing = message
        self.update_alerts(self._alerts)

    def update_alerts(self, alerts: list[Alert]) -> None:
        self._alerts = alerts
        messages = [self._i18n.t(f"home.alert.{a.key}", value=f"{a.value:.0f}") for a in alerts]
        if getattr(self, "_gpu_sharing", None):
            messages.append(self._gpu_sharing)  # type: ignore[arg-type]
        self._system_alert_text.setText("\n".join(messages))
        self._system_alert_text.setVisible(bool(messages))

    def update_system_snapshot(self, snapshot: SystemSnapshot) -> None:
        self._last_snapshot = snapshot
        self._cpu_card.set_value(f"{snapshot.cpu_percent:.0f}%", snapshot.cpu_percent)
        self._cpu_card.set_detail(self._i18n.t("home.card.cpu_detail", cores=snapshot.cpu_cores, os=snapshot.os_name))

        self._ram_card.set_value(f"{snapshot.ram_percent:.0f}%", snapshot.ram_percent)
        self._ram_card.set_detail(
            self._i18n.t(
                "home.card.ram_detail",
                used=snapshot.ram_used_gb,
                total=snapshot.ram_total_gb,
                available=snapshot.ram_available_gb,
            )
        )

        self._disk_card.set_value(f"{snapshot.disk_percent:.0f}%", snapshot.disk_percent)
        self._disk_card.set_detail(
            self._i18n.t(
                "home.card.disk_detail",
                used=snapshot.disk_used_gb,
                total=snapshot.disk_total_gb,
                free=snapshot.disk_free_gb,
            )
        )

    def refresh_activity(self, entries: list[ActivityEntry] | None = None) -> None:
        items = entries if entries is not None else self._orchestrator.activity_log.entries
        clear_layout(self._activity_layout)

        if not items:
            empty = QLabel(self._i18n.t("home.activity.empty"))
            empty.setObjectName("MutedText")
            empty.setContentsMargins(0, 12, 0, 12)
            self._activity_layout.addWidget(empty)
            return

        visible = items[:6]
        for index, entry in enumerate(visible):
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 8, 0, 8)
            row_layout.setSpacing(12)

            dot = QLabel(row_widget)
            dot.setFixedSize(8, 8)
            dot.setObjectName("ActivityDot")
            dot.setProperty("state", entry.state.value)
            row_layout.addWidget(dot, alignment=Qt.AlignmentFlag.AlignVCenter)

            text = QLabel(self._i18n.t(entry.message_key, **entry.params), row_widget)
            text.setObjectName("ActivityText")
            text.setWordWrap(True)
            row_layout.addWidget(text, stretch=1)

            ts = QLabel(entry.timestamp.strftime("%H:%M"), row_widget)
            ts.setObjectName("ActivityTime")
            row_layout.addWidget(ts, alignment=Qt.AlignmentFlag.AlignVCenter)

            self._activity_layout.addWidget(row_widget)
            if index < len(visible) - 1:
                self._activity_layout.addWidget(divider())

    def _greeting_key(self) -> str:
        hour = datetime.now().hour
        if 5 <= hour < 12:
            return "home.greeting_morning"
        if 12 <= hour < 18:
            return "home.greeting_afternoon"
        return "home.greeting_evening"

    def retranslate(self) -> None:
        greeting = getattr(self, "_briefing_greeting", "") or self._i18n.t(self._greeting_key())
        self._greeting_label.setText(greeting)
        self._ask_pane.set_title(self._i18n.t("home.ask"))
        self._retry_btn.setText(self._i18n.t("connection.retry"))
        self._quick_input.setPlaceholderText(self._i18n.t("home.quick_placeholder"))
        self._quick_btn.setText(self._i18n.t("home.quick_button"))
        self._briefing_close.setToolTip(self._i18n.t("undo.close"))
        self._briefing_title.setText(self._i18n.t("briefing.title"))

        self._computer_pane.set_title(self._i18n.t("home.section.computer"))
        self._recent_pane.set_title(self._i18n.t("home.section.recent"))
        for label, key in zip(self._recent_heads, ("nav.chat", "list.kind", "list.when"), strict=True):
            label.setText(self._i18n.t(key))
        self._conn_card.set_title(self._i18n.t("home.card.ai_status"))
        self._model_card.set_title(self._i18n.t("home.card.active_model"))

        self._gpu_card.set_title(self._i18n.t("home.card.gpu"))
        self._analyze_btn.setText(self._i18n.t("home.analyze"))
        self._analyze_btn.setToolTip(self._i18n.t("home.analyze_tooltip"))
        self.update_alerts(self._alerts)
        self._cpu_card.set_title(self._i18n.t("home.card.cpu"))
        self._ram_card.set_title(self._i18n.t("home.card.ram"))
        self._disk_card.set_title(self._i18n.t("home.card.disk"))

        self._activity_pane.set_title(self._i18n.t("home.section.activity"))

        self.update_health(self._last_health)
        if self._last_snapshot is not None:
            self.update_system_snapshot(self._last_snapshot)
        self.refresh_activity()
        self.refresh_recent()
