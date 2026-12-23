"""The production board: a rail per step, like the one over a diner's kitchen hatch.

Each job hangs from it as a guest check, and is dragged from one rail to the next.
"""

from __future__ import annotations

from datetime import UTC, datetime

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from core.workshop import BOARD_STAGES, PrintJob, duration, money
from interface.components.icons import icon_size, make_icon
from interface.components.list_row import ElidedLabel
from interface.components.pane import SHADOW, chrome_font, shadow_colour
from interface.components.piece import paint_photo
from interface.components.workshop_art import INK, STEEL, STEEL_D, STEEL_L
from interface.dates import day_label
from interface.motion import reduced_motion
from interface.styles.theme import PALETTE, px, repolish
from localization.i18n import TranslationManager

_TONES = {"todo": "note", "doing": "note_blue", "paint": "note_pink", "finish": "note_green", "deliver": "note"}


def due_text(i18n: TranslationManager, due_at: datetime) -> str:
    due = due_at.astimezone()
    days = (due.date() - datetime.now().date()).days
    if days == 1:
        return i18n.t("notebook.tomorrow")
    return i18n.t(f"weekday.{due.weekday()}") if 1 < days < 7 else day_label(i18n, due.date())


class JobCard(QWidget):
    """A small guest check: the one of ``guest_check`` seen from afar."""

    advance_requested = Signal(int)
    menu_requested = Signal(int, QPoint)
    open_requested = Signal(int)
    grabbed = Signal(object, QPoint)  # this card, held at (own coordinates)
    dragged = Signal(QPoint)  # global position
    dropped = Signal()

    HEIGHT = 150
    BAND = 28  # coloured by step, with the number
    TEAR = 5

    PHOTO = 62

    def __init__(
        self, job: PrintJob, i18n: TranslationManager, parent: QWidget | None = None, resin: str = "grey"
    ) -> None:
        super().__init__(parent)
        self.setObjectName("JobCard")
        self._i18n = i18n
        self.job = job
        self.resin = resin
        self._press: QPoint | None = None
        self._dragging = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.first = True  # held by the rail itself; the others by a pin
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 4, 8, 8 + self.TEAR + SHADOW)
        column.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(4)
        self.number = QLabel(self)
        self.number.setObjectName("JobNumber")
        head.addWidget(self.number)
        head.addStretch(1)
        self.more = QPushButton(self)
        self.more.setObjectName("IconButton")
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setIcon(make_icon("more", PALETTE["note_text"], 16))
        self.more.setIconSize(icon_size(16))
        self.more.setFixedSize(px(26), px(22))
        self.more.clicked.connect(self._open_menu)
        head.addWidget(self.more)
        column.addLayout(head)
        words = QVBoxLayout()
        words.setSpacing(4)
        self._beside = QHBoxLayout()  # the photo of the piece, when there is one, goes at the right
        self._beside.addLayout(words, stretch=1)
        column.addLayout(self._beside)
        self.title = ElidedLabel("", self)
        self.title.setObjectName("JobTitle")
        words.addWidget(self.title)
        self.who = ElidedLabel("", self)
        self.who.setObjectName("JobWho")
        words.addWidget(self.who)
        self.numbers = ElidedLabel("", self)
        self.numbers.setObjectName("JobText")
        words.addWidget(self.numbers)
        self.bar = QProgressBar(self)
        self.bar.setTextVisible(False)
        column.addWidget(self.bar)
        column.addStretch(1)
        foot = QHBoxLayout()
        foot.setSpacing(4)
        self.next = QPushButton(self)
        self.next.setObjectName("JobNext")
        self.next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next.clicked.connect(lambda: self.advance_requested.emit(self.job.id))
        foot.addWidget(self.next)
        foot.addStretch(1)
        self.price = QLabel(self)
        self.price.setObjectName("JobPrice")
        foot.addWidget(self.price)
        column.addLayout(foot)
        self.show_job(job)

    def show_job(self, job: PrintJob) -> None:
        t, self.job = self._i18n.t, job
        self._beside.setContentsMargins(0, 0, px(self.PHOTO) + 8 if job.picture else 0, 0)
        self.number.setText(f"{job.id:06d}")
        self.price.setText(f"R$ {job.price:.0f}" if job.price else "")
        self.price.setToolTip(money(job.price, self._i18n.language) if job.price else "")
        self.title.set_full_text(job.title)
        late = False
        parts = [job.client] if job.client else []
        if job.due_at is not None:
            late = job.due_at.astimezone().date() < datetime.now().date()
            parts.append(due_text(self._i18n, job.due_at))
        self.who.set_full_text(" · ".join(parts))
        self.who.setProperty("late", late)
        repolish(self.who)
        progress = job.progress(datetime.now(UTC)) if job.stage == "doing" else None
        self.bar.setVisible(progress is not None)
        if progress is not None and job.ends_at is not None:
            self.bar.setValue(round(progress * 100))
            ends = job.ends_at.astimezone()
            text = t("workshop.ready") if progress >= 1 else t("workshop.ends", when=f"{ends:%H:%M}")
        else:
            amounts = [duration(job.minutes)] if job.minutes else []
            amounts += [f"{job.ml:.0f} ml"] if job.ml else []
            text = " · ".join(amounts)
        self.numbers.set_full_text(text)
        self.next.setText(t(f"workshop.next.{job.next_stage}") + " →" if job.next_stage else "")
        self.next.setVisible(job.next_stage is not None)
        self.setToolTip("\n".join(line for line in (job.title, " · ".join(parts)) if line))
        self.setAccessibleName(f"{job.title}, {t(f'workshop.stage.{job.stage}')}")
        self.update()

    def _open_menu(self) -> None:
        self.menu_requested.emit(self.job.id, self.more.mapToGlobal(QPoint(0, self.more.height())))

    def contextMenuEvent(self, event) -> None:
        self.menu_requested.emit(self.job.id, event.globalPos())

    def mouseDoubleClickEvent(self, _event) -> None:
        self._press = None
        self.open_requested.emit(self.job.id)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()

    def mouseMoveEvent(self, event) -> None:
        if self._press is None:
            return
        if not self._dragging and (event.position().toPoint() - self._press).manhattanLength() > 6:
            self._dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.grabbed.emit(self, self._press)
        if self._dragging:
            self.dragged.emit(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, _event) -> None:
        self._press = None
        if self._dragging:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.dropped.emit()

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.UngrabMouse and self._dragging:
            self._dragging, self._press = False, None
            self.dropped.emit()
        return super().event(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        width, height = self.width() - SHADOW, self.height() - SHADOW - self.TEAR
        painter.fillRect(SHADOW, SHADOW, width, height, QColor(*shadow_colour()))
        line, paper = QColor(PALETTE["check_line"]), QColor(PALETTE["check_paper"])
        edge = QColor(PALETTE["note_line"])
        painter.fillRect(0, 0, width, height, edge)
        painter.fillRect(1, 1, width - 2, height - 1, paper)
        band = px(self.BAND)
        painter.fillRect(1, 1, width - 2, band, QColor(PALETTE[_TONES.get(self.job.stage, "note")]))
        painter.fillRect(1, 1 + band, width - 2, 2, line)
        # The lines the words are written on, and the bottom torn off the pad.
        rule = QColor(line)
        rule.setAlpha(80)
        for label in (self.title, self.who, self.numbers):
            under = label.geometry()
            painter.fillRect(8, under.bottom() + 2, under.right() - 8 if self.job.picture else width - 16, 1, rule)
        if self.job.picture:
            side = px(self.PHOTO)
            place = QRect(width - side - 8, px(self.BAND) + 8, side, side)
            paint_photo(
                painter, place, self.job.picture, self.resin, PALETTE["check_paper"], PALETTE["check_tint"],
                PALETTE["check_line"],
            )  # fmt: skip
        for x in range(0, width, 8):
            painter.fillRect(x, height, min(4, width - x), 2, paper)
            painter.fillRect(x, height + 2, min(4, width - x), 1, edge)
            painter.fillRect(x + 4, height, max(0, min(4, width - x - 4)), 1, edge)
        if self.first:  # in the shade of the rail
            painter.fillRect(0, 0, width, 3, QColor(0, 0, 0, 110))
        else:
            middle = width // 2
            painter.fillRect(middle - 6, 3, 12, 12, QColor(PALETTE["note_line"]))
            painter.fillRect(middle - 5, 4, 10, 10, QColor(PALETTE["check_red"]))
            painter.fillRect(middle - 3, 6, 3, 3, QColor(PALETTE["check_paper"]))
        painter.end()


class Kanban(QWidget):
    """Five rails side by side; in a narrow window they go on to a second (or third) row."""

    moved = Signal(int, str, object)  # job id, stage, id of the job now after it (None = last)

    GAP = 12
    CARD_GAP = 10
    HEAD = 42  # the sign and, under it, the rail
    RAIL = 12
    MIN_COLUMN = 176

    def __init__(self, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self._cards: dict[str, list[JobCard]] = {stage: [] for stage in BOARD_STAGES}
        self._dragged: JobCard | None = None
        self._over = ""
        self._grab = QPoint()
        self._slides: dict[QWidget, QPropertyAnimation] = {}

    @property
    def dragging(self) -> bool:
        return self._dragged is not None

    def cards(self, stage: str | None = None) -> list[JobCard]:
        return [c for s in BOARD_STAGES if stage in (None, s) for c in self._cards[s]]

    def set_cards(self, cards: list[JobCard]) -> None:
        before = self.cards()
        for gone in [c for c in before if c not in cards]:
            self._stop(gone)
            gone.hide()
        self._cards = {s: [c for c in cards if c.job.stage == s] for s in BOARD_STAGES}
        fresh = [c for c in cards if c not in before]
        self._arrange(animate=True, fresh=fresh)
        for card in fresh:
            card.show()

    # ----- geometry ------------------------------------------------------------------------------

    def _per_row(self) -> int:
        fit = max(1, (self.width() + self.GAP) // (px(self.MIN_COLUMN) + self.GAP))
        return next(n for n in (5, 3, 2, 1) if n <= fit)

    def _tall(self, stage: str) -> int:
        cards = max(1, len(self._cards[stage]))
        return px(self.HEAD) + cards * (px(JobCard.HEIGHT) + self.CARD_GAP)

    def _columns(self) -> dict[str, QRect]:
        each = self._per_row()
        width = (self.width() - self.GAP * (each - 1)) // each
        found, top = {}, 0
        for start in range(0, len(BOARD_STAGES), each):
            row = BOARD_STAGES[start : start + each]
            height = max(self._tall(stage) for stage in row)
            for number, stage in enumerate(row):
                found[stage] = QRect(number * (width + self.GAP), top, width, height)
            top += height + self.GAP
        return found

    def _place(self, column: QRect, index: int) -> QRect:
        top = column.top() + px(self.HEAD) + index * (px(JobCard.HEIGHT) + self.CARD_GAP)
        return QRect(column.left() + 8, top, column.width() - 16, px(JobCard.HEIGHT))

    def _arrange(self, animate: bool, fresh: list[JobCard] | None = None) -> None:
        columns = self._columns()
        for stage, cards in self._cards.items():
            for index, card in enumerate(cards):
                card.first = index == 0 and card is not self._dragged
                card.update()
                if card is self._dragged:
                    continue
                place = self._place(columns[stage], index)
                card.resize(place.size())
                if animate and card not in (fresh or []) and self.isVisible() and not reduced_motion():
                    self._slide(card, place.topLeft())
                else:
                    self._stop(card)
                    card.move(place.topLeft())
        last = columns[BOARD_STAGES[-1]]
        needed = max(px(self.HEAD) * 2, last.bottom() + 1)
        if needed != self.minimumHeight():
            self.setMinimumHeight(needed)
            self.updateGeometry()
        self.update()

    def _slide(self, card: QWidget, to: QPoint) -> None:
        running = self._slides.get(card)
        if running is not None and running.endValue() == to:
            return
        self._stop(card)
        if card.pos() == to:
            return
        slide = QPropertyAnimation(card, b"pos", self)
        slide.setDuration(180)
        slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        slide.setEndValue(to)
        slide.finished.connect(lambda: self._slides.pop(card, None))
        self._slides[card] = slide
        slide.start()

    def _stop(self, card: QWidget) -> None:
        slide = self._slides.pop(card, None)
        if slide is not None:
            slide.stop()
            slide.deleteLater()

    def sizeHint(self) -> QSize:
        return QSize(px(self.MIN_COLUMN) * 3, self.minimumHeight())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange(animate=False)

    # ----- dragging --------------------------------------------------------------------------------

    def grab_card(self, card: JobCard, at: QPoint) -> None:
        self._stop(card)
        self._dragged, self._grab, self._over = card, at, card.job.stage
        card.raise_()

    def drag_to(self, point: QPoint) -> None:
        card = self._dragged
        if card is None:
            return
        card.move(point - self._grab)
        columns = self._columns()
        centre = card.geometry().center()
        # The column under the card, or the nearest one.
        stage = min(columns, key=lambda s: _distance(columns[s], centre))
        others = [c for c in self._cards[stage] if c is not card]
        step = px(JobCard.HEIGHT) + self.CARD_GAP
        index = round((card.y() - self._place(columns[stage], 0).top()) / step)
        index = max(0, min(len(others), index))
        if stage != self._over or self._cards[stage].index(card) != index:
            self._cards[self._over].remove(card)
            self._cards[stage].insert(index, card)
            self._over = stage
            self._arrange(animate=True)

    def drop(self) -> None:
        card, self._dragged = self._dragged, None
        if card is None:
            return
        stage, self._over = self._over, ""
        self._arrange(animate=True)
        after = self._cards[stage].index(card) + 1
        following = self._cards[stage][after].job.id if after < len(self._cards[stage]) else None
        self.moved.emit(card.job.id, stage, following)

    # ----- the rails ---------------------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        for stage, column in self._columns().items():
            if self._dragged is not None and stage == self._over:
                here = QColor(PALETTE["accent"])
                here.setAlpha(60)
                painter.fillRect(column, here)
            self._paint_sign(painter, stage, column)
            self._paint_rail(painter, column)
            if not self._cards[stage]:
                self._paint_blank(painter, stage, column)
        painter.end()

    def _paint_sign(self, painter: QPainter, stage: str, column: QRect) -> None:
        line = QColor(PALETTE["border_strong"])
        sign = QRect(column.left() + 8, column.top(), column.width() - 16, px(self.HEAD - self.RAIL))
        for x in (sign.left() + 10, sign.right() - 12):  # what holds the sign to the rail
            painter.fillRect(x, sign.bottom() - 2, 4, 6, line)
        painter.fillRect(sign.adjusted(0, 0, 0, -3), line)
        painter.fillRect(sign.adjusted(1, 1, -1, -4), QColor(PALETTE["bg_app"]))
        painter.setFont(chrome_font(18))
        painter.setPen(QColor(PALETTE["text_primary"]))
        count = str(len(self._cards[stage]))
        room = sign.adjusted(10, 0, -10, -3)
        painter.drawText(room, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, count)
        room.setRight(room.right() - painter.fontMetrics().horizontalAdvance(count) - 6)
        name = self._i18n.t(f"workshop.stage.{stage}")
        shown = painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, room.width())
        painter.drawText(room, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)

    def _paint_rail(self, painter: QPainter, column: QRect) -> None:
        """Brushed steel, with the marbles that hold the paper."""
        tall = px(self.RAIL)
        rail = QRect(column.left(), column.top() + px(self.HEAD) - tall, column.width(), tall)
        painter.fillRect(rail.adjusted(2, 3, 2, 3), QColor(0, 0, 0, 70))
        painter.fillRect(rail, QColor(INK))
        painter.fillRect(rail.adjusted(1, 1, -1, -1), QColor(STEEL_L))
        painter.fillRect(rail.adjusted(1, 1, -1, -(tall - 3)), QColor("#D5D9E3"))
        painter.fillRect(rail.adjusted(1, tall - 5, -1, -1), QColor(STEEL))
        for x in range(rail.left() + 14, rail.right() - 8, 28):
            painter.fillRect(x, rail.top() + 4, 4, 4, QColor(STEEL_D))
            painter.fillRect(x, rail.top() + 4, 2, 2, QColor("#FFFFFF"))

    def _paint_blank(self, painter: QPainter, stage: str, column: QRect) -> None:
        """A check nobody wrote on yet."""
        paper = self._place(column, 0)
        paper.setHeight(px(64))
        painter.fillRect(paper.translated(SHADOW, SHADOW), QColor(*shadow_colour()))
        painter.fillRect(paper, QColor(PALETTE["check_line"]))
        painter.fillRect(paper.adjusted(1, 0, -1, -1), QColor(PALETTE["check_paper"]))
        painter.fillRect(paper.left(), paper.top(), paper.width(), 3, QColor(0, 0, 0, 110))
        painter.setFont(self.font())
        painter.setPen(QColor(PALETTE["check_ink"]))
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        painter.drawText(paper.adjusted(8, 4, -8, -4), flags, self._i18n.t(f"workshop.empty.{stage}"))


def _distance(column: QRect, point: QPoint) -> int:
    across = max(column.left() - point.x(), 0, point.x() - column.right())
    down = max(column.top() - point.y(), 0, point.y() - column.bottom())
    return across + down
