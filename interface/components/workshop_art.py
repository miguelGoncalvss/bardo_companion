"""The furniture of Bardo's 3D printing workshop, painted pixel by pixel.

One bench per step of a job: the resin rack, the printer, the painting table, the curing
station and the parcels. Coordinates are sprite pixels (the same size as Bardo's own), y
growing down from the shelf at the top of the room; everything stands on ``FEET``.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter

from interface.components.resin_printer import RESINS

ROOM_H = 76  # from the shelf to the edge of the floor
FLOOR = 58  # where the wall ends
FEET = 68  # where he and the furniture stand
BENCH_W = 36  # every bench is about this wide

DAY = {
    "wall": "#D8CDB8", "wall2": "#CFC3AB", "seam": "#BFB196", "base": "#8A5A33", "base2": "#6A4124",
    "floor": "#B8814F", "floor2": "#A87243", "gap": "#8A5A33", "shelf": "#8A5A33", "shelf2": "#B27A48",
    "sky": "#9CCBEF", "sky2": "#CFE8FA", "sun": "#FFE9A8", "glow": "#FFE9A8",
}  # fmt: skip
NIGHT = {
    "wall": "#2C2F4A", "wall2": "#282B44", "seam": "#22253B", "base": "#3F2C26", "base2": "#2A1D1A",
    "floor": "#4E382E", "floor2": "#463128", "gap": "#33231E", "shelf": "#4F382D", "shelf2": "#6E4F3D",
    "sky": "#141A36", "sky2": "#1D2547", "sun": "#E9ECF8", "glow": "#FFD98A",
}  # fmt: skip
INK = "#14161F"
WOOD, WOOD_L, WOOD_D = "#8A5A33", "#B27A48", "#5E3B20"
STEEL, STEEL_L, STEEL_D = "#6A7186", "#9AA3B5", "#454B5E"
CARD, CARD_L, CARD_D = "#C08F58", "#DDB37C", "#96693C"


class Ink:
    """Boxes of colour on a painter whose unit is one sprite pixel."""

    def __init__(self, painter: QPainter, dx: float = 0.0, dy: float = 0.0) -> None:
        self._painter, self.dx, self.dy = painter, dx, dy

    def box(self, x: float, y: float, w: float, h: float, color: str, alpha: int = 255) -> None:
        if w > 0 and h > 0:
            shade = QColor(color)
            shade.setAlpha(alpha)
            self._painter.fillRect(round(x + self.dx), round(y + self.dy), round(w), round(h), shade)

    def framed(self, x: float, y: float, w: float, h: float, color: str) -> None:
        self.box(x - 1, y - 1, w + 2, h + 2, INK)
        self.box(x, y, w, h, color)


# ----- the room ---------------------------------------------------------------------------------


def paint_wall(ink: Ink, area: QRect, colors: dict[str, str]) -> None:
    """Boards going up to the ceiling."""
    ink.box(area.x(), area.y(), area.width(), area.height(), colors["wall"])
    for number, x in enumerate(range(area.x(), area.right() + 1, 14)):
        if number % 2:
            ink.box(x, area.y(), 14, area.height(), colors["wall2"])
        ink.box(x, area.y(), 1, area.height(), colors["seam"])


QUESTION = (".###.", "#...#", "....#", "..##.", "..#..", ".....", "..#..")


def paint_question(ink: Ink, x: float, y: float) -> None:
    """A small balloon with a question mark: he can be asked."""
    ink.box(x + 1, y - 1, 11, 13, INK)
    ink.box(x - 1, y + 1, 15, 9, INK)
    ink.box(x, y, 13, 11, INK)
    ink.box(x + 1, y + 1, 11, 9, "#FFFFFF")
    ink.box(x + 2, y, 9, 11, "#FFFFFF")
    ink.box(x, y + 2, 13, 7, "#FFFFFF")
    ink.box(x + 1, y + 12, 4, 2, INK)
    ink.box(x + 2, y + 11, 2, 2, "#FFFFFF")
    for row, line in enumerate(QUESTION):
        for column, dot in enumerate(line):
            if dot == "#":
                ink.box(x + 4 + column, y + 2 + row, 1, 1, INK)


def paint_floor(ink: Ink, width: int, colors: dict[str, str]) -> None:
    ink.box(0, FLOOR - 4, width, 4, colors["base"])
    ink.box(0, FLOOR - 4, width, 1, colors["shelf2"])
    ink.box(0, FLOOR - 1, width, 1, colors["base2"])
    for row, y in enumerate(range(FLOOR, ROOM_H, 6)):
        ink.box(0, y, width, 6, colors["floor2" if row % 2 else "floor"])
        ink.box(0, y, width, 1, colors["gap"])
        for x in range(17 + row * 23, width, 61):
            ink.box(x, y, 1, 6, colors["gap"])


def paint_shelf(ink: Ink, width: int, colors: dict[str, str]) -> None:
    """The board the orders above disappear behind."""
    ink.box(0, 0, width, 5, INK)
    ink.box(0, 1, width, 1, colors["shelf2"])
    ink.box(0, 2, width, 2, colors["shelf"])
    ink.box(0, 5, width, 2, INK, 60)
    for x in range(20, width, 90):
        ink.box(x, 5, 3, 4, INK)
        ink.box(x + 1, 5, 1, 3, colors["shelf2"])


def paint_window(ink: Ink, x: float, colors: dict[str, str]) -> None:
    """The frame; what is seen through it is ``paint_sky``."""
    ink.framed(x, 13, 26, 24, colors["shelf2"])
    ink.framed(x - 2, 38, 30, 2, colors["shelf2"])


def paint_pegboard(ink: Ink, x: float) -> None:
    """Tools for looking after the printer."""
    ink.framed(x, 13, 28, 22, CARD_L)
    for px in range(2, 28, 4):
        for py in range(15, 35, 4):
            ink.box(x + px, py, 1, 1, CARD_D)
    ink.box(x + 4, 16, 3, 3, STEEL)
    ink.box(x + 5, 16, 1, 1, CARD_L)
    ink.box(x + 5, 19, 1, 9, STEEL)
    ink.box(x + 4, 28, 3, 2, STEEL)
    ink.box(x + 11, 16, 1, 8, STEEL_D)
    ink.box(x + 10, 24, 3, 7, "#D64A60")
    ink.box(x + 16, 16, 1, 6, STEEL_D)
    ink.box(x + 15, 22, 3, 7, "#E0A43A")
    ink.box(x + 21, 17, 5, 2, STEEL)
    ink.box(x + 22, 19, 1, 6, "#4C63D2")
    ink.box(x + 24, 19, 1, 6, "#4C63D2")


def paint_clock(ink: Ink, x: float, hour: int, minute: int) -> None:
    """A round clock that tells the real time."""
    for inset, color in ((0, INK), (1, "#D64A60"), (2, "#F7F1E1")):
        size = 17 - 2 * inset
        ink.box(x + inset + 3, 13 + inset, size - 6, size, color)
        ink.box(x + inset + 1, 14 + inset, size - 2, size - 2, color)
        ink.box(x + inset, 16 + inset, size, size - 6, color)
    for turn, length, color in (((hour % 12 + minute / 60) / 12, 3.5, INK), (minute / 60, 5.5, STEEL_D)):
        a = math.tau * turn
        for step in range(round(length * 2) + 1):
            ink.box(x + 8 + math.sin(a) * step / 2, 21 - math.cos(a) * step / 2, 1, 1, color)


def paint_calendar(ink: Ink, x: float, day: int) -> None:
    ink.framed(x, 14, 17, 19, "#F7F1E1")
    ink.box(x, 14, 17, 5, "#D64A60")
    ink.box(x + 3, 12, 2, 3, STEEL_L)
    ink.box(x + 12, 12, 2, 3, STEEL_L)
    text = f"{day:02d}"
    for number, digit in enumerate(text):
        for row, bits in enumerate(_DIGITS[int(digit)]):
            for column in range(3):
                if bits >> (2 - column) & 1:
                    ink.box(x + 3 + number * 6 + column * 1.7, 21 + row * 2, 2, 2, INK)


_DIGITS = (
    (7, 5, 5, 5, 7), (2, 6, 2, 2, 7), (7, 1, 7, 4, 7), (7, 1, 3, 1, 7), (5, 5, 7, 1, 1),
    (7, 4, 7, 1, 7), (7, 4, 7, 5, 7), (7, 1, 1, 1, 1), (7, 5, 7, 5, 7), (7, 5, 7, 1, 7),
)  # fmt: skip


# ----- the benches (x is the left edge) ------------------------------------------------------------


def _shadow(ink: Ink, x: float, width: float) -> None:
    ink.box(x - 2, FEET - 1, width + 4, 3, INK, 60)


def _table(ink: Ink, x: float, width: float, height: float, wood: bool = True) -> float:
    """Legs and a top; returns the y of the top."""
    top = FEET - height
    main, light, dark = (WOOD, WOOD_L, WOOD_D) if wood else (STEEL, STEEL_L, STEEL_D)
    _shadow(ink, x, width)
    for leg in (x + 2, x + width - 5):
        ink.framed(leg, top + 3, 3, height - 4, dark)
    ink.framed(x + 5, top + 3, width - 10, 5, main)
    ink.box(x + width / 2 - 2, top + 5, 4, 1, light)
    ink.framed(x, top, width, 3, light)
    ink.box(x, top + 2, width, 1, main)
    return top


def paint_rack(ink: Ink, x: float) -> None:
    """Bottles of resin, waiting to be shaken."""
    _shadow(ink, x, 34)
    ink.framed(x, FEET - 52, 34, 51, WOOD_D)
    kinds = list(RESINS)
    for board in range(3):
        base = FEET - 37 + board * 16
        ink.box(x + 2, base - 13, 30, 13, "#3A2618")
        ink.box(x, base, 34, 2, WOOD_L)
        ink.box(x, base + 2, 34, 1, INK)
        if board == 2:
            ink.framed(x + 4, base - 9, 11, 9, CARD)
            ink.box(x + 4, base - 9, 11, 2, CARD_L)
            ink.box(x + 8, base - 9, 3, 9, CARD_L)
            ink.framed(x + 19, base - 8, 9, 8, STEEL)
            ink.box(x + 19, base - 8, 9, 2, STEEL_L)
            continue
        for number in range(4):
            base_color, light, dark = RESINS[kinds[(board * 4 + number + 3) % len(kinds)]]
            left = x + 3 + number * 7
            ink.box(left + 1, base - 11, 3, 3, STEEL_D)
            ink.box(left, base - 8, 5, 8, base_color)
            ink.box(left, base - 8, 1, 8, light)
            ink.box(left + 4, base - 8, 1, 8, dark)
            ink.box(left + 1, base - 6, 3, 3, "#F7F1E1")


def paint_print_bench(ink: Ink, x: float) -> None:
    _table(ink, x, BENCH_W, 19, wood=False)


def paint_bench_printer(ink: Ink, x: float, progress: float, cycle: float, printing: bool, resin: str) -> None:
    """The printer on its bench: ``progress`` is the real one."""
    base, light, dark = RESINS.get(resin, RESINS["grey"])
    left, foot = x + 2, FEET - 20
    lit = printing and cycle < 0.45
    lift = (0.0 if cycle < 0.45 else 2.0 if cycle < 0.8 else 1.0) if printing else 0.0
    grown = round(13 * progress)
    ink.framed(left, foot - 10, 26, 9, STEEL)
    ink.box(left, foot - 10, 26, 1, STEEL_L)
    ink.box(left + 7, foot - 8, 12, 5, "#1D2B3A")
    ink.box(left + 8, foot - 5, 10 * progress, 1, "#7FDDB0")
    ink.box(left + 21, foot - 7, 2, 2, "#7FDDB0" if printing else "#D64A60")
    ink.framed(left + 10, foot - 36, 6, 25, STEEL_D)
    ink.box(left + 12, foot - 35, 2, 23, "#23252F")
    plate = foot - 13 - grown - lift
    if not printing and progress <= 0:
        plate = foot - 26  # parked up, out of the way
    for row in range(grown):
        half = (7, 7, 6, 5, 4, 4, 5, 6, 7, 7, 6, 5, 3)[row]
        ink.box(left + 13 - half, plate + row, half * 2, 1, base)
        ink.box(left + 13 - half, plate + row, 1, 1, light)
        ink.box(left + 12 + half, plate + row, 1, 1, dark)
    ink.framed(left + 4, plate - 3, 18, 2, "#C9CCD9")
    ink.box(left + 2, foot - 15, 22, 4, base, 190)
    ink.box(left + 2, foot - 15, 22, 1, light)
    if lit:
        ink.box(left + 4, foot - 13, 18, 2, "#D9C8FF")
        ink.box(left - 2, foot - 17, 30, 7, "#B79BFF", 55)
    for side in (left + 1, left + 24):
        ink.box(side, foot - 17, 1, 6, INK)


def paint_painting_table(ink: Ink, x: float, night: bool, colors: dict[str, str]) -> None:
    top = _table(ink, x, BENCH_W, 18)
    for row in range(17):  # the lamp's light, behind everything it falls on
        half = 3 + row * 0.62
        shine = round((95 if night else 110) * (1 - row / 24))
        ink.box(x + 14.5 - half, top - 18 + row, half * 2, 1, colors["glow"], shine)
    for number, color in enumerate(("#D64A60", "#6D8BFF", "#F2C46B", "#44B383")):
        ink.framed(x + 17 + number * 5, top - 5, 3, 4, color)
        ink.box(x + 17 + number * 5, top - 5, 3, 1, "#F7F1E1")
    ink.framed(x + 11, top - 6, 3, 5, "#9CCBEF")  # water and brushes
    for number, lean in enumerate((-1, 1, 3)):
        ink.box(x + 11 + lean, top - 12 + number, 1, 6, WOOD_L)
    # The lamp bends over the work.
    ink.framed(x + 2, top - 2, 7, 1, STEEL_D)
    ink.box(x + 5, top - 16, 2, 14, INK)
    ink.box(x + 6, top - 20, 2, 5, INK)
    ink.box(x + 8, top - 22, 5, 2, INK)
    ink.framed(x + 11, top - 23, 7, 4, "#D64A60")
    ink.box(x + 12, top - 19, 5, 1, colors["glow"])


def paint_cure_bench(ink: Ink, x: float) -> None:
    top = _table(ink, x, BENCH_W, 18, wood=False)
    # The wash tank.
    ink.framed(x + 2, top - 13, 11, 12, "#9CCBEF")
    ink.box(x + 2, top - 13, 11, 3, STEEL_L)
    ink.box(x + 2, top - 10, 1, 9, "#CFE8FA")
    ink.box(x + 5, top - 6, 5, 3, RESINS["grey"][0])


def paint_cure_light(ink: Ink, x: float, seconds: float, on: bool) -> None:
    """Pieces turning under the ultraviolet lamp, and the tank stirring."""
    top = FEET - 18
    for number in range(3):
        rise = (seconds * 5 + number * 3.3) % 9
        ink.box(x + 4 + number * 3, top - 2 - rise, 1, 1, "#FFFFFF")
    left = x + 17
    ink.framed(left, top - 3, 16, 2, STEEL_D)
    ink.framed(left + 1, top - 20, 14, 16, "#5B3FA0" if on else "#3A4058")
    if on:
        ink.box(left + 1, top - 20, 14, 16, "#B79BFF", 90 + round(50 * math.sin(seconds * 3)))
    turn = math.cos(seconds * 2.2)
    wide = 2 + abs(turn) * 3
    ink.box(left + 8 - wide, top - 13, wide * 2, 8, RESINS["skin"][0])
    ink.box(left + 8 - wide * (0.5 if turn > 0 else -0.1), top - 16, max(2, wide * 0.8), 3, RESINS["skin"][1])
    ink.box(left + 3, top - 5, 10, 1, STEEL_L)
    ink.box(left + 2, top - 19, 2, 13, "#FFFFFF", 70)
    ink.box(left, top - 22, 16, 1, INK)
    if on:
        ink.box(left - 2, top - 22, 20, 21, "#B79BFF", 30)


def paint_parcels(ink: Ink, x: float) -> None:
    top = _table(ink, x, BENCH_W, 16)

    def parcel(left: float, foot: float, w: int, h: int) -> None:
        ink.framed(left, foot - h, w, h - 1, CARD)
        ink.box(left, foot - h, w, 2, CARD_L)
        ink.box(left + w // 2 - 1, foot - h, 3, h - 1, CARD_L)
        ink.box(left + w - 6, foot - 6, 4, 3, "#F7F1E1")

    parcel(x + 2, top - 1, 14, 11)
    parcel(x + 4, top - 13, 10, 8)
    parcel(x + 19, top - 1, 15, 10)
    parcel(x + 9, FEET, 17, 9)


def picture(width: int, height: int, paint) -> QImage:
    """Run ``paint(ink)`` on a clear canvas."""
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    paint(Ink(painter))
    painter.end()
    return image


# ----- what makes it a place ---------------------------------------------------------------------

DAY |= {"panel": "#C4AE88", "panel2": "#B79F77", "rail": "#8F6A43", "beam": "#FFF6CF"}
NIGHT |= {"panel": "#25273C", "panel2": "#1F2134", "rail": "#4F382D", "beam": "#8FA3E8"}
LEAF, LEAF_L, LEAF_D = "#3E8E6B", "#5DCB9A", "#2B6A4E"
BULBS = ("#FFD98A", "#FF9AA2", "#9CD8FF", "#B8F0B0", "#E2B8FF")


def paint_panelling(ink: Ink, width: int, colors: dict[str, str]) -> None:
    """The lower wall, in wood up to the height of the window sill."""
    ink.box(0, 40, width, FLOOR - 44, colors["panel"])
    ink.box(0, 39, width, 2, colors["rail"])
    ink.box(0, 41, width, 1, INK, 50)
    for x in range(0, width, 22):
        ink.box(x + 3, 44, 16, 1, colors["panel2"])
        ink.box(x + 3, 44, 1, 8, colors["panel2"])
        ink.box(x + 18, 44, 1, 8, INK, 25)
        ink.box(x + 3, 52, 16, 1, INK, 25)


def paint_beam(ink: Ink, x: float, night: bool, colors: dict[str, str]) -> None:
    """The light of the window, falling across the wall and the floor."""
    for row in range(38, ROOM_H, 2):
        fade = 1 - (row - 38) / 60
        left, wide = x - (row - 38) * 0.75, 26 + (row - 38) * 0.25
        ink.box(left, row, wide, 2, colors["beam"], round((26 if night else 58) * fade))


def paint_rug(ink: Ink, centre: float) -> None:
    for row, half in enumerate((18, 25, 29, 31, 31, 29, 25, 18)):
        y = 65 + row
        ink.box(centre - half, y, half * 2, 1, "#7C2A40")
        ink.box(centre - half + 2, y, half * 2 - 4, 1, "#A33C53")
        if 1 <= row <= 6:
            inner = half - 7
            ink.box(centre - inner, y, inner * 2, 1, "#E0A43A" if row in (1, 6) else "#8E3048")
    for x in range(-12, 13, 8):
        ink.box(centre + x - 1, 68, 3, 1, "#F2C46B")
        ink.box(centre + x, 67, 1, 3, "#F2C46B")


def paint_bin(ink: Ink, x: float) -> None:
    ink.box(x - 1, FEET, 13, 2, INK, 60)
    ink.framed(x, FEET - 11, 10, 11, STEEL)
    for bar in range(1, 10, 3):
        ink.box(x + bar, FEET - 9, 1, 8, STEEL_D)
    for dx, dy in ((1, -14), (5, -15), (4, -12)):
        ink.framed(x + dx, FEET + dy, 4, 3, "#F7F1E1")


def paint_floor_plant(ink: Ink, x: float) -> None:
    ink.box(x - 1, FEET, 14, 2, INK, 60)
    ink.framed(x + 1, FEET - 9, 10, 9, "#B5573A")
    ink.box(x, FEET - 10, 12, 3, "#D0714F")
    ink.box(x, FEET - 11, 12, 1, INK)


def paint_leaves(ink: Ink, x: float, seconds: float) -> None:
    """A tall plant that hardly ever keeps still."""
    for number, (dx, tall, lean) in enumerate(((-1, 13, -4), (2, 20, -2), (5, 24, 1), (8, 18, 3), (10, 12, 5))):
        sway = math.sin(seconds * 0.9 + number) * 0.9
        for step in range(tall):
            k = step / tall
            width = 4 if 0.3 < k < 0.85 else 2
            left = x + dx + (lean + sway) * k * k * 1.6
            color = LEAF_L if step % 6 == 0 else LEAF if number % 2 else LEAF_D
            ink.box(left, FEET - 11 - step, width, 1, color)


def paint_lights(ink: Ink, width: int, seconds: float, night: bool) -> None:
    """A string of little bulbs under the shelf, each with its own rhythm."""
    span = 45
    for x in range(0, width, 3):
        ink.box(x, 6 + 4 * math.sin(math.pi * (x % span) / span), 3, 1, INK, 150)
    for number, x in enumerate(range(5, width, 9)):
        y = 7 + 4 * math.sin(math.pi * (x % span) / span)
        color = BULBS[number % len(BULBS)]
        shine = 0.55 + 0.45 * math.sin(seconds * 1.7 + number * 2.1)
        if night:
            ink.box(x - 3, y - 1, 8, 7, color, round(46 * shine))
        ink.box(x, y, 2, 1, INK)
        ink.box(x, y + 1, 2, 3, color, 130 + round(125 * shine))
        if shine > 0.85:
            ink.box(x, y + 1, 1, 1, "#FFFFFF")


def paint_sky(ink: Ink, x: float, seconds: float, night: bool, colors: dict[str, str]) -> None:
    """What passes by the window: clouds and a bird, or stars that twinkle and one that falls."""
    left, right = x + 2, x + 24

    def seen(px: float, py: float, w: float, h: float, color: str, alpha: int = 255) -> None:
        start, end = max(left, px), min(right, px + w)
        ink.box(start, py, end - start, h, color, alpha)

    ink.box(left, 15, 22, 12, colors["sky"])
    ink.box(left, 27, 22, 8, colors["sky2"])
    if night:
        for px, py, w, h in ((14, 17, 6, 6), (13, 18, 8, 4)):
            ink.box(x + px, py, w, h, colors["sun"])
        ink.box(x + 13, 17, 4, 4, colors["sky"])
        for number, (sx, sy) in enumerate(((5, 18), (9, 23), (6, 30), (18, 29), (21, 25), (11, 32))):
            ink.box(x + sx, sy, 1, 1, "#FFFFFF", 110 + round(145 * abs(math.sin(seconds * 1.3 + number * 1.7))))
        falling = seconds % 19.0
        if falling < 0.7:
            for step in range(4):
                seen(x + 4 + falling * 26 - step * 2, 16 + falling * 14 - step, 2, 1, "#FFFFFF", 240 - step * 55)
    else:
        ink.box(x + 15, 17, 5, 5, colors["sun"])
        ink.box(x + 14, 18, 7, 3, colors["sun"])
        for pace, py, w in ((1.1, 20, 9), (0.7, 28, 12)):
            cloud = x - w + (seconds * pace + py) % (24 + 2 * w)
            seen(cloud, py, w, 2, "#FFFFFF")
            seen(cloud + 2, py - 1, w - 5, 1, "#FFFFFF")
        flight = seconds % 23.0
        if flight < 4.5:
            bird_x, bird_y = x + flight * 6 - 2, 24 - math.sin(flight * 2) * 2
            up = int(seconds * 6) % 2
            for dx, dy in ((-2, -up), (-1, 0), (0, 1), (1, 0), (2, -up)):
                seen(bird_x + dx, bird_y + dy, 1, 1, INK)
    ink.box(x + 12, 15, 2, 20, colors["shelf2"])
    ink.box(x + 2, 24, 22, 1, colors["shelf2"])
    # A pot on the sill.
    ink.framed(x + 18, 34, 5, 3, "#B5573A")
    for number in range(4):
        sway = math.sin(seconds * 1.4 + number) * 0.6
        ink.box(x + 17 + number * 2 + sway, 29 + number % 2, 2, 4, LEAF_L if number % 2 else LEAF)
        ink.box(x + 17 + number * 2 + sway, 28 + number % 2, 2, 1, "#FF9AA2")


def paint_motes(ink: Ink, x: float, seconds: float, colors: dict[str, str]) -> None:
    """Dust dancing in the light."""
    for number in range(7):
        fall = (seconds * (1.6 + number % 3 * 0.5) + number * 6.7) % 30
        drift = math.sin(seconds * 0.7 + number * 2) * 3
        glow = round(170 * math.sin(math.pi * fall / 30))
        ink.box(x + 4 + number * 3.4 - fall * 0.75 + drift, 38 + fall, 1, 1, colors["beam"], max(0, glow))


def paint_second_hand(ink: Ink, x: float, second: int) -> None:
    a = math.tau * second / 60
    for step in range(12):
        ink.box(x + 8 + math.sin(a) * step / 2, 21 - math.cos(a) * step / 2, 1, 1, "#D64A60")
    ink.box(x + 8, 21, 1, 1, INK)


def paint_mug(ink: Ink, x: float, foot: float, seconds: float) -> None:
    """Coffee, still hot."""
    ink.framed(x, foot - 5, 5, 5, "#6D8BFF")
    ink.box(x, foot - 5, 5, 1, WOOD_D)
    ink.box(x + 6, foot - 4, 2, 1, INK)
    ink.box(x + 7, foot - 4, 1, 3, INK)
    for number in range(3):
        rise = (seconds * 4 + number * 4) % 12
        ink.box(
            x + 1 + number + math.sin(seconds * 2 + rise * 0.6 + number) * 1.4, foot - 7 - rise, 2, 2, "#FFFFFF",
            round(120 * (1 - rise / 12)),
        )  # fmt: skip


# ----- on the shelf (y = 0 is the board they stand on; they go up from it) --------------------------------

# Painted pieces: one for every order delivered.
MINIS: tuple[tuple[str, ...], ...] = (
    (  # a big-headed figure
        "..YYYYYY..", ".YYYYYYYY.", ".YSSSSSSY.", ".SSSSSSSS.", ".SeSSSSeS.", ".SeSSSSeS.", ".cSSSSSSc.",
        "..SSSSSS..", "...RRRR...", "..SRRRRS..", "...RRRR...", "...u..u...", "...O..O...",
    ),
    (  # a dragon
        ".T.....T..", ".TT.T.TT..", "TTTTTTTTT.", ".TTTeTT...", "..TTTTTTT.", "...TTT....", "..TTTTT.T.",
        ".TTUUTT.TT", ".TTUUTT..T", ".TTUUTTTTT", "..TTTTTTT.", "..TT.TT...",
    ),
    (  # the knight of a chess set
        "...V.V....", "..VVVVV...", ".VVeVVVV..", "VVVVVVVV..", "VVV.VVVV..", "....VVVV..", "...VVVV...",
        "...VVVV...", "..VVVVVV..", "..AAAAAA..", ".VVVVVVVV.",
    ),
    (  # a wizard
        "....G.....", "...GGG....", "...GGGG...", "..GGGGG...", ".GGGGGGG..", "..SeSeS..F", "..wwwww..L", "..wwwww..L",
        ".GGwwwGG.L", ".GGGwGGGSL", ".GGGGGGG.L", ".GGGGGGG.L", ".hhhhhhh.L",
    ),
    (  # a tower
        "A.AA.AA.A.", "AAAAAAAAA.", ".AAAAAAA..", "..AAaAA...", "..AAaAA...", "..AAAAA...", "..AaAAA...",
        "..AAAAA...", "..AABAA...", ".AABBBAA..", ".AABBBAA..",
    ),
    (  # a goblin with its shield
        "E........E", "EE.EEEE.EE", ".EEEEEEEE.", "..EFEEFE..", "..EEEEEE..", "...EwEw...", "..YYYYYY..",
        ".EYYYYBBB.", "..YYYYBgB.", "..YYYYBBB.", "...E..E...", "..EE..EE..",
    ),
)  # fmt: skip


def paint_mini(ink: Ink, x: float, kind: int, colors: dict[str, str]) -> None:
    rows = MINIS[kind % len(MINIS)]
    top = -3 - len(rows)
    cells = {(c, r) for r, row in enumerate(rows) for c, mark in enumerate(row) if mark != "."}
    for column, row in cells:  # the outline first
        ink.box(x + column - 1, top + row, 3, 1, INK)
        ink.box(x + column, top + row - 1, 1, 3, INK)
    for column, row in cells:
        ink.box(x + column, top + row, 1, 1, colors[rows[row][column]])
    ink.framed(x + 1, -2, 8, 2, "#23252F")
    ink.box(x + 1, -2, 8, 1, STEEL)


def paint_books(ink: Ink, x: float) -> None:
    spines = ((0, 3, 14, "#A33C53"), (4, 4, 12, "#3346B0"), (9, 3, 15, "#3E8E6B"), (13, 4, 11, "#E0A43A"))
    for dx, w, h, color in spines:
        ink.framed(x + dx, -h, w, h, color)
        ink.box(x + dx, -h + 2, w, 1, "#F4E4C4")
        ink.box(x + dx, -3, w, 1, "#F4E4C4")


def paint_radio(ink: Ink, x: float) -> None:
    ink.box(x + 14, -20, 1, 9, STEEL_L)
    ink.framed(x, -11, 18, 11, "#C8693F")
    ink.box(x, -11, 18, 1, "#E89363")
    ink.box(x + 2, -8, 7, 6, INK)
    for px in range(3, 9, 2):
        for py in (-7, -5, -3):
            ink.box(x + px, py, 1, 1, STEEL_L)
    ink.box(x + 11, -8, 5, 2, "#FFE9A8")
    ink.framed(x + 12, -4, 2, 2, "#F4E4C4")


def paint_hanging_plant(ink: Ink, x: float) -> None:
    for dx, length in ((1, 8), (15, 14), (11, 5)):  # it trails over the edge
        for step in range(length + 6):
            sway = 1 if (step // 3) % 2 else 0
            ink.box(x + dx + sway, -8 + step, 1, 1, LEAF_D)
            if step % 3 == 1:
                ink.box(x + dx + sway - 1, -8 + step, 3, 2, LEAF_L if step % 2 else LEAF)
    for dx, tall in ((3, 6), (6, 9), (9, 10), (12, 7)):  # and a few leaves stand up
        ink.box(x + dx, -7 - tall, 2, tall, LEAF if dx % 2 else LEAF_D)
        ink.box(x + dx - 1, -6 - tall, 4, 3, LEAF)
        ink.box(x + dx, -7 - tall, 2, 2, LEAF_L)
    ink.framed(x + 4, -7, 9, 7, "#F4E4C4")
    ink.box(x + 3, -8, 11, 2, "#E0A43A")
    ink.box(x + 4, -4, 9, 1, "#4C63D2")


def paint_d20(ink: Ink, x: float) -> None:
    """A twenty-sided die, showing its best face."""
    outline = (1, 3, 5, 7, 9, 9, 9, 9, 9, 9, 9, 9, 7, 5, 3, 1)
    for row, half in enumerate(outline):
        ink.box(x + 9 - half - 1, -17 + row, half * 2 + 2, 2, INK)
    for row, half in enumerate(outline):
        ink.box(x + 9 - half, -17 + row, half, 1, "#7C5BD6")
        ink.box(x + 9, -17 + row, half, 1, "#5B3FA0")
    for row in range(9):  # the face in front
        ink.box(x + 9 - row * 0.8 - 1, -14 + row, row * 1.6 + 2, 1, "#A98CF0")
    ink.box(x + 1, -5, 16, 1, "#4A3288")
    for number, digit in enumerate((2, 0)):
        for row, bits in enumerate(_DIGITS[digit]):
            for column in range(3):
                if bits >> (2 - column) & 1:
                    ink.box(x + 5 + number * 4 + column, -10 + row, 1, 1, "#FFFFFF")


def paint_trophy(ink: Ink, x: float) -> None:
    ink.framed(x + 3, -4, 9, 4, WOOD)
    ink.framed(x + 6, -7, 3, 3, "#E0A43A")
    ink.framed(x + 3, -16, 9, 9, "#F2C46B")
    ink.box(x + 3, -16, 3, 9, "#FFE9A8")
    for side in (x, x + 13):
        ink.framed(side, -14, 2, 5, "#E0A43A")


SHELF_THINGS = (paint_books, paint_radio, paint_hanging_plant, paint_d20, paint_trophy)


# ----- higher up, for when the rails are not full --------------------------------------------------------


def paint_blueprint(ink: Ink, x: float, y: float) -> None:
    ink.framed(x, y, 30, 22, "#3557B0")
    for px in range(5, 30, 5):
        ink.box(x + px, y, 1, 22, "#4A6CC6")
    for py in range(5, 22, 5):
        ink.box(x, y + py, 30, 1, "#4A6CC6")
    rows = MINIS[2]
    solid = {(c, r) for r, row in enumerate(rows) for c, mark in enumerate(row) if mark != "."}
    for c, r in solid:  # only its contour, as if drawn with a pen
        if any((c + dx, r + dy) not in solid for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            ink.box(x + 5 + c, y + 5 + r, 1, 1, "#E6ECFF")
        else:
            ink.box(x + 5 + c, y + 5 + r, 1, 1, "#6F8EDC")
    ink.box(x + 18, y + 6, 1, 11, "#E6ECFF")
    for py in (6, 16):
        ink.box(x + 17, y + py, 3, 1, "#E6ECFF")
    ink.box(x + 22, y + 9, 5, 1, "#E6ECFF")
    ink.box(x + 22, y + 12, 4, 1, "#E6ECFF")
    for corner in (x + 1, x + 27):
        ink.box(corner, y + 1, 2, 2, "#D64A60")


def paint_map(ink: Ink, x: float, y: float) -> None:
    ink.framed(x, y, 30, 22, "#E8D3A2")
    ink.box(x, y + 20, 30, 2, "#CDB27C")
    for dx, dy, w, h in ((3, 4, 9, 7), (6, 9, 9, 6), (19, 5, 8, 9), (17, 14, 5, 3)):
        ink.box(x + dx, y + dy, w, h, "#A9BF78")
    for step in range(9):  # the way to the treasure
        ink.box(x + 6 + step * 2, y + 13 - round(math.sin(step * 0.8) * 3), 1, 1, "#7C2A40")
    for step in range(3):
        ink.box(x + 23 + step, y + 8 + step, 1, 1, "#D64A60")
        ink.box(x + 25 - step, y + 8 + step, 1, 1, "#D64A60")


# ----- the cat ------------------------------------------------------------------------------------------------

CAT_SIT = [
    ".......a...a..", ".......AA.AA..", ".......AAAAA..", ".......AeAeA..", ".......AAcAA..", ".......wwwww..",
    "......AAwwA...", ".....aAAwwA...", "....AAAAwwA...", "....aAAAwwA...", "....AAAAAwA...", "....AAAAAAAA..",
    "....AAAwwAww..",
]  # fmt: skip
CAT_BLINK = [row.replace("AeAeA", "AaAaA") for row in CAT_SIT]
CAT_SLEEP = [
    "..........a..a..", ".....AAAAAAAAA..", "...AAaAaAAAAAAA.", "..AAAaAaAAaaAaa.", ".AAAAaAaAAAAAcA.",
    ".aAAAAAAAAAwwww.", ".aaAAAAAAAAAAA..", "..aaaaaaaaaa....",
]  # fmt: skip
CAT_BREATH = [CAT_SLEEP[0], ".....aAAAAAAAA..", *CAT_SLEEP[1:]]
_CAT_BODY = [
    "a............a..a.", "A............AAAA.", "A............AAeA.", "A............AAAcA", ".AAaAaAaAAAAAAwwA.",
    "..AAAAAAAAAAAAA...", "..AAAAAAAAAAAw....", "..AAwwwwwwwAAA....",
]  # fmt: skip
_CAT_LEGS = (
    ["..AA.AA...AA.AA...", "..A...A...A...A...", ".ww...ww.ww...ww.."],
    ["...AA.......AA....", "...AA.......AA....", "...ww.......ww...."],
    ["...AAA.....AAA....", "...A.A.....A.A....", "..ww.ww...ww.ww..."],
    ["...AA.......AA....", "...AA.......AA....", "...ww.......ww...."],
)
CAT_WALK = tuple([*_CAT_BODY, *legs] for legs in _CAT_LEGS)


def paint_cat_tail(ink: Ink, x: float, seconds: float, facing: int) -> None:
    """Sitting, only the tail has something to say."""
    swing = math.sin(seconds * 2.1) * (1.0 if seconds % 9 < 6 else 0.2)
    for step in range(9):
        k = step / 8
        dx = -k * 4 - swing * 3 * k * k
        px = x + (4 + dx if facing > 0 else 10 - dx)
        ink.box(px - 1, FEET - 3 - step * 0.7, 3, 2, INK)
        ink.box(px, FEET - 3 - step * 0.7, 2, 1, STEEL_L if step < 7 else "#FFFFFF")


# ----- a bottle of resin, close up --------------------------------------------------------------------

BOTTLE_W, BOTTLE_H = 14, 23


def paint_bottle(ink: Ink, x: float, foot: float, resin: str, level: float | None, seconds: float = 0.0) -> None:
    """``level`` is how much is left (0 to 1); None when nobody said."""
    base, light, dark = RESINS.get(resin, RESINS["grey"])
    top = foot - 17
    ink.framed(x + 4, foot - BOTTLE_H + 1, 6, 4, STEEL_D)  # the cap
    ink.box(x + 4, foot - BOTTLE_H + 1, 6, 1, STEEL_L)
    ink.box(x + 2, top - 1, 10, 1, INK)
    ink.framed(x + 1, top, 12, 17, "#EEF1F8")
    ink.box(x + 1, top, 12, 17, base, 45)
    full = 16 if level is None else max(0, min(16, round(16 * level)))
    if full:
        ink.box(x + 1, foot - full, 12, full, base, 255 if level is not None else 150)
        ink.box(x + 1, foot - full, 12, 1, light)
        ink.box(x + 11, foot - full, 2, full, dark, 200)
        for number in range(2):  # a bubble finds its way up
            rise = (seconds * 2.2 + number * 7) % max(1, full)
            ink.box(x + 4 + number * 4, foot - 1 - rise, 1, 1, light)
    ink.box(x + 2, top + 1, 1, 14, "#FFFFFF", 170)
    ink.box(x + 3, top + 5, 8, 7, "#F7F1E1")  # the label
    ink.box(x + 3, top + 5, 8, 2, dark)
    ink.box(x + 4, top + 9, 6, 1, "#9AA3B5")


def paint_board(ink: Ink, x: float, y: float, width: float, colors: dict[str, str]) -> None:
    """A wall shelf with its brackets; things stand on ``y``."""
    ink.box(x + 2, y + 5, width - 4, 2, INK, 50)
    ink.framed(x, y + 1, width, 3, colors["shelf"])
    ink.box(x, y + 1, width, 1, colors["shelf2"])
    for left in (x + 6, x + width - 9):
        ink.framed(left, y + 5, 3, 5, colors["shelf"])


def paint_worktop(ink: Ink, y: float, width: float, colors: dict[str, str]) -> None:
    """The top of the bench, seen from a little above."""
    ink.box(0, y, width, 40, colors["floor"])
    ink.box(0, y, width, 1, colors["shelf2"])
    for x in range(-20, round(width), 67):
        ink.box(x, y + 4, 40, 1, colors["floor2"])
        ink.box(x + 30, y + 7, 30, 1, colors["floor2"])
    ink.box(0, y + 10, width, 1, INK)
    ink.box(0, y + 11, width, 12, colors["shelf"])
    ink.box(0, y + 11, width, 1, colors["shelf2"])


def paint_toolbox(ink: Ink, x: float, foot: float) -> None:
    ink.box(x + 7, foot - 17, 12, 2, INK)
    ink.box(x + 7, foot - 15, 2, 3, INK)
    ink.box(x + 17, foot - 15, 2, 3, INK)
    ink.framed(x, foot - 12, 26, 12, "#C22B43")
    ink.box(x, foot - 12, 26, 2, "#E5667A")
    ink.box(x, foot - 7, 26, 1, INK)
    ink.framed(x + 11, foot - 9, 4, 4, "#E0A43A")


def paint_warning(ink: Ink, x: float, y: float, seconds: float) -> None:
    """Something is worn out: a sign that breathes."""
    y += round(math.sin(seconds * 3))
    for row in range(11):
        half = 1 + row * 0.6
        ink.box(x + 7 - half - 1, y + row, half * 2 + 2, 2, INK)
    for row in range(10):
        half = 1 + row * 0.6
        ink.box(x + 7 - half, y + 1 + row, half * 2, 1, "#F2C46B")
    ink.box(x + 6, y + 4, 2, 4, INK)
    ink.box(x + 6, y + 9, 2, 1, INK)
