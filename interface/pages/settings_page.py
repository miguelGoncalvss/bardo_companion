"""Settings page for language selection, Ollama configuration, and inference controls."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ai.model_manager import ModelManager
from ai.prompts import CUSTOM_PREFIX, PERSONALITY_PRESETS
from ai.schemas import HealthStatus
from config.settings import (
    APP_VERSION,
    AppSettings,
    get_default_data_dir,
    get_user_data_dir,
    resolve_database_path,
)
from core.backup import auto_backups, create_backup, inspect_backup, stage_restore
from core.orchestrator import BardoOrchestrator
from interface.components.flow_layout import FlowLayout
from interface.components.icons import icon_size, make_icon
from interface.components.layout import card, on_desk, scroll_page
from interface.components.pane import Pane
from interface.components.settings_form import SettingsForm
from interface.components.shelf import ShelfButton
from interface.components.wrap_check import WrappingCheckBox
from interface.log_viewer import LogViewerDialog
from interface.motion import fade_in
from interface.pages.tools_page import ToolsPage
from interface.style_dialog import StyleDialog
from interface.styles.theme import PALETTE, UI_SCALES, px, set_tone
from interface.undo import pending_deletes
from interface.workers import VoiceDownloadWorker
from voice.stt import MODEL_SIZES, stt_available
from voice.tts import TextToSpeech, tts_available


class SettingsPage(QWidget):
    """Configures Bardo's language, Ollama endpoint, active model, and inference options."""

    settings_applied = Signal()
    refresh_connection_requested = Signal()
    restart_requested = Signal()  # a restore was staged, or the text size changed
    theme_changed = Signal(str)  # applied live by the main window

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n

        self._loading = True
        self._sections: list[tuple[str, QWidget, QLabel]] = []  # (tab, container, title)
        self._current_section: QVBoxLayout | None = None

        desk = on_desk(self)
        desk.addWidget(self._build_panel_list(), alignment=Qt.AlignmentFlag.AlignTop)

        # The open panel
        self._panel_pane = Pane(parent=self)
        desk.addWidget(self._panel_pane, stretch=1)
        notices = QWidget(self._panel_pane)
        notes = QVBoxLayout(notices)
        notes.setContentsMargins(24, 12, 24, 0)
        notes.setSpacing(8)
        self._save_feedback = QLabel("", notices)
        self._save_feedback.setObjectName("Feedback")
        self._save_feedback.setWordWrap(True)
        self._save_feedback.setVisible(False)
        notes.addWidget(self._save_feedback)
        self._restart_notice = self._build_restart_notice(notices)
        notes.addWidget(self._restart_notice)
        self._panel_pane.body.addWidget(notices)

        self._stack = QStackedWidget(self._panel_pane)
        self._panel_pane.body.addWidget(self._stack, stretch=1)
        foot = QFrame(self._panel_pane)
        foot.setObjectName("PaneFooter")
        foot_row = QHBoxLayout(foot)
        foot_row.setContentsMargins(16, 4, 16, 4)
        self._subtitle = QLabel(foot)
        self._subtitle.setObjectName("SectionHint")
        foot_row.addWidget(self._subtitle, stretch=1)
        self._saved_label = QLabel(foot)
        self._saved_label.setObjectName("SavedIndicator")
        self._saved_label.setVisible(False)
        foot_row.addWidget(self._saved_label)
        self._panel_pane.body.addWidget(foot)

        self._form_page = QWidget()
        layout = scroll_page(self._form_page, max_width=px(780), top=8)
        self._form_layout = layout
        self._tools_page = ToolsPage(orchestrator, embedded=True)
        self._stack.addWidget(self._form_page)
        self._stack.addWidget(self._tools_page)
        self._no_results = QLabel(self._form_page)
        self._no_results.setObjectName("MutedText")
        self._no_results.setVisible(False)
        layout.addWidget(self._no_results)
        self._tools_result = self._build_tools_result(self._form_page)
        layout.addWidget(self._tools_result)

        # General & Language section
        self._sec_general = self._open_section(layout, "general")

        general_card = QFrame(self)
        general_form = self._make_form(general_card)

        self._lang_label = QLabel(general_card)
        self._lang_combo = QComboBox(general_card)
        for code, display_name in self._i18n.available_languages.items():
            self._lang_combo.addItem(display_name, userData=code)
        general_form.addRow(self._lang_label, self._lang_combo)

        self._lang_hint = QLabel(general_card)
        self._lang_hint.setObjectName("SectionHint")
        self._lang_hint.setWordWrap(True)
        general_form.addRow("", self._lang_hint)

        self._auto_scroll_check = WrappingCheckBox(general_card)
        general_form.addRow("", self._auto_scroll_check)
        self._hotkey_check = WrappingCheckBox(general_card)
        general_form.addRow("", self._hotkey_check)
        self._autostart_check = WrappingCheckBox(general_card)
        general_form.addRow("", self._autostart_check)
        self._ollama_check = WrappingCheckBox(general_card)
        general_form.addRow("", self._ollama_check)
        self._updates_check = WrappingCheckBox(general_card)
        general_form.addRow("", self._updates_check)
        self._notify_check = WrappingCheckBox(general_card)
        general_form.addRow("", self._notify_check)
        self._section_body(general_card)

        # Appearance section (applies on restart: colours and sizes are baked into widgets)
        self._sec_appearance = self._open_section(layout, "appearance")
        appearance_card = QFrame(self)
        appearance_form = self._make_form(appearance_card)
        self._theme_label = QLabel(appearance_card)
        self._theme_combo = QComboBox(appearance_card)
        for theme in ("auto", "light", "dark"):
            self._theme_combo.addItem(theme, userData=theme)
        appearance_form.addRow(self._theme_label, self._theme_combo)
        self._scale_label = QLabel(appearance_card)
        self._scale_combo = QComboBox(appearance_card)
        for scale in UI_SCALES:
            self._scale_combo.addItem(f"{round(scale * 100)}%", userData=scale)
        appearance_form.addRow(self._scale_label, self._scale_combo)
        self._reduce_motion_check = WrappingCheckBox(appearance_card)
        appearance_form.addRow("", self._reduce_motion_check)
        self._stage_check = WrappingCheckBox(appearance_card)
        appearance_form.addRow("", self._stage_check)
        self._appearance_hint = QLabel(appearance_card)
        self._appearance_hint.setObjectName("SectionHint")
        self._appearance_hint.setWordWrap(True)
        appearance_form.hint(self._appearance_hint)
        self._section_body(appearance_card)

        # Personality section
        self._sec_personality = self._open_section(layout, "personality")
        personality_card = QFrame(self)
        personality_form = self._make_form(personality_card)
        self._preset_label = QLabel(personality_card)
        self._preset_combo = QComboBox(personality_card)
        self._preset_combo.setMinimumWidth(px(220))
        self._preset_combo.currentIndexChanged.connect(self._update_preset_hint)
        # Wraps: on narrow windows the buttons go under the list instead of off the edge.
        preset_host = QWidget(personality_card)
        preset_row = FlowLayout(preset_host)
        preset_row.setSpacing(8)
        preset_row.addWidget(self._preset_combo)
        self._style_new_btn = QPushButton(personality_card)
        self._style_edit_btn = QPushButton(personality_card)
        self._style_delete_btn = QPushButton(personality_card)
        for button, handler in (
            (self._style_new_btn, self._on_new_style),
            (self._style_edit_btn, self._on_edit_style),
            (self._style_delete_btn, self._on_delete_style),
        ):
            button.setObjectName("GhostButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(handler)
            preset_row.addWidget(button)
        personality_form.addRow(self._preset_label, preset_host, wide=True)
        self._preset_hint = QLabel(personality_card)
        self._preset_hint.setObjectName("SectionHint")
        self._preset_hint.setWordWrap(True)
        personality_form.addRow("", self._preset_hint)
        self._instructions_label = QLabel(personality_card)
        self._instructions_edit = QPlainTextEdit(personality_card)
        self._instructions_edit.setFixedHeight(px(84))
        personality_form.addRow(self._instructions_label, self._instructions_edit, wide=True)
        self._section_body(personality_card)

        # Voice section
        self._sec_voice = self._open_section(layout, "voice")
        self._voice_container = self._sections[-1][1]
        voice_card = QFrame(self)
        voice_form = self._make_form(voice_card)
        self._stt_label = QLabel(voice_card)
        self._stt_combo = QComboBox(voice_card)
        for size in MODEL_SIZES:
            self._stt_combo.addItem(size, userData=size)
        voice_form.addRow(self._stt_label, self._stt_combo)
        self._voice_label = QLabel(voice_card)
        voice_row = QHBoxLayout()
        self._voice_status = QLabel(voice_card)
        self._voice_status.setObjectName("Feedback")
        self._voice_status.setWordWrap(True)
        voice_row.addWidget(self._voice_status, stretch=1)
        self._voice_download_btn = QPushButton(voice_card)
        self._voice_download_btn.setObjectName("SecondaryButton")
        self._voice_download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._voice_download_btn.clicked.connect(self._on_download_voice)
        voice_row.addWidget(self._voice_download_btn)
        voice_form.addRow(self._voice_label, voice_row)
        self._auto_speak_check = WrappingCheckBox(voice_card)
        voice_form.addRow("", self._auto_speak_check)
        self._auto_send_check = WrappingCheckBox(voice_card)
        voice_form.addRow("", self._auto_send_check)
        self._voice_hint = QLabel(voice_card)
        self._voice_hint.setObjectName("SectionHint")
        self._voice_hint.setWordWrap(True)
        voice_form.hint(self._voice_hint)
        self._voice_available = stt_available() or tts_available()
        self._voice_worker: VoiceDownloadWorker | None = None
        self._section_body(voice_card)

        # Data section: backup / restore / logs
        self._sec_data = self._open_section(layout, "data")
        data_card = QWidget(self)
        data_layout = QVBoxLayout(data_card)
        data_layout.setContentsMargins(0, 12, 0, 12)
        data_layout.setSpacing(12)
        data_buttons = QHBoxLayout()
        data_buttons.setSpacing(8)
        self._backup_btn = QPushButton(data_card)
        self._backup_btn.setObjectName("SecondaryButton")
        self._backup_btn.clicked.connect(self._on_backup)
        self._restore_btn = QPushButton(data_card)
        self._restore_btn.setObjectName("SecondaryButton")
        self._restore_btn.clicked.connect(self._on_restore)
        self._logs_btn = QPushButton(data_card)
        self._logs_btn.setObjectName("GhostButton")
        self._logs_btn.clicked.connect(self.show_logs)
        for button in (self._backup_btn, self._restore_btn, self._logs_btn):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            data_buttons.addWidget(button)
        data_buttons.addStretch(1)
        data_layout.addLayout(data_buttons)
        self._auto_backup_check = WrappingCheckBox(data_card)
        data_layout.addWidget(self._auto_backup_check)
        self._auto_backup_status = QLabel(data_card)
        self._auto_backup_status.setObjectName("SectionHint")
        self._auto_backup_status.setWordWrap(True)
        data_layout.addWidget(self._auto_backup_status)
        self._data_feedback = QLabel(data_card)
        self._data_feedback.setObjectName("Feedback")
        self._data_feedback.setWordWrap(True)
        self._data_feedback.setVisible(False)
        data_layout.addWidget(self._data_feedback)
        self._data_hint = QLabel(data_card)
        self._data_hint.setObjectName("SectionHint")
        self._data_hint.setWordWrap(True)
        data_layout.addWidget(self._data_hint)
        self._section_body(data_card)

        # AI Engine section
        self._sec_ai = self._open_section(layout, "models")

        ai_card = QFrame(self)
        ai_form = self._make_form(ai_card)

        self._url_label = QLabel(ai_card)
        self._url_input = QLineEdit(ai_card)
        ai_form.addRow(self._url_label, self._url_input)

        self._model_label = QLabel(ai_card)
        self._model_combo = QComboBox(ai_card)
        self._model_combo.setEditable(True)
        ai_form.addRow(self._model_label, self._model_combo)

        # The buttons have a row of their own: beside the list there is no room for their names.
        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        model_row.setContentsMargins(0, 0, 0, 12)
        self._refresh_models_btn = QPushButton(ai_card)
        self._refresh_models_btn.setObjectName("SecondaryButton")
        self._refresh_models_btn.setIcon(make_icon("refresh", PALETTE["text_secondary"], 15))
        self._refresh_models_btn.setIconSize(icon_size(15))
        self._refresh_models_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_models_btn.clicked.connect(self._on_test_or_refresh_clicked)
        model_row.addWidget(self._refresh_models_btn)

        self._test_conn_btn = QPushButton(ai_card)
        self._test_conn_btn.setObjectName("SecondaryButton")
        self._test_conn_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._test_conn_btn.clicked.connect(self._on_test_or_refresh_clicked)
        model_row.addWidget(self._test_conn_btn)
        model_row.addStretch(1)
        ai_form.addRow("", model_row)

        # Model routing: hard messages to a stronger model.
        self._routing_check = WrappingCheckBox(ai_card)
        ai_form.addRow("", self._routing_check)
        self._strong_label = QLabel(ai_card)
        self._strong_combo = QComboBox(ai_card)
        ai_form.addRow(self._strong_label, self._strong_combo)
        self._routing_hint = QLabel(ai_card)
        self._routing_hint.setObjectName("SectionHint")
        self._routing_hint.setWordWrap(True)
        ai_form.addRow("", self._routing_hint)
        self._routing_check.toggled.connect(self._strong_combo.setEnabled)
        self._coding_label = QLabel(ai_card)
        self._coding_combo = QComboBox(ai_card)
        ai_form.addRow(self._coding_label, self._coding_combo)
        self._heavy_label = QLabel(ai_card)
        self._heavy_combo = QComboBox(ai_card)
        ai_form.addRow(self._heavy_label, self._heavy_combo)
        self._auto_coding_check = WrappingCheckBox(ai_card)
        ai_form.addRow("", self._auto_coding_check)
        self._project_label = QLabel(ai_card)
        self._project_input = QLineEdit(ai_card)
        self._project_input.editingFinished.connect(self._save_settings)
        ai_form.addRow(self._project_label, self._project_input)
        self._project_web_check = WrappingCheckBox(ai_card)
        ai_form.addRow("", self._project_web_check)

        self._conn_feedback = QLabel("", ai_card)
        self._conn_feedback.setObjectName("Feedback")
        self._conn_feedback.setWordWrap(True)
        self._conn_feedback.setVisible(False)
        ai_form.addRow("", self._conn_feedback)
        self._section_body(ai_card)

        # Inference parameters section
        self._sec_inference = self._open_section(layout, "performance")

        inf_card = QFrame(self)
        inf_form = self._make_form(inf_card)

        self._temp_label = QLabel(inf_card)
        self._temp_spin = QDoubleSpinBox(inf_card)
        self._temp_spin.setRange(0.0, 2.0)
        self._temp_spin.setSingleStep(0.1)
        self._temp_spin.setDecimals(2)
        inf_form.addRow(self._temp_label, self._temp_spin)

        self._ctx_label = QLabel(inf_card)
        self._ctx_spin = QSpinBox(inf_card)
        self._ctx_spin.setRange(2, 200)
        inf_form.addRow(self._ctx_label, self._ctx_spin)

        self._enable_memory_check = WrappingCheckBox(inf_card)
        inf_form.addRow("", self._enable_memory_check)

        self._recalled_label = QLabel(inf_card)
        self._recalled_spin = QSpinBox(inf_card)
        self._recalled_spin.setRange(0, 30)
        inf_form.addRow(self._recalled_label, self._recalled_spin)

        self._db_path_label = QLabel(inf_card)
        self._db_path_input = QLineEdit(inf_card)
        inf_form.addRow(self._db_path_label, self._db_path_input)
        self._encrypt_check = WrappingCheckBox(inf_card)
        inf_form.addRow("", self._encrypt_check)

        self._timeout_label = QLabel(inf_card)
        self._timeout_spin = QSpinBox(inf_card)
        self._timeout_spin.setRange(5, 600)
        inf_form.addRow(self._timeout_label, self._timeout_spin)

        self._window_label = QLabel(inf_card)
        self._window_combo = QComboBox(inf_card)
        for tokens in (4096, 8192, 16384, 32768):
            self._window_combo.addItem(f"{tokens:,}".replace(",", "."), userData=tokens)
        inf_form.addRow(self._window_label, self._window_combo)
        # Performance: how much of the model runs on the GPU (measured, not guessed).
        self._perf_label = QLabel(inf_card)
        perf_box = QWidget(inf_card)
        perf_layout = QVBoxLayout(perf_box)
        perf_layout.setContentsMargins(0, 0, 0, 0)
        perf_layout.setSpacing(4)
        self._calibrate_btn = QPushButton(perf_box)
        self._calibrate_btn.setObjectName("SecondaryButton")
        self._calibrate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._calibrate_btn.clicked.connect(self._on_calibrate_clicked)
        perf_layout.addWidget(self._calibrate_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        self._perf_status = QLabel(perf_box)
        self._perf_status.setObjectName("SectionHint")
        self._perf_status.setWordWrap(True)
        perf_layout.addWidget(self._perf_status)
        inf_form.addRow(self._perf_label, perf_box)
        self._keep_ready_check = WrappingCheckBox(inf_card)
        inf_form.addRow("", self._keep_ready_check)
        self._auto_think_check = WrappingCheckBox(inf_card)
        inf_form.addRow("", self._auto_think_check)
        self._calibration_worker: Any = None  # CalibrationWorker while running
        self._window_hint = QLabel(inf_card)
        self._window_hint.setObjectName("SectionHint")
        self._window_hint.setWordWrap(True)
        inf_form.hint(self._window_hint)

        self._keep_label = QLabel(inf_card)
        self._keep_spin = QSpinBox(inf_card)
        self._keep_spin.setRange(0, 1440)
        inf_form.addRow(self._keep_label, self._keep_spin)
        self._section_body(inf_card)

        # Advanced: back to the defaults (asks first: it undoes every change).
        reset_host = QWidget(self._form_page)
        reset_row = QHBoxLayout(reset_host)
        reset_row.setContentsMargins(0, 12, 0, 0)
        self._reset_btn = QPushButton(reset_host)
        self._reset_btn.setObjectName("SecondaryButton")
        self._reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset_btn.clicked.connect(self._reset_defaults)
        reset_row.addWidget(self._reset_btn)
        reset_row.addStretch(1)
        layout.addWidget(reset_host)
        self._sections.append(("performance", reset_host, QLabel()))

        layout.addStretch(1)

        # Saving: every change is applied a moment after it is made.
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._save_settings)
        self._saved_timer = QTimer(self)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.timeout.connect(lambda: self._saved_label.setVisible(False))

        for spin in (self._temp_spin, self._ctx_spin, self._recalled_spin, self._timeout_spin, self._keep_spin):
            spin.setFixedWidth(130)
        self._forms = [general_form, appearance_form, personality_form, voice_form, ai_form, inf_form]
        self._panel = "general"
        for hint in (
            self._lang_hint,
            self._conn_feedback,
            self._preset_hint,
            self._appearance_hint,
            self._routing_hint,
            self._voice_hint,
            self._voice_status,
        ):
            hint.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self.load_from_orchestrator()
        self._connect_autosave()
        self.retranslate()
        self.show_panel("general")

    # ----- sections, tabs and search ---------------------------------------------------

    PANELS: ClassVar[list[tuple[str, str, str]]] = [  # key, picture, name
        ("general", "ic-home", "settings.section.general"),
        ("appearance", "ic-look", "settings.section.appearance"),
        ("voice", "ic-voice", "settings.section.voice"),
        ("personality", "ic-mask", "settings.section.personality"),
        ("models", "ic-brain", "settings.panel.models"),
        ("performance", "ic-speed", "settings.panel.performance"),
        ("permissions", "ic-lock", "settings.panel.permissions"),
        ("data", "ic-disk", "data.section"),
    ]
    NARROW_BELOW = 820  # page width where the panel list becomes a single column

    def _build_panel_list(self) -> Pane:
        """ "Painéis de controle": one picture per subject, and a search across all of them."""
        self._list_pane = Pane(parent=self)
        inside = QVBoxLayout()
        inside.setContentsMargins(12, 12, 12, 12)
        inside.setSpacing(12)
        self._list_pane.body.addLayout(inside)
        self._search = QLineEdit(self._list_pane)
        self._search.setObjectName("SettingsSearch")
        self._search.setClearButtonEnabled(True)
        self._search.addAction(make_icon("search", PALETTE["text_muted"], 16), QLineEdit.ActionPosition.LeadingPosition)
        self._search.textChanged.connect(self._on_search)
        inside.addWidget(self._search)
        self._grid = QGridLayout()
        self._grid.setSpacing(4)
        inside.addLayout(self._grid)
        self._panel_buttons: dict[str, ShelfButton] = {}
        for key, picture, _name in self.PANELS:
            button = ShelfButton(picture, self._list_pane, icon=40)
            button.clicked.connect(lambda _c=False, k=key: self.show_panel(k))
            self._panel_buttons[key] = button
        self._grid_columns = 0
        return self._list_pane

    def _arrange(self) -> None:
        """Three pictures per row, or a narrow strip of small ones."""
        narrow = self.width() < px(self.NARROW_BELOW)
        columns = 1 if narrow else 3
        if columns == self._grid_columns:
            return
        self._grid_columns = columns
        shown = [b for k, b in self._panel_buttons.items() if k != "voice" or self._voice_available]
        for button in self._panel_buttons.values():
            self._grid.removeWidget(button)
            button.setVisible(button in shown)
        for number, button in enumerate(shown):
            button.set_compact(narrow)
            self._grid.addWidget(button, number // columns, number % columns)
        self._search.setVisible(not narrow)
        self._list_pane.setFixedWidth(px(80 if narrow else 356))
        for form in self._forms:
            form.set_stacked(narrow and self.width() < px(self.STACK_FORMS_BELOW))

    def _open_section(self, layout: QVBoxLayout, tab: str) -> QLabel:
        """Start the section of panel ``tab``; returns its title (shown in search results)."""
        container = QWidget(self._form_page)
        box = QVBoxLayout(container)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        title = QLabel(container)
        title.setObjectName("SectionTitle")
        box.addWidget(title)
        layout.addWidget(container)
        self._sections.append((tab, container, title))
        self._current_section = box
        return title

    def _section_body(self, widget: QWidget) -> None:
        assert self._current_section is not None
        self._current_section.addWidget(widget)

    def _build_tools_result(self, parent: QWidget) -> QFrame:
        frame, rows = card(parent)
        row = QHBoxLayout()
        self._tools_result_text = QLabel(frame)
        self._tools_result_text.setObjectName("BodyText")
        self._tools_result_text.setWordWrap(True)
        row.addWidget(self._tools_result_text, stretch=1)
        self._tools_result_btn = QPushButton(frame)
        self._tools_result_btn.setObjectName("SecondaryButton")
        self._tools_result_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tools_result_btn.clicked.connect(lambda: self.show_panel("permissions"))
        row.addWidget(self._tools_result_btn)
        rows.addLayout(row)
        frame.setVisible(False)
        return frame

    def _build_restart_notice(self, parent: QWidget) -> QFrame:
        frame = QFrame(parent)
        frame.setObjectName("AlertBanner")
        frame.setProperty("severity", "warning")
        row = QHBoxLayout(frame)
        row.setContentsMargins(16, 8, 8, 8)
        self._restart_text = QLabel(frame)
        self._restart_text.setObjectName("AlertBody")
        self._restart_text.setWordWrap(True)
        row.addWidget(self._restart_text, stretch=1)
        self._restart_btn = QPushButton(frame)
        self._restart_btn.setObjectName("SecondaryButton")
        self._restart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._restart_btn.clicked.connect(self.restart_requested.emit)
        row.addWidget(self._restart_btn)
        frame.setVisible(False)
        return frame

    def current_panel(self) -> str:
        return self._panel

    def show_panel(self, key: str) -> None:
        self._panel = key
        for name, button in self._panel_buttons.items():
            button.set_selected(name == key)
        if self._search.text():
            self._search.blockSignals(True)
            self._search.clear()
            self._search.blockSignals(False)
        self._no_results.setVisible(False)
        self._tools_result.setVisible(False)
        self._panel_pane.set_title(self._i18n.t(next(name for k, _p, name in self.PANELS if k == key)))
        if key == "permissions":
            self._stack.setCurrentWidget(self._tools_page)
            self._tools_page.refresh_view()
            fade_in(self._tools_page)
            return
        self._stack.setCurrentWidget(self._form_page)
        for panel, container, title in self._sections:
            container.setVisible(panel == key)
            title.setVisible(False)  # the pane already says it
        fade_in(self._form_page)

    # ----- "Calibrar desempenho" -----------------------------------------------------

    def _show_calibration_status(self) -> None:
        summaries = [
            saved["summary"]
            for model in self._orchestrator.models_to_calibrate()
            if (saved := self._orchestrator.calibration_for(model)).get("summary")
        ]
        if summaries and self._orchestrator.performance_options():
            self._perf_status.setText(self._i18n.t("settings.calibrate_done", summary=" · ".join(summaries)))
        else:
            self._perf_status.setText(self._i18n.t("settings.calibrate_none"))

    def _on_calibrate_clicked(self) -> None:
        from interface.workers import CalibrationWorker

        if self._calibration_worker is not None:
            self._calibration_worker.cancel_event.set()
            return
        worker = CalibrationWorker(self._orchestrator, parent=self)
        self._calibration_worker = worker
        self._calibrate_btn.setText(self._i18n.t("settings.calibrate_cancel"))
        worker.progress.connect(self._on_calibration_progress)
        worker.completed.connect(self._on_calibration_done)
        worker.failed.connect(
            lambda error: self._perf_status.setText(self._i18n.t("settings.calibrate_failed", error=error[:160]))
        )
        worker.finished.connect(self._on_calibration_finished)
        worker.start()

    def _on_calibration_progress(self, done: int, total: int, label: str) -> None:
        label, _, model = label.partition("@")
        kind, _, value = label.partition(":")
        what = {
            "layers": self._i18n.t("settings.calibrate_layers", count=value),
            "threads": self._i18n.t("settings.calibrate_threads", count=value),
        }.get(kind, self._i18n.t("settings.calibrate_baseline"))
        what = f"{model} · {what}" if model else what
        self._perf_status.setText(self._i18n.t("settings.calibrate_running", what=what, done=done + 1, total=total))

    def _on_calibration_done(self, result) -> None:
        if result.generate_tps <= 0:
            self._perf_status.setText(self._i18n.t("settings.calibrate_failed", error="Ollama"))
            return
        self._show_calibration_status()

    def _on_calibration_finished(self) -> None:
        self._calibration_worker = None
        self._calibrate_btn.setText(self._i18n.t("settings.calibrate"))

    def _section_allowed(self, container: QWidget) -> bool:
        return container is not self._voice_container or self._voice_available

    @staticmethod
    def _fold(text: str) -> str:
        import unicodedata

        plain = unicodedata.normalize("NFKD", text.lower())
        return "".join(ch for ch in plain if not unicodedata.combining(ch))

    def _haystack(self, widget: QWidget) -> str:
        parts: list[str] = []
        for child in [widget, *widget.findChildren(QWidget)]:
            if isinstance(child, (QLabel, QCheckBox, QPushButton, WrappingCheckBox)):
                parts.append(child.text())
            elif isinstance(child, QComboBox):
                parts += [child.itemText(i) for i in range(child.count())]
            elif isinstance(child, (QLineEdit, QPlainTextEdit)):
                parts.append(child.placeholderText())
        return self._fold(" ".join(parts))

    @classmethod
    def _matches(cls, query: str, haystack: str) -> bool:
        """Every word of the query starts some word of the text ("tema" ≠ "sistema")."""
        import re

        words = re.findall(r"\w+", haystack)
        return all(any(word.startswith(part) for word in words) for part in re.findall(r"\w+", query))

    def _on_search(self, text: str) -> None:
        """Show the matching sections of every tab (and a shortcut to Ferramentas)."""
        query = self._fold(text.strip())
        if not query:
            self.show_panel(self._panel)
            return
        for button in self._panel_buttons.values():
            button.set_selected(False)
        self._panel_pane.set_title(self._i18n.t("settings.search_results"))
        self._stack.setCurrentWidget(self._form_page)
        found = 0
        for _panel, container, title in self._sections:
            match = self._section_allowed(container) and self._matches(query, self._haystack(container))
            container.setVisible(match)
            title.setVisible(bool(title.text()))
            found += match
        tools_match = self._matches(query, self._fold(self._i18n.t("settings.panel.permissions"))) or self._matches(
            query, self._haystack(self._tools_page)
        )
        self._tools_result.setVisible(tools_match)
        self._no_results.setText(self._i18n.t("settings.search_empty", query=text.strip()))
        self._no_results.setVisible(not found and not tools_match)

    # ----- saving ------------------------------------------------------------------------

    def _connect_autosave(self) -> None:
        def later(*_args, delay: int = 600) -> None:
            if not self._loading:
                self._save_timer.start(delay)

        for combo in (
            self._lang_combo,
            self._theme_combo,
            self._scale_combo,
            self._preset_combo,
            self._stt_combo,
            self._model_combo,
            self._strong_combo,
            self._coding_combo,
            self._heavy_combo,
            self._window_combo,
        ):
            combo.currentIndexChanged.connect(later)
        for check in (
            self._auto_scroll_check,
            self._hotkey_check,
            self._autostart_check,
            self._ollama_check,
            self._updates_check,
            self._notify_check,
            self._auto_speak_check,
            self._auto_send_check,
            self._routing_check,
            self._enable_memory_check,
            self._reduce_motion_check,
            self._stage_check,
            self._keep_ready_check,
            self._auto_think_check,
            self._encrypt_check,
            self._auto_backup_check,
            self._project_web_check,
        ):
            check.toggled.connect(later)
        for spin in (self._temp_spin, self._ctx_spin, self._recalled_spin, self._timeout_spin, self._keep_spin):
            spin.valueChanged.connect(later)
        for line in (self._url_input, self._db_path_input):
            line.editingFinished.connect(later)
        model_edit = self._model_combo.lineEdit()
        if model_edit is not None:
            model_edit.editingFinished.connect(later)
        self._instructions_edit.textChanged.connect(lambda: later(delay=1200))

    def _show_saved(self) -> None:
        self._saved_label.setText(f"✓ {self._i18n.t('settings.saved_short')}")
        self._saved_label.setVisible(True)
        self._saved_timer.start(2400)

    def _tts(self) -> TextToSpeech:
        return TextToSpeech(get_user_data_dir() / "voices", self._orchestrator.settings.language)

    def _refresh_voice_status(self) -> None:
        if not tts_available():
            self._voice_status.setText(self._i18n.t("voice.tts_missing"))
            set_tone(self._voice_status, "warning")
            self._voice_download_btn.setVisible(False)
            return
        tts = self._tts()
        installed = tts.is_installed()
        self._voice_status.setText(
            self._i18n.t("voice.installed" if installed else "voice.not_installed", voice=tts.voice_name)
        )
        set_tone(self._voice_status, "success" if installed else "muted")
        self._voice_download_btn.setVisible(not installed and self._voice_worker is None)

    def _on_download_voice(self) -> None:
        if self._voice_worker is not None:
            return
        self._voice_worker = VoiceDownloadWorker(self._tts(), parent=self)
        self._voice_worker.done.connect(self._refresh_voice_status)
        self._voice_worker.failed.connect(self._on_voice_download_failed)
        self._voice_worker.finished.connect(self._on_voice_worker_finished)
        self._voice_status.setText(self._i18n.t("voice.downloading_voice"))
        set_tone(self._voice_status, "info")
        self._voice_download_btn.setVisible(False)
        self._voice_worker.start()

    def _on_voice_download_failed(self, error: str) -> None:
        self._voice_status.setText(self._i18n.t("voice.tts_error", error=error))
        set_tone(self._voice_status, "danger")

    def _on_voice_worker_finished(self) -> None:
        if self._voice_worker is not None:
            self._voice_worker.deleteLater()
            self._voice_worker = None
        self._refresh_voice_status()

    # ----- data: backup, restore, logs -------------------------------------------------

    def _data_message(self, text: str, tone: str) -> None:
        self._data_feedback.setText(text)
        set_tone(self._data_feedback, tone)
        self._data_feedback.setVisible(True)

    def _db_path(self) -> Path:
        return self._orchestrator.db.db_path or resolve_database_path(self._orchestrator.settings.database_path)

    def refresh_backup_status(self) -> None:
        settings = self._orchestrator.settings
        folder = Path(settings.backup_directory)
        made = auto_backups(folder)
        if settings.auto_backup and settings.encrypt_database:
            text = self._i18n.t("backup.paused")
        elif made:
            text = self._i18n.t("backup.last", date=f"{made[-1][0]:%d/%m/%Y}", folder=folder)
        else:
            text = self._i18n.t("backup.none", folder=folder)
        self._auto_backup_status.setText(text)

    def _on_backup(self) -> None:
        t = self._i18n.t
        default = Path.home() / "Documents" / f"Bardo backup {datetime.now():%Y-%m-%d}.zip"
        path, _ = QFileDialog.getSaveFileName(self, t("data.backup_title"), str(default), "Zip (*.zip)")
        if not path:
            return
        try:
            info = create_backup(self._db_path(), self._orchestrator.settings_store.path, Path(path), APP_VERSION)
        except Exception as exc:
            self._data_message(t("data.backup_failed", error=str(exc)), "danger")
            return
        self._data_message(
            t("data.backup_done", path=path, conversations=info.conversations, memories=info.memories), "success"
        )

    def _on_restore(self) -> None:
        t = self._i18n.t
        path, _ = QFileDialog.getOpenFileName(
            self, t("data.restore_title"), str(Path.home() / "Documents"), "Zip (*.zip)"
        )
        if not path:
            return
        try:
            info = inspect_backup(Path(path))
        except ValueError as exc:
            self._data_message(t("data.restore_invalid", error=str(exc)), "danger")
            return
        reply = QMessageBox.question(
            self,
            t("data.restore_title"),
            t("data.restore_confirm", created=info.created, conversations=info.conversations, memories=info.memories),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        stage_restore(Path(path), get_default_data_dir())
        self._data_message(t("data.restore_staged"), "warning")
        self.restart_requested.emit()

    def show_logs(self) -> None:
        LogViewerDialog(get_default_data_dir() / "bardo.log", self._i18n, self).exec()

    def _fill_presets(self, selected: str | None = None) -> None:
        """Built-in styles, then the user's own (marked ★)."""
        current = selected if selected is not None else (self._preset_combo.currentData() or "balanced")
        self._preset_combo.blockSignals(True)
        self._preset_combo.clear()
        for preset in PERSONALITY_PRESETS:
            self._preset_combo.addItem(self._i18n.t(f"settings.personality.{preset}"), userData=preset)
        for style in self._orchestrator.settings.custom_styles:
            self._preset_combo.addItem(f"★ {style['name']}", userData=CUSTOM_PREFIX + style["name"])
        self._preset_combo.setCurrentIndex(max(0, self._preset_combo.findData(current)))
        self._preset_combo.blockSignals(False)
        self._update_preset_hint()

    def _selected_custom_style(self) -> dict | None:
        preset = str(self._preset_combo.currentData() or "")
        if not preset.startswith(CUSTOM_PREFIX):
            return None
        name = preset[len(CUSTOM_PREFIX) :]
        return next((s for s in self._orchestrator.settings.custom_styles if s.get("name") == name), None)

    def _update_preset_hint(self) -> None:
        style = self._selected_custom_style()
        if style is not None:
            self._preset_hint.setText(style.get("description") or "; ".join(style.get("traits", [])[:3]))
        else:
            preset = self._preset_combo.currentData() or "balanced"
            self._preset_hint.setText(self._i18n.t(f"settings.personality.{preset}_hint"))
        is_custom = style is not None
        self._style_edit_btn.setEnabled(is_custom)
        self._style_delete_btn.setEnabled(is_custom)

    def _on_new_style(self) -> None:
        dialog = StyleDialog(self._i18n, parent=self)
        if dialog.exec() and dialog.result_style:
            self._orchestrator.save_custom_style(dialog.result_style)
            self._fill_presets(CUSTOM_PREFIX + dialog.result_style["name"])

    def _on_edit_style(self) -> None:
        style = self._selected_custom_style()
        if style is None:
            return
        dialog = StyleDialog(self._i18n, style, parent=self)
        if dialog.exec() and dialog.result_style:
            self._orchestrator.save_custom_style(dialog.result_style, replaces=style["name"])
            self._fill_presets(CUSTOM_PREFIX + dialog.result_style["name"])

    def _on_delete_style(self) -> None:
        style = self._selected_custom_style()
        if style is None:
            return
        was_selected = self._orchestrator.settings.personality_preset == CUSTOM_PREFIX + style["name"]
        self._orchestrator.delete_custom_style(style["name"])
        self._fill_presets(self._orchestrator.settings.personality_preset)

        def undo() -> None:
            self._orchestrator.save_custom_style(style)
            if was_selected:
                self._orchestrator.update_settings(personality_preset=CUSTOM_PREFIX + style["name"])
                self._orchestrator.refresh_personality()
            self._fill_presets(self._orchestrator.settings.personality_preset)

        pending_deletes().offer_undo(self._i18n.t("undo.style_deleted", name=style["name"]), undo)

    # Below this page width labels move above their fields.
    STACK_FORMS_BELOW = 860

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange()

    @staticmethod
    def _make_form(host: QFrame) -> SettingsForm:
        return SettingsForm(host)

    def load_from_orchestrator(self) -> None:
        self._loading = True
        try:
            self._load_fields()
        finally:
            self._loading = False

    def _load_fields(self) -> None:
        settings = self._orchestrator.settings
        lang_idx = self._lang_combo.findData(settings.language)
        if lang_idx >= 0:
            self._lang_combo.setCurrentIndex(lang_idx)

        self._auto_scroll_check.setChecked(settings.auto_scroll)
        self._stt_combo.setCurrentIndex(max(0, self._stt_combo.findData(settings.stt_model)))
        self._auto_speak_check.setChecked(settings.auto_speak_replies)
        self._auto_send_check.setChecked(settings.auto_send_dictation)
        self._hotkey_check.setChecked(settings.global_hotkey_enabled)
        self._autostart_check.setChecked(settings.start_with_windows)
        self._ollama_check.setChecked(settings.auto_start_ollama)
        self._updates_check.setChecked(settings.check_updates)
        self._theme_combo.setCurrentIndex(max(0, self._theme_combo.findData(settings.theme)))
        scale_index = min(range(len(UI_SCALES)), key=lambda i: abs(UI_SCALES[i] - settings.ui_scale))
        self._scale_combo.setCurrentIndex(scale_index)
        self._notify_check.setChecked(settings.notify_on_reply)
        self._reduce_motion_check.setChecked(settings.reduce_motion)
        self._stage_check.setChecked(settings.mascot_stage)
        self._keep_ready_check.setChecked(settings.keep_model_ready)
        self._auto_think_check.setChecked(settings.auto_think)
        self._encrypt_check.setChecked(settings.encrypt_database)
        self._auto_backup_check.setChecked(settings.auto_backup)
        self.refresh_backup_status()
        self._show_calibration_status()
        self._fill_presets(settings.personality_preset)
        self._instructions_edit.setPlainText(settings.personality_instructions)
        self._url_input.setText(settings.ollama_base_url)
        self._populate_models(
            self._orchestrator.model_manager.installed_model_names,
            selected=settings.default_model,
        )
        self._temp_spin.setValue(settings.temperature)
        self._ctx_spin.setValue(settings.max_context_messages)
        self._enable_memory_check.setChecked(settings.enable_long_term_memory)
        self._recalled_spin.setValue(settings.max_recalled_memories)
        self._db_path_input.setText(settings.database_path)
        self._timeout_spin.setValue(int(settings.request_timeout_seconds))
        index = self._window_combo.findData(settings.context_window)
        if index < 0:
            self._window_combo.addItem(str(settings.context_window), userData=settings.context_window)
            index = self._window_combo.count() - 1
        self._window_combo.setCurrentIndex(index)
        self._keep_spin.setValue(settings.keep_alive_minutes)
        self._routing_check.setChecked(settings.model_routing)
        self._strong_combo.setEnabled(settings.model_routing)
        self._auto_coding_check.setChecked(settings.auto_coding)
        self._project_input.setText(settings.project_directory)
        self._project_web_check.setChecked(settings.project_web_search)
        if self._coding_combo.findData(settings.coding_model) < 0 and settings.coding_model:
            self._coding_combo.addItem(settings.coding_model, userData=settings.coding_model)
        self._coding_combo.setCurrentIndex(max(0, self._coding_combo.findData(settings.coding_model)))
        if self._heavy_combo.findData(settings.coding_model_heavy) < 0 and settings.coding_model_heavy:
            self._heavy_combo.addItem(settings.coding_model_heavy, userData=settings.coding_model_heavy)
        self._heavy_combo.setCurrentIndex(max(0, self._heavy_combo.findData(settings.coding_model_heavy)))
        if self._strong_combo.findData(settings.strong_model) < 0 and settings.strong_model:
            self._strong_combo.addItem(settings.strong_model, userData=settings.strong_model)
        self._strong_combo.setCurrentIndex(max(0, self._strong_combo.findData(settings.strong_model)))

    def _populate_models(self, model_names: list[str], selected: str) -> None:
        current_text = selected.strip() or self._model_combo.currentText().strip()
        self._model_combo.clear()
        seen: set[str] = set()
        for name in [current_text, ModelManager.DEFAULT_MODEL, *model_names]:
            cleaned = name.strip()
            if cleaned and cleaned not in seen:
                self._model_combo.addItem(cleaned)
                seen.add(cleaned)
        if current_text:
            self._model_combo.setCurrentText(current_text)
        strong = self._strong_combo.currentData() or self._orchestrator.settings.strong_model
        self._strong_combo.clear()
        self._strong_combo.addItem(self._i18n.t("settings.routing_none"), userData="")
        for name in model_names:
            if not any(tag in name for tag in ("embed", "bge-")):  # embedding models cannot chat
                self._strong_combo.addItem(name, userData=name)
        if strong and self._strong_combo.findData(strong) < 0:
            self._strong_combo.addItem(strong, userData=strong)
        self._strong_combo.setCurrentIndex(max(0, self._strong_combo.findData(strong)))
        coder = self._coding_combo.currentData() or self._orchestrator.settings.coding_model
        self._coding_combo.clear()
        self._coding_combo.addItem(self._i18n.t("settings.routing_none"), userData="")
        for name in model_names:
            if not any(tag in name for tag in ("embed", "bge-")):
                self._coding_combo.addItem(name, userData=name)
        if coder and self._coding_combo.findData(coder) < 0:
            self._coding_combo.addItem(coder, userData=coder)
        self._coding_combo.setCurrentIndex(max(0, self._coding_combo.findData(coder)))
        heavy = self._heavy_combo.currentData() or self._orchestrator.settings.coding_model_heavy
        self._heavy_combo.clear()
        self._heavy_combo.addItem(self._i18n.t("settings.coding_heavy_none"), userData="")
        for name in model_names:
            if not any(tag in name for tag in ("embed", "bge-")):
                self._heavy_combo.addItem(name, userData=name)
        if heavy and self._heavy_combo.findData(heavy) < 0:
            self._heavy_combo.addItem(heavy, userData=heavy)
        self._heavy_combo.setCurrentIndex(max(0, self._heavy_combo.findData(heavy)))

    def update_health(self, status: HealthStatus) -> None:
        if status.available:
            names = [m.name for m in status.models]
            self._populate_models(names, selected=self._model_combo.currentText())
            version = status.version or self._i18n.t("common.unknown")
            set_tone(self._conn_feedback, "success")
            self._conn_feedback.setText(self._i18n.t("settings.connection_ok", version=version, count=len(names)))
            self._conn_feedback.setVisible(True)
        else:
            set_tone(self._conn_feedback, "danger")
            self._conn_feedback.setText(self._i18n.t("settings.connection_fail", error=status.error or status.base_url))
            self._conn_feedback.setVisible(True)

    def _on_test_or_refresh_clicked(self) -> None:
        url = self._url_input.text().strip()
        if not url.startswith(("http://", "https://")):
            set_tone(self._conn_feedback, "danger")
            self._conn_feedback.setText(self._i18n.t("settings.invalid_url"))
            self._conn_feedback.setVisible(True)
            return

        self._orchestrator.client.configure(base_url=url)
        set_tone(self._conn_feedback, "info")
        self._conn_feedback.setText(self._i18n.t("connection.checking"))
        self._conn_feedback.setVisible(True)
        self.refresh_connection_requested.emit()

    def _save_settings(self) -> None:
        url = self._url_input.text().strip()
        model = self._model_combo.currentText().strip() or ModelManager.DEFAULT_MODEL
        lang_code = self._lang_combo.currentData() or "pt_BR"

        try:
            # Start from the current settings so fields this page does not edit
            # (tool permissions, the chat's "Pensar" toggle, ...) are preserved.
            new_settings = AppSettings.model_validate(
                {
                    **self._orchestrator.settings.model_dump(),
                    **dict(
                        language=lang_code,
                        ollama_base_url=url,
                        default_model=model,
                        temperature=float(self._temp_spin.value()),
                        max_context_messages=int(self._ctx_spin.value()),
                        enable_long_term_memory=self._enable_memory_check.isChecked(),
                        max_recalled_memories=int(self._recalled_spin.value()),
                        database_path=self._db_path_input.text().strip(),
                        request_timeout_seconds=float(self._timeout_spin.value()),
                        context_window=int(self._window_combo.currentData()),
                        keep_alive_minutes=int(self._keep_spin.value()),
                        auto_scroll=self._auto_scroll_check.isChecked(),
                        stt_model=self._stt_combo.currentData() or "base",
                        auto_speak_replies=self._auto_speak_check.isChecked(),
                        auto_send_dictation=self._auto_send_check.isChecked(),
                        global_hotkey_enabled=self._hotkey_check.isChecked(),
                        start_with_windows=self._autostart_check.isChecked(),
                        auto_start_ollama=self._ollama_check.isChecked(),
                        check_updates=self._updates_check.isChecked(),
                        theme=self._theme_combo.currentData() or "dark",
                        model_routing=self._routing_check.isChecked(),
                        strong_model=str(self._strong_combo.currentData() or ""),
                        coding_model=str(self._coding_combo.currentData() or ""),
                        coding_model_heavy=str(self._heavy_combo.currentData() or ""),
                        auto_coding=self._auto_coding_check.isChecked(),
                        project_directory=self._project_input.text().strip(),
                        project_web_search=self._project_web_check.isChecked(),
                        ui_scale=float(self._scale_combo.currentData() or 1.0),
                        notify_on_reply=self._notify_check.isChecked(),
                        reduce_motion=self._reduce_motion_check.isChecked(),
                        mascot_stage=self._stage_check.isChecked(),
                        keep_model_ready=self._keep_ready_check.isChecked(),
                        auto_think=self._auto_think_check.isChecked(),
                        encrypt_database=self._encrypt_check.isChecked(),
                        auto_backup=self._auto_backup_check.isChecked(),
                        personality_preset=self._preset_combo.currentData() or "balanced",
                        personality_instructions=self._instructions_edit.toPlainText().strip()[:1500],
                    ),
                }
            )
        except Exception as exc:
            set_tone(self._save_feedback, "danger")
            self._save_feedback.setText(self._i18n.t("settings.invalid_value", error=str(exc).splitlines()[0][:160]))
            self._save_feedback.setVisible(True)
            return

        if new_settings == self._orchestrator.settings:
            return
        old = self._orchestrator.settings
        theme_changed = old.theme != new_settings.theme
        scale_changed = old.ui_scale != new_settings.ui_scale
        self._orchestrator.apply_settings(new_settings)
        self._save_feedback.setVisible(False)
        self._show_saved()
        self.settings_applied.emit()
        if theme_changed:
            self.theme_changed.emit(new_settings.theme)
        if scale_changed:
            self._restart_notice.setVisible(True)

    def _reset_defaults(self) -> None:
        reply = QMessageBox.question(
            self,
            self._i18n.t("settings.reset_confirm_title"),
            self._i18n.t("settings.reset_confirm_body"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        defaults = AppSettings()
        self._orchestrator.apply_settings(defaults)
        self.load_from_orchestrator()
        self._show_saved()
        self.settings_applied.emit()

    def retranslate(self) -> None:
        self._subtitle.setText(self._i18n.t("settings.subtitle"))
        self._sec_general.setText(self._i18n.t("settings.section.general"))
        self._sec_personality.setText(self._i18n.t("settings.section.personality"))
        self._sec_appearance.setText(self._i18n.t("settings.section.appearance"))
        self._routing_check.setText(self._i18n.t("settings.routing"))
        self._strong_label.setText(self._i18n.t("settings.strong_model"))
        self._routing_hint.setText(self._i18n.t("settings.routing_hint"))
        if self._strong_combo.count():
            self._strong_combo.setItemText(0, self._i18n.t("settings.routing_none"))
        self._theme_label.setText(self._i18n.t("settings.theme"))
        self._scale_label.setText(self._i18n.t("settings.ui_scale"))
        self._appearance_hint.setText(self._i18n.t("settings.appearance_hint"))
        for index in range(self._theme_combo.count()):
            self._theme_combo.setItemText(index, self._i18n.t(f"theme.{self._theme_combo.itemData(index)}"))
        self._sec_voice.setText(self._i18n.t("settings.section.voice"))
        self._sec_data.setText(self._i18n.t("data.section"))
        self._backup_btn.setText(self._i18n.t("data.backup"))
        self._restore_btn.setText(self._i18n.t("data.restore"))
        self._logs_btn.setText(self._i18n.t("data.logs"))
        self._data_hint.setText(self._i18n.t("data.hint"))
        self._auto_backup_check.setText(self._i18n.t("settings.auto_backup"))
        self.refresh_backup_status()
        self._stt_label.setText(self._i18n.t("voice.stt_model"))
        self._voice_label.setText(self._i18n.t("voice.voice"))
        self._voice_download_btn.setText(self._i18n.t("voice.download"))
        self._auto_speak_check.setText(self._i18n.t("voice.auto_speak"))
        self._auto_send_check.setText(self._i18n.t("voice.auto_send"))
        self._voice_hint.setText(self._i18n.t("voice.hint"))
        for index, size in enumerate(MODEL_SIZES):
            self._stt_combo.setItemText(index, self._i18n.t(f"voice.stt.{size}"))
        self._refresh_voice_status()
        self._preset_label.setText(self._i18n.t("settings.personality.preset"))
        self._instructions_label.setText(self._i18n.t("settings.personality.instructions"))
        self._instructions_edit.setPlaceholderText(self._i18n.t("settings.personality.instructions_placeholder"))
        self._style_new_btn.setText(self._i18n.t("style.new"))
        self._style_edit_btn.setText(self._i18n.t("style.edit"))
        self._style_delete_btn.setText(self._i18n.t("style.delete"))
        self._fill_presets()
        self._sec_ai.setText(self._i18n.t("settings.section.ai"))
        self._sec_inference.setText(self._i18n.t("settings.section.inference"))

        self._lang_label.setText(self._i18n.t("settings.language"))
        self._lang_hint.setText(self._i18n.t("settings.language_hint"))
        self._auto_scroll_check.setText(self._i18n.t("settings.auto_scroll"))
        self._hotkey_check.setText(self._i18n.t("settings.global_hotkey"))
        self._autostart_check.setText(self._i18n.t("settings.start_with_windows"))
        self._ollama_check.setText(self._i18n.t("settings.auto_start_ollama"))
        self._updates_check.setText(self._i18n.t("settings.check_updates"))
        self._notify_check.setText(self._i18n.t("settings.notify_on_reply"))
        self._reduce_motion_check.setText(self._i18n.t("settings.reduce_motion"))
        self._stage_check.setText(self._i18n.t("settings.mascot_stage"))
        self._keep_ready_check.setText(self._i18n.t("settings.keep_model_ready"))
        self._auto_think_check.setText(self._i18n.t("settings.auto_think"))
        self._coding_label.setText(self._i18n.t("settings.coding_model"))
        self._heavy_label.setText(self._i18n.t("settings.coding_model_heavy"))
        self._auto_coding_check.setText(self._i18n.t("settings.auto_coding"))
        self._project_label.setText(self._i18n.t("settings.project_directory"))
        self._project_web_check.setText(self._i18n.t("settings.project_web_search"))
        self._project_input.setPlaceholderText(self._i18n.t("settings.project_directory_hint"))
        self._encrypt_check.setText(self._i18n.t("settings.encrypt_database"))
        self._perf_label.setText(self._i18n.t("settings.performance"))
        if self._calibration_worker is None:
            self._calibrate_btn.setText(self._i18n.t("settings.calibrate"))
            self._show_calibration_status()

        self._url_label.setText(self._i18n.t("settings.ollama_url"))
        self._model_label.setText(self._i18n.t("settings.model"))
        self._refresh_models_btn.setText(f" {self._i18n.t('settings.refresh_models')}")
        self._test_conn_btn.setText(self._i18n.t("settings.test_connection"))

        self._temp_label.setText(self._i18n.t("settings.temperature"))
        self._ctx_label.setText(self._i18n.t("settings.context_messages"))
        self._enable_memory_check.setText(self._i18n.t("settings.enable_memory"))
        self._recalled_label.setText(self._i18n.t("settings.recalled_memories"))
        self._db_path_label.setText(self._i18n.t("settings.database_path"))
        self._timeout_label.setText(self._i18n.t("settings.timeout"))
        self._window_label.setText(self._i18n.t("settings.context_window"))
        self._window_hint.setText(self._i18n.t("settings.context_window_hint"))
        self._keep_label.setText(self._i18n.t("settings.keep_alive"))
        self._keep_spin.setSuffix(self._i18n.t("settings.minutes_suffix"))

        self._reset_btn.setText(self._i18n.t("settings.reset"))
        self._list_pane.set_title(self._i18n.t("settings.panels"))
        for key, _picture, name in self.PANELS:
            self._panel_buttons[key].set_label(self._i18n.t(name))
            if key == self._panel:
                self._panel_pane.set_title(self._i18n.t(name))
        self._search.setPlaceholderText(self._i18n.t("settings.search_placeholder"))
        self._tools_result_text.setText(self._i18n.t("settings.tools_result"))
        self._tools_result_btn.setText(self._i18n.t("settings.open_tools"))
        self._restart_text.setText(self._i18n.t("settings.restart_notice"))
        self._restart_btn.setText(self._i18n.t("settings.restart_now"))
        self._tools_page.retranslate()
