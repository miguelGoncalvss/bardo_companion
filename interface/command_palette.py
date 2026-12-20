"""Ctrl+K: one field for pages, actions and conversations."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from interface.components.icons import make_icon
from interface.styles.theme import PALETTE, px


@dataclass
class Command:
    title: str
    group: str  # shown on the right ("Página", "Ação", "Conversa")
    run: Callable[[], None]
    icon: str = "chevron-right"
    keywords: list[str] = field(default_factory=list)


def fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in plain if not unicodedata.combining(ch))


def score(command: Command, query: str) -> int | None:
    """Lower is better; None = no match. Words of the query must start words of the command."""
    if not query:
        return 0
    words = re.findall(r"\w+", fold(" ".join([command.title, *command.keywords])))
    parts = re.findall(r"\w+", fold(query))
    if not all(any(word.startswith(part) for word in words) for part in parts):
        return None
    return 0 if fold(command.title).startswith(fold(query)) else 1


class CommandPalette(QDialog):
    """A frameless box over the window; Enter runs the highlighted command."""

    MAX_RESULTS = 12

    def __init__(
        self,
        parent: QWidget,
        commands: list[Command],
        conversations: Callable[[str], list[Command]],
        placeholder: str,
        empty_text: str,
    ) -> None:
        super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setModal(True)
        self.setObjectName("CommandPalette")
        self._commands = commands
        self._conversations = conversations
        self._empty_text = empty_text
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame(self)
        frame.setObjectName("PaletteFrame")
        outer.addWidget(frame)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        self.input = QLineEdit(frame)
        self.input.setObjectName("PaletteInput")
        self.input.setPlaceholderText(placeholder)
        self.input.addAction(make_icon("search", PALETTE["text_muted"], 16), QLineEdit.ActionPosition.LeadingPosition)
        self.input.textChanged.connect(self._filter)
        self.input.installEventFilter(self)
        layout.addWidget(self.input)
        self.list = QListWidget(frame)
        self.list.setObjectName("PaletteList")
        self.list.itemActivated.connect(self._run_item)
        self.list.itemClicked.connect(self._run_item)
        layout.addWidget(self.list)
        self._empty = QLabel(empty_text, frame)
        self._empty.setObjectName("MutedText")
        self._empty.setVisible(False)
        layout.addWidget(self._empty)
        self._shown: list[Command] = []
        self.setFixedWidth(px(560))
        self._filter("")

    def popup(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            origin = parent.mapToGlobal(parent.rect().topLeft())
            self.move(origin.x() + (parent.width() - self.width()) // 2, origin.y() + px(96))
        self.input.setFocus()
        self.open()

    def results(self) -> list[str]:
        return [c.title for c in self._shown]

    def _filter(self, text: str) -> None:
        query = text.strip()
        ranked = [(s, i, c) for i, c in enumerate(self._commands) if (s := score(c, query)) is not None]
        ranked.sort(key=lambda item: (item[0], item[1]))
        shown = [c for _s, _i, c in ranked]
        shown += self._conversations(query)
        self._shown = shown[: self.MAX_RESULTS]
        self.list.clear()
        for command in self._shown:
            item = QListWidgetItem(make_icon(command.icon, PALETTE["text_muted"], 16), f"{command.title}")
            item.setToolTip(command.group)
            item.setData(Qt.ItemDataRole.UserRole + 1, command.group)
            self.list.addItem(item)
        self.list.setVisible(bool(self._shown))
        self._empty.setVisible(not self._shown)
        if self._shown:
            self.list.setCurrentRow(0)
        rows = min(len(self._shown), 8)
        row_height = self.list.sizeHintForRow(0) if self._shown else px(36)
        self.list.setFixedHeight(max(1, rows) * max(row_height, px(32)) + 2 * self.list.frameWidth() + 4)
        self.adjustSize()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.input and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.list.count():
                step = 1 if key == Qt.Key.Key_Down else -1
                self.list.setCurrentRow((self.list.currentRow() + step) % self.list.count())
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.run_current()
                return True
        return super().eventFilter(watched, event)

    def run_current(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self._run_item(item)

    def _run_item(self, item: QListWidgetItem) -> None:
        row = self.list.row(item)
        if 0 <= row < len(self._shown):
            command = self._shown[row]
            self.accept()
            command.run()
