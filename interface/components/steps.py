"""The numbered cards of a form: what is asked, a drawing of it, and few fields in sight."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from interface.components import bard_art
from interface.components import workshop_art as art
from interface.components.piece import piece_image
from interface.styles.theme import PALETTE, px


class StepPicture(QWidget):
    """A little scene for the step; that of the piece shows the piece itself once there is a file."""

    GRID = 26

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._picture, self._resin = b"", "grey"
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(self.GRID * max(3, px(3)), self.GRID * max(3, px(3)))

    def show_piece(self, picture: bytes, resin: str) -> None:
        if (picture, resin) != (self._picture, self._resin):
            self._picture, self._resin = picture, resin
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        night = QColor(PALETTE["surface"]).lightness() < 128
        colors = art.NIGHT if night else art.DAY
        unit, side = max(3, px(3)), self.GRID

        def paint(ink: art.Ink) -> None:
            ink.box(0, 0, side, side, art.INK)
            art.paint_wall(ink, QRect(1, 1, side - 2, side - 8), colors)
            ink.box(1, side - 7, side - 2, 6, colors["floor"])
            ink.box(1, side - 7, side - 2, 1, colors["shelf2"])
            foot = side - 4
            if self._kind == "piece" and not self._picture:
                ink.dy = float(foot)
                art.paint_mini(ink, 8, 2, bard_art.COLORS)
            elif self._kind == "work":
                for number, color in enumerate(("#D64A60", "#6D8BFF", "#F2C46B")):
                    ink.framed(3 + number * 5, foot - 4, 3, 4, color)
                    ink.box(3 + number * 5, foot - 4, 3, 1, "#F7F1E1")
                for step in range(13):  # a brush leaning on the wall
                    ink.box(20 - step * 0.45, foot - 17 + step, 2, 1, art.WOOD_L if step < 8 else art.STEEL_L)
                ink.box(13, foot - 4, 3, 4, "#D64A60")
                ink.framed(4, foot - 11, 9, 4, "#E0A43A")
            elif self._kind == "price":
                for column, tall in enumerate((3, 5, 4)):
                    for number in range(tall):
                        left, top = 3 + column * 7, foot - 2 - number * 3
                        ink.framed(left, top, 5, 2, "#E0A43A" if number % 2 else "#F2C46B")
                        ink.box(left, top, 5, 1, "#FFE9A8")

            for x, y, w, h in ((0, 0, side, 1), (0, side - 1, side, 1), (0, 0, 1, side), (side - 1, 0, 1, side)):
                ink.dy = 0.0
                ink.box(x, y, w, h, art.INK)

        bard_art.blit(painter, art.picture(side, side, paint), 0, 0, unit)
        if self._kind == "piece" and self._picture:
            inside = self.rect().adjusted(unit, unit, -unit, -unit)
            cell = max(1, px(1))
            image = piece_image(self._picture, self._resin, inside.height() // cell - 4)
            if image is not None:
                painter.fillRect(inside, QColor(PALETTE["check_tint"]))
                size = QRect(0, 0, image.width() * cell, image.height() * cell)
                size.moveCenter(inside.center())
                painter.drawImage(size, image)
        painter.end()


class StepCard(QFrame):
    """Number and name on a strip; the drawing on the left of what is asked."""

    def __init__(self, number: int, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StepCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        strip = QFrame(self)
        strip.setObjectName("PaneHeader")
        across = QHBoxLayout(strip)
        across.setContentsMargins(8, 4, 12, 4)
        across.setSpacing(8)
        badge = QLabel(str(number), strip)
        badge.setObjectName("StepNumber")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(px(24), px(24))
        across.addWidget(badge)
        self.title = QLabel(strip)
        self.title.setObjectName("SectionTitle")
        across.addWidget(self.title)
        across.addStretch(1)
        outer.addWidget(strip)
        inside = QHBoxLayout()
        inside.setContentsMargins(12, 12, 12, 12)
        inside.setSpacing(16)
        self.picture = StepPicture(kind, self)
        inside.addWidget(self.picture, alignment=Qt.AlignmentFlag.AlignTop)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        inside.addLayout(self.body, stretch=1)
        outer.addLayout(inside)
        outer.addStretch(1)
