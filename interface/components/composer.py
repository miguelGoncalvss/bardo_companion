"""Chat composer: multi-line input, "Pensar" toggle, attachments and send/stop buttons."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from interface.components.icons import icon_size, make_icon
from interface.styles.theme import PALETTE, repolish


class ChatInputEdit(QPlainTextEdit):
    """Multi-line chat input where Enter submits and Shift+Enter inserts a newline."""

    submit_requested = Signal()
    focus_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ComposerInput")
        self.setFixedHeight(48)
        self.setTabChangesFocus(True)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            event.accept()
            self.submit_requested.emit()
            return
        super().keyPressEvent(event)


class Composer(QFrame):
    """Rounded input box with the reasoning toggle on the left and send/stop on the right.

    ``extra_left`` lets the page add more controls (e.g. attach image, microphone) next
    to the "Pensar" chip without the composer knowing about them.
    """

    submit_requested = Signal()
    stop_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Composer")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 8, 8)
        outer.setSpacing(4)

        self.input = ChatInputEdit(self)
        self.input.submit_requested.connect(self.submit_requested.emit)
        self.input.focus_changed.connect(self._on_focus)
        outer.addWidget(self.input)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        outer.addLayout(bar)

        self.think_button = QPushButton(self)
        self.think_button.setObjectName("ToggleChip")
        self.think_button.setCheckable(True)
        self.think_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.think_button.setIconSize(icon_size(15))
        self.think_button.setFixedHeight(28)
        bar.addWidget(self.think_button, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.extra_left = QHBoxLayout()
        self.extra_left.setSpacing(6)
        bar.addLayout(self.extra_left)
        bar.addStretch(1)

        self.send_button = QPushButton(self)
        self.send_button.setObjectName("SendButton")
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.setFixedSize(36, 36)
        self.send_button.setIcon(make_icon("send", "#FFFFFF", 18, 2.0))
        self.send_button.setIconSize(icon_size(18))
        self.send_button.clicked.connect(self.submit_requested.emit)
        bar.addWidget(self.send_button, alignment=Qt.AlignmentFlag.AlignBottom)

        self.stop_button = QPushButton(self)
        self.stop_button.setObjectName("StopButton")
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setFixedSize(36, 36)
        self.stop_button.setIcon(make_icon("stop", PALETTE["text_primary"], 18))
        self.stop_button.setIconSize(icon_size(18))
        self.stop_button.setVisible(False)
        self.stop_button.clicked.connect(self.stop_requested.emit)
        bar.addWidget(self.stop_button, alignment=Qt.AlignmentFlag.AlignBottom)

    def set_generating(self, generating: bool) -> None:
        self.send_button.setVisible(not generating)
        self.stop_button.setVisible(generating)
        self.stop_button.setEnabled(generating)
        self.input.setReadOnly(generating)

    def text(self) -> str:
        return self.input.toPlainText()

    def clear_silently(self) -> None:
        """Clear without emitting textChanged (avoids mood flicker on send)."""
        self.input.blockSignals(True)
        self.input.clear()
        self.input.blockSignals(False)

    def _on_focus(self, focused: bool) -> None:
        self.setProperty("focused", focused)
        repolish(self)
