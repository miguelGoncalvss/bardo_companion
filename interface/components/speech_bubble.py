"""A speech balloon the mascot uses to say one sentence (overlay inside the main window)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class SpeechBubble(QFrame):
    WIDTH = 300

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("SpeechBubble")
        self.setFixedWidth(self.WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        self._label = QLabel(self)
        self._label.setObjectName("SpeechText")
        self._label.setWordWrap(True)
        layout.addWidget(self._label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def say(self, text: str, anchor: QWidget, seconds: int = 14) -> None:
        """Show ``text`` just above-right of ``anchor`` (e.g. the mascot card)."""
        self._label.setText(text)
        self.adjustSize()
        parent = self.parentWidget()
        assert parent is not None
        corner = anchor.mapTo(parent, QPoint(anchor.width() - 24, 0))
        x = min(corner.x(), parent.width() - self.width() - 12)
        y = max(8, corner.y() - self.height() - 8)
        self.move(x, y)
        self.raise_()
        self.show()
        self._timer.start(seconds * 1000)

    def mousePressEvent(self, event) -> None:
        self.hide()
        super().mousePressEvent(event)
