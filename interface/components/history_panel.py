"""Conversation list beside the chat: new chat, recent conversations, delete."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from interface.components.icons import icon_size, make_icon
from interface.styles.theme import PALETTE


class HistoryPanel(QFrame):
    """Emits intents; the chat page decides what they do."""

    new_requested = Signal()
    delete_requested = Signal()
    conversation_selected = Signal(str)

    WIDTH = 248

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._updating = False
        self.setObjectName("HistoryPanel")
        self.setFixedWidth(self.WIDTH)
        self.setStyleSheet(f"QFrame#HistoryPanel {{ border-right: 1px solid {PALETTE['border']}; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 20, 12, 12)
        layout.setSpacing(10)

        self.new_button = QPushButton(self)
        self.new_button.setObjectName("SecondaryButton")
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.setIcon(make_icon("plus", PALETTE["text_primary"], 16))
        self.new_button.setIconSize(icon_size(16))
        self.new_button.clicked.connect(self.new_requested.emit)
        layout.addWidget(self.new_button)

        layout.addSpacing(6)
        self.header = QLabel(self)
        self.header.setObjectName("SidebarCaption")
        layout.addWidget(self.header)

        self.list = QListWidget(self)
        self.list.setObjectName("ConversationList")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setWordWrap(False)
        self.list.currentItemChanged.connect(self._on_current_changed)
        layout.addWidget(self.list, stretch=1)

        self.delete_button = QPushButton(self)
        self.delete_button.setObjectName("GhostButton")
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.setIcon(make_icon("trash", PALETTE["text_muted"], 16))
        self.delete_button.setIconSize(icon_size(16))
        self.delete_button.clicked.connect(self.delete_requested.emit)
        layout.addWidget(self.delete_button, alignment=Qt.AlignmentFlag.AlignLeft)

    def set_conversations(self, items: list[tuple[str, str]], active_id: str) -> None:
        """``items`` = [(conversation_id, title)], newest first."""
        self._updating = True
        try:
            self.list.clear()
            selected_row = 0
            for row, (conv_id, title) in enumerate(items):
                item = QListWidgetItem(title)
                item.setData(Qt.ItemDataRole.UserRole, conv_id)
                self.list.addItem(item)
                if conv_id == active_id:
                    selected_row = row
            if self.list.count() > 0:
                self.list.setCurrentRow(selected_row)
        finally:
            self._updating = False

    def set_busy(self, busy: bool) -> None:
        for widget in (self.new_button, self.delete_button, self.list):
            widget.setEnabled(not busy)

    def retranslate(self, new_label: str, header: str, delete_label: str) -> None:
        self.new_button.setText(f"  {new_label}")
        self.header.setText(header)
        self.delete_button.setText(f" {delete_label}")

    def _on_current_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if self._updating or current is None:
            return
        conv_id = current.data(Qt.ItemDataRole.UserRole)
        if conv_id:
            self.conversation_selected.emit(str(conv_id))
