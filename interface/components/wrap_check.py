"""A checkbox whose text wraps (Qt's QCheckBox keeps its text on one line)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QSizePolicy, QWidget


class WrappingCheckBox(QWidget):
    """Same API the settings page uses from QCheckBox: text, checked, toggled, enabled."""

    toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.box = QCheckBox(self)
        self.box.toggled.connect(self.toggled.emit)
        row.addWidget(self.box, alignment=Qt.AlignmentFlag.AlignTop)
        self.label = QLabel(self)
        self.label.setObjectName("CheckText")
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(self.label, stretch=1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.box.toggle()
        super().mousePressEvent(event)

    def setText(self, text: str) -> None:
        self.label.setText(text)
        self.box.setAccessibleName(text)

    def text(self) -> str:
        return self.label.text()

    def isChecked(self) -> bool:
        return self.box.isChecked()

    def setChecked(self, checked: bool) -> None:
        self.box.setChecked(checked)

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        self.box.setEnabled(enabled)
