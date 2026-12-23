"""Conversation list beside the chat: new chat, recent conversations, delete."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from interface.components.icons import icon_size, make_icon
from interface.styles.theme import PALETTE


class HistoryPanel(QFrame):
    """Emits intents; the chat page decides what they do."""

    new_requested = Signal()
    delete_requested = Signal()
    conversation_selected = Signal(str)
    search_changed = Signal(str)
    # Context-menu actions on a specific conversation id.
    rename_requested = Signal(str)
    pin_requested = Signal(str, bool)
    export_requested = Signal(str, str)  # id, "md" | "pdf"
    delete_one_requested = Signal(str)

    WIDTH = 248

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._updating = False
        self.setObjectName("HistoryPanel")
        self.setFixedWidth(self.WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 20, 12, 12)
        layout.setSpacing(12)

        self.new_button = QPushButton(self)
        self.new_button.setObjectName("SecondaryButton")
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.setIcon(make_icon("plus", PALETTE["text_primary"], 16))
        self.new_button.setIconSize(icon_size(16))
        self.new_button.clicked.connect(self.new_requested.emit)
        layout.addWidget(self.new_button)
        self.new_button.hide()  # the sidebar, right beside it, already has this button

        self.search = QLineEdit(self)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(make_icon("search", PALETTE["text_muted"], 15), QLineEdit.ActionPosition.LeadingPosition)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(lambda: self.search_changed.emit(self.search.text()))
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        layout.addWidget(self.search)

        layout.addSpacing(8)
        self.header = QLabel(self)
        self.header.setObjectName("SidebarCaption")
        layout.addWidget(self.header)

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
        self._pin_icon = make_icon("pin", PALETTE["accent_text"], 14)
        layout.addWidget(self.list, stretch=1)

        self.delete_button = QPushButton(self)
        self.delete_button.setObjectName("GhostButton")
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.setIcon(make_icon("trash", PALETTE["text_muted"], 16))
        self.delete_button.setIconSize(icon_size(16))
        self.delete_button.clicked.connect(self.delete_requested.emit)
        layout.addWidget(self.delete_button, alignment=Qt.AlignmentFlag.AlignLeft)
        # Deleting lives in each conversation's menu and the chat's "⋯" menu (with Desfazer),
        # not as a loose button whose target is unclear.
        self.delete_button.hide()

    def set_conversations(self, items: list[tuple[str, str, bool]], active_id: str) -> None:
        """``items`` = [(conversation_id, title, pinned)], pinned first then newest."""
        self._updating = True
        try:
            self.list.clear()
            selected_row = 0
            for row, (conv_id, title, pinned) in enumerate(items):
                item = QListWidgetItem(title)
                item.setData(Qt.ItemDataRole.UserRole, conv_id)
                item.setData(Qt.ItemDataRole.UserRole + 1, pinned)
                if pinned:
                    item.setIcon(self._pin_icon)
                self.list.addItem(item)
                if conv_id == active_id:
                    selected_row = row
            if self.list.count() > 0:
                self.list.setCurrentRow(selected_row)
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
        for widget in (self.new_button, self.delete_button, self.list):
            widget.setEnabled(not busy)

    def set_menu_labels(self, **labels: str) -> None:
        """rename, pin, unpin, export_md, export_pdf, delete, search_placeholder."""
        self._menu_labels = labels
        self.search.setPlaceholderText(labels.get("search_placeholder", ""))

    def _show_menu(self, position) -> None:
        item = self.list.itemAt(position)
        if item is None:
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
