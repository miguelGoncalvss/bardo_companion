"""Chat composer: multi-line input, "Pensar" toggle, attachments and send/stop buttons."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from interface.attachments import is_image_file
from interface.components.file_chip import FileChip
from interface.components.icons import icon_size, make_icon
from interface.components.image_thumb import ImageThumb
from interface.styles.theme import PALETTE, px, repolish


class ChatInputEdit(QPlainTextEdit):
    """Multi-line chat input where Enter submits and Shift+Enter inserts a newline."""

    submit_requested = Signal()
    focus_changed = Signal(bool)
    image_pasted = Signal(object)  # QImage

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ComposerInput")
        self.setFixedHeight(px(48))
        self.setTabChangesFocus(True)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        """Pasting a screenshot (Ctrl+V) attaches it instead of inserting nothing."""
        if source.hasImage():
            self.image_pasted.emit(source.imageData())
            return
        super().insertFromMimeData(source)

    page_requested = Signal(int)  # PageUp (-1) / PageDown (+1): scroll the messages

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self.page_requested.emit(-1 if event.key() == Qt.Key.Key_PageUp else 1)
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            event.accept()
            self.submit_requested.emit()
            return
        super().keyPressEvent(event)


class Composer(QFrame):
    """The message field, with what can go along with the message under it."""

    submit_requested = Signal()
    stop_requested = Signal()
    attach_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Composer")
        self._attachments: list[str] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        # Images waiting to be sent with the next message.
        self._strip_host = QWidget(self)
        self._strip = QHBoxLayout(self._strip_host)
        self._strip.setContentsMargins(0, 4, 0, 4)
        self._strip.setSpacing(8)
        self._strip.addStretch(1)
        self._strip_host.setVisible(False)
        outer.addWidget(self._strip_host)

        self.input = ChatInputEdit(self)
        self.input.submit_requested.connect(self.submit_requested.emit)
        self.input.focus_changed.connect(self._on_focus)
        outer.addWidget(self.input)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        outer.addLayout(bar)

        # Each button says what it does; without room for the names, only pictures are left.
        self.think_button = self._tool("think", checkable=True)
        # "Programador": answer with the programming model, whatever the question.
        self.code_button = self._tool("code", checkable=True)
        self.code_button.setVisible(False)
        # The project folder BardoCode works in during this conversation.
        self.folder_button = self._tool("folder")
        self.attach_button = self._tool("image")
        self.attach_button.clicked.connect(self.attach_requested.emit)
        self.mic_button = self._tool("mic")
        self.mic_button.setVisible(False)
        self._tools = (
            self.think_button,
            self.code_button,
            self.folder_button,
            self.attach_button,
            self.mic_button,
        )
        for button in self._tools:
            bar.addWidget(button)
        bar.addStretch(1)

        self.send_button = QPushButton(self)
        self.send_button.setObjectName("SendButton")
        self.send_button.clicked.connect(self.submit_requested.emit)
        self.stop_button = QPushButton(self)
        self.stop_button.setObjectName("StopButton")
        self.stop_button.setVisible(False)
        self.stop_button.clicked.connect(self.stop_requested.emit)
        for button in (self.send_button, self.stop_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(px(36))
            bar.addWidget(button)
        self._labels: dict[QPushButton, str] = {}

    def _tool(self, icon: str, checkable: bool = False) -> QPushButton:
        button = QPushButton(self)
        button.setObjectName("ToggleChip")
        button.setCheckable(checkable)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIcon(make_icon(icon, PALETTE["text_secondary"], 16))
        button.setIconSize(icon_size(16))
        button.setMinimumHeight(px(32))
        return button

    def set_label(self, button: QPushButton, label: str) -> None:
        self._labels[button] = label
        button.setAccessibleName(label)
        self._fit_labels()

    def _fit_labels(self) -> None:
        """Names while they fit in the row; pictures alone when they do not."""
        shown = [b for b in self._tools if not b.isHidden()]
        needed = self.send_button.sizeHint().width() + 24
        for button in shown:
            text = self._labels.get(button, "")
            needed += button.fontMetrics().horizontalAdvance(text) + px(62)
        fits = needed <= max(self.width(), 1)
        for button in self._tools:
            text = f" {self._labels.get(button, '')}".rstrip() if fits else ""
            if button.text() != text:
                button.setText(text)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_labels()

    def set_generating(self, generating: bool) -> None:
        self.send_button.setVisible(not generating)
        self.stop_button.setVisible(generating)
        self.stop_button.setEnabled(generating)
        self.input.setReadOnly(generating)

    # ----- attachments --------------------------------------------------------

    def add_attachment(self, path: str) -> None:
        if path in self._attachments:
            return
        self._attachments.append(path)
        widget: QWidget
        if is_image_file(path):
            widget = ImageThumb(path, height=56, removable=True, parent=self._strip_host)
        else:
            widget = FileChip(path, removable=True, parent=self._strip_host)
        widget.removed.connect(self.remove_attachment)  # type: ignore[attr-defined]
        self._strip.insertWidget(self._strip.count() - 1, widget)
        self._strip_host.setVisible(True)

    def remove_attachment(self, path: str) -> None:
        if path in self._attachments:
            self._attachments.remove(path)
        for index in range(self._strip.count()):
            item = self._strip.itemAt(index)
            widget = item.widget() if item is not None else None
            if isinstance(widget, ImageThumb | FileChip) and widget.path == path:
                self._strip.removeWidget(widget)
                widget.deleteLater()
                break
        self._strip_host.setVisible(bool(self._attachments))

    def attachments(self) -> list[str]:
        return list(self._attachments)

    def image_attachments(self) -> list[str]:
        return [p for p in self._attachments if is_image_file(p)]

    def file_attachments(self) -> list[str]:
        return [p for p in self._attachments if not is_image_file(p)]

    def clear_attachments(self) -> None:
        for path in list(self._attachments):
            self.remove_attachment(path)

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
