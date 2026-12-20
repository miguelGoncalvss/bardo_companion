"""Clickable star rating (1–5) for a memory's importance."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget


class StarRating(QWidget):
    valueChanged = Signal(int)

    def __init__(self, value: int = 4, maximum: int = 5, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = value
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._stars: list[QPushButton] = []
        for index in range(1, maximum + 1):
            star = QPushButton(self)
            star.setObjectName("StarButton")
            star.setCursor(Qt.CursorShape.PointingHandCursor)
            star.setFlat(True)
            star.clicked.connect(lambda _c=False, v=index: self.setValue(v))
            row.addWidget(star)
            self._stars.append(star)
        self._paint()

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:
        value = max(1, min(len(self._stars), int(value)))
        changed = value != self._value
        self._value = value
        self._paint()
        if changed:
            self.valueChanged.emit(value)

    def set_tooltips(self, template: str) -> None:
        """``template`` with ``{value}`` and ``{maximum}``, e.g. "Importância {value} de {maximum}"."""
        for index, star in enumerate(self._stars, start=1):
            text = template.format(value=index, maximum=len(self._stars))
            star.setToolTip(text)
            star.setAccessibleName(text)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self.setValue(self._value + 1)
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self.setValue(self._value - 1)
        else:
            super().keyPressEvent(event)

    def _paint(self) -> None:
        for index, star in enumerate(self._stars, start=1):
            star.setText("★" if index <= self._value else "☆")
            star.setProperty("filled", index <= self._value)
            star.style().unpolish(star)
            star.style().polish(star)
