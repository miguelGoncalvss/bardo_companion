"""Conversation list beside the chat: new chat, search, and the conversations by day."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from interface.components.icons import icon_size, make_icon
from interface.components.layout import divider
from interface.components.pane import Pane
from interface.components.pixel import pixel_icon
from interface.styles.theme import PALETTE, px


@dataclass(frozen=True)
class ConversationEntry:
    id: str
    title: str
    group: str  # "Hoje", "Ontem", "Fixadas"...
    pinned: bool = False
    project: bool = False  # has a BardoCode folder


class HistoryPanel(Pane):
    """Emits intents; the chat page decides what they do."""

    new_requested = Signal()
    conversation_selected = Signal(str)
    search_changed = Signal(str)
    # Context-menu actions on a specific conversation id.
    rename_requested = Signal(str)
    pin_requested = Signal(str, bool)
    export_requested = Signal(str, str)  # id, "md" | "pdf"
    delete_one_requested = Signal(str)

    WIDTH = 256

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(closable=True, parent=parent)
        self._updating = False
        self.setFixedWidth(self.WIDTH)
        top = QWidget(self)
        layout = QVBoxLayout(top)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        self.body.addWidget(top)
        self.body.addWidget(divider(self))

        self.new_button = QPushButton(self)
        self.new_button.setObjectName("SecondaryButton")
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.clicked.connect(self.new_requested.emit)
        layout.addWidget(self.new_button)

        self.search = QLineEdit(self)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(make_icon("search", PALETTE["text_muted"], 15), QLineEdit.ActionPosition.LeadingPosition)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(lambda: self.search_changed.emit(self.search.text()))
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        layout.addWidget(self.search)

        self.list = QListWidget(self)
        self.list.setObjectName("ConversationList")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setWordWrap(False)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.list.installEventFilter(self)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)
        self._menu_labels: dict[str, str] = {}
        self._chat_icon, self._folder_icon = pixel_icon("sm-chat"), pixel_icon("sm-folder")
        self.list.setIconSize(icon_size(px(16)))
        self.body.addWidget(self.list, stretch=1)

    def set_conversations(self, items: list[ConversationEntry], active_id: str) -> None:
        """Pinned first, then newest; a heading opens each group of days."""
        self._updating = True
        try:
            self.list.clear()
            group = None
            for entry in items:
                if entry.group != group:
                    group = entry.group
                    heading = QListWidgetItem(group)
                    heading.setFlags(Qt.ItemFlag.NoItemFlags)
                    self.list.addItem(heading)
                item = QListWidgetItem(self._folder_icon if entry.project else self._chat_icon, entry.title)
                item.setToolTip(entry.title)
                item.setData(Qt.ItemDataRole.UserRole, entry.id)
                item.setData(Qt.ItemDataRole.UserRole + 1, entry.pinned)
                self.list.addItem(item)
                if entry.id == active_id or self.list.currentItem() is None:
                    self.list.setCurrentItem(item)
        finally:
            self._updating = False

    def eventFilter(self, obj, event) -> bool:
        """F2 renames and Delete removes the selected conversation (keyboard users)."""
        if obj is self.list and event.type() == QEvent.Type.KeyPress:
            item = self.list.currentItem()
            if item is not None and event.key() in (Qt.Key.Key_F2, Qt.Key.Key_Delete):
                conv_id = str(item.data(Qt.ItemDataRole.UserRole))
                if event.key() == Qt.Key.Key_F2:
                    self.rename_requested.emit(conv_id)
                else:
                    self.delete_one_requested.emit(conv_id)
                return True
        return super().eventFilter(obj, event)

    def set_busy(self, busy: bool) -> None:
        for widget in (self.new_button, self.list):
            widget.setEnabled(not busy)

    def set_menu_labels(self, **labels: str) -> None:
        """rename, pin, unpin, export_md, export_pdf, delete, search_placeholder."""
        self._menu_labels = labels
        self.search.setPlaceholderText(labels.get("search_placeholder", ""))

    def _show_menu(self, position) -> None:
        item = self.list.itemAt(position)
        if item is None or not item.data(Qt.ItemDataRole.UserRole):
            return
        conv_id = str(item.data(Qt.ItemDataRole.UserRole))
        pinned = bool(item.data(Qt.ItemDataRole.UserRole + 1))
        labels = self._menu_labels
        menu = QMenu(self)
        menu.addAction(labels.get("rename", "Rename"), lambda: self.rename_requested.emit(conv_id))
        menu.addAction(
            labels.get("unpin" if pinned else "pin", "Pin"), lambda: self.pin_requested.emit(conv_id, not pinned)
        )
        menu.addSeparator()
        menu.addAction(labels.get("export_md", "Markdown"), lambda: self.export_requested.emit(conv_id, "md"))
        menu.addAction(labels.get("export_pdf", "PDF"), lambda: self.export_requested.emit(conv_id, "pdf"))
        menu.addSeparator()
        menu.addAction(labels.get("delete", "Delete"), lambda: self.delete_one_requested.emit(conv_id))
        menu.exec(self.list.viewport().mapToGlobal(position))

    def retranslate(self, new_label: str, title: str) -> None:
        self.new_button.setText(new_label)
        self.set_title(title)

    def _on_current_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if self._updating or current is None:
            return
        conv_id = current.data(Qt.ItemDataRole.UserRole)
        if conv_id:
            self.conversation_selected.emit(str(conv_id))
