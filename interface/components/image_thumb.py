"""Clickable image thumbnail (opens the file), optionally with a remove button."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QMouseEvent, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from interface.components.icons import icon_size, make_icon
from interface.styles.theme import PALETTE


class _OpenOnClickLabel(QLabel):
    def __init__(self, path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = path

    def mousePressEvent(self, event: QMouseEvent) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._path))
        super().mousePressEvent(event)


class ImageThumb(QWidget):
    removed = Signal(str)

    def __init__(self, path: str, height: int = 64, removable: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.path = path
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            pixmap = pixmap.scaledToHeight(height)
        self._label = _OpenOnClickLabel(path, self)
        self._label.setPixmap(pixmap)
        self._label.setObjectName("ImageThumb")
        self._label.setToolTip(Path(path).name)
        self._label.setCursor(Qt.CursorShape.PointingHandCursor)
        width = max(24, pixmap.width())
        self.setFixedSize(width, height)
        self._label.setGeometry(0, 0, width, height)
        if removable:
            button = QPushButton(self)
            button.setObjectName("ThumbRemove")
            button.setIcon(make_icon("close", PALETTE["text_primary"], 12, 2.2))
            button.setIconSize(icon_size(12))
            button.setFixedSize(20, 20)
            button.move(width - 22, 2)
            button.clicked.connect(lambda: self.removed.emit(self.path))
