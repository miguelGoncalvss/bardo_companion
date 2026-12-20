"""Loading placeholders shaped like the content that is coming (instead of "0" or "—")."""

from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from interface.motion import reduced_motion
from interface.styles.theme import PALETTE
from interface.styles.tokens import RADIUS


class SkeletonBar(QWidget):
    """A rounded bar that softly pulses while data loads (still with reduced motion)."""

    def __init__(self, height: int = 14, width: int | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(height)
        if width is not None:
            self.setFixedWidth(width)
        else:
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._strength = 1.0
        self._pulse = QPropertyAnimation(self, b"strength", self)
        self._pulse.setDuration(1100)
        self._pulse.setStartValue(1.0)
        self._pulse.setKeyValueAt(0.5, 0.55)
        self._pulse.setEndValue(1.0)
        self._pulse.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._pulse.setLoopCount(-1)

    def _get_strength(self) -> float:
        return self._strength

    def _set_strength(self, value: float) -> None:
        self._strength = value
        self.update()

    strength = Property(float, _get_strength, _set_strength)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not reduced_motion():
            self._pulse.start()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._pulse.stop()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(PALETTE["skeleton"])
        color.setAlphaF(max(0.0, min(1.0, self._strength)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        radius = min(RADIUS["sm"], self.height() / 2)
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
