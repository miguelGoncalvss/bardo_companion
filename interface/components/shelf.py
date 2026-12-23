"""One entry of the side menu: a pixel picture with its name underneath."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QPushButton, QWidget

from interface.components.pane import chrome_font
from interface.components.pixel import draw_pixel
from interface.styles.theme import PALETTE, px


class ShelfButton(QPushButton):
    """The page on screen has its name inverted, like a selected icon."""

    def __init__(self, picture: str, parent: QWidget | None = None, icon: int = 32) -> None:
        super().__init__(parent)
        self.setObjectName("ShelfButton")
        self.picture = picture
        self._icon = icon
        self.label = ""
        self.selected = False
        self.compact = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_label(self, label: str) -> None:
        self.label = label
        self.setAccessibleName(label)
        self.setToolTip(label if self.compact else "")
        self.updateGeometry()
        self.update()

    def set_selected(self, selected: bool) -> None:
        self.selected = selected
        self.update()

    def set_compact(self, compact: bool) -> None:
        self.compact = compact
        self.set_label(self.label)

    def sizeHint(self) -> QSize:
        text = 0 if self.compact else px(28)
        return QSize(px(44 if self.compact else 112), px(self._icon) + px(12) + text)

    def minimumSizeHint(self) -> QSize:
        return QSize(px(40), self.sizeHint().height())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        icon = px(self._icon)
        if self.compact and self.selected:
            painter.fillRect(self.rect(), QColor(PALETTE["accent_fill"]))
        elif self.underMouse() or self.isDown():
            painter.fillRect(self.rect(), QColor(PALETTE["surface_hover"]))
        painter.setOpacity(1.0 if self.isEnabled() else 0.4)
        draw_pixel(painter, self.picture, (self.width() - icon) // 2, px(6), icon)
        if not self.compact:
            painter.setFont(chrome_font(18))
            metrics = painter.fontMetrics()
            text = metrics.elidedText(self.label, Qt.TextElideMode.ElideRight, self.width() - 8)
            width = metrics.horizontalAdvance(text) + px(10)
            box = QRect((self.width() - width) // 2, icon + px(10), width, px(22))
            if self.selected:
                painter.fillRect(box, QColor(PALETTE["accent_fill"]))
            painter.setPen(QColor(PALETTE["on_accent" if self.selected else "text_primary"]))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        if self.hasFocus():
            painter.setPen(QColor(PALETTE["accent"]))
            painter.drawRect(self.rect().adjusted(1, 1, -2, -2))
        painter.end()

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)
