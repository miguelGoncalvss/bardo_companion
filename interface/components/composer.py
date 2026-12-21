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
    """Rounded input box with the reasoning toggle on the left and send/stop on the right.

    ``extra_left`` lets the page add more controls (e.g. attach image, microphone) next
    to the "Pensar" chip without the composer knowing about them.
    """

    submit_requested = Signal()
    stop_requested = Signal()
    attach_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Composer")
        self._attachments: list[str] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 8, 8, 8)
        outer.setSpacing(4)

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

        self.think_button = QPushButton(self)
        self.think_button.setObjectName("ToggleChip")
        self.think_button.setCheckable(True)
        self.think_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.think_button.setIconSize(icon_size(15))
        self.think_button.setFixedHeight(px(28))
        bar.addWidget(self.think_button, alignment=Qt.AlignmentFlag.AlignVCenter)

        # "Programador": answer with the programming model, whatever the question.
        self.code_button = QPushButton(self)
        self.code_button.setObjectName("ToggleChip")
        self.code_button.setCheckable(True)
        self.code_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.code_button.setIconSize(icon_size(15))
        self.code_button.setFixedHeight(px(28))
        self.code_button.setVisible(False)
        bar.addWidget(self.code_button, alignment=Qt.AlignmentFlag.AlignVCenter)

        # "Pasta": the project folder BardoCode works in during this conversation.
        self.folder_button = QPushButton(self)
        self.folder_button.setObjectName("IconButton")
        self.folder_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.folder_button.setIcon(make_icon("folder", PALETTE["text_secondary"], 17))
        self.folder_button.setIconSize(icon_size(17))
        self.folder_button.setFixedSize(px(30), px(30))
        bar.addWidget(self.folder_button, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.attach_button = QPushButton(self)
        self.attach_button.setObjectName("IconButton")
        self.attach_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.attach_button.setIcon(make_icon("image", PALETTE["text_secondary"], 17))
        self.attach_button.setIconSize(icon_size(17))
        self.attach_button.setFixedSize(px(30), px(30))
        self.attach_button.clicked.connect(self.attach_requested.emit)
        bar.addWidget(self.attach_button, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.extra_left = QHBoxLayout()
        self.extra_left.setSpacing(8)
        bar.addLayout(self.extra_left)
        bar.addStretch(1)

        self.send_button = QPushButton(self)
        self.send_button.setObjectName("SendButton")
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.setFixedSize(px(36), px(36))
        self.send_button.setIcon(make_icon("send", "#FFFFFF", 18, 2.0))
        self.send_button.setIconSize(icon_size(18))
        self.send_button.clicked.connect(self.submit_requested.emit)
        bar.addWidget(self.send_button, alignment=Qt.AlignmentFlag.AlignBottom)

        self.stop_button = QPushButton(self)
        self.stop_button.setObjectName("StopButton")
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setFixedSize(px(36), px(36))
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
