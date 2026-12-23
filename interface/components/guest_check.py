"""A job written on a diner's guest check: blue rules, a stamped number, the total at the bottom.

Everything is written straight on the lines, as a waiter would. The script lettering is a
real handwriting font drawn small and without smoothing, then enlarged: pixel cursive.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QEasingCurve, QPoint, QPropertyAnimation, QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPixmap, QValidator
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QLineEdit,
    QPushButton,
    QWidget,
)

from core.workshop import PrintJob, duration, money
from interface.components.pane import chrome_font
from interface.motion import reduced_motion
from interface.styles.theme import PALETTE, px
from interface.styles.tokens import FONT_SIZE
from localization.i18n import TranslationManager

_DURATION = re.compile(r"^\s*(?:(\d+)\s*[h:])?\s*(?:(\d+)\s*(?:min|m)?)?\s*$", re.IGNORECASE)
_HOURS = re.compile(r"^\s*(\d+[.,]\d+)\s*h\s*$", re.IGNORECASE)  # 6,5h


def script(text: str, color: str, size: int = 15, factor: int = 0) -> QPixmap:
    """``text`` in pixel handwriting, each of its pixels two units wide."""
    font = QFont()
    font.setFamilies(["Segoe Script", "Brush Script MT", "Comic Sans MS"])
    font.setPixelSize(size)
    font.setBold(True)
    font.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
    metrics = QFontMetrics(font)
    image = QImage(metrics.horizontalAdvance(text) + 8, metrics.height() + 2, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setFont(font)
    painter.setPen(QColor(color))
    painter.drawText(2, metrics.ascent() + 1, text)
    painter.end()
    factor = factor or max(1, px(2))
    return QPixmap.fromImage(image.scaled(image.width() * factor, image.height() * factor))


def paint_tray(painter: QPainter, whole: QRect) -> None:
    """The red tray the bill comes on."""
    step = px(4)

    def stepped(area: QRect, color: str) -> None:
        shade = QColor(PALETTE[color])
        painter.fillRect(area.adjusted(2 * step, 0, -2 * step, 0), shade)
        painter.fillRect(area.adjusted(step, step, -step, -step), shade)
        painter.fillRect(area.adjusted(0, 2 * step, 0, -2 * step), shade)

    stepped(whole, "check_edge")
    stepped(whole.adjusted(2, 2, -2, -2), "check_tray")
    shine = QColor(PALETTE["check_shine"])
    painter.fillRect(3 * step, px(6), whole.width() - 6 * step, 2, shine)
    painter.fillRect(px(6), 3 * step, 2, whole.height() // 3, shine)


def paint_slip(painter: QPainter, paper: QRect, tooth: int) -> None:
    """The paper, torn off the pad along its teeth."""
    body = paper.adjusted(0, 0, 0, -tooth)
    painter.fillRect(body.translated(px(4), px(4)), QColor(0, 0, 0, 90))
    color = QColor(PALETTE["check_paper"])
    painter.fillRect(body, color)
    half = tooth // 2
    for x in range(paper.left(), paper.right() + 1, tooth * 2):
        painter.fillRect(x, body.bottom() + 1, min(tooth, paper.right() + 1 - x), half, color)
        painter.fillRect(x + half // 2, body.bottom() + 1 + half, half, half, color)


def write(
    painter: QPainter, base: QFont, where: QRect, how: Qt.AlignmentFlag, text: str, color: str, size: str = "caption"
) -> None:
    font = QFont(base)
    font.setPixelSize(px(FONT_SIZE[size]))
    painter.setFont(font)
    painter.setPen(QColor(color))
    shown = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, where.width())
    painter.drawText(where, how, shown)


class DurationBox(QDoubleSpinBox):
    """Minutes, written "4h30"."""

    def textFromValue(self, value: float) -> str:
        return duration(value)

    def valueFromText(self, text: str) -> float:
        decimal = _HOURS.match(text)
        if decimal is not None:
            return round(float(decimal[1].replace(",", ".")) * 60)
        found = _DURATION.match(text)
        if found is None or not (found[1] or found[2]):
            return self.value()
        return float(int(found[1] or 0) * 60 + int(found[2] or 0))

    def validate(self, text: str, position: int) -> tuple[QValidator.State, str, int]:
        found = _DURATION.match(text)
        good = _HOURS.match(text) is not None or (found is not None and bool(found[1] or found[2]))
        fits = good and self.valueFromText(text) <= self.maximum()
        state = QValidator.State.Acceptable if fits else QValidator.State.Intermediate
        return state, text, position


class GuestCheck(QDialog):
    """Edit a job. ``changes`` gives what to keep once it is accepted."""

    TRAY = 20  # the tray showing around the paper
    PAPER = 440
    HEAD, CELLS, NAMES, ROW, TOTAL, TEAR = 76, 60, 26, 36, 68, 6
    ROWS = 6
    BUTTONS = 64
    QTY, VALUE = 56, 136  # widths of the side columns

    def __init__(
        self, i18n: TranslationManager, job: PrintJob, parent: QWidget | None = None, resin: str = "grey"
    ) -> None:
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setObjectName("GuestCheck")
        self._i18n, self._job, self._resin = i18n, job, resin
        self._held: QPoint | None = None
        t = i18n.t
        self.setWindowTitle(t("workshop.edit"))
        tall = self.HEAD + self.CELLS + self.NAMES + self.ROW * self.ROWS + self.TOTAL + self.TEAR
        self._paper = QRect(px(self.TRAY), px(self.TRAY), px(self.PAPER), px(tall))
        self.setFixedSize(self._paper.width() + 2 * px(self.TRAY), self._paper.bottom() + 1 + px(self.BUTTONS))

        self.client = self._line(job.client, "workshop.field.client", 200)
        self.has_date = QCheckBox(self)
        self.has_date.setObjectName("CheckBox")
        self.has_date.setChecked(job.due_at is not None)
        self.has_date.setAccessibleName(t("workshop.has_date"))
        self.has_date.setToolTip(t("workshop.has_date"))
        evening = datetime.now().astimezone().replace(hour=18, minute=0)
        start = (job.due_at.astimezone() if job.due_at else evening + timedelta(days=7)).replace(tzinfo=None)
        self._hour = start.time().replace(second=0, microsecond=0)  # kept: the check only shows the day
        self.date = QDateEdit(QDate(start.year, start.month, start.day), self)
        self.date.setObjectName("CheckField")
        self.date.setDisplayFormat("dd/MM/yy")
        self.date.setCalendarPopup(True)
        self.date.setAccessibleName(t("workshop.check.delivery"))
        self.has_date.toggled.connect(self._show_date)

        self.pieces = self._number(job.pieces, "workshop.field.pieces", top=10000, bottom=1)
        self.pieces.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title = self._line(job.title, "workshop.field.title", 200)
        self.ml = self._number(job.ml, "workshop.check.resin", suffix=" ml", decimals=1, top=20000, step=5)
        self.time = DurationBox(self)
        self._dress(self.time, job.minutes, "workshop.check.time", top=43200, step=15)
        self.price = self._number(job.price, "workshop.field.price", prefix="R$ ", decimals=2, top=1e6, step=5)
        self.price.setObjectName("CheckTotal")
        self.price.valueChanged.connect(lambda _value: self.update())

        self.cancel = QPushButton(t("style.cancel"), self)
        self.cancel.setObjectName("SecondaryButton")
        self.cancel.clicked.connect(self.reject)
        self.save = QPushButton(t("memory.save"), self)
        self.save.setObjectName("PrimaryButton")
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        for button in (self.cancel, self.save):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._place()
        self._show_date(self.has_date.isChecked())
        self.title.setFocus()

    # ----- the fields ------------------------------------------------------------------------

    def _line(self, text: str, name: str, longest: int) -> QLineEdit:
        edit = QLineEdit(text, self)
        edit.setObjectName("CheckField")
        edit.setMaxLength(longest)
        edit.setAccessibleName(self._i18n.t(name))
        edit.setCursorPosition(0)
        return edit

    def _number(self, value: float, name: str, **limits) -> QDoubleSpinBox:
        box = QDoubleSpinBox(self)
        self._dress(box, value, name, **limits)
        return box

    def _dress(
        self,
        box: QDoubleSpinBox,
        value: float,
        name: str,
        top: float,
        bottom: float = 0,
        step: float = 1,
        decimals: int = 0,
        prefix: str = "",
        suffix: str = "",
    ) -> None:
        box.setObjectName("CheckField")
        box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)  # the arrow keys still work
        box.setAlignment(Qt.AlignmentFlag.AlignRight)
        box.setDecimals(decimals)
        box.setRange(bottom, top)
        box.setSingleStep(step)
        box.setPrefix(prefix)
        box.setSuffix(suffix)
        box.setGroupSeparatorShown(True)
        box.setValue(value)
        box.setAccessibleName(self._i18n.t(name))
        box.setToolTip(self._i18n.t(name))

    def _show_date(self, shown: bool) -> None:
        self.date.setVisible(shown)
        self.has_date.setText("" if shown else self._i18n.t("workshop.check.no_date"))
        cell = self._cells()[1]
        wide = px(26) if shown else cell.width() - px(12)
        self.has_date.setGeometry(cell.left() + px(8), cell.top() + px(24), wide, px(30))

    # ----- where things are ----------------------------------------------------------------------

    def _table(self) -> QRect:
        paper = self._paper
        top = paper.top() + px(self.HEAD) + px(self.CELLS)
        return QRect(paper.left() + px(14), top, paper.width() - px(28), px(self.NAMES) + self.ROWS * px(self.ROW))

    def _cells(self) -> list[QRect]:
        """Client, delivery and step, under the name of the check."""
        table = self._table()
        top, tall = self._paper.top() + px(self.HEAD), px(self.CELLS)
        first, second = round(table.width() * 0.38), round(table.width() * 0.36)
        return [
            QRect(table.left(), top, first, tall),
            QRect(table.left() + first, top, second, tall),
            QRect(table.left() + first + second, top, table.width() - first - second, tall),
        ]

    def _row(self, number: int) -> tuple[QRect, QRect, QRect]:
        """Quantity, item and value of a line."""
        table = self._table()
        top, tall = table.top() + px(self.NAMES) + number * px(self.ROW), px(self.ROW)
        qty, value = px(self.QTY), px(self.VALUE)
        return (
            QRect(table.left(), top, qty, tall),
            QRect(table.left() + qty, top, table.width() - qty - value, tall),
            QRect(table.right() + 1 - value, top, value, tall),
        )

    def _place(self) -> None:
        def on(widget: QWidget, where: QRect) -> None:
            widget.setGeometry(where.adjusted(px(4), 3, -px(4), -2))

        client, delivery, _stage = self._cells()
        self.client.setGeometry(client.adjusted(px(2), px(24), -px(6), -px(4)))
        self.date.setGeometry(delivery.adjusted(px(30), px(24), -px(2), -px(4)))
        on(self.pieces, self._row(0)[0])
        on(self.title, self._row(0)[1].united(self._row(0)[2]))
        on(self.ml, self._row(1)[2])
        on(self.time, self._row(2)[2])
        table = self._table()
        self.price.setGeometry(
            table.right() + 1 - px(170), table.bottom() + 1 + px(16), px(170) - px(4), px(self.TOTAL) - px(24)
        )
        right, middle = self._paper.right() + 1, self._paper.bottom() + px(self.BUTTONS) // 2
        for button in (self.save, self.cancel):
            size = button.sizeHint()
            wide = max(size.width(), px(104))
            button.setGeometry(right - wide, middle - size.height() // 2, wide, size.height())
            right -= wide + px(10)

    # ----- the paper --------------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        paint_tray(painter, self.rect())
        self._paint_paper(painter)
        self._paint_words(painter)
        painter.end()

    def _paint_paper(self, painter: QPainter) -> None:
        paint_slip(painter, self._paper, px(self.TEAR))
        line, table = QColor(PALETTE["check_line"]), self._table()
        painter.fillRect(table, QColor(PALETTE["check_tint"]))
        cells = self._cells()
        painter.fillRect(table.left(), cells[0].top(), table.width(), 2, line)
        for cell in cells[1:]:
            painter.fillRect(cell.left(), cell.top(), 1, cell.height(), line)
        painter.fillRect(table.left(), table.top(), table.width(), 2, line)
        for number in range(self.ROWS):
            painter.fillRect(table.left(), self._row(number)[0].top(), table.width(), 1, line)
        painter.fillRect(table.left(), table.bottom(), table.width(), 2, line)
        qty, _item, value = self._row(0)
        painter.fillRect(qty.right(), table.top(), 1, table.height(), line)
        # The name of the piece uses the whole first line: the value column starts under it.
        below = value.bottom() + 1
        painter.fillRect(value.left(), below, 2, table.bottom() - below, line)
        painter.fillRect(value.left(), table.top(), 2, px(self.NAMES), line)

    def _paint_words(self, painter: QPainter) -> None:
        t, job, table = self._i18n.t, self._job, self._table()
        blue, ink, red = (PALETTE[name] for name in ("check_line", "check_ink", "check_red"))
        left_middle = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        right_middle = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        centre = Qt.AlignmentFlag.AlignCenter

        name = script(t("workshop.check.name"), blue, 19)
        head = QRect(table.left(), self._paper.top(), table.width(), px(self.HEAD))
        painter.drawPixmap(head.left() - px(2), head.top() + (head.height() - name.height()) // 2, name)
        painter.setFont(chrome_font(FONT_SIZE["display"] + 4))
        painter.setPen(QColor(red))
        painter.drawText(head.adjusted(0, px(10), 0, 0), right_middle, f"{job.id:06d}")
        write(painter, self.font(), head.adjusted(0, px(8), 0, -px(46)), right_middle, t("workshop.check.number"), blue)

        from interface.components.piece import paint_photo  # it draws on this very paper

        square = px(66)
        photo = QRect(table.right() - px(112) - square, self._paper.top() + px(6), square, square)
        paint_photo(painter, photo, job.picture, self._resin, PALETTE["check_paper"], PALETTE["check_tint"], blue)
        cells = self._cells()
        labels = ("workshop.field.client", "workshop.check.delivery", "workshop.check.stage")
        for cell, label in zip(cells, labels, strict=True):
            write(
                painter, self.font(), cell.adjusted(px(8), px(5), -px(4), -px(36)), left_middle, t(label).upper(), blue
            )
        step = cells[2].adjusted(px(8), px(24), -px(4), -px(4))
        write(painter, self.font(), step, left_middle, t(f"workshop.step.{job.stage}"), ink, "body")

        qty, item, value = (QRect(c.left(), table.top(), c.width(), px(self.NAMES)) for c in self._row(0))
        write(painter, self.font(), qty, centre, t("workshop.check.qty").upper(), blue)
        write(painter, self.font(), item.adjusted(px(12), 0, 0, 0), left_middle, t("workshop.check.item").upper(), blue)
        write(
            painter,
            self.font(),
            value.adjusted(0, 0, -px(12), 0),
            right_middle,
            t("workshop.check.value").upper(),
            blue,
        )

        lines = [(1, "workshop.check.resin", ""), (2, "workshop.check.time", "")]
        if job.cost > 0:
            language = self._i18n.language
            lines.append((3, "workshop.check.cost", money(job.cost, language)))
            lines.append((4, "workshop.check.left", money(self.price.value() - job.cost, language)))
        for number, label, amount in lines:
            _qty, where, side = self._row(number)
            write(painter, self.font(), where.adjusted(px(12), 0, -px(4), 0), left_middle, t(label), ink, "body")
            write(painter, self.font(), side.adjusted(0, 0, -px(12), 0), right_middle, amount, ink, "body")

        thanks = script(t("workshop.check.thanks"), blue, 14)
        foot = QRect(table.left(), table.bottom() + 1, table.width(), px(self.TOTAL))
        painter.drawPixmap(foot.left(), foot.top() + (foot.height() - thanks.height()) // 2, thanks)
        beside = QRect(foot.left(), self.price.y(), self.price.x() - foot.left() - px(8), self.price.height())
        write(painter, self.font(), beside, right_middle, t("workshop.check.total").upper(), blue)

    # ----- the window has no title bar: hold the paper to move it ------------------------------------------

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._held = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._held is not None:
            self.move(event.globalPosition().toPoint() - self._held)

    def mouseReleaseEvent(self, _event) -> None:
        self._held = None

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if reduced_motion():
            return
        drop = QPropertyAnimation(self, b"pos", self)  # put down on the counter
        drop.setDuration(170)
        drop.setEasingCurve(QEasingCurve.Type.OutCubic)
        drop.setStartValue(self.pos() - QPoint(0, px(18)))
        drop.setEndValue(self.pos())
        drop.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    # ----- what was written ------------------------------------------------------------------------------------

    def changes(self) -> dict[str, object]:
        """What to keep; the layers go with the time when that changes."""
        for box in (self.pieces, self.ml, self.time, self.price):
            box.interpretText()
        values: dict[str, object] = {
            "title": self.title.text().strip(),
            "client": self.client.text().strip(),
            "price": self.price.value(),
            "pieces": int(self.pieces.value()),
            "ml": self.ml.value(),
        }
        if abs(self.time.value() - self._job.minutes) > 0.5:
            values |= {"minutes": self.time.value(), "layers": 0.0}
        day = self.date.date()
        due = datetime.combine(date(day.year(), day.month(), day.day()), self._hour).astimezone()
        values["due_at"] = due if self.has_date.isChecked() else None
        return values
