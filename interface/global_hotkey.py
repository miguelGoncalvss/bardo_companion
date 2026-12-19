"""System-wide hotkey (Windows) that summons the quick-ask window from any app."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from collections.abc import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QByteArray
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
_HOTKEY_ID = 0xB0B


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback: Callable[[], None]) -> None:
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):  # type: ignore[override]
        raw = event_type.data() if isinstance(event_type, QByteArray) else event_type
        if bytes(raw) == b"windows_generic_MSG":
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                self._callback()
                return True, 0
        return False, 0


class GlobalHotkey:
    """Registers Ctrl+Alt+B (by default). ``registered`` is False where unsupported or taken."""

    def __init__(self, callback: Callable[[], None], key: str = "B", modifiers: int = MOD_CONTROL | MOD_ALT) -> None:
        self.registered = False
        self._filter: _HotkeyFilter | None = None
        if os.name != "nt" or "pytest" in sys.modules:
            return
        app = QApplication.instance()
        if app is None:
            return
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        if not user32.RegisterHotKey(None, _HOTKEY_ID, modifiers | MOD_NOREPEAT, ord(key.upper())):
            logger.info("Global hotkey Ctrl+Alt+%s unavailable (already in use?)", key)
            return
        self._filter = _HotkeyFilter(callback)
        app.installNativeEventFilter(self._filter)
        self.registered = True

    def unregister(self) -> None:
        if self.registered:
            ctypes.windll.user32.UnregisterHotKey(None, _HOTKEY_ID)  # type: ignore[attr-defined]
            app = QApplication.instance()
            if app is not None and self._filter is not None:
                app.removeNativeEventFilter(self._filter)
            self.registered = False
