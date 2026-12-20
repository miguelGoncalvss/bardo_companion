"""Clickable image thumbnail (opens the file), optionally with a remove button.

With ``menu_labels`` a right-click menu offers open / save as / show in folder / copy,
e.g. for the clean images Bardo hands back.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QUrl, Signal
from PySide6.QtGui import QContextMenuEvent, QDesktopServices, QGuiApplication, QImage, QMouseEvent, QPixmap
from PySide6.QtWidgets import QFileDialog, QLabel, QMenu, QPushButton, QWidget

from interface.components.icons import icon_size, make_icon
from interface.styles.theme import PALETTE

# Keys of ``menu_labels``: open, save_as, show_in_folder, copy, save_title.
MENU_KEYS = ("open", "save_as", "show_in_folder", "copy")


def show_in_folder(path: str) -> None:
    """Open the file manager with ``path`` selected (just the folder outside Windows)."""
    if sys.platform == "win32":
        QProcess.startDetached("explorer", [f"/select,{Path(path)}"])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))


class _OpenOnClickLabel(QLabel):
    def __init__(self, path: str, parent: QWidget | None = None, menu_labels: dict[str, str] | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._menu_labels = menu_labels

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._path))
        super().mousePressEvent(event)

    def build_menu(self) -> QMenu | None:
        if not self._menu_labels:
            return None
        labels = self._menu_labels
        menu = QMenu(self)
        menu.addAction(labels["open"], lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self._path)))
        menu.addAction(labels["save_as"], self._save_as)
        menu.addAction(labels["show_in_folder"], lambda: show_in_folder(self._path))
        menu.addAction(labels["copy"], lambda: QGuiApplication.clipboard().setImage(QImage(self._path)))
        return menu

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.build_menu()
        if menu is None:
            super().contextMenuEvent(event)
            return
        menu.exec(event.globalPos())

    def _save_as(self) -> None:
        source = Path(self._path)
        title = (self._menu_labels or {}).get("save_title", "")
        target, _ = QFileDialog.getSaveFileName(
            self, title, str(Path.home() / "Downloads" / source.name), f"*{source.suffix}"
        )
        if target:
            shutil.copyfile(source, target)


class ImageThumb(QWidget):
    removed = Signal(str)

    def __init__(
        self,
        path: str,
        height: int = 64,
        removable: bool = False,
        parent: QWidget | None = None,
        menu_labels: dict[str, str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            pixmap = pixmap.scaledToHeight(height)
        self._label = _OpenOnClickLabel(path, self, menu_labels)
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
