"""System tray icon: open Bardo, quick question, quit — and desktop notifications."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from interface.components.mascot import mascot_icon


class TrayController(QObject):
    open_requested = Signal()
    quick_requested = Signal()
    quit_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.available = QSystemTrayIcon.isSystemTrayAvailable()
        self._tray = QSystemTrayIcon(mascot_icon(), self)
        self._menu = QMenu()
        self._open = self._menu.addAction("")
        self._quick = self._menu.addAction("")
        self._menu.addSeparator()
        self._quit = self._menu.addAction("")
        self._open.triggered.connect(self.open_requested.emit)
        self._quick.triggered.connect(self.quick_requested.emit)
        self._quit.triggered.connect(self.quit_requested.emit)
        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_activated)
        if self.available:
            self._tray.show()

    def retranslate(self, open_label: str, quick_label: str, quit_label: str, tooltip: str) -> None:
        self._open.setText(open_label)
        self._quick.setText(quick_label)
        self._quit.setText(quit_label)
        self._tray.setToolTip(tooltip)

    def notify(self, title: str, body: str) -> None:
        if self.available and QSystemTrayIcon.supportsMessages():
            self._tray.showMessage(title, body, mascot_icon(), 6000)

    def hide(self) -> None:
        self._tray.hide()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_requested.emit()
