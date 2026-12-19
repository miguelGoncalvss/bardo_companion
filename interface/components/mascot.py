"""Bardo's pixel-art mascot: crisp rendering plus a small animated widget."""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from core.states import BardoState
from interface.components import mascot_sprites as sprites

# Rows of the sprite that make up the head (beret + face) for avatars and icons.
HEAD_ROWS = (0, 15)

_STATE_TO_ANIMATION = {
    BardoState.IDLE: "idle",
    BardoState.THINKING: "thinking",
    BardoState.EXECUTING: "executing",
    BardoState.SUCCESS: "success",
    BardoState.ERROR: "error",
}
_FRAME_MS = {"idle": 420, "thinking": 380, "executing": 260, "success": 600, "error": 600}


def _dpr() -> float:
    app = QGuiApplication.instance()
    return app.devicePixelRatio() if isinstance(app, QGuiApplication) else 1.0


@lru_cache(maxsize=128)
def _render(frame_key: tuple[str, ...], device_scale: int) -> QPixmap:
    """Paint a frame at an integer device-pixel scale (no smoothing → crisp pixels)."""
    rows = list(frame_key)
    width, height = len(rows[0]), len(rows)
    pixmap = QPixmap(width * device_scale, height * device_scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    colors = {key: QColor(value) for key, value in sprites.PALETTE.items()}
    for y, row in enumerate(rows):
        for x, char in enumerate(row):
            if char != ".":
                painter.fillRect(x * device_scale, y * device_scale, device_scale, device_scale, colors[char])
    painter.end()
    return pixmap


def mascot_pixmap(
    frame: list[str] | None = None,
    height: int = 40,
    head_only: bool = False,
) -> QPixmap:
    """Return a crisp pixmap no taller than ``height`` logical pixels."""
    rows = list(frame or sprites.IDLE)
    if head_only:
        rows = rows[HEAD_ROWS[0]:HEAD_ROWS[1]]
    dpr = _dpr()
    scale = max(1, int(height * dpr // len(rows)))
    pixmap = QPixmap(_render(tuple(rows), scale))
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def mascot_icon() -> QIcon:
    """Window/taskbar icon: the mascot's head at a few sizes."""
    icon = QIcon()
    for size in (16, 32, 48, 64, 128, 256):
        rows = sprites.IDLE[HEAD_ROWS[0]:HEAD_ROWS[1]]
        scale = max(1, size // len(rows[0]))
        icon.addPixmap(_render(tuple(rows), scale))
    return icon


class MascotWidget(QWidget):
    """Animated mascot reflecting Bardo's state (idle bob + blink, thinking, playing…)."""

    def __init__(self, height: int = 40, head_only: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._head_only = head_only
        self._rows = (HEAD_ROWS[1] - HEAD_ROWS[0]) if head_only else sprites.HEIGHT
        self._scale_logical = max(1.0, height / self._rows)
        width = math.ceil(sprites.WIDTH * self._scale_logical)
        # Extra headroom so the idle bob never clips.
        self._bob_px = max(1, round(self._scale_logical))
        self.setFixedSize(width, math.ceil(self._rows * self._scale_logical) + self._bob_px)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self._animation = "idle"
        self._frame_index = 0
        self._tick = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(_FRAME_MS["idle"])

    def set_state(self, state: BardoState | str) -> None:
        name = _STATE_TO_ANIMATION.get(state, state) if isinstance(state, BardoState) else state
        if name not in sprites.FRAMES or name == self._animation:
            return
        self._animation = name
        self._frame_index = 0
        self._timer.start(_FRAME_MS.get(name, 400))
        self.update()

    def _advance(self) -> None:
        frames = sprites.FRAMES[self._animation]
        self._frame_index = (self._frame_index + 1) % len(frames)
        self._tick += 1
        self.update()

    def _current_rows(self) -> list[str]:
        rows = sprites.FRAMES[self._animation][self._frame_index]
        if self._head_only:
            rows = rows[HEAD_ROWS[0]:HEAD_ROWS[1]]
        return rows

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        rows = self._current_rows()
        dpr = self.devicePixelRatioF()
        device_scale = max(1, int(self._scale_logical * dpr))
        pixmap = _render(tuple(rows), device_scale)
        logical_w = pixmap.width() / dpr
        logical_h = pixmap.height() / dpr
        # Gentle bob while idle or playing; still otherwise.
        bob = 0
        if self._animation in ("idle", "executing") and (self._tick // 2) % 2 == 1:
            bob = self._bob_px
        x = (self.width() - logical_w) / 2
        y = self.height() - logical_h - bob
        painter.drawPixmap(QRectF(x, y, logical_w, logical_h), pixmap, QRectF(pixmap.rect()))
