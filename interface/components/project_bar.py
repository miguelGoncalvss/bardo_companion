"""Strip above the composer while BardoCode works in a project folder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from interface.components.icons import icon_size, make_icon
from interface.styles.theme import PALETTE
from localization.i18n import TranslationManager


class ProjectBar(QFrame):
    open_requested = Signal()
    undo_requested = Signal()
    leave_requested = Signal()

    def __init__(self, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self.setObjectName("SuggestionBar")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 4, 4, 4)
        row.setSpacing(4)
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)  # a folder name is not markup
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.label, stretch=1)
        self.open_button = self._button("code", self.open_requested)
        self.undo_button = self._button("undo", self.undo_requested)
        self.leave_button = self._button("close", self.leave_requested)
        for button in (self.open_button, self.undo_button, self.leave_button):
            row.addWidget(button)
        self.hide()

    def _button(self, icon: str, signal) -> QPushButton:
        button = QPushButton(self)
        button.setObjectName("IconButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIcon(make_icon(icon, PALETTE["text_secondary"], 15))
        button.setIconSize(icon_size(15))
        button.setFixedSize(28, 28)
        button.clicked.connect(signal.emit)
        return button

    def _retitle(self) -> None:
        for button, key in (
            (self.open_button, "project.open_vscode"),
            (self.undo_button, "project.undo"),
            (self.leave_button, "project.leave"),
        ):
            button.setToolTip(self._i18n.t(key))
            button.setAccessibleName(self._i18n.t(key))

    def show_project(self, root: Path, changed: int, can_undo: bool, busy: bool) -> None:
        self._retitle()
        text = self._i18n.t("project.bar", name=root.name)
        if can_undo and changed:
            text += " · " + self._i18n.t("project.changed", count=changed)
        self.label.setText(text)
        self.label.setToolTip(str(root))
        self.open_button.setEnabled(True)
        self.undo_button.setVisible(can_undo)
        self.set_busy(busy)
        self.show()

    def show_missing(self, root: Path) -> None:
        """The folder was moved or deleted since: BardoCode is off until another is chosen."""
        self._retitle()
        self.label.setText(self._i18n.t("project.missing", name=root.name))
        self.label.setToolTip(str(root))
        self.open_button.setEnabled(False)
        self.undo_button.setVisible(False)
        self.leave_button.setEnabled(True)
        self.show()

    def set_busy(self, busy: bool) -> None:
        self.undo_button.setEnabled(not busy)
        self.leave_button.setEnabled(not busy)
