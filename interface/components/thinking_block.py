"""Collapsible block showing the model's reasoning, streamed live while it thinks."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QFrame, QPushButton, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget

from interface.components.icons import icon_size, make_icon
from interface.styles.theme import PALETTE


class _ReasoningView(QTextBrowser):
    """Plain-text view that grows with its content up to a cap, then scrolls."""

    def __init__(self, max_height: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ThinkingText")
        self._max_height = max_height
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(0)
        self.document().contentsChanged.connect(self.update_height)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.update_height()

    def update_height(self) -> None:
        width = self.viewport().width()
        if width > 20:
            self.document().setTextWidth(width)
        content = int(self.document().size().height()) + 4
        self.setFixedHeight(max(18, min(self._max_height, content)))

    def scroll_to_end(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())


class ThinkingBlock(QWidget):
    """Header toggle ("Pensando…" / "Ver raciocínio") plus an indented reasoning view.

    While live it stays expanded and follows the stream; when the answer starts it
    collapses so the reply gets the attention, and the user can reopen it.
    """

    LIVE_MAX_HEIGHT = 180
    FULL_MAX_HEIGHT = 360

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._live = False
        self._expanded = True
        self._pending = ""
        self._labels = {"live": "Thinking", "show": "Show reasoning", "hide": "Hide reasoning"}
        self._dots = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._toggle = QPushButton(self)
        self._toggle.setObjectName("ThinkingToggle")
        self._toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle.setIconSize(icon_size(14))
        self._toggle.clicked.connect(self._on_toggle)
        layout.addWidget(self._toggle, alignment=Qt.AlignmentFlag.AlignLeft)

        self._body = QFrame(self)
        self._body.setObjectName("ThinkingBody")
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(12, 2, 4, 2)
        self._view = _ReasoningView(self.LIVE_MAX_HEIGHT, self._body)
        body_layout.addWidget(self._view)
        layout.addWidget(self._body)

        # Coalesce token deltas (~25 FPS) so long reasoning streams stay smooth.
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(40)
        self._flush_timer.timeout.connect(self._flush)

        self._dots_timer = QTimer(self)
        self._dots_timer.setInterval(450)
        self._dots_timer.timeout.connect(self._tick_dots)

        self.setVisible(False)
        self._refresh_header()

    # ----- public API ------------------------------------------------------

    def set_labels(self, live: str, show: str, hide: str) -> None:
        self._labels = {"live": live, "show": show, "hide": hide}
        self._refresh_header()

    def start_live(self) -> None:
        self._live = True
        self._expanded = True
        self._view._max_height = self.LIVE_MAX_HEIGHT
        self.setVisible(True)
        self._body.setVisible(True)
        self._dots_timer.start()
        self._refresh_header()

    def append(self, delta: str) -> None:
        if not self._live:
            self.start_live()
        self._pending += delta
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def finish(self) -> None:
        """Stop the live view and collapse (no-op if there was no reasoning)."""
        self._flush()
        self._dots_timer.stop()
        self._live = False
        if not self.has_text():
            self.setVisible(False)
            return
        self._set_expanded(False)

    def set_text(self, text: str) -> None:
        """Show stored reasoning (history re-render), collapsed."""
        self._view.setPlainText(text.strip())
        self._live = False
        self.setVisible(bool(text.strip()))
        self._set_expanded(False)

    def has_text(self) -> bool:
        return bool(self._view.toPlainText().strip())

    # ----- internals -------------------------------------------------------

    def _flush(self) -> None:
        if not self._pending:
            return
        text, self._pending = self._pending, ""
        if not self.has_text():
            text = text.lstrip()
        cursor = QTextCursor(self._view.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        self._view.update_height()
        self._view.scroll_to_end()

    def _tick_dots(self) -> None:
        self._dots = (self._dots + 1) % 4
        self._refresh_header()

    def _on_toggle(self) -> None:
        if self._live:
            return
        self._set_expanded(not self._expanded)

    def _set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self._view._max_height = self.FULL_MAX_HEIGHT
        self._body.setVisible(expanded)
        if expanded:
            self._view.update_height()
        self._refresh_header()

    def _refresh_header(self) -> None:
        if self._live:
            text = self._labels["live"] + "." * self._dots
            icon = "think"
            color = PALETTE["accent_text"]
        else:
            text = self._labels["hide"] if self._expanded else self._labels["show"]
            icon = "chevron-down" if self._expanded else "chevron-right"
            color = PALETTE["text_muted"]
        self._toggle.setText(f" {text}")
        self._toggle.setIcon(make_icon(icon, color, 14))
        self._toggle.setProperty("live", self._live)
        self._toggle.style().unpolish(self._toggle)
        self._toggle.style().polish(self._toggle)
