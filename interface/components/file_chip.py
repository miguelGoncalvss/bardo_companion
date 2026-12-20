"""Chip for an attached document: icon + file name; click opens it, optional remove button."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from interface.attachments import display_name
from interface.components.icons import icon_pixmap, icon_size, make_icon
from interface.styles.theme import PALETTE

_KIND = {".pdf": "PDF", ".docx": "Word", ".md": "Markdown", ".markdown": "Markdown", ".txt": "Texto"}


class FileChip(QFrame):
    removed = Signal(str)

    def __init__(self, path: str, removable: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self.setObjectName("FileChip")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        name = display_name(path)
        suffix = Path(name).suffix.lower()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 8 if removable else 12, 8)
        layout.setSpacing(8)
        icon = QLabel(self)
        icon.setPixmap(icon_pixmap("file", PALETTE["accent_text"], 22))
        layout.addWidget(icon)
        texts = QLabel(self)
        kind = _KIND.get(suffix, suffix.lstrip(".").upper() or "Arquivo")
        short = name if len(name) <= 34 else name[:31] + "…"
        texts.setText(f"<b>{short}</b><br><span style='color:{PALETTE['text_muted']}'>{kind}</span>")
        texts.setObjectName("FileChipText")
        layout.addWidget(texts)
        self.setToolTip(name)
        if removable:
            button = QPushButton(self)
            button.setObjectName("ThumbRemove")
            button.setIcon(make_icon("close", PALETTE["text_primary"], 12, 2.2))
            button.setIconSize(icon_size(12))
            button.setFixedSize(20, 20)
            button.clicked.connect(lambda: self.removed.emit(self.path))
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)

    def mousePressEvent(self, event) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))
        super().mousePressEvent(event)
