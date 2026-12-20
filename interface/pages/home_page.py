"""Home dashboard page displaying Bardo identity, AI status, telemetry, activity, and quick command."""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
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
from interface.components.icons import icon_pixmap, icon_size, make_icon
from interface.components.layout import PageHeader, ResponsiveGrid, divider, scroll_page, section_title
from interface.components.metric_card import MetricCard
from interface.components.status_indicator import state_color
from interface.styles.theme import PALETTE, px, repolish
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

        layout = scroll_page(self)

        # Header: greeting
        self._header = PageHeader(self)
        self._greeting_label = self._header.title
        self._subtitle_label = self._header.subtitle
        self._analyze_btn = QPushButton(self._header)
        self._analyze_btn.setObjectName("SecondaryButton")
        self._analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._analyze_btn.setIcon(make_icon("search", PALETTE["text_secondary"], 15))
        self._analyze_btn.setIconSize(icon_size(15))
        self._analyze_btn.clicked.connect(self._on_analyze_clicked)
        self._header.add_trailing(self._analyze_btn)
        layout.addWidget(self._header)

        # Daily briefing
        self._briefing = QFrame(self)
        self._briefing.setObjectName("Card")
        briefing_layout = QVBoxLayout(self._briefing)
        briefing_layout.setContentsMargins(18, 14, 12, 14)
        briefing_layout.setSpacing(8)
        briefing_head = QHBoxLayout()
        self._briefing_title = QLabel(self._briefing)
        self._briefing_title.setObjectName("SectionTitle")
        self._briefing_title.setStyleSheet("padding-top: 0px;")
        briefing_head.addWidget(self._briefing_title, stretch=1)
        close = QPushButton(self._briefing)
        close.setObjectName("IconButton")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setIcon(make_icon("close", PALETTE["text_muted"], 13))
        close.setIconSize(icon_size(13))
        close.setFixedSize(px(26), px(26))
        close.clicked.connect(lambda: self._briefing.setVisible(False))
        briefing_head.addWidget(close)
        briefing_layout.addLayout(briefing_head)
        self._briefing_rows = QVBoxLayout()
        self._briefing_rows.setSpacing(6)
        briefing_layout.addLayout(self._briefing_rows)
        self._briefing.setVisible(False)
        layout.addWidget(self._briefing)

        # Resource alerts (disk almost full, RAM pressure)
        self._system_alert = QFrame(self)
        self._system_alert.setObjectName("AlertBanner")
        self._system_alert.setProperty("severity", "warning")
        sys_alert_layout = QHBoxLayout(self._system_alert)
        sys_alert_layout.setContentsMargins(16, 10, 14, 10)
        sys_alert_layout.setSpacing(12)
        sys_icon = QLabel(self._system_alert)
        sys_icon.setPixmap(icon_pixmap("alert", PALETTE["warning_text"], 18))
        sys_alert_layout.addWidget(sys_icon, alignment=Qt.AlignmentFlag.AlignTop)
        self._system_alert_text = QLabel(self._system_alert)
        self._system_alert_text.setObjectName("AlertBody")
        self._system_alert_text.setWordWrap(True)
        sys_alert_layout.addWidget(self._system_alert_text, stretch=1)
        self._system_alert.setVisible(False)
        self._alerts: list[Alert] = []
        layout.addWidget(self._system_alert)

        # Offline / missing model actionable alert banner
        self._alert_banner = QFrame(self)
        self._alert_banner.setObjectName("AlertBanner")
        alert_layout = QHBoxLayout(self._alert_banner)
        alert_layout.setContentsMargins(16, 12, 14, 12)
        alert_layout.setSpacing(12)

        alert_icon = QLabel(self._alert_banner)
        self._alert_icon = alert_icon
        alert_layout.addWidget(alert_icon, alignment=Qt.AlignmentFlag.AlignTop)

        alert_text_box = QVBoxLayout()
        alert_text_box.setSpacing(3)
        self._alert_title = QLabel(self._alert_banner)
        self._alert_title.setObjectName("AlertTitle")
        alert_text_box.addWidget(self._alert_title)

        self._alert_body = QLabel(self._alert_banner)
        self._alert_body.setObjectName("AlertBody")
        self._alert_body.setWordWrap(True)
        alert_text_box.addWidget(self._alert_body)
        alert_layout.addLayout(alert_text_box, stretch=1)

        self._retry_btn = QPushButton(self._alert_banner)
        self._retry_btn.setObjectName("SecondaryButton")
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.clicked.connect(self.retry_connection_requested.emit)
        alert_layout.addWidget(self._retry_btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        self._alert_banner.setVisible(False)
        layout.addWidget(self._alert_banner)

        # Quick command composer
        self._quick_section_label = section_title(self, layout, spacing_before=16)
        quick_card = QFrame(self)
        quick_card.setObjectName("Composer")
        quick_layout = QHBoxLayout(quick_card)
        quick_layout.setContentsMargins(14, 8, 8, 8)
        quick_layout.setSpacing(8)

        self._quick_input = QLineEdit(quick_card)
        self._quick_input.setObjectName("ComposerInput")
        self._quick_input.returnPressed.connect(self._submit_quick_command)
        quick_layout.addWidget(self._quick_input, stretch=1)

        self._quick_btn = QPushButton(quick_card)
        self._quick_btn.setObjectName("SendButton")
        self._quick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quick_btn.setFixedSize(px(34), px(34))
        self._quick_btn.setIcon(make_icon("send", "#FFFFFF", 18, 2.0))
        self._quick_btn.setIconSize(icon_size(18))
        self._quick_btn.clicked.connect(self._submit_quick_command)
        quick_layout.addWidget(self._quick_btn)
        layout.addWidget(quick_card)

        # AI status cards
        self._status_section_label = section_title(self, layout)
        ai_row = ResponsiveGrid(min_column_width=260, parent=self)
        self._conn_card = MetricCard(show_progress=False, parent=self)
        self._model_card = MetricCard(show_progress=False, parent=self)
        ai_row.add_widget(self._conn_card)
        ai_row.add_widget(self._model_card)
        layout.addWidget(ai_row)

        # System telemetry cards
        self._telemetry_section_label = section_title(self, layout)
        telemetry_row = ResponsiveGrid(min_column_width=200, parent=self)
        self._cpu_card = MetricCard(show_progress=True, parent=self, show_history=True)
        self._ram_card = MetricCard(show_progress=True, parent=self, show_history=True)
        self._gpu_card = MetricCard(show_progress=True, parent=self, show_history=True)
        self._disk_card = MetricCard(show_progress=True, parent=self)
        telemetry_row.add_widget(self._cpu_card)
        telemetry_row.add_widget(self._ram_card)
        if gpu_available:
            telemetry_row.add_widget(self._gpu_card)
        else:
            self._gpu_card.hide()
        telemetry_row.add_widget(self._disk_card)
        layout.addWidget(telemetry_row)

        # Recent activity
        self._activity_section_label = section_title(self, layout)
        activity_card = QFrame(self)
        activity_card.setObjectName("Card")
        self._activity_layout = QVBoxLayout(activity_card)
        self._activity_layout.setContentsMargins(18, 6, 18, 6)
        self._activity_layout.setSpacing(0)
        layout.addWidget(activity_card)

        layout.addStretch(1)
        self.retranslate()

    def _submit_quick_command(self) -> None:
        text = self._quick_input.text().strip()
        if not text:
            return
        self._quick_input.clear()
        self.quick_command_submitted.emit(text)

    def set_state(self, state: BardoState) -> None:
        # Live state is shown in the sidebar; nothing page-specific to update.
        del state

    def update_health(self, status: HealthStatus | None) -> None:
        self._last_health = status
        model_name = self._orchestrator.model_manager.active_model
        url = self._orchestrator.settings.ollama_base_url

        if status is None:
            self._conn_card.set_value(self._i18n.t("connection.checking"))
            self._conn_card.set_detail(url)
            self._model_card.set_value(model_name)
            self._model_card.set_detail("")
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
        color = PALETTE["warning_text"] if severity == "warning" else PALETTE["danger_text"]
        self._alert_icon.setPixmap(icon_pixmap("alert", color, 18))
        for widget in (self._alert_banner, self._alert_title):
            widget.setProperty("severity", severity)
            repolish(widget)

    _BRIEFING_ICONS: ClassVar[dict[str, str]] = {
        "reminders": "pin",
        "unfinished": "chat",
        "system": "alert",
        "conflicts": "user",
        "clear": "think",
    }

    def show_briefing(self, briefing) -> None:
        """Fill the "Resumo do dia" card (items may carry an action button)."""
        while self._briefing_rows.count():
            item = self._briefing_rows.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        for entry in briefing.items:
            if entry.kind == "system":
                continue  # already shown by the resource banner right below
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(10)
            icon = QLabel()
            icon.setPixmap(icon_pixmap(self._BRIEFING_ICONS.get(entry.kind, "think"), PALETTE["accent_text"], 16))
            row_layout.addWidget(icon)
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
        self._briefing_title.setText(f"{self._i18n.t('briefing.title')} · {briefing.greeting}")
        self._briefing.setVisible(True)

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
        if not messages:
            self._system_alert.setVisible(False)
            return
        self._system_alert_text.setText("  ·  ".join(messages))
        self._system_alert.setVisible(True)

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
        while self._activity_layout.count():
            child = self._activity_layout.takeAt(0)
            widget = child.widget() if child is not None else None
            if widget is not None:
                widget.hide()
                widget.deleteLater()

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
            row_layout.setContentsMargins(0, 11, 0, 11)
            row_layout.setSpacing(12)

            dot = QLabel(row_widget)
            dot.setFixedSize(7, 7)
            dot.setStyleSheet(f"background-color: {state_color(entry.state)}; border-radius: 3px;")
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
        self._greeting_label.setText(self._i18n.t(self._greeting_key()))
        self._subtitle_label.setText(self._i18n.t("home.subtitle"))

        self._retry_btn.setText(self._i18n.t("connection.retry"))
        self._quick_section_label.setText(self._i18n.t("home.section.quick_command"))
        self._quick_input.setPlaceholderText(self._i18n.t("home.quick_placeholder"))
        self._quick_btn.setToolTip(self._i18n.t("home.quick_send"))

        self._status_section_label.setText(self._i18n.t("home.section.status"))
        self._conn_card.set_title(self._i18n.t("home.card.ai_status"))
        self._model_card.set_title(self._i18n.t("home.card.active_model"))

        self._telemetry_section_label.setText(self._i18n.t("home.section.telemetry"))
        self._gpu_card.set_title(self._i18n.t("home.card.gpu"))
        self._analyze_btn.setText(f" {self._i18n.t('home.analyze')}")
        self._analyze_btn.setToolTip(self._i18n.t("home.analyze_tooltip"))
        self.update_alerts(self._alerts)
        self._cpu_card.set_title(self._i18n.t("home.card.cpu"))
        self._ram_card.set_title(self._i18n.t("home.card.ram"))
        self._disk_card.set_title(self._i18n.t("home.card.disk"))

        self._activity_section_label.setText(self._i18n.t("home.section.activity"))

        self.update_health(self._last_health)
        if self._last_snapshot is not None:
            self.update_system_snapshot(self._last_snapshot)
        self.refresh_activity()
