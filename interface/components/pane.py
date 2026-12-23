"""The windows inside Bardo's window: a striped title, a black outline and a hard shadow.

``Desk`` is the textured background they stand on.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QSizePolicy, QVBoxLayout, QWidget

from interface.styles.theme import CHROME_FONT, PALETTE, px

SHADOW = 3


def chrome_font(size: int = 20) -> QFont:
    """The pixel font of titles, menus and buttons (drawn on whole pixels)."""
    font = QFont(CHROME_FONT)
    font.setPixelSize(px(size))
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


class Desk(QWidget):
    """The desk top behind the panes."""

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(PALETTE["desk"]))
        tile = QPixmap(4, 4)
        tile.fill(Qt.GlobalColor.transparent)
        dots = QPainter(tile)
        dots.fillRect(0, 0, 1, 1, QColor(PALETTE["desk_dot"]))
        dots.fillRect(2, 2, 1, 1, QColor(PALETTE["desk_dot"]))
        dots.end()
        painter.fillRect(self.rect(), QBrush(tile))
        painter.end()


class TitleStrip(QWidget):
    """Stripes with a centred title; a square at the left when the pane can be put away."""

    close_requested = Signal()
    title_clicked = Signal()

    def __init__(self, title: str = "", closable: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._closable = closable
        self._pressed = False
        self.title_enabled = False  # a click on the title does something (renames a chat)
        self.setFixedHeight(px(28))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(title)

    def text(self) -> str:
        return self._title

    def setText(self, title: str) -> None:
        if title != self._title:
            self._title = title
            self.setAccessibleName(title)
            self.update()

    def minimumSizeHint(self) -> QSize:
        return QSize(px(80), px(28))

    def _box(self) -> QRect:
        side = px(13)
        return QRect(px(9), (self.height() - side) // 2, side, side)

    def _title_rect(self) -> QRect:
        metrics = QFontMetrics(chrome_font())
        room = self.width() - 2 * (self._box().right() + px(16))
        width = min(metrics.horizontalAdvance(self._title), max(0, room))
        return QRect((self.width() - width) // 2, 0, width + 1, self.height() - 1)

    def mousePressEvent(self, event) -> None:
        point = event.position().toPoint()
        if self._closable and self._box().adjusted(-6, -6, 6, 6).contains(point):
            self._pressed = True
            self.update()
        elif self.title_enabled and self._title_rect().contains(point):
            self.title_clicked.emit()
        else:
            event.ignore()  # the main window's own strip moves the window

    def mouseReleaseEvent(self, event) -> None:
        if self._pressed:
            self._pressed = False
            self.update()
            if self._box().adjusted(-6, -6, 6, 6).contains(event.position().toPoint()):
                self.close_requested.emit()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        line = QColor(PALETTE["border_strong"])
        painter.fillRect(self.rect(), QColor(PALETTE["bg_app"]))
        painter.fillRect(0, self.height() - 1, self.width(), 1, line)
        text = self._title_rect()
        gap = px(8)
        left = self._box().right() + gap if self._closable else gap
        stripes = QColor(PALETTE["stripe"])
        for number in range(5):
            y = self.height() // 2 - 7 + number * 3
            painter.fillRect(QRect(QPoint(left, y), QPoint(text.left() - gap, y)), stripes)
            painter.fillRect(QRect(QPoint(text.right() + gap, y), QPoint(self.width() - gap, y)), stripes)
        if self._closable:
            painter.fillRect(self._box(), line if self._pressed else QColor(PALETTE["surface"]))
            painter.setPen(line)
            painter.drawRect(self._box().adjusted(0, 0, -1, -1))
        painter.setFont(chrome_font())
        painter.setPen(QColor(PALETTE["text_primary"]))
        shown = painter.fontMetrics().elidedText(self._title, Qt.TextElideMode.ElideRight, text.width())
        painter.drawText(text, Qt.AlignmentFlag.AlignCenter, shown)
        painter.end()


class Pane(QFrame):
    """A window on the desk. Put things in ``body``."""

    def __init__(
        self, title: str = "", closable: bool = False, parent: QWidget | None = None, tone: str = "surface"
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Pane")
        self._tone = tone
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1 + SHADOW, 1 + SHADOW)  # the outline and the shadow
        outer.setSpacing(0)
        self.strip = TitleStrip(title, closable, self)
        outer.addWidget(self.strip)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        outer.addLayout(self.body, stretch=1)

    def set_title(self, title: str) -> None:
        self.strip.setText(title)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        width, height = self.width() - SHADOW, self.height() - SHADOW
        shadow = QColor(*_shadow_colour())
        painter.fillRect(SHADOW, height, width, SHADOW, shadow)
        painter.fillRect(width, SHADOW, SHADOW, height - SHADOW, shadow)
        painter.fillRect(0, 0, width, height, QColor(PALETTE["border_strong"]))
        painter.fillRect(1, 1, width - 2, height - 2, QColor(PALETTE[self._tone]))
        painter.end()


def _shadow_colour() -> tuple[int, int, int, int]:
    return (0, 0, 0, 140) if QColor(PALETTE["surface"]).lightness() < 128 else (21, 21, 28, 90)


class Note(QFrame):
    """A yellow sticky note (what matters today, a question about a memory)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StickyNote")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        width, height = self.width() - SHADOW, self.height() - SHADOW
        shadow = QColor(*_shadow_colour())
        painter.fillRect(SHADOW, height, width, SHADOW, shadow)
        painter.fillRect(width, SHADOW, SHADOW, height - SHADOW, shadow)
        painter.fillRect(0, 0, width, height, QColor(PALETTE["note_line"]))
        painter.fillRect(1, 1, width - 2, height - 2, QColor(PALETTE["note"]))
        painter.end()
