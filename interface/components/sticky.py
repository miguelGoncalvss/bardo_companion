"""One sticky note: words you can change in place, a box to tick and a time to be reminded of."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPolygon
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from interface.components.icons import icon_size, make_icon
from interface.components.pane import SHADOW, shadow_colour
from interface.dates import day_label
from interface.styles.theme import PALETTE, px, repolish
from localization.i18n import TranslationManager
from memory.notebook import Sticky


def when_text(i18n: TranslationManager, sticky: Sticky, now: datetime | None = None) -> str:
    """ "Hoje, 15:00 · todo dia" ("" without a time)."""
    if sticky.due_at is None:
        return ""
    due = sticky.due_at.astimezone()
    days = (due.date() - (now or datetime.now()).date()).days
    day = i18n.t("notebook.tomorrow") if days == 1 else day_label(i18n, due.date())
    if 1 < days < 7:
        day = i18n.t(f"weekday.{due.weekday()}")
    text = f"{day}, {due:%H:%M}"
    return f"{text} · {i18n.t(f'notebook.repeat.{sticky.repeat}').lower()}" if sticky.repeat else text


class StickyWidget(QWidget):
    text_changed = Signal(int, str)
    ticked = Signal(int, bool)
    menu_requested = Signal(int, QPoint)
    when_requested = Signal(int)
    grabbed = Signal(object, QPoint)  # this note, held at (own coordinates)
    dragged = Signal(QPoint)  # global position
    dropped = Signal()

    FOLD = 14

    def __init__(self, sticky: Sticky, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StickyWidget")
        self._i18n = i18n
        self.sticky = sticky
        self._press: QPoint | None = None
        self._dragging = False
        self.movable = True

        column = QVBoxLayout(self)
        column.setContentsMargins(12, 8, 12, 12)
        column.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(4)
        self.box = QCheckBox(self)
        self.box.setObjectName("StickyBox")
        self.box.clicked.connect(lambda on: self.ticked.emit(self.sticky.id, on))
        head.addWidget(self.box)
        self.when = QPushButton(self)
        self.when.setObjectName("StickyWhen")
        self.when.setCursor(Qt.CursorShape.PointingHandCursor)
        self.when.clicked.connect(lambda: self.when_requested.emit(self.sticky.id))
        head.addWidget(self.when)
        head.addStretch(1)
        self.more = QPushButton(self)
        self.more.setObjectName("IconButton")
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setIcon(make_icon("more", PALETTE["note_text"], 16))
        self.more.setIconSize(icon_size(16))
        self.more.setFixedSize(px(26), px(24))
        self.more.clicked.connect(self._open_menu)
        head.addWidget(self.more)
        column.addLayout(head)
        self.edit = QPlainTextEdit(self)
        self.edit.setObjectName("StickyText")
        self.edit.setTabChangesFocus(True)
        self.edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.edit.installEventFilter(self)
        column.addWidget(self.edit, stretch=1)
        self._saving = QTimer(self)
        self._saving.setSingleShot(True)
        self._saving.setInterval(600)
        self._saving.timeout.connect(self.save)
        self.edit.textChanged.connect(self._saving.start)
        self.show_sticky(sticky)

    def show_sticky(self, sticky: Sticky) -> None:
        """Bring the note up to date without touching words that are being written."""
        self.sticky = sticky
        if not self.edit.hasFocus() and self.edit.toPlainText() != sticky.text:
            self.edit.blockSignals(True)
            self.edit.setPlainText(sticky.text)
            self.edit.blockSignals(False)
        t = self._i18n.t
        self.box.setVisible(sticky.task)
        self.box.setChecked(sticky.done)
        self.box.setAccessibleName(t("notebook.done"))
        self.box.setToolTip(t("notebook.done"))
        self.when.setText(when_text(self._i18n, sticky))
        self.when.setVisible(sticky.due_at is not None)
        self.when.setToolTip(t("notebook.change_time"))
        self.when.setProperty("late", sticky.late())
        repolish(self.when)
        self.more.setToolTip(t("notebook.more"))
        self.edit.setAccessibleName(t("notebook.note"))
        self.edit.setReadOnly(sticky.done)
        font = QFont(self.edit.font())
        font.setStrikeOut(sticky.done)
        self.edit.setFont(font)
        self.update()

    def save(self) -> None:
        self._saving.stop()
        text = self.edit.toPlainText().strip()
        if text and text != self.sticky.text:
            self.text_changed.emit(self.sticky.id, text)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.edit and event.type() == QEvent.Type.FocusOut:
            self.save()
            if not self.edit.toPlainText().strip():  # erased by accident: deleting is in the menu
                self.edit.setPlainText(self.sticky.text)
        return super().eventFilter(watched, event)

    def _open_menu(self) -> None:
        self.menu_requested.emit(self.sticky.id, self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def contextMenuEvent(self, event) -> None:
        self.menu_requested.emit(self.sticky.id, event.globalPos())

    # ----- dragging by the edge of the paper ------------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.movable:
            self._press = event.position().toPoint()

    def mouseMoveEvent(self, event) -> None:
        if self._press is None:
            return
        point = event.position().toPoint()
        if not self._dragging and (point - self._press).manhattanLength() > 6:
            self._dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.grabbed.emit(self, self._press)
        if self._dragging:
            self.dragged.emit(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, _event) -> None:
        self._press = None
        if self._dragging:
            self._dragging = False
            self.unsetCursor()
            self.dropped.emit()

    def paintEvent(self, _event) -> None:
        """Coloured paper with a folded corner; it lifts off the desk while dragged."""
        painter = QPainter(self)
        name = self.sticky.color
        paper = QColor(PALETTE["note" if name == "yellow" else f"note_{name}"])
        line, fold = QColor(PALETTE["note_line"]), px(self.FOLD)
        lift = SHADOW + (3 if self._dragging else 0)
        w, h = self.width() - lift - 1, self.height() - lift - 1

        def sheet(dx: int) -> QPolygon:
            corners = [(0, 0), (w, 0), (w, h - fold), (w - fold, h), (0, h)]
            return QPolygon([QPoint(x + dx, y + dx) for x, y in corners])

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(*shadow_colour()))
        painter.drawPolygon(sheet(lift))
        painter.setPen(line)
        painter.setBrush(paper)
        painter.drawPolygon(sheet(0))
        painter.setBrush(paper.darker(118))
        painter.drawPolygon(QPolygon([QPoint(w - fold, h), QPoint(w - fold, h - fold), QPoint(w, h - fold)]))
        painter.end()
