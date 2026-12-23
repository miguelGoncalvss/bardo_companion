"""Bardo draws his own title bar; Windows keeps doing the rest.

The window still counts as a normal one for Windows: it casts a shadow, snaps to the
edges, minimizes with the usual animation and resizes from its borders. Only the area the
system would use for its title bar is handed to us (``WM_NCCALCSIZE``), and we answer which
part of the window is under the mouse (``WM_NCHITTEST``).
"""

from __future__ import annotations

import ctypes
import logging
import sys
from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

_WM_NCCALCSIZE, _WM_NCHITTEST = 0x0083, 0x0084
_GWL_STYLE = -16
_WS_FRAME = 0x00C00000 | 0x00040000 | 0x00020000 | 0x00010000 | 0x00080000  # caption, border, min, max, menu
_SWP = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # keep size, place and order; frame changed
_HIT = {
    (-1, -1): 13, (0, -1): 12, (1, -1): 14,
    (-1, 0): 10, (1, 0): 11,
    (-1, 1): 16, (0, 1): 15, (1, 1): 17,
}  # fmt: skip
_CAPTION = 2
BORDER = 6


def supported() -> bool:
    return sys.platform == "win32" and QGuiApplication.platformName() == "windows"


class NativeFrame:
    """Gives ``window`` a client-side title bar. ``caption_at`` says whether a point drags it."""

    def __init__(self, window: QWidget, caption_at: Callable[[QPoint], bool]) -> None:
        self._window = window
        self._caption_at = caption_at
        self.active = supported()
        if self.active:
            window.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)

    def apply(self) -> None:
        """Call once the window has a handle (and again if Qt recreates it)."""
        if not self.active:
            return
        try:
            user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
            handle = ctypes.c_void_p(int(self._window.winId()))
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            style = user32.GetWindowLongPtrW(handle, _GWL_STYLE)
            user32.SetWindowLongPtrW(handle, _GWL_STYLE, style | _WS_FRAME)
            margins = (ctypes.c_int * 4)(0, 0, 0, 1)  # one pixel of system frame keeps the shadow
            dwm.DwmExtendFrameIntoClientArea(handle, ctypes.byref(margins))
            corners = ctypes.c_int(1)  # square corners, like the rest
            dwm.DwmSetWindowAttribute(handle, 33, ctypes.byref(corners), 4)
            user32.SetWindowPos.argtypes = [ctypes.c_void_p] * 2 + [ctypes.c_int] * 4 + [ctypes.c_uint]
            user32.SetWindowPos(handle, None, 0, 0, 0, 0, _SWP)
        except (AttributeError, OSError) as exc:
            logger.warning("Could not set up the custom title bar: %s", exc)

    def handle(self, message) -> tuple[bool, int] | None:
        """Answer a native message, or None to let Qt handle it."""
        if not self.active:
            return None
        from ctypes import wintypes

        msg = wintypes.MSG.from_address(int(message))
        if msg.message == _WM_NCCALCSIZE and msg.wParam:
            if ctypes.windll.user32.IsZoomed(ctypes.c_void_p(msg.hWnd)):
                self._keep_inside_screen(msg)
            return True, 0
        if msg.message == _WM_NCHITTEST:
            return self._hit_test()
        return None

    def _keep_inside_screen(self, msg) -> None:
        """A maximized window hangs over the screen by its (now invisible) border."""
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        dpi = user32.GetDpiForWindow(ctypes.c_void_p(msg.hWnd))
        pad = user32.GetSystemMetricsForDpi(92, dpi)
        x = user32.GetSystemMetricsForDpi(32, dpi) + pad
        y = user32.GetSystemMetricsForDpi(33, dpi) + pad
        rect = wintypes.RECT.from_address(msg.lParam)
        rect.left += x
        rect.top += y
        rect.right -= x
        rect.bottom -= y

    def _hit_test(self) -> tuple[bool, int] | None:
        point = self._window.mapFromGlobal(QCursor.pos())
        if not (self._window.isMaximized() or self._window.isFullScreen()):
            width, height = self._window.width(), self._window.height()
            side = (
                -1 if point.x() < BORDER else 1 if point.x() >= width - BORDER else 0,
                -1 if point.y() < BORDER else 1 if point.y() >= height - BORDER else 0,
            )
            if side in _HIT:
                return True, _HIT[side]
        return (True, _CAPTION) if self._caption_at(point) else None
