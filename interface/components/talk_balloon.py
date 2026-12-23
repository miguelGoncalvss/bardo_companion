"""Talking to Bardo inside his workshop: a comic balloon over his head to ask and be answered.

``TalkBalloon`` is the balloon itself; ``RoomTalk`` opens it where he stands, keeps him
listening and thinking while it lasts, and says what was asked. Who answers is not its concern.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPen, QPolygon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from interface.components.icons import make_icon
from interface.components.markdown_renderer import MarkdownRenderer
from interface.components.pane import SHADOW, shadow_colour
from interface.components.workshop_room import WorkshopRoom
from interface.motion import fade_in, reduced_motion
from interface.styles.theme import PALETTE, px
from interface.styles.tokens import MOTION_MS
from localization.i18n import TranslationManager

STEP = 4  # its corners and its tail are drawn in steps of this many pixels
TAIL = 4  # steps down to him
EXAMPLES = ("workshop.talk.example1", "workshop.talk.example2", "workshop.talk.example3")


def outline(box: QRect, tail_x: int) -> QPolygon:
    """The balloon: a box with stepped corners and a stepped tail that ends at ``tail_x``."""
    left, top, right, bottom, s = box.left(), box.top(), box.right(), box.bottom(), STEP
    points = [(left + 2 * s, top), (right - 2 * s, top), (right - 2 * s, top + s), (right - s, top + s)]
    points += [(right - s, top + 2 * s), (right, top + 2 * s), (right, bottom - 2 * s), (right - s, bottom - 2 * s)]
    points += [(right - s, bottom - s), (right - 2 * s, bottom - s), (right - 2 * s, bottom)]
    for row in range(TAIL):  # its right side goes straight down, the left one in steps
        points += [(tail_x + s, bottom + row * s)] if row == 0 else []
        points += [(tail_x + s, bottom + (row + 1) * s)] if row == TAIL - 1 else []
    for row in range(TAIL, 0, -1):
        points += [(tail_x - (TAIL - row) * s, bottom + row * s), (tail_x - (TAIL - row) * s, bottom + (row - 1) * s)]
    points += [(left + 2 * s, bottom), (left + 2 * s, bottom - s), (left + s, bottom - s)]
    points += [(left + s, bottom - 2 * s), (left, bottom - 2 * s), (left, top + 2 * s), (left + s, top + 2 * s)]
    points += [(left + s, top + s), (left + 2 * s, top + s)]
    return QPolygon([QPoint(x, y) for x, y in points])


class TalkBalloon(QWidget):
    asked = Signal(str)
    close_requested = Signal()
    chat_requested = Signal()
    typing = Signal(bool)

    WIDTH = 420
    LINE = 36  # the least height of the answer

    def __init__(self, i18n: TranslationManager, parent: QWidget) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self._renderer = MarkdownRenderer()
        self._tail_x = 60
        self._tallest = 400
        self._dots = 0
        self._question = ""
        self._tip: QPoint | None = None
        self._space = QRect()
        self.waiting = False
        column = QVBoxLayout(self)
        column.setContentsMargins(20, 12, 20 + SHADOW, 16 + TAIL * STEP + SHADOW)
        column.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.title = QLabel(self)
        self.title.setObjectName("MutedText")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        head.addWidget(self.title, stretch=1)
        self.close_button = QPushButton(self)
        self.close_button.setObjectName("IconButton")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.clicked.connect(self.close_requested)
        head.addWidget(self.close_button)
        column.addLayout(head)

        self.answer = QTextBrowser(self)
        self.answer.setObjectName("MessageContent")
        self.answer.setOpenExternalLinks(True)
        self.answer.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        column.addWidget(self.answer)

        self.examples = QWidget(self)
        ideas = QVBoxLayout(self.examples)
        ideas.setContentsMargins(0, 0, 0, 0)
        ideas.setSpacing(4)
        self._ideas: list[QPushButton] = []
        for _key in EXAMPLES:
            idea = QPushButton(self.examples)
            idea.setObjectName("SourceChip")
            idea.setCursor(Qt.CursorShape.PointingHandCursor)
            idea.clicked.connect(lambda _on=False, button=idea: self._send(button.text()))
            ideas.addWidget(idea, alignment=Qt.AlignmentFlag.AlignLeft)
            self._ideas.append(idea)
        column.addWidget(self.examples)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.input = QLineEdit(self)
        self.input.setObjectName("ComposerInput")
        self.input.returnPressed.connect(lambda: self._send(self.input.text()))
        self.input.textChanged.connect(lambda text: self.typing.emit(bool(text.strip())))
        row.addWidget(self.input, stretch=1)
        self.ask_button = QPushButton(self)
        self.ask_button.setObjectName("SecondaryButton")
        self.ask_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ask_button.clicked.connect(lambda: self._send(self.input.text()))
        row.addWidget(self.ask_button)
        column.addLayout(row)

        self.chat_button = QPushButton(self)
        self.chat_button.setObjectName("TextAction")
        self.chat_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chat_button.clicked.connect(self.chat_requested)
        column.addWidget(self.chat_button, alignment=Qt.AlignmentFlag.AlignLeft)

        self._pondering = QTimer(self)
        self._pondering.setInterval(350)
        self._pondering.timeout.connect(self._ponder)
        self.hide()
        self.retranslate()
        self.start_over()

    # ----- what it says --------------------------------------------------------------------------

    def start_over(self) -> None:
        """Nothing asked yet: some ideas of what he knows."""
        self.set_waiting(False)
        self._question = ""
        self.input.clear()
        self.answer.clear()
        self._arrange()

    def ask(self, question: str) -> None:
        self._question = " ".join(question.split())
        self.input.clear()
        self.answer.clear()
        self.set_waiting(True)
        self.input.setFocus()  # ready for the next one
        self._dots = 2 if reduced_motion() else 0
        self._ponder()
        if not reduced_motion():
            self._pondering.start()
        self._arrange()

    def say(self, markdown_text: str) -> None:
        self._pondering.stop()
        self.answer.setHtml(self._renderer.render(markdown_text))
        self._arrange()
        bar = self.answer.verticalScrollBar()
        bar.setValue(bar.maximum() if self.waiting else 0)  # follow it, then back to the start

    def set_waiting(self, waiting: bool) -> None:
        self.waiting = waiting
        self.ask_button.setEnabled(not waiting)
        if not waiting:
            self._pondering.stop()

    def _ponder(self) -> None:
        self._dots = self._dots % 3 + 1
        self.answer.setPlainText(" ".join("•" * self._dots))

    def _send(self, text: str) -> None:
        if text.strip() and not self.waiting:
            self.asked.emit(text.strip())

    # ----- its size and place ------------------------------------------------------------------------

    def point_at(self, tip: QPoint, space: QRect) -> None:
        """Stand over ``tip`` (his head), all of it inside ``space`` (both in the parent)."""
        width = min(px(self.WIDTH), space.width())
        self.setFixedWidth(width)
        self._tallest = max(120, tip.y() - space.top())
        self._tip, self._space = QPoint(tip), QRect(space)
        self._arrange()

    def _arrange(self) -> None:
        """As tall as what it says, up to the space there is; its tail stays on him."""
        begun = bool(self._question)
        self.answer.setVisible(begun)
        self.chat_button.setVisible(begun)
        self.title.setText(self._shown_title())
        self.examples.setVisible(not begun)
        layout = self.layout()
        assert layout is not None
        if begun:
            self.answer.setFixedHeight(self.LINE)
            layout.activate()
            rest = layout.sizeHint().height() - self.LINE
            bars = Qt.ScrollBarPolicy
            self.answer.setVerticalScrollBarPolicy(bars.ScrollBarAlwaysOff)  # it takes some of the width
            document = self.answer.document()
            document.setTextWidth(max(80, self.answer.viewport().width()))
            around = self.answer.height() - self.answer.viewport().height()
            wanted = round(document.size().height()) + around + 2
            most = max(self.LINE, self._tallest - rest)
            self.answer.setFixedHeight(max(self.LINE, min(wanted, most)))
            if wanted > most:
                self.answer.setVerticalScrollBarPolicy(bars.ScrollBarAsNeeded)
        layout.activate()
        if not begun and layout.sizeHint().height() > self._tallest:  # a low window: only the field
            self.examples.setVisible(False)
            layout.activate()
        height = layout.sizeHint().height()
        if self._tip is None:
            return
        self.setFixedHeight(height)
        reach = TAIL * STEP + 3 * STEP  # the tail does not touch the corners
        left = self._tip.x() - self.width() // 3
        left = max(self._space.left(), min(left, self._space.right() + 1 - self.width()))
        self._tail_x = max(reach, min(self._tip.x() - left, self.width() - SHADOW - reach))
        self.move(left, max(self._space.top(), self._tip.y() - height + SHADOW))
        self.update()

    def _shown_title(self) -> str:
        if not self._question:
            return self._i18n.t("workshop.talk.title")
        room = self.width() - 60 - self.close_button.sizeHint().width()
        return self.title.fontMetrics().elidedText(f"“{self._question}”", Qt.TextElideMode.ElideRight, max(60, room))

    def retranslate(self) -> None:
        t = self._i18n.t
        for button, key in zip(self._ideas, EXAMPLES, strict=True):
            button.setText(t(key))
        self.input.setPlaceholderText(t("workshop.talk.placeholder"))
        self.ask_button.setText(t("home.quick_button"))
        self.chat_button.setText(t("quick.open_chat"))
        self.close_button.setToolTip(t("undo.close"))
        self.close_button.setAccessibleName(t("undo.close"))
        self.close_button.setIcon(make_icon("close", PALETTE["text_secondary"], 14))

    def event(self, event: QEvent) -> bool:
        # Esc is a shortcut of the window (stop the answer): here it says goodbye instead.
        override = event.type() == QEvent.Type.ShortcutOverride and isinstance(event, QKeyEvent)
        if override and event.key() == Qt.Key.Key_Escape:  # type: ignore[attr-defined]
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_requested.emit()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        event.accept()  # not for the orders behind it

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        box = QRect(1, 1, self.width() - SHADOW - 3, self.height() - SHADOW - TAIL * STEP - 3)
        shape = outline(box, self._tail_x)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(*shadow_colour()))
        painter.drawPolygon(shape.translated(SHADOW, SHADOW))
        line = QPen(QColor(PALETTE["border_strong"]), 2)
        line.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(line)
        painter.setBrush(QColor(PALETTE["surface"]))
        painter.drawPolygon(shape)
        painter.end()


class RoomTalk(QObject):
    """One talk with him in the room, from the click to the goodbye."""

    asked = Signal(str)
    ended = Signal()
    chat_wanted = Signal()

    def __init__(self, room: WorkshopRoom, i18n: TranslationManager, board: QWidget) -> None:
        super().__init__(board)
        self._room, self._board = room, board
        self.balloon = TalkBalloon(i18n, board)
        self.balloon.asked.connect(self.ask)
        self.balloon.close_requested.connect(self.close)
        self.balloon.chat_requested.connect(self.chat_wanted)
        self.balloon.typing.connect(self._on_typing)
        self.open = False

    def possible(self) -> bool:
        return self._room.scale > 0 and self._room.isVisible()

    def toggle(self) -> None:
        if self.open:
            self.close()
        else:
            self.start()

    def start(self) -> None:
        if self.open or not self.possible():
            return
        self.open = True
        self._room.start_talk()
        self.balloon.start_over()
        self.place()
        self.balloon.show()
        self.balloon.raise_()
        fade_in(self.balloon, MOTION_MS["panel"])
        self.balloon.input.setFocus()

    def ask(self, question: str) -> None:
        self.start()
        if not self.open or self.balloon.waiting:
            return
        self.balloon.ask(question)
        self._room.talk("thinking")
        self.asked.emit(question)

    def answering(self, text: str) -> None:
        """Some more words of the answer."""
        if self.open and self.balloon.waiting and text.strip():
            self._room.talk("writing")
            self.balloon.say(text)

    def answered(self, text: str) -> None:
        if self.open:
            self.balloon.set_waiting(False)
            self.balloon.say(text)
            self._room.talk("idle")

    def failed(self, text: str) -> None:
        if self.open:
            self.balloon.set_waiting(False)
            self.balloon.say(text)
            self._room.talk("worried")

    def close(self) -> None:
        if not self.open:
            return
        self.open = False
        self.balloon.set_waiting(False)
        self.balloon.hide()
        self._room.end_talk()
        self.ended.emit()

    def place(self) -> None:
        """Over his head, wherever he stopped."""
        if not self.open:
            return
        if not self._room.scale:  # the window got too low for the room
            self.close()
            return
        head = self._room.mapTo(self._board, self._room.head())
        self.balloon.point_at(head, self._board.rect().adjusted(8, 8, -8 - SHADOW, -8 - SHADOW))

    def _on_typing(self, writing: bool) -> None:
        if self.open and writing and not self.balloon.waiting:
            self._room.talk("listening")
