"""Settings page for language selection, Ollama configuration, and inference controls."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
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
from core.backup import create_backup, inspect_backup, stage_restore
from core.orchestrator import BardoOrchestrator
from interface.components.icons import icon_size, make_icon
from interface.components.layout import PageHeader, card, scroll_page, section_title
from interface.log_viewer import LogViewerDialog
from interface.style_dialog import StyleDialog
from interface.styles.theme import PALETTE, UI_SCALES, px, set_tone
from interface.workers import VoiceDownloadWorker
from voice.stt import MODEL_SIZES, stt_available
from voice.tts import TextToSpeech, tts_available


class SettingsPage(QWidget):
    """Configures Bardo's language, Ollama endpoint, active model, and inference options."""

    settings_applied = Signal()
    refresh_connection_requested = Signal()
    restart_requested = Signal()  # a restore was staged: the app must restart to apply it

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n

        layout = scroll_page(self, max_width=px(780))

        self._header = PageHeader(self)
        self._title = self._header.title
        self._subtitle = self._header.subtitle
        layout.addWidget(self._header)

        # General & Language section
        self._sec_general = section_title(self, layout, spacing_before=12)

        general_card = QFrame(self)
        general_card.setObjectName("Card")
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

        self._auto_scroll_check = QCheckBox(general_card)
        general_form.addRow("", self._auto_scroll_check)
        self._hotkey_check = QCheckBox(general_card)
        general_form.addRow("", self._hotkey_check)
        self._notify_check = QCheckBox(general_card)
        general_form.addRow("", self._notify_check)
        layout.addWidget(general_card)

        # Appearance section (applies on restart: colours and sizes are baked into widgets)
        self._sec_appearance = section_title(self, layout)
        appearance_card = QFrame(self)
        appearance_card.setObjectName("Card")
        appearance_form = self._make_form(appearance_card)
        self._theme_label = QLabel(appearance_card)
        self._theme_combo = QComboBox(appearance_card)
        for theme in ("dark", "light"):
            self._theme_combo.addItem(theme, userData=theme)
        appearance_form.addRow(self._theme_label, self._theme_combo)
        self._scale_label = QLabel(appearance_card)
        self._scale_combo = QComboBox(appearance_card)
        for scale in UI_SCALES:
            self._scale_combo.addItem(f"{round(scale * 100)}%", userData=scale)
        appearance_form.addRow(self._scale_label, self._scale_combo)
        self._appearance_hint = QLabel(appearance_card)
        self._appearance_hint.setObjectName("SectionHint")
        self._appearance_hint.setWordWrap(True)
        appearance_form.addRow("", self._appearance_hint)
        layout.addWidget(appearance_card)

        # Personality section
        self._sec_personality = section_title(self, layout)
        personality_card = QFrame(self)
        personality_card.setObjectName("Card")
        personality_form = self._make_form(personality_card)
        self._preset_label = QLabel(personality_card)
        self._preset_combo = QComboBox(personality_card)
        self._preset_combo.setMinimumWidth(px(220))
        self._preset_combo.currentIndexChanged.connect(self._update_preset_hint)
        preset_row = QHBoxLayout()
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
        preset_row.addStretch(1)
        personality_form.addRow(self._preset_label, preset_row)
        self._preset_hint = QLabel(personality_card)
        self._preset_hint.setObjectName("SectionHint")
        self._preset_hint.setWordWrap(True)
        personality_form.addRow("", self._preset_hint)
        self._instructions_label = QLabel(personality_card)
        self._instructions_edit = QPlainTextEdit(personality_card)
        self._instructions_edit.setFixedHeight(px(84))
        personality_form.addRow(self._instructions_label, self._instructions_edit)
        layout.addWidget(personality_card)

        # Voice section
        self._sec_voice = section_title(self, layout)
        voice_card = QFrame(self)
        voice_card.setObjectName("Card")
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
        voice_row.addWidget(self._voice_status, stretch=1)
        self._voice_download_btn = QPushButton(voice_card)
        self._voice_download_btn.setObjectName("SecondaryButton")
        self._voice_download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._voice_download_btn.clicked.connect(self._on_download_voice)
        voice_row.addWidget(self._voice_download_btn)
        voice_form.addRow(self._voice_label, voice_row)
        self._auto_speak_check = QCheckBox(voice_card)
        voice_form.addRow("", self._auto_speak_check)
        self._auto_send_check = QCheckBox(voice_card)
        voice_form.addRow("", self._auto_send_check)
        self._voice_hint = QLabel(voice_card)
        self._voice_hint.setObjectName("SectionHint")
        self._voice_hint.setWordWrap(True)
        voice_form.addRow("", self._voice_hint)
        voice_card.setVisible(stt_available() or tts_available())
        self._voice_worker: VoiceDownloadWorker | None = None
        layout.addWidget(voice_card)

        # Data section: backup / restore / logs
        self._sec_data = section_title(self, layout)
        data_card, data_layout = card(self)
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
        self._logs_btn.clicked.connect(self._on_show_logs)
        for button in (self._backup_btn, self._restore_btn, self._logs_btn):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            data_buttons.addWidget(button)
        data_buttons.addStretch(1)
        data_layout.addLayout(data_buttons)
        self._data_feedback = QLabel(data_card)
        self._data_feedback.setObjectName("Feedback")
        self._data_feedback.setWordWrap(True)
        self._data_feedback.setVisible(False)
        data_layout.addWidget(self._data_feedback)
        self._data_hint = QLabel(data_card)
        self._data_hint.setObjectName("SectionHint")
        self._data_hint.setWordWrap(True)
        data_layout.addWidget(self._data_hint)
        layout.addWidget(data_card)

        # AI Engine section
        self._sec_ai = section_title(self, layout)

        ai_card = QFrame(self)
        ai_card.setObjectName("Card")
        ai_form = self._make_form(ai_card)

        self._url_label = QLabel(ai_card)
        self._url_input = QLineEdit(ai_card)
        ai_form.addRow(self._url_label, self._url_input)

        self._model_label = QLabel(ai_card)
        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        self._model_combo = QComboBox(ai_card)
        self._model_combo.setEditable(True)
        model_row.addWidget(self._model_combo, stretch=1)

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
        ai_form.addRow(self._model_label, model_row)

        # Model routing: hard messages to a stronger model.
        self._routing_check = QCheckBox(ai_card)
        ai_form.addRow("", self._routing_check)
        self._strong_label = QLabel(ai_card)
        self._strong_combo = QComboBox(ai_card)
        self._strong_combo.setMinimumWidth(220)
        ai_form.addRow(self._strong_label, self._strong_combo)
        self._routing_hint = QLabel(ai_card)
        self._routing_hint.setObjectName("SectionHint")
        self._routing_hint.setWordWrap(True)
        ai_form.addRow("", self._routing_hint)
        self._routing_check.toggled.connect(self._strong_combo.setEnabled)

        self._conn_feedback = QLabel("", ai_card)
        self._conn_feedback.setObjectName("Feedback")
        self._conn_feedback.setWordWrap(True)
        self._conn_feedback.setVisible(False)
        ai_form.addRow("", self._conn_feedback)
        layout.addWidget(ai_card)

        # Inference parameters section
        self._sec_inference = section_title(self, layout)

        inf_card = QFrame(self)
        inf_card.setObjectName("Card")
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

        self._enable_memory_check = QCheckBox(inf_card)
        inf_form.addRow("", self._enable_memory_check)

        self._recalled_label = QLabel(inf_card)
        self._recalled_spin = QSpinBox(inf_card)
        self._recalled_spin.setRange(0, 30)
        inf_form.addRow(self._recalled_label, self._recalled_spin)

        self._db_path_label = QLabel(inf_card)
        self._db_path_input = QLineEdit(inf_card)
        inf_form.addRow(self._db_path_label, self._db_path_input)

        self._timeout_label = QLabel(inf_card)
        self._timeout_spin = QSpinBox(inf_card)
        self._timeout_spin.setRange(5, 600)
        inf_form.addRow(self._timeout_label, self._timeout_spin)

        self._window_label = QLabel(inf_card)
        self._window_combo = QComboBox(inf_card)
        for tokens in (4096, 8192, 16384, 32768):
            self._window_combo.addItem(f"{tokens:,}".replace(",", "."), userData=tokens)
        inf_form.addRow(self._window_label, self._window_combo)
        self._window_hint = QLabel(inf_card)
        self._window_hint.setObjectName("SectionHint")
        self._window_hint.setWordWrap(True)
        inf_form.addRow("", self._window_hint)

        self._keep_label = QLabel(inf_card)
        self._keep_spin = QSpinBox(inf_card)
        self._keep_spin.setRange(0, 1440)
        inf_form.addRow(self._keep_label, self._keep_spin)
        layout.addWidget(inf_card)

        # Action row
        layout.addSpacing(12)
        actions = QHBoxLayout()
        actions.setSpacing(12)

        self._save_btn = QPushButton(self)
        self._save_btn.setObjectName("PrimaryButton")
        self._save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_btn.clicked.connect(self._save_settings)
        actions.addWidget(self._save_btn)

        self._reset_btn = QPushButton(self)
        self._reset_btn.setObjectName("GhostButton")
        self._reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset_btn.clicked.connect(self._reset_defaults)
        actions.addWidget(self._reset_btn)

        self._save_feedback = QLabel("", self)
        self._save_feedback.setObjectName("Feedback")
        actions.addWidget(self._save_feedback)
        actions.addStretch(1)
        layout.addLayout(actions)

        layout.addStretch(1)

        for spin in (self._temp_spin, self._ctx_spin, self._recalled_spin, self._timeout_spin, self._keep_spin):
            spin.setFixedWidth(130)
        self._forms = [general_form, appearance_form, personality_form, voice_form, ai_form, inf_form]
        self._field_labels = [
            self._lang_label,
            self._url_label,
            self._model_label,
            self._temp_label,
            self._ctx_label,
            self._recalled_label,
            self._db_path_label,
            self._timeout_label,
            self._window_label,
            self._keep_label,
            self._preset_label,
            self._instructions_label,
            self._stt_label,
            self._voice_label,
            self._theme_label,
            self._scale_label,
            self._strong_label,
        ]
        self._stacked_forms: bool | None = None
        for label in self._field_labels:
            label.setObjectName("FieldLabel")
            label.setMinimumWidth(px(200))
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
        self._lang_combo.setMinimumWidth(260)

        self.load_from_orchestrator()
        self.retranslate()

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

    def _on_show_logs(self) -> None:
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
        reply = QMessageBox.question(
            self,
            self._i18n.t("style.delete_title"),
            self._i18n.t("style.delete_body", name=style["name"]),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._orchestrator.delete_custom_style(style["name"])
            self._fill_presets(self._orchestrator.settings.personality_preset)

    # Below this page width labels move above their fields.
    STACK_FORMS_BELOW = 860

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        stacked = self.width() < px(self.STACK_FORMS_BELOW)
        if stacked == self._stacked_forms:
            return
        self._stacked_forms = stacked
        policy = QFormLayout.RowWrapPolicy.WrapAllRows if stacked else QFormLayout.RowWrapPolicy.DontWrapRows
        for form in self._forms:
            form.setRowWrapPolicy(policy)
            form.setVerticalSpacing(10 if stacked else 14)
        for label in self._field_labels:
            label.setMinimumWidth(0 if stacked else px(200))

    @staticmethod
    def _make_form(card_widget: QFrame) -> QFormLayout:
        form = QFormLayout(card_widget)
        form.setContentsMargins(20, 20, 20, 20)
        form.setHorizontalSpacing(28)
        form.setVerticalSpacing(16)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        return form

    def load_from_orchestrator(self) -> None:
        settings = self._orchestrator.settings
        lang_idx = self._lang_combo.findData(settings.language)
        if lang_idx >= 0:
            self._lang_combo.setCurrentIndex(lang_idx)

        self._auto_scroll_check.setChecked(settings.auto_scroll)
        self._stt_combo.setCurrentIndex(max(0, self._stt_combo.findData(settings.stt_model)))
        self._auto_speak_check.setChecked(settings.auto_speak_replies)
        self._auto_send_check.setChecked(settings.auto_send_dictation)
        self._hotkey_check.setChecked(settings.global_hotkey_enabled)
        self._theme_combo.setCurrentIndex(max(0, self._theme_combo.findData(settings.theme)))
        scale_index = min(range(len(UI_SCALES)), key=lambda i: abs(UI_SCALES[i] - settings.ui_scale))
        self._scale_combo.setCurrentIndex(scale_index)
        self._notify_check.setChecked(settings.notify_on_reply)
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
                        theme=self._theme_combo.currentData() or "dark",
                        model_routing=self._routing_check.isChecked(),
                        strong_model=str(self._strong_combo.currentData() or ""),
                        ui_scale=float(self._scale_combo.currentData() or 1.0),
                        notify_on_reply=self._notify_check.isChecked(),
                        personality_preset=self._preset_combo.currentData() or "balanced",
                        personality_instructions=self._instructions_edit.toPlainText().strip()[:1500],
                    ),
                }
            )
        except Exception as exc:
            set_tone(self._save_feedback, "danger")
            self._save_feedback.setText(str(exc))
            return

        old = self._orchestrator.settings
        appearance_changed = (old.theme, old.ui_scale) != (new_settings.theme, new_settings.ui_scale)
        self._orchestrator.apply_settings(new_settings)
        set_tone(self._save_feedback, "success")
        self._save_feedback.setText(self._i18n.t("settings.saved_feedback"))
        self.settings_applied.emit()
        if appearance_changed:
            reply = QMessageBox.question(
                self,
                self._i18n.t("settings.appearance_restart_title"),
                self._i18n.t("settings.appearance_restart_body"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.restart_requested.emit()

    def _reset_defaults(self) -> None:
        defaults = AppSettings()
        self._orchestrator.apply_settings(defaults)
        self.load_from_orchestrator()
        set_tone(self._save_feedback, "success")
        self._save_feedback.setText(self._i18n.t("settings.saved_feedback"))
        self.settings_applied.emit()

    def retranslate(self) -> None:
        self._title.setText(self._i18n.t("settings.title"))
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
        for index, theme in enumerate(("dark", "light")):
            self._theme_combo.setItemText(index, self._i18n.t(f"settings.theme.{theme}"))
        self._sec_voice.setText(self._i18n.t("settings.section.voice"))
        self._sec_data.setText(self._i18n.t("data.section"))
        self._backup_btn.setText(self._i18n.t("data.backup"))
        self._restore_btn.setText(self._i18n.t("data.restore"))
        self._logs_btn.setText(self._i18n.t("data.logs"))
        self._data_hint.setText(self._i18n.t("data.hint"))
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
        self._notify_check.setText(self._i18n.t("settings.notify_on_reply"))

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

        self._save_btn.setText(self._i18n.t("settings.save"))
        self._reset_btn.setText(self._i18n.t("settings.reset"))
