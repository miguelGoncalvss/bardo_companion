"""Floating quick-ask box (Ctrl+Alt+B): ask without opening the whole app."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from interface.components.markdown_renderer import MarkdownRenderer
from interface.components.mascot import MascotWidget
from interface.components.pane import Pane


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
        outer.setSpacing(0)
        # Bardo stands on the edge of the little window.
        stand = QHBoxLayout()
        stand.addStretch(1)
        self.mascot = MascotWidget(height=68, parent=self)
        stand.addWidget(self.mascot)
        stand.addSpacing(24)
        outer.addLayout(stand)
        outer.addSpacing(-4)
        self._panel = Pane(closable=True, parent=self)
        self._panel.strip.close_requested.connect(self.hide)
        outer.addWidget(self._panel)
        self.mascot.raise_()
        layout = QVBoxLayout()
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(12)
        self._panel.body.addLayout(layout)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.input = QLineEdit(self._panel)
        self.input.setObjectName("ComposerInput")
        self.input.returnPressed.connect(self._submit)
        row.addWidget(self.input, stretch=1)
        self.ask_button = QPushButton(self._panel)
        self.ask_button.setObjectName("PrimaryButton")
        self.ask_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ask_button.clicked.connect(self._submit)
        row.addWidget(self.ask_button)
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
        self.open_button.setObjectName("TextAction")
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

    def retranslate(self, title: str, ask: str, placeholder: str, hint: str, open_label: str) -> None:
        self._panel.set_title(title)
        self.ask_button.setText(ask)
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
