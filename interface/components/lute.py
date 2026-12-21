"""The lute in the sidebar card: Bardo's instrument, with reactions of its own.

Strings shimmer when idle, tremble while thinking, vibrate with notes rising while he
answers, burst into notes when done, snap on an error, and a "z" floats when he sleeps.
Same interface as ``MascotWidget`` (set_state / flash / set_accessory) so the status card
can use either.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from core.states import BardoState
from interface.components import stage_sprites

# 16 x 20, neck up. "r" are the strings, "n" the wood of neck and bridge.
LUTE: list[str] = [
    ".....oooooo.....",
    ".....onnnno.....",
    "......onno......",
    "......orro......",
    "......orro......",
    "......orro......",
    "......orro......",
    ".....ooLLoo.....",
    "....oLLrrLLo....",
    "...oLLLrrLLLo...",
    "..oLLLrrrrLLLo..",
    "..oLLroooorLLo..",
    ".oLLLroooorLLLo.",
    ".oLLLroooorLLLo.",
    ".oLLLLrrrrLLLLo.",
    ".oLLLLLrrLLLLLo.",
    "..oLlLLnnLLlLo..",
    "..olLLLLLLLLlo..",
    "...ollLLLLllo...",
    ".....oooooo.....",
]
LUTE = [row[1:] for row in LUTE]  # the first column is empty: 15 wide on the canvas
assert all(len(row) == 15 for row in LUTE)

CANVAS_W = 18  # same width as the mascot; notes rise at the right edge
CANVAS_H = 20
STRING_ROWS = range(3, 7)

NOTE = ["..qq", "..q.", "..q.", "qqq.", "qq.."]
QUESTION = [".qq.", "q..q", "..q.", "....", "..q."]
HEART = [".k.k.", "kkkkk", ".kkk.", "..k.."]
ZED = ["qqq", "..q", ".q.", "qqq"]
CROSS = ["x.x", ".x.", "x.x"]
WAVE = ["q..", ".q.", ".q.", "q.."]

_STATE_MODE = {
    BardoState.IDLE: "idle",
    BardoState.THINKING: "thinking",
    BardoState.EXECUTING: "playing",
    BardoState.SUCCESS: "success",
    BardoState.ERROR: "error",
}
_MOOD_MODE = {
    "idle": "idle",
    "thinking": "thinking",
    "searching": "thinking",
    "listening": "listening",
    "writing": "playing",
    "coding": "playing",
    "executing": "playing",
    "tool": "playing",
    "success": "success",
    "wave": "success",
    "jump": "success",
    "error": "error",
    "memory": "memory",
    "sleeping": "sleeping",
}


def mode_for(state: BardoState | str) -> str:
    if isinstance(state, BardoState):
        return _STATE_MODE.get(state, "idle")
    return _MOOD_MODE.get(state, "idle")


def frame(mode: str, tick: int) -> list[str]:
    """The canvas (CANVAS_W x CANVAS_H) for ``mode`` at animation step ``tick``."""
    rows = [row + "." * (CANVAS_W - len(row)) for row in LUTE]

    def put(shape: list[str], x: int, y: int) -> None:
        for dy, line in enumerate(shape):
            row = y + dy
            if not 0 <= row < CANVAS_H:
                continue
            chars = list(rows[row])
            for dx, char in enumerate(line):
                if char != "." and 0 <= x + dx < CANVAS_W:
                    chars[x + dx] = char
            rows[row] = "".join(chars)

    def strings(pattern: str) -> None:
        for row in STRING_ROWS:
            rows[row] = rows[row][:5] + pattern + rows[row][9:]

    if mode == "idle":
        if tick % 24 in (0, 1):  # a glint runs down the strings now and then
            glint = 3 + tick % 24
            rows[glint] = rows[glint][:6] + "ww" + rows[glint][8:]
    elif mode == "thinking":
        strings("orro" if tick % 4 < 2 else "oqro")
        put(QUESTION, 14, 1 - (tick % 2))
    elif mode == "playing":
        strings("oqqo" if tick % 2 else "orqo")
        rise = tick % 8
        put(NOTE, 14, 12 - rise)
        if rise > 3:
            put(NOTE, 14, 18 - rise)
    elif mode == "success":
        strings("oqqo" if tick % 2 else "orro")
        burst = tick % 6
        put(NOTE, 14, 9 - burst)
        put(NOTE, 14, 15 - burst)
        put(NOTE, 14, 3 - burst)
    elif mode == "error":
        # The left string snapped: gone from the neck, curling off to the side.
        for row in STRING_ROWS:
            rows[row] = rows[row][:6] + "o" + rows[row][7:]
        put(["x", ".x", "..x"], 2, 2)
        put(CROSS, 15, 2)
    elif mode == "listening":
        put(WAVE, 15 + (tick % 2), 8)
    elif mode == "memory":
        put(HEART, 13, 3 - (tick % 2))
    elif mode == "sleeping":
        put(ZED, 15, 4 - (tick % 4))
    return rows


class LuteWidget(QWidget):
    """Animated lute; click it to hear (well, see) a strum."""

    clicked = Signal()
    TICK_MS = 140

    def __init__(self, height: int = 40, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scale = max(1, height // CANVAS_H)
        self.setFixedSize(CANVAS_W * self._scale, CANVAS_H * self._scale)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode = "idle"
        self._flash_mode: str | None = None
        self._tick = 0
        self._timer = QTimer(self)
        self._timer.setInterval(self.TICK_MS)
        self._timer.timeout.connect(self._advance)
        self._timer.start()
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._end_flash)

    def set_state(self, state: BardoState | str) -> None:
        mode = mode_for(state)
        if mode != self.mode:
            self.mode = mode
            self._tick = 0
            self.update()

    def flash(self, animation: str, duration_ms: int = 1500) -> None:
        self._flash_mode = mode_for(animation)
        self._tick = 0
        self._flash_timer.start(duration_ms)
        self.update()

    def _end_flash(self) -> None:
        self._flash_mode = None
        self.update()

    def set_accessory(self, _accessory: str | None) -> None:
        """Topic accessories are for the bard himself; the lute keeps its look."""

    @property
    def shown_mode(self) -> str:
        return self._flash_mode or self.mode

    def mousePressEvent(self, event) -> None:
        self.clicked.emit()
        self.flash("success", 900)  # a strum
        super().mousePressEvent(event)

    def _advance(self) -> None:
        self._tick += 1
        self.update()

    def paintEvent(self, _event) -> None:
        s = self._scale
        painter = QPainter(self)
        colors = {key: QColor(value) for key, value in stage_sprites.PALETTE.items()}
        for y, row in enumerate(frame(self.shown_mode, self._tick)):
            for x, char in enumerate(row):
                if char != ".":
                    painter.fillRect(x * s, y * s, s, s, colors[char])
        painter.end()
