"""The user's resins as bottles on a shelf: colour, how much is left, and what a litre costs."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QPushButton, QWidget

from interface.components import bard_art
from interface.components import workshop_art as art
from interface.components.flow_layout import FlowLayout
from interface.components.pane import chrome_font
from interface.styles.theme import FONT_FAMILY, PALETTE, px
from interface.styles.tokens import FONT_SIZE

SHELF = art.BOTTLE_H + 1  # where the board is, in sprite pixels
UNIT = 4


class ResinShelf(QWidget):
    """The wall and the board, all the way across; as many boards as the bottles need."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row = FlowLayout(self, spacing=0)
        self.row.setContentsMargins(px(8), 0, px(8), 0)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        colors = art.NIGHT if QColor(PALETTE["surface"]).lightness() < 128 else art.DAY
        unit, wide = px(UNIT), self.width() // px(UNIT) + 1

        def paint(ink: art.Ink) -> None:
            art.paint_wall(ink, QRect(0, 0, wide, SHELF + 9), colors)
            ink.box(0, SHELF, wide, 1, art.INK)
            ink.box(0, SHELF + 1, wide, 3, colors["shelf"])
            ink.box(0, SHELF + 1, wide, 1, colors["shelf2"])
            ink.box(0, SHELF + 4, wide, 1, art.INK)
            ink.box(0, SHELF + 5, wide, 1, art.INK, 60)

        board = art.picture(wide, SHELF + 9, paint)
        for top in sorted({child.y() for child in self.findChildren(ResinBottle) if child.isVisibleTo(self)}):
            bard_art.blit(painter, board, 0, top + px(4), unit)
        painter.end()


class ResinBottle(QPushButton):
    """One bottle on its stretch of shelf. Without a colour it is the place for a new one."""

    def __init__(
        self, name: str, color: str, level: float | None, notes: list[str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ShelfButton")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._name, self._color, self._level = name, color, level
        self._notes = notes
        self.setAccessibleName(". ".join([name, *(note for note in notes if note)]))
        self.setToolTip(name)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(px(128), px(8 + (art.BOTTLE_H + 9) * UNIT + 3 * 18 + 6))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        colors = art.NIGHT if QColor(PALETTE["surface"]).lightness() < 128 else art.DAY
        unit = px(UNIT)
        wide = self.width() // unit + 1
        x = (wide - art.BOTTLE_W) // 2

        def paint(ink: art.Ink) -> None:
            if self.isChecked() or self.underMouse():
                ink.box(x - 4, 0, art.BOTTLE_W + 8, SHELF, colors["glow"], 130 if self.isChecked() else 70)
            if self._color:
                art.paint_bottle(ink, x, SHELF, self._color, self._level)
            else:  # a plus where the next one will stand
                ink.box(x + 4, SHELF - 16, 6, 14, art.INK)
                ink.box(x, SHELF - 12, 14, 6, art.INK)
                ink.box(x + 5, SHELF - 15, 4, 12, colors["shelf2"])
                ink.box(x + 1, SHELF - 11, 12, 4, colors["shelf2"])

        bard_art.blit(painter, art.picture(wide, SHELF, paint), 0, px(4), unit)
        tag = QRect(px(6), px(4) + (SHELF + 6) * unit, self.width() - px(12), px(3 * 18 + 6))
        painter.fillRect(tag, QColor(PALETTE["check_line" if self.isChecked() or self.hasFocus() else "border_strong"]))
        painter.fillRect(tag.adjusted(1, 1, -1, -1), QColor(PALETTE["check_paper"]))
        line = QRect(tag.left() + 4, tag.top() + px(2), tag.width() - 8, px(20))
        centre = Qt.AlignmentFlag.AlignCenter
        painter.setFont(chrome_font(18))
        painter.setPen(QColor(PALETTE["check_ink"]))
        metrics = painter.fontMetrics()
        painter.drawText(line, centre, metrics.elidedText(self._name, Qt.TextElideMode.ElideRight, line.width()))
        font = QFont()
        font.setFamilies([name.strip(" '\"") for name in FONT_FAMILY.split(",")])  # not the pixel one of the buttons
        font.setPixelSize(px(FONT_SIZE["caption"]))
        painter.setFont(font)
        for number, note in enumerate(self._notes):
            if number == 1 and self._level is not None and self._level < 0.15:
                painter.setPen(QColor(PALETTE["check_red"]))
            shown = painter.fontMetrics().elidedText(note, Qt.TextElideMode.ElideRight, line.width())
            painter.drawText(line.translated(0, px(18) * (number + 1)), centre, shown)
        painter.end()
