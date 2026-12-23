"""Pixel-art icons: small pictures that keep hard edges at any size and on any screen."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from interface.styles import theme

_FOLDER = Path(__file__).resolve().parents[1] / "styles" / "assets" / "pixel"
_INK = (21, 21, 21)


@lru_cache(maxsize=96)
def _image(name: str, dark: bool) -> QImage:
    """The drawing as stored; at night its black outline becomes the light line colour."""
    image = QImage(str(_FOLDER / f"{name}.png")).convertToFormat(QImage.Format.Format_ARGB32)
    if dark:
        line = QColor(theme.DARK_PALETTE["border_strong"]).rgba()
        for y in range(image.height()):
            for x in range(image.width()):
                color = image.pixelColor(x, y)
                if color.alpha() and (color.red(), color.green(), color.blue()) == _INK:
                    image.setPixel(x, y, line)
    return image


def draw_pixel(painter: QPainter, name: str, x: float, y: float, size: float) -> None:
    """Draw icon ``name`` in a ``size`` square. Between whole scales it is enlarged with hard
    pixels first and then reduced, so no pixel looks fatter than its neighbours."""
    image = _image(name, theme.CURRENT_THEME == "dark")
    if image.isNull():
        return
    device = size * painter.device().devicePixelRatioF() / image.width()
    whole = abs(device - round(device)) < 0.02 and device >= 1
    if not whole:
        zoom = max(2, math.ceil(device))
        image = image.scaled(image.width() * zoom, image.height() * zoom)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not whole)
    painter.drawImage(QRect(round(x), round(y), round(size), round(size)), image)
    painter.restore()


class _PixelEngine(QIconEngine):
    def __init__(self, name: str) -> None:
        super().__init__()
        self._name = name

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        if mode == QIcon.Mode.Disabled:
            painter.setOpacity(0.4)
        side = min(rect.width(), rect.height())
        draw_pixel(painter, self._name, rect.x() + (rect.width() - side) / 2, rect.y(), side)

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, QRect(0, 0, size.width(), size.height()), mode, state)
        painter.end()
        return pixmap

    def clone(self) -> QIconEngine:
        return _PixelEngine(self._name)


def pixel_icon(name: str) -> QIcon:
    """A QIcon that follows the theme (``ic-…`` are 32 px drawings, ``sm-…`` 16 px)."""
    return QIcon(_PixelEngine(name))


class PixelIcon(QWidget):
    """One icon on its own."""

    def __init__(self, name: str, size: int = 32, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._name = name
        self.setFixedSize(size, size)

    def set_name(self, name: str) -> None:
        self._name = name
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        draw_pixel(painter, self._name, 0, 0, self.width())
        painter.end()
