"""Bardo asks for permission inside the conversation, under the reply he is writing.

Answered, the card shrinks to one line that stays as a record of what was allowed or not.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from interface.components.mascot import MascotWidget
from interface.motion import fade_in


class ConfirmCard(QFrame):
    answered = Signal(bool)

    def __init__(
        self,
        title: str,
        what: str,
        details: str = "",
        note: str = "",
        *,
        allow: str,
        deny: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ConfirmCard")
        self._open = True
        across = QHBoxLayout(self)
        across.setContentsMargins(16, 12, 16, 12)
        across.setSpacing(16)
        self._bardo = MascotWidget(height=72, parent=self)
        self._bardo.set_state("present")
        across.addWidget(self._bardo, alignment=Qt.AlignmentFlag.AlignVCenter)
        column = QVBoxLayout()
        across.addLayout(column, stretch=1)
        column.setSpacing(8)
        self.title = self._text(title, "ConfirmTitle")
        self.what = self._text(what, "ConfirmWhat")
        self.details = self._text(details, "SectionHint")
        self.note = self._text(note, "SectionHint")
        for label in (self.title, self.what, self.details, self.note):
            label.setVisible(bool(label.text()))
            column.addWidget(label)
        self._buttons = QWidget(self)
        row = QHBoxLayout(self._buttons)
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(12)
        row.addStretch(1)
        self.allow_button = QPushButton(allow, self._buttons)
        self.allow_button.setObjectName("PrimaryButton")
        self.deny_button = QPushButton(deny, self._buttons)
        self.deny_button.setObjectName("SecondaryButton")
        for button, answer in ((self.deny_button, False), (self.allow_button, True)):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, a=answer: self._answer(a))
            row.addWidget(button)
        column.addWidget(self._buttons)

    def _text(self, text: str, name: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)  # names and commands are not markup
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    @property
    def is_open(self) -> bool:
        return self._open

    def _answer(self, allowed: bool) -> None:
        if self._open:
            self._open = False
            self.answered.emit(allowed)

    def settle(self, summary: str) -> None:
        """Close the question and leave one line saying how it ended."""
        self._open = False
        for widget in (self._bardo, self.what, self.details, self.note, self._buttons):
            widget.hide()
        self.title.setText(summary)
        self.title.setObjectName("SectionHint")
        self.setProperty("settled", True)
        for widget in (self, self.title):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(16, 4, 16, 4)

    def appear(self) -> None:
        self.show()
        fade_in(self)
