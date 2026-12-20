"""A short notice at the bottom of the window, optionally with an action ("Desfazer")."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from interface.components.icons import icon_size, make_icon
from interface.motion import fade_in
from interface.styles.theme import PALETTE, px


class Toast(QFrame):
    """Floats over its parent window, centred near the bottom; hides itself."""

    MARGIN = 24

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("Toast")
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 8, 8, 8)
        row.setSpacing(8)
        self._text = QLabel(self)
        self._text.setObjectName("ToastText")
        row.addWidget(self._text, stretch=1)
        self._action = QPushButton(self)
        self._action.setObjectName("ToastAction")
        self._action.setCursor(Qt.CursorShape.PointingHandCursor)
        self._action.clicked.connect(self._on_action)
        row.addWidget(self._action)
        self._close = QPushButton(self)
        self._close.setObjectName("IconButton")
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.setIcon(make_icon("close", PALETTE["text_muted"], 14))
        self._close.setIconSize(icon_size(14))
        self._close.setFixedSize(px(28), px(28))
        self._close.clicked.connect(self.hide)
        row.addWidget(self._close)
        self._callback: Callable[[], None] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(
        self,
        text: str,
        action: str | None = None,
        on_action: Callable[[], None] | None = None,
        seconds: float = 4.0,
        close_label: str = "",
    ) -> None:
        self._text.setText(text)
        self._callback = on_action
        self._action.setVisible(bool(action))
        self._action.setText(action or "")
        self._close.setToolTip(close_label)
        self._close.setAccessibleName(close_label)
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()
        fade_in(self, 180)
        self._timer.start(int(seconds * 1000))

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        width = min(max(self.sizeHint().width(), px(320)), parent.width() - 2 * self.MARGIN)
        self.resize(width, self.sizeHint().height())
        self.move((parent.width() - width) // 2, parent.height() - self.height() - self.MARGIN)

    def _on_action(self) -> None:
        callback, self._callback = self._callback, None
        self.hide()
        if callback is not None:
            callback()
