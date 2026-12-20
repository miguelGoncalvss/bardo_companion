"""Floating quick-ask box (Ctrl+Alt+B): ask without opening the whole app."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from interface.components.markdown_renderer import MarkdownRenderer
from interface.components.mascot import MascotWidget


class QuickAskWindow(QWidget):
    """Spotlight-style box. The page that owns the chat streams the answer into it."""

    ask = Signal(str)
    open_chat_requested = Signal()

    WIDTH = 620
    MAX_ANSWER_HEIGHT = 320

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(self.WIDTH)
        self._renderer = MarkdownRenderer()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._panel = QFrame(self)
        self._panel.setObjectName("QuickPanel")
        outer.addWidget(self._panel)
        layout = QVBoxLayout(self._panel)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.mascot = MascotWidget(height=40, head_only=True, parent=self._panel)
        row.addWidget(self.mascot)
        self.input = QLineEdit(self._panel)
        self.input.setObjectName("QuickInput")
        self.input.returnPressed.connect(self._submit)
        row.addWidget(self.input, stretch=1)
        layout.addLayout(row)

        self.answer = QTextBrowser(self._panel)
        self.answer.setObjectName("MessageContent")
        self.answer.setOpenExternalLinks(True)
        self.answer.setFixedHeight(36)
        self.answer.setVisible(False)
        layout.addWidget(self.answer)

        footer = QHBoxLayout()
        self.hint = QLabel(self._panel)
        self.hint.setObjectName("MutedText")
        footer.addWidget(self.hint, stretch=1)
        self.open_button = QPushButton(self._panel)
        self.open_button.setObjectName("GhostButton")
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button.clicked.connect(self.open_chat_requested.emit)
        footer.addWidget(self.open_button)
        layout.addLayout(footer)

    def summon(self) -> None:
        """Show centred near the top of the screen under the cursor, ready to type."""
        screen = QGuiApplication.screenAt(self.cursor().pos()) or QGuiApplication.primaryScreen()
        geometry = screen.availableGeometry()
        self.adjustSize()
        self.move(geometry.center().x() - self.WIDTH // 2, geometry.top() + int(geometry.height() * 0.18))
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        self.input.selectAll()

    def show_answer(self, markdown_text: str) -> None:
        self.answer.setVisible(True)
        self.answer.setHtml(self._renderer.render(markdown_text))
        # Grow with the answer (short replies stay compact), scroll beyond MAX_ANSWER_HEIGHT.
        document = self.answer.document()
        document.setTextWidth(max(200, self.answer.viewport().width()))
        self.answer.setFixedHeight(int(min(self.MAX_ANSWER_HEIGHT, max(36, document.size().height() + 12))))
        bar = self.answer.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.adjustSize()

    def retranslate(self, placeholder: str, hint: str, open_label: str) -> None:
        self.input.setPlaceholderText(placeholder)
        self.hint.setText(hint)
        self.open_button.setText(open_label)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.show_answer("…")
            self.ask.emit(text)
