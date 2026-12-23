"""The furniture of Bardo's stage, painted pixel by pixel and gently animated.

A prop is a size, a painter and how many different pictures per second it needs; pictures
are kept, so a prop that repeats itself is painted once per picture.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtGui import QImage, QPainter

from interface.components.bard_art import color, new_canvas, outlined


class Pen:
    def __init__(self, image: QImage) -> None:
        self._painter = QPainter(image)

    def box(self, x: float, y: float, w: float, h: float, key: str) -> None:
        if w > 0 and h > 0:
            self._painter.fillRect(1 + round(x), 1 + round(y), round(w), round(h), color(key))

    def line(self, x0: float, y0: float, x1: float, y1: float, size: int, key: str) -> None:
        steps = max(1, round(max(abs(x1 - x0), abs(y1 - y0))))
        for i in range(steps + 1):
            self.box(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps, size, size, key)

    def end(self) -> None:
        self._painter.end()


# Books on the shelf: colour and height, one list per board.
_BOOKS = [
    [("B", 8), ("R", 7), ("E", 8), ("P", 6), ("B", 7), ("G", 8), ("g", 6)],
    [("E", 7), ("P", 8), ("R", 8), ("B", 6), ("g", 7), ("E", 8), ("2", 7)],
    [("G", 8), ("B", 8), ("E", 6), ("2", 8), ("P", 7), ("R", 8), ("B", 6)],
]


def _shelf(p: Pen, t: float) -> None:
    p.box(0, 6, 22, 34, "Y")
    p.box(1, 8, 20, 30, "y")
    p.box(20, 6, 2, 34, "y")
    for board, books in enumerate(_BOOKS):
        base = 17 + board * 10
        p.box(0, base, 22, 2, "Y")
        p.box(0, base + 1, 22, 1, "0")
        x = 2
        for number, (key, height) in enumerate(books):
            width = 3 if (number + board) % 3 == 0 else 2
            if x + width > 20:
                break
            p.box(x, base - height, width, height, key)
            p.box(x, base - height + 2, width, 1, "4" if key != "P" else "p")
            x += width
    p.box(0, 6, 22, 2, "0")
    # On top: a candle whose flame trembles, and a little plant.
    flicker = round(t * 9)
    p.box(4, 2, 3, 4, "P")
    p.box(4 + (flicker % 3 == 0), -1 + (flicker % 4 == 0), 2, 3, "F")
    p.box(5, 0, 1, 1, "w")
    p.box(14, 3, 5, 3, "O")
    lean = 1 if math.sin(t * 1.1) > 0.6 else 0
    p.box(16, 0, 1, 3, "E")
    p.box(13 + lean, 0, 2, 2, "T")
    p.box(18 + lean, -1, 2, 2, "T")
    p.box(15 + lean, -3, 2, 3, "Q")


def _laptop(p: Pen, t: float) -> None:
    # A stool, and on it a laptop whose screen fills with code.
    p.box(1, 17, 21, 2, "0")
    p.box(1, 19, 21, 1, "Y")
    p.line(3, 20, 2, 26, 2, "Y")
    p.line(19, 20, 20, 26, 2, "Y")
    p.box(4, 23, 16, 1, "y")
    p.box(5, 1, 17, 13, "a")
    p.box(6, 2, 15, 11, "Z")
    lines = [(0, 5, "k"), (2, 7, "I"), (2, 5, "T"), (4, 6, "F"), (2, 4, "I"), (0, 3, "k"), (0, 6, "I"), (2, 8, "T")]
    typed = t * 5
    first = max(0, int(typed / 6) - 4)
    for row in range(5):
        index = first + row
        indent, length, key = lines[index % len(lines)]
        shown = min(length, max(0, int(typed - index * 6) * 2))
        p.box(7 + indent, 3 + row * 2, shown, 1, key)
        if shown < length:
            p.box(7 + indent + shown, 3 + row * 2, 1, 1, "w")
            break
    p.box(1, 14, 21, 2, "A")
    p.box(1, 16, 21, 1, "a")
    p.box(3, 14, 13, 1, "V")


def _telescope(p: Pen, t: float) -> None:
    sway = math.sin(t * 1.3) * 1.5
    p.line(9, 14, 3, 26, 2, "Y")
    p.line(10, 14, 17, 26, 2, "Y")
    p.line(10, 14, 10, 25, 1, "y")
    p.line(2, 15 + sway / 2, 18, 4 - sway / 2, 4, "g")
    p.line(2, 18 + sway / 2, 18, 7 - sway / 2, 1, "f")
    p.line(15, 5 - sway / 2, 18, 3 - sway / 2, 6, "n")
    p.box(20, 3 - sway / 2, 2, 6, "I")
    p.box(8, 12, 4, 3, "a")


def _hourglass(p: Pen, t: float) -> None:
    k = (t % 9.0) / 9.0
    p.box(1, 0, 16, 2, "Y")
    p.box(1, 20, 16, 2, "Y")
    p.box(2, 2, 1, 18, "y")
    p.box(15, 2, 1, 18, "y")
    for row in range(18):
        half = max(1.0, 5.5 * abs(row - 8.5) / 8.5)
        p.box(9 - half, 2 + row, half * 2, 1, "I")
        top, bottom = row < 9, row >= 9
        if (top and row > 1 + 7.5 * k) or (bottom and row >= 18 - 7.5 * k):
            p.box(9 - half + 1, 2 + row, half * 2 - 2, 1, "U")
    p.box(9 - (round(t * 12) % 2) * 0.4, 10, 1, 9, "U")
    p.box(6, 4, 1, 3, "w")


def _scroll(p: Pen, t: float) -> None:
    # A lectern; the lines appear as he writes.
    p.box(9, 15, 3, 10, "Y")
    p.box(5, 25, 11, 2, "y")
    p.box(1, 2, 18, 13, "P")
    p.box(0, 1, 20, 2, "p")
    p.box(0, 14, 20, 2, "p")
    written = (t * 9) % 62
    for row in range(5):
        length = [13, 11, 13, 9, 12][row]
        p.box(3, 4 + row * 2, min(length, max(0, written - row * 12)), 1, "G")
    p.box(17, 10, 3, 4, "Z")
    p.box(17, 9, 3, 1, "a")


def _camera(p: Pen, t: float) -> None:
    p.line(9, 14, 3, 26, 2, "Y")
    p.line(10, 14, 17, 26, 2, "Y")
    p.line(10, 14, 10, 25, 1, "y")
    p.box(1, 3, 18, 11, "a")
    p.box(1, 3, 18, 3, "A")
    p.box(5, 0, 7, 3, "a")
    p.box(6, 5, 8, 8, "Z")
    p.box(7, 6, 6, 6, "I")
    p.box(8, 7, 2, 2, "w")
    p.box(15, 4, 2, 1, "x" if round(t * 2) % 2 else "3")


def _frame(p: Pen, t: float) -> None:
    # A picture on an easel; a shine runs across it while it is cleaned.
    p.line(5, 16, 2, 27, 2, "Y")
    p.line(16, 16, 19, 27, 2, "Y")
    p.box(0, 1, 22, 17, "g")
    p.box(2, 3, 18, 13, "I")
    p.box(2, 12, 18, 4, "T")
    p.box(5, 9, 8, 3, "E")
    p.box(7, 7, 4, 2, "E")
    p.box(15, 5, 3, 3, "F")
    shine = (t * 16) % 34
    for row in range(13):
        x = shine - row * 0.6
        if 0 <= x < 17:
            p.box(2 + x, 3 + row, 2, 1, "w")


def _chest(p: Pen, t: float) -> None:
    opened = min(1.0, max(0.0, (t - 0.15) / 0.25))
    lid = round(5 * opened)
    if opened > 0:
        p.box(3, 7 - lid, 18, lid + 2, "F" if round(t * 5) % 2 else "N")
    p.box(1, 3 - lid, 22, 5, "Y")
    p.box(1, 3 - lid, 22, 1, "0")
    p.box(1, 9, 22, 9, "Y")
    p.box(1, 9, 22, 1, "g")
    p.box(1, 17, 22, 1, "y")
    for x in (3, 19):
        p.box(x, 9, 2, 9, "g")
        p.box(x, 3 - lid, 2, 5, "g")
    p.box(10, 8, 4, 5, "g")
    p.box(11, 10, 2, 2, "n")


def _anvil(p: Pen, t: float) -> None:
    glow = "F" if (t % 0.62) > 0.38 else "g"
    p.box(5, 0, 12, 2, glow)
    p.box(7, 0, 4, 1, "w")
    p.box(1, 2, 20, 4, "A")
    p.box(0, 3, 3, 2, "A")
    p.box(1, 5, 20, 1, "a")
    p.box(7, 6, 9, 3, "a")
    p.box(4, 9, 15, 3, "a")
    p.box(4, 9, 15, 1, "A")
    p.box(2, 12, 19, 3, "O")
    p.box(2, 14, 19, 1, "1")


def _flask(p: Pen, t: float) -> None:
    # A potion over a small flame, bubbling and changing colour.
    p.box(7, 0, 5, 1, "V")
    p.box(8, 1, 3, 6, "I")
    key = ("T", "Q", "H", "k")[int(t / 1.4) % 4]
    for row in range(10):
        half = [2, 3, 4, 5, 6, 7, 7, 7, 6, 5][row]
        p.box(9.5 - half, 7 + row, half * 2, 1, "I")
        level = 3 + (1 if math.sin(t * 6) > 0.3 else 0)
        if row >= level:
            p.box(10.5 - half, 7 + row, half * 2 - 2, 1, key)
    bubble = (t * 9) % 6
    p.box(7, 15 - bubble, 1, 1, "w")
    p.box(12, 15 - (bubble + 3) % 6, 1, 1, "w")
    p.box(4, 11, 1, 3, "w")
    p.box(2, 18, 16, 1, "a")
    p.line(2, 18, 1, 26, 1, "a")
    p.line(17, 18, 18, 26, 1, "a")
    dance = round(t * 11) % 3
    p.box(8, 21 - (dance == 1), 4, 4 + (dance == 1), "g")
    p.box(9, 22 - (dance == 2), 2, 3, "F")
    p.box(6, 25, 8, 2, "a")


def _boxes(p: Pen, t: float) -> None:
    for x, y in ((0, 12), (11, 12), (5, 1)):
        p.box(x, y, 11, 11, "0")
        p.box(x + 9, y, 2, 11, "Y")
        p.box(x, y + 10, 11, 1, "Y")
        p.box(x + 4, y, 2, 11, "U")
        p.box(x + 1, y + 6, 3, 2, "P")


def _papers(p: Pen, t: float) -> None:
    # A drawer full of files, one of them peeking out.
    p.box(1, 9, 20, 14, "a")
    p.box(1, 9, 20, 2, "A")
    p.box(3, 13, 16, 8, "A")
    p.box(9, 16, 4, 2, "Z")
    peek = 2 * (0.5 + 0.5 * math.sin(t * 2.6))
    p.box(3, 4, 6, 6, "U")
    p.box(8, 3 - peek, 7, 7 + peek, "P")
    p.box(9, 5 - peek, 4, 1, "p")
    p.box(9, 7 - peek, 5, 1, "p")
    p.box(14, 5, 5, 5, "R")


def _rocket(p: Pen, t: float) -> None:
    p.box(6, 0, 2, 2, "x")
    p.box(5, 2, 4, 3, "x")
    p.box(4, 5, 6, 12, "W")
    p.box(9, 5, 1, 12, "V")
    p.box(5, 8, 4, 4, "a")
    p.box(6, 9, 2, 2, "I")
    p.box(1, 13, 3, 6, "x")
    p.box(10, 13, 3, 6, "x")
    p.box(5, 17, 4, 2, "a")
    flame = 3 + round(t * 14) % 3
    p.box(5, 19, 4, flame, "g")
    p.box(6, 19, 2, flame - 1, "F")


def _printer(p: Pen, t: float) -> None:
    """A resin printer: the piece grows from the plate, one flash of light per layer."""
    grown = min(9, int(t % 8.0 * 1.4))
    cycle = t % 0.8
    lifted = 0 if cycle < 0.4 else 2
    plate = 16 - grown - lifted
    p.box(9, 0, 4, 17, "a")
    p.box(10, 1, 1, 15, "A")
    p.box(5, plate - 2, 12, 2, "V")
    widths = (8, 8, 6, 4, 4, 6, 8, 6, 4)
    for row in range(grown):
        p.box(11 - widths[row] / 2, plate + row, widths[row], 1, "T")
        p.box(11 - widths[row] / 2, plate + row, 1, 1, "Q")
    p.box(2, 14, 18, 1, "I")
    p.box(1, 12, 1, 6, "a")
    p.box(20, 12, 1, 6, "a")
    p.box(1, 17, 20, 1, "w" if cycle < 0.4 else "a")
    p.box(0, 18, 22, 9, "A")
    p.box(0, 18, 22, 1, "V")
    p.box(6, 20, 10, 5, "Z")
    p.box(7, 23, 8 * grown / 9, 1, "T")


@dataclass(frozen=True)
class PropArt:
    width: int
    height: int
    paint: Callable[[Pen, float], None]
    fps: float = 0.0  # different pictures per second (0 = still)
    top: int = 0  # rows painted above 0 (a flame on the shelf)


ART: dict[str, PropArt] = {
    "shelf": PropArt(22, 40, _shelf, 8, top=4),
    "laptop": PropArt(23, 27, _laptop, 10),
    "telescope": PropArt(23, 27, _telescope, 6),
    "hourglass": PropArt(18, 22, _hourglass, 10),
    "scroll": PropArt(20, 27, _scroll, 8),
    "camera": PropArt(20, 27, _camera, 2),
    "frame": PropArt(22, 28, _frame, 16),
    "chest": PropArt(24, 18, _chest, 12, top=4),
    "anvil": PropArt(22, 15, _anvil, 10),
    "flask": PropArt(20, 27, _flask, 12),
    "boxes": PropArt(23, 23, _boxes),
    "papers": PropArt(22, 23, _papers, 10),
    "rocket": PropArt(14, 24, _rocket, 14),
    "printer": PropArt(22, 27, _printer, 5),
}


@lru_cache(maxsize=160)
def _picture(name: str, number: int) -> QImage:
    art = ART[name]
    layer = new_canvas(art.width + 2, art.height + art.top + 2)
    shifted = _Shifted(layer, art.top)
    art.paint(shifted, number / art.fps if art.fps else 0.0)
    shifted.end()
    return outlined(layer)


class _Shifted(Pen):
    """A pen for props with something sticking out above their own top."""

    def __init__(self, image: QImage, rows: int) -> None:
        super().__init__(image)
        self._rows = rows

    def box(self, x: float, y: float, w: float, h: float, key: str) -> None:
        super().box(x, y + self._rows, w, h, key)


def prop_picture(name: str, seconds: float) -> QImage:
    """How prop ``name`` looks after ``seconds`` on stage; its last row stands on the floor."""
    art = ART[name]
    return _picture(name, int(seconds * art.fps) if art.fps else 0)
