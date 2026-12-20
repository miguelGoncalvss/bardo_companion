"""Dialog to create or edit a personality style of your own."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from ai.prompts import clean_style
from interface.styles.theme import px, set_tone
from localization.i18n import TranslationManager


class StyleDialog(QDialog):
    def __init__(self, i18n: TranslationManager, style: dict | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        t = i18n.t
        self._t = t
        self.result_style: dict | None = None
        self.setWindowTitle(t("style.edit_title") if style else t("style.new_title"))
        self.setMinimumWidth(px(520))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self._name = QLineEdit(self)
        self._name.setPlaceholderText(t("style.name_placeholder"))
        self._description = QLineEdit(self)
        self._description.setPlaceholderText(t("style.description_placeholder"))
        self._traits = QPlainTextEdit(self)
        self._traits.setPlaceholderText(t("style.traits_placeholder"))
        self._traits.setMinimumHeight(px(150))
        form.addRow(t("style.name"), self._name)
        form.addRow(t("style.description"), self._description)
        form.addRow(t("style.traits"), self._traits)
        layout.addLayout(form)
        hint = QLabel(t("style.hint"), self)
        hint.setObjectName("SectionHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self._error = QLabel(self)
        self._error.setObjectName("Feedback")
        self._error.setVisible(False)
        layout.addWidget(self._error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        save = buttons.button(QDialogButtonBox.StandardButton.Save)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if save is not None:
            save.setText(t("style.save"))
        if cancel is not None:
            cancel.setText(t("style.cancel"))
        layout.addWidget(buttons)
        if style:
            self._name.setText(style.get("name", ""))
            self._description.setText(style.get("description", ""))
            self._traits.setPlainText("\n".join(style.get("traits", [])))

    def _on_save(self) -> None:
        try:
            self.result_style = clean_style(self._name.text(), self._description.text(), self._traits.toPlainText())
        except ValueError as exc:
            self._error.setText(self._t(f"style.error_{exc}"))
            set_tone(self._error, "danger")
            self._error.setVisible(True)
            return
        self.accept()
