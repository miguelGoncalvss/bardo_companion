"""What to charge for a print, written on the same guest check as the orders."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QWidget

from interface.components.guest_check import paint_slip, paint_tray, script, write
from interface.components.pane import chrome_font
from interface.components.piece import paint_photo
from interface.styles.theme import PALETTE, px
from interface.styles.tokens import FONT_SIZE
from localization.i18n import TranslationManager


class BillCheck(QWidget):
    TRAY = 16
    HEAD, CELLS, ROW, COST, TOTAL, NOTES, TEAR = 62, 50, 26, 34, 58, 48, 6
    LINES = 10  # always as many: the paper does not change size while the numbers change
    BUTTON, GAP = 34, 10

    def __init__(self, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self._cells = ("", "", "")
        self._rows: list[tuple[str, str, float]] = []
        self._cost = ""
        self._photo = (b"", "grey")
        self.price = QLabel(self)
        self.price.setObjectName("CheckPrice")
        self.price.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.details = QLabel(self)
        self.details.setObjectName("CheckDetails")
        self.details.setWordWrap(True)
        self.details.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.example = QPushButton(self)
        self.example.setObjectName("CheckLink")
        self.to_board = QPushButton(self)
        self.to_board.setObjectName("PrimaryButton")
        self.copy = QPushButton(self)
        self.copy.setObjectName("SecondaryButton")
        for button in (self.example, self.to_board, self.copy):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self._paper(400).bottom() + 1 + px(3 * self.GAP + 2 * self.BUTTON + 4))

    def set_bill(self, cells: tuple[str, str, str], rows: list[tuple[str, str, float]], cost: str) -> None:
        """Piece, client and resin; then (what, amount, share of the cost) for each line."""
        self._cells, self._rows, self._cost = cells, rows, cost
        self.setAccessibleName("; ".join([*(f"{name}: {amount}" for name, amount, _share in rows), cost]))
        self.update()

    def set_photo(self, picture: bytes, resin: str) -> None:
        if (picture, resin) != self._photo:
            self._photo = (picture, resin)
            self._lay_out()
            self.update()

    def rows(self) -> list[tuple[str, str, float]]:
        return list(self._rows)

    # ----- where things are ------------------------------------------------------------------

    def _paper(self, width: int | None = None) -> QRect:
        tall = self.HEAD + self.CELLS + self.ROW * self.LINES + self.COST + self.TOTAL + self.NOTES + self.TEAR
        side = px(self.TRAY)
        return QRect(side, side, (self.width() if width is None else width) - 2 * side, px(tall))

    def _table(self) -> QRect:
        paper = self._paper()
        top = paper.top() + px(self.HEAD + self.CELLS)
        return QRect(paper.left() + px(12), top, paper.width() - px(24), px(self.ROW * self.LINES + self.COST))

    def sizeHint(self) -> QSize:
        return QSize(px(380), self.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(px(290), self.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._lay_out()

    def _photo_place(self) -> QRect:
        """At the bottom left of the paper, clipped over the total."""
        table, side = self._table(), px(94)
        return QRect(table.left(), table.bottom() + 1 + px(8), side, side)

    def _lay_out(self) -> None:
        table, paper = self._table(), self._paper()
        beside = px(104) if self._photo[0] else 0
        top = table.bottom() + 1
        self.price.setGeometry(table.left() + px(70), top + px(4), table.width() - px(70), px(self.TOTAL) - px(6))
        self.details.setGeometry(
            table.left() + beside, top + px(self.TOTAL), table.width() - beside, px(self.NOTES) - px(6)
        )
        button = px(self.BUTTON)
        y = paper.bottom() + 1 + px(self.GAP + 2)
        for one in (self.to_board, self.copy):
            one.setGeometry(paper.left(), y, paper.width(), button)
            y += button + px(self.GAP)
        self.place_link()

    def place_link(self) -> None:
        """Right after the name of the check, where the date would be."""
        size = self.example.sizeHint()
        table = self._table()
        room = table.width()
        self.example.setGeometry(
            table.left(),
            self._paper().top() + px(self.HEAD) - size.height() - 1,
            min(room, size.width()),
            size.height(),
        )

    # ----- painting ------------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        paint_tray(painter, self.rect())
        self._paint_paper(painter)
        painter.end()

    def _paint_paper(self, painter: QPainter) -> None:
        t, paper, table = self._i18n.t, self._paper(), self._table()
        blue, ink, red = (PALETTE[name] for name in ("check_line", "check_ink", "check_red"))
        line = QColor(blue)
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        paint_slip(painter, paper, px(self.TEAR))

        heading = script(t("workshop.check.quote"), blue, 16)
        painter.drawPixmap(table.left() - px(2), paper.top() + px(4), heading)
        stamp = QRect(table.right() - px(110), paper.top() + px(8), px(110), px(34))
        painter.setFont(chrome_font(FONT_SIZE["title"]))
        painter.setPen(QColor(red))
        painter.drawText(stamp, right, f"{date.today():%d/%m/%y}")

        # Piece, client, resin.
        top = paper.top() + px(self.HEAD)
        painter.fillRect(table.left(), top, table.width(), 2, line)
        labels = ("workshop.field.title", "workshop.field.client", "workshop.field.resin")
        for number, (label, value) in enumerate(zip(labels, self._cells, strict=True)):
            third = table.width() / 3
            cell = QRect(round(table.left() + third * number), top, round(third), px(self.CELLS))
            if number:
                painter.fillRect(cell.left(), top, 1, cell.height(), line)
            inside = cell.adjusted(px(6), px(4), -px(4), 0)
            write(
                painter,
                self.font(),
                QRect(inside.topLeft(), QSize(inside.width(), px(18))),
                left,
                t(label).upper(),
                blue,
            )
            low = QRect(inside.left(), inside.top() + px(20), inside.width(), px(20))
            write(painter, self.font(), low, left, value, ink, "body")

        # The lines: behind each, how much it weighs in the cost.
        painter.fillRect(table, QColor(PALETTE["check_tint"]))
        painter.fillRect(table.left(), table.top(), table.width(), 2, line)
        weight = QColor(blue)
        weight.setAlpha(45)
        column = table.right() + 1 - px(104)
        for number in range(self.LINES):
            row = QRect(table.left(), table.top() + number * px(self.ROW), table.width(), px(self.ROW))
            if number < len(self._rows):
                what, amount, share = self._rows[number]
                painter.fillRect(row.left(), row.top() + 2, round(row.width() * share), row.height() - 3, weight)
                name = QRect(row.left() + px(8), row.top(), column - row.left() - px(12), row.height())
                write(painter, self.font(), name, left, what, ink, "body")
                write(painter, self.font(), row.adjusted(0, 0, -px(8), 0), right, amount, ink, "body")
            painter.fillRect(row.left(), row.bottom() + 1, row.width(), 1, line)
        painter.fillRect(column, table.top(), 2, px(self.ROW * self.LINES), line)
        cost = QRect(table.left(), table.bottom() + 1 - px(self.COST), table.width(), px(self.COST))
        write(painter, self.font(), cost.adjusted(0, 0, -px(8), 0), right, self._cost, ink, "body")
        painter.fillRect(table.left(), table.bottom(), table.width(), 2, line)
        picture, resin = self._photo
        shown = paint_photo(
            painter, self._photo_place(), picture, resin, PALETTE["check_paper"], PALETTE["check_tint"], blue
        )
        total = QRect(table.left() + (px(104) if shown else 0), self.price.y(), px(70), self.price.height())
        write(painter, self.font(), total, left, t("workshop.check.total").upper(), blue)

    def slip(self) -> tuple[QPixmap, QRect]:
        """The paper alone, and where it is on the screen: to take it to the board."""
        paper = self._paper()
        return self.grab(paper), QRect(self.mapToGlobal(paper.topLeft()), paper.size())
