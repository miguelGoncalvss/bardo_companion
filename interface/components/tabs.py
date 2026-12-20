"""Segmented tabs: a row of exclusive buttons that switch a stacked view."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton, QWidget


class SegmentedTabs(QFrame):
    """``set_labels`` once (and on retranslate); ``changed`` emits the new index."""

    changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Segmented")
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(4, 4, 4, 4)
        self._row.setSpacing(4)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.idClicked.connect(self._on_clicked)
        self._buttons: list[QPushButton] = []

    def set_labels(self, labels: list[str]) -> None:
        while len(self._buttons) < len(labels):
            button = QPushButton(self)
            button.setObjectName("SegmentButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self._group.addButton(button, len(self._buttons))
            self._row.addWidget(button)
            self._buttons.append(button)
            if len(self._buttons) == 1:
                button.setChecked(True)
        for button, label in zip(self._buttons, labels, strict=False):
            button.setText(label)

    def current(self) -> int:
        return max(0, self._group.checkedId())

    def set_current(self, index: int, emit: bool = True) -> None:
        if not 0 <= index < len(self._buttons):
            return
        self._buttons[index].setChecked(True)
        if emit:
            self.changed.emit(index)

    def clear_selection(self) -> None:
        """No tab checked (e.g. while search results from every tab are shown)."""
        self._group.setExclusive(False)
        for button in self._buttons:
            button.setChecked(False)
        self._group.setExclusive(True)

    def button(self, index: int) -> QPushButton:
        return self._buttons[index]

    def _on_clicked(self, index: int) -> None:
        self.changed.emit(index)
