"""Tiny line chart of the last few minutes of a 0–100 metric (CPU, RAM, GPU…)."""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from interface.styles.theme import PALETTE


class Sparkline(QWidget):
    """Keeps ``capacity`` samples; draws a smooth line with a soft fill under it."""

    # Below this many samples (1 min at one sample every 2 s) the line says nothing yet.
    MIN_SAMPLES = 30

    def __init__(self, capacity: int = 150, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._values: deque[float] = deque(maxlen=capacity)
        self._role = "accent"  # a palette role, read when painting (themes can change)
        self.setFixedHeight(34)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def push(self, value: float) -> None:
        self._values.append(max(0.0, min(100.0, value)))
        self.update()

    def set_color(self, role: str) -> None:
        """Colour by palette role ("accent", "warning", "danger")."""
        self._role = role
        self.update()

    @property
    def color(self) -> QColor:
        return QColor(PALETTE.get(self._role, PALETTE["accent"]))

    @property
    def values(self) -> list[float]:
        return list(self._values)

    def paintEvent(self, _event) -> None:
        if len(self._values) < self.MIN_SAMPLES:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        capacity = self._values.maxlen or len(self._values)
        step = w / max(1, capacity - 1)
        start_x = w - step * (len(self._values) - 1)
        points = [QPointF(start_x + i * step, h - 2 - (v / 100.0) * (h - 4)) for i, v in enumerate(self._values)]

        line = QPainterPath(points[0])
        for point in points[1:]:
            line.lineTo(point)
        fill = QPainterPath(line)
        fill.lineTo(points[-1].x(), h)
        fill.lineTo(points[0].x(), h)
        fill.closeSubpath()

        gradient = QLinearGradient(0, 0, 0, h)
        color = self.color
        top = QColor(color)
        top.setAlpha(70)
        bottom = QColor(color)
        bottom.setAlpha(0)
        gradient.setColorAt(0, top)
        gradient.setColorAt(1, bottom)
        painter.fillPath(fill, gradient)
        pen = QPen(color, 1.6)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(line)
