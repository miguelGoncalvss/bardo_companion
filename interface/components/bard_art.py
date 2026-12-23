"""Draws Bardo from a ``Pose``: every part painted pixel by pixel on a small canvas.

The canvas is ``CANVAS_W`` x ``CANVAS_H`` sprite pixels with the body starting at
(``ORIGIN_X``, ``ORIGIN_Y``). Parts that never change are painted once and kept. Each part
gets its own dark outline, so arms stay readable in front of the tunic in both themes.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import fields, replace
from functools import lru_cache

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from interface.components import mascot_sprites as sprites
from interface.components.bard_pose import FEET_Y, REST_R, Point, Pose, arms, lerp
from interface.components.particles import SHAPES

CANVAS_W = 64
CANVAS_H = 68
ORIGIN_X = 12
ORIGIN_Y = 16
FEET_ROW = ORIGIN_Y + FEET_Y  # the canvas row that touches the floor

COLORS: dict[str, str] = {
    **sprites.PALETTE,
    "A": "#9AA3B5",  # metal
    "a": "#5A6273",
    "B": "#B5473A",  # book cover
    "b": "#7E2F27",
    "E": "#3E8E6B",
    "R": "#5577D9",
    "Z": "#1C2433",  # screen
    "I": "#CFE3FF",  # glass
    "P": "#F7F1E1",  # paper
    "p": "#D9CFB6",
    "U": "#E8C77A",  # straw, sand
    "Y": "#8A5A33",  # wood
    "y": "#5E3B20",
    "J": "#93AAFF",  # beret highlight
    "j": "#35459E",  # beret band
    "N": "#FFE0A0",  # feather quill
    "Q": "#5DCB9A",  # tunic highlight
    "u": "#39406B",  # trousers
    "v": "#2B3054",  # trousers, back leg
    "O": "#8A5A33",  # boots
    "0": "#B27A48",  # boot fold
    "1": "#6A4124",  # boot sole
    "2": "#A33C53",  # cape
    "3": "#7C2A40",  # cape shadow
    "4": "#F4E4C4",  # collar and cuffs
    "5": "#E6A765",  # lute highlight
    "6": "#7A3636",  # inside of the mouth
    "7": "#E98B8B",  # tongue
    "8": "#6B4A2E",  # brows
}
_QCOLORS: dict[str, QColor] = {}


def color(key: str) -> QColor:
    if key not in _QCOLORS:
        _QCOLORS[key] = QColor(COLORS[key])
    return _QCOLORS[key]


def new_canvas(width: int = CANVAS_W, height: int = CANVAS_H) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    return image


def outlined(layer: QImage, key: str = "o") -> QImage:
    """``layer`` with a one-pixel outline around everything painted on it."""
    shape = layer.copy()
    painter = QPainter(shape)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(shape.rect(), color(key))
    painter.end()
    result = new_canvas(layer.width(), layer.height())
    painter = QPainter(result)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        painter.drawImage(dx, dy, shape)
    painter.drawImage(0, 0, layer)
    painter.end()
    return result


def rows_image(rows: list[str], outline: bool = False) -> QImage:
    """An image from text rows ("." is transparent)."""
    pad = 1 if outline else 0
    image = new_canvas(max(len(r) for r in rows) + 2 * pad, len(rows) + 2 * pad)
    painter = QPainter(image)
    for y, row in enumerate(rows):
        for x, char in enumerate(row):
            if char != ".":
                painter.fillRect(x + pad, y + pad, 1, 1, color(char))
    painter.end()
    return outlined(image) if outline else image


@lru_cache(maxsize=64)
def shape_image(kind: str) -> QImage:
    """A floating particle (note, heart, spark...)."""
    return rows_image(SHAPES[kind])


def scale2x(rows: list[str]) -> list[str]:
    """Double a sprite, rounding its corners (the Scale2x algorithm)."""
    height, width = len(rows), len(rows[0])

    def at(x: int, y: int) -> str:
        return rows[min(height - 1, max(0, y))][min(width - 1, max(0, x))]

    out: list[str] = []
    for y in range(height):
        top, bottom = [], []
        for x in range(width):
            p, a, b, c, d = at(x, y), at(x, y - 1), at(x + 1, y), at(x - 1, y), at(x, y + 1)
            top += [a if c == a and c != d and a != b else p, b if a == b and a != c and b != d else p]
            bottom += [c if d == c and d != b and c != a else p, d if b == d and b != a and d != c else p]
        out += ["".join(top), "".join(bottom)]
    return out


def mirrored(image: QImage) -> QImage:
    return image.flipped(Qt.Orientation.Horizontal)


class _Brush:
    """Paints sprite pixels in body coordinates."""

    def __init__(self, layer: QImage, dx: float = 0.0, dy: float = 0.0) -> None:
        self.painter = QPainter(layer)
        self.dx, self.dy = ORIGIN_X + round(dx), ORIGIN_Y + round(dy)

    def rect(self, x: float, y: float, w: int, h: int, key: str) -> None:
        if w > 0 and h > 0:
            self.painter.fillRect(round(x) + self.dx, round(y) + self.dy, w, h, color(key))

    def spans(self, top: int, rows: list[tuple[int, int]], key: str) -> None:
        """One filled run (first x, last x) per row, from ``top`` down."""
        for number, (first, last) in enumerate(rows):
            self.rect(first, top + number, last - first + 1, 1, key)

    def limb(self, a: Point, b: Point, width: int, key: str) -> None:
        steps = max(1, round(max(abs(b[0] - a[0]), abs(b[1] - a[1]))))
        half = width // 2
        for i in range(steps + 1):
            x, y = lerp(a[0], b[0], i / steps), lerp(a[1], b[1], i / steps)
            self.rect(round(x) - half, round(y) - half, width, width, key)

    def end(self) -> None:
        self.painter.end()


# ----- the lute (any angle) ------------------------------------------------------------------


def _lute_pixel(u: float, v: float) -> str | None:
    """The lute's colour at ``u`` along the neck and ``v`` across it."""
    if -7.5 <= u <= 6.5:
        k = (u + 1.2) / 7.0
        half = 5.7 * math.sqrt(max(0.0, 1 - k * k)) * (1 - 0.18 * max(0.0, k))
        if abs(v) <= half:
            hole = math.hypot(u - 0.8, v)
            if abs(v) < 0.55 and u > -4.4:
                return "r"
            if hole < 1.8:
                return "n"
            if hole < 2.7:
                return "r"
            if -5.0 < u < -4.0 and abs(v) < 2.2:
                return "n"
            if v > half - 1.6:
                return "l"
            return "5" if v < -half + 1.5 and u < 4 else "L"
    if 6.0 < u <= 14.5 and abs(v) <= 1.3:
        return "r" if abs(v) < 0.45 else "n"
    if 14.5 < u <= 18.0 and abs(v) <= 1.9:
        return "1" if int(u * 2) % 3 == 0 else "n"
    return None


@lru_cache(maxsize=180)
def lute_image(angle: int, zoom: float = 1.0) -> QImage:
    """The lute, neck pointing at ``angle`` degrees (0 = right, -90 = up), centred on its body."""
    radius = math.ceil(19 * zoom) + 1
    image = new_canvas(radius * 2 + 1, radius * 2 + 1)
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    painter = QPainter(image)
    for y in range(-radius, radius + 1):
        for x in range(-radius, radius + 1):
            key = _lute_pixel((x * cos + y * sin) / zoom, (y * cos - x * sin) / zoom)
            if key:
                painter.fillRect(x + radius, y + radius, 1, 1, color(key))
    painter.end()
    return outlined(image)


def _lute(angle: float) -> QImage:
    return lute_image(round(angle / 3) * 3 % 360)


# ----- the head ----------------------------------------------------------------------------------

HEAD_BOTTOM = 30
_BERET = [(15, 25), (12, 28), (9, 30), (7, 32), (6, 32), (5, 32), (5, 32), (6, 32)]  # rows 6-13
_FACE = [(8, 27)] * 12 + [(9, 26), (10, 25), (12, 23)]  # rows 15-29
_NO_BERET = {"chef_hat", "grad_cap"}


@lru_cache(maxsize=8)
def _head_base(accessory: str | None) -> QImage:
    layer = new_canvas()
    brush = _Brush(layer)
    brush.spans(15, _FACE, "S")
    brush.rect(8, 16, 20, 1, "s")  # the beret's shadow on the forehead
    brush.rect(26, 17, 2, 10, "s")
    brush.rect(25, 27, 2, 1, "s")
    brush.rect(12, 29, 12, 1, "s")
    if accessory not in _NO_BERET:
        brush.spans(6, _BERET, "H")
        brush.spans(11, [(24, 32), (20, 32), (17, 32)], "h")  # folds on the shaded side
        brush.rect(28, 9, 4, 2, "h")
        brush.spans(7, [(13, 17), (10, 14), (8, 11)], "J")
        brush.spans(14, [(6, 31), (7, 30)], "j")
        brush.rect(8, 14, 8, 1, "h")
    brush.end()
    return outlined(layer)


@lru_cache(maxsize=8)
def _accessory_image(accessory: str) -> QImage | None:
    overlay = sprites.ACCESSORIES.get(accessory)
    if not overlay:
        return None
    rows = ["." * sprites.WIDTH] * sprites.HEIGHT
    for index, row in overlay.items():
        rows[index] = row.replace("_", ".").replace("o", ".")
    layer = new_canvas()
    painter = QPainter(layer)
    painter.drawImage(ORIGIN_X, ORIGIN_Y, rows_image(scale2x(rows)))
    painter.end()
    return outlined(layer)


@lru_cache(maxsize=64)
def _feather(step: int) -> QImage:
    """A plume growing from the band; the tip bends the most (``step``: quarter pixels)."""
    sway = step / 4
    layer = new_canvas()
    brush = _Brush(layer)
    widths = (2, 2, 3, 4, 5, 5, 6, 6, 6, 6, 5, 5, 4, 3, 2, 1)
    count = len(widths)
    for i, width in enumerate(widths):
        k = i / (count - 1)
        x = 19.5 + 10.0 * k**0.9 + sway * k * k * 1.6
        y = 12.0 - i + abs(sway) * k * k * 0.35
        left = round(x - width / 2)
        brush.rect(left, y, width, 1, "F")
        brush.rect(left + width - 1, y, 1, 1, "f")
        if width > 3:
            brush.rect(left + width - 2, y, 1 if i % 3 else 2, 1, "f")
            brush.rect(left + width // 2 - 1, y, 1, 1, "N")
    brush.end()
    return outlined(layer)


def _eye(brush: _Brush, x: int, pose: Pose, big: bool = False) -> None:
    if pose.eyes == "dizzy":
        for i in range(5):
            brush.rect(x + i - 0.4, 19 + i, 1, 1, "x")
            brush.rect(x + 4 - i - 0.4, 19 + i, 1, 1, "x")
        return
    if pose.eyes == "happy":
        brush.rect(x + 1, 20, 2, 1, "e")
        brush.rect(x, 21, 1, 1, "e")
        brush.rect(x + 3, 21, 1, 1, "e")
        brush.rect(x - 1, 22, 1, 1, "e")
        brush.rect(x + 4, 22, 1, 1, "e")
        return
    width, height = (6, 7) if big else (4, 5)
    lx, ly = round(pose.look[0] * 0.75), round(pose.look[1] * 0.75)
    top = (18 if big else 19) + ly
    left = x + lx - (1 if big else 0)
    visible = round(height * (1 - pose.lid))
    if visible <= 1:  # closed: a curved lash line
        brush.rect(left, 22, width, 1, "e")
        brush.rect(left - 1, 21, 1, 1, "e")
        brush.rect(left + width, 21, 1, 1, "e")
        return
    first = top + height - visible
    brush.rect(left, first, width, visible, "e")
    if visible >= 3:
        # The sparkle leads the way he is looking.
        sx = left + (width - 2 if pose.look[0] > -0.8 else 0)
        brush.rect(sx, first, 2, 2, "w")
        if visible == height:
            brush.rect(left + (0 if sx > left else width - 1), top + height - 2, 1, 1, "q")
    if pose.lid > 0.15:
        brush.rect(left, first - 1, width, 1, "s")


def _mouth(brush: _Brush, pose: Pose) -> None:
    x, y = 18 + round(pose.look[0] * 0.3), 25
    if pose.open > 0.12 or pose.mouth == "o":
        if pose.mouth == "o":
            width, height = (2, 2) if pose.open < 0.35 else (4, 4)
        else:
            width = 6 if pose.mouth == "grin" else 5 if pose.open > 0.55 else 4
            height = 1 + round(3 * pose.open)
        left = x - width // 2
        brush.rect(left, y, width, height, "6")
        if height >= 3 and width >= 4:
            brush.rect(left + 1, y + height - 1, width - 2, 1, "7")
            if pose.mouth == "grin":
                brush.rect(left + 1, y, width - 2, 1, "w")
        return
    if pose.mouth == "grin":
        brush.rect(x - 4, y - 1, 1, 1, "m")
        brush.rect(x + 3, y - 1, 1, 1, "m")
        brush.rect(x - 3, y, 6, 2, "6")
        brush.rect(x - 2, y, 4, 1, "w")
        brush.rect(x - 2, y + 2, 4, 1, "m")
    elif pose.mouth == "wobbly":
        for i in range(8):
            brush.rect(x - 4 + i, y + (i // 2) % 2, 1, 1, "m")
    elif pose.mouth == "sad":
        brush.rect(x - 2, y, 4, 1, "m")
        brush.rect(x - 3, y + 1, 1, 1, "m")
        brush.rect(x + 2, y + 1, 1, 1, "m")
    elif pose.mouth == "flat":
        brush.rect(x - 2, y + 1, 4, 1, "m")
    else:  # a small smile
        brush.rect(x - 3, y, 1, 1, "m")
        brush.rect(x + 2, y, 1, 1, "m")
        brush.rect(x - 2, y + 1, 4, 1, "m")


def _face(brush: _Brush, pose: Pose, magnify: bool) -> None:
    brush.rect(9, 24, 3, 2, "c")
    brush.rect(24, 24, 3, 2, "c")
    _eye(brush, 12, pose)
    _eye(brush, 20, pose, big=magnify)
    if abs(pose.brow) > 0.4 and pose.eyes == "open":
        y = 17 - round(max(0.0, pose.brow - 0.6)) + (1 if pose.brow < 0 else 0)
        inner = -1 if pose.brow < -1 else 1 if pose.brow < 0 else 0  # worried: the inner ends go up
        brush.rect(12, y, 2, 1, "8")
        brush.rect(14, y + inner, 2, 1, "8")
        brush.rect(20, y + inner, 2, 1, "8")
        brush.rect(22, y, 2, 1, "8")
    _mouth(brush, pose)
    if pose.glasses:
        for left in (10, 19):
            brush.rect(left + 1, 17, 6, 1, "G")
            brush.rect(left + 1, 25, 6, 1, "G")
            brush.rect(left, 18, 1, 7, "G")
            brush.rect(left + 7, 18, 1, 7, "G")
            brush.rect(left + 5, 18, 1, 1, "I")
            brush.rect(left + 6, 19, 1, 1, "I")
        brush.rect(18, 20, 1, 1, "G")
        brush.rect(8, 20, 2, 1, "G")
        brush.rect(27, 20, 1, 1, "G")


def _head(pose: Pose, accessory: str | None) -> QImage:
    layer = new_canvas()
    painter = QPainter(layer)
    painter.drawImage(0, 0, _head_base(accessory))
    if accessory not in _NO_BERET:
        painter.drawImage(0, 0, _feather(round(pose.feather * 4)))
    painter.end()
    brush = _Brush(layer)
    _face(brush, pose, magnify=pose.item == "magnifier")
    if accessory not in _NO_BERET:  # a golden pin holds the feather
        brush.rect(18, 12, 3, 3, "g")
        brush.rect(18, 12, 2, 1, "N")
    brush.end()
    extra = _accessory_image(accessory) if accessory else None
    if extra is not None and not (pose.glasses and accessory == "sunglasses"):
        painter = QPainter(layer)
        painter.drawImage(0, 0, extra)
        painter.end()
    return layer


def _draw_tilted(painter: QPainter, head: QImage, dx: float, dy: float, tilt: float) -> None:
    """The head moved by (dx, dy); its top leans sideways by ``tilt`` pixels, in thin slices."""
    bottom = ORIGIN_Y + HEAD_BOTTOM + 2
    if round(tilt) == 0:
        painter.drawImage(round(dx), round(dy), head)
        return
    y = 0
    while y < bottom:
        shift = round(tilt * (bottom - y) / 30.0)
        end = y + 1
        while end < bottom and round(tilt * (bottom - end) / 30.0) == shift:
            end += 1
        painter.drawImage(round(dx) + shift, round(dy) + y, head, 0, y, head.width(), end - y)
        y = end


# ----- body, legs, arms ------------------------------------------------------------------------------


@lru_cache(maxsize=6)
def _torso(stretch: int) -> QImage:
    """The tunic; ``stretch`` (0-1) is a breath in."""
    layer = new_canvas()
    brush = _Brush(layer)
    top = 30 - stretch
    rows = [
        (12, 23),
        (11, 24),
        (10, 25),
        (9, 26),
        (9, 26),
        (9, 26),
        (9, 26),
        (9, 26),
        (8, 27),
        (8, 27),
        (7, 28),
        (7, 28),
    ]
    if stretch:
        rows.insert(3, (9, 26))
    brush.spans(top, rows, "T")
    for number, (_first, last) in enumerate(rows):  # shaded on his left side
        brush.rect(last - 2, top + number, 3, 1, "t")
    brush.rect(11, 33, 2, 4, "Q")
    brush.rect(14, top, 8, 2, "4")  # collar
    brush.rect(17, top + 2, 2, 1, "4")
    brush.rect(17, 34, 1, 1, "t")
    brush.rect(17, 36, 1, 1, "t")
    brush.rect(8, 38, 20, 2, "n")  # belt and buckle
    brush.rect(16, 37, 4, 4, "g")
    brush.rect(17, 38, 2, 2, "n")
    for x in (9, 14, 19, 24):  # scalloped hem
        brush.rect(x, 41, 2, 1, "t")
    brush.end()
    return outlined(layer)


def _legs(pose: Pose) -> QImage:
    layer = new_canvas()
    brush = _Brush(layer)
    hip_y = 41.0 + pose.crouch
    hips = 0.5 * pose.lean
    for hip, foot, leg in ((21.5, pose.foot_r, "v"), (13.5, pose.foot_l, "u")):
        ankle = (hip + foot[0], FEET_Y - 3.0 - foot[1])
        # A bent knee points outwards.
        knee = ((hip + hips + ankle[0]) / 2 + (0.8 if hip > 18 else -0.8) * (pose.crouch + foot[1]) / 2, 0.0)
        middle = (knee[0], (hip_y + ankle[1]) / 2)
        brush.limb((hip + hips, hip_y), middle, 4, leg)
        brush.limb(middle, ankle, 4, leg)
        x, y = round(ankle[0]), round(ankle[1])
        brush.rect(x - 2, y - 1, 4, 1, "0")
        brush.rect(x - 2, y, 5, 2, "O")
        brush.rect(x - 2, y + 2, 6, 1, "1")
    brush.end()
    return outlined(layer)


@lru_cache(maxsize=96)
def _cape(lean_step: int, sway_step: int) -> QImage:
    """The cape behind him; leaning and swaying in quarter pixels."""
    layer = new_canvas()
    brush = _Brush(layer)
    lean, sway, rows = lean_step / 4, sway_step / 4, 15
    for i in range(rows):
        k = i / (rows - 1)
        drift = sway * k * k * 1.6
        half = 9.0 + 4.0 * k
        left, right = 18 + lean * (1 - k * 0.5) + drift - half, 18 + lean * (1 - k * 0.5) + drift + half
        y = 31 + i - abs(sway) * k * k * 0.3
        brush.rect(left, y, round(right) - round(left), 1, "2")
        for fold in (0.12, 0.86):
            brush.rect(lerp(left, right, fold), y, 2, 1, "3")
    brush.end()
    return outlined(layer)


def _bone(brush: _Brush, a: Point, b: Point, thick: tuple[float, float], light: str, dark: str) -> None:
    """A rounded limb from ``a`` to ``b``, tapering from one thickness to the other, lit from the top left."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = max(0.01, dx * dx + dy * dy)
    edge = max(thick) + 1
    for y in range(math.floor(min(a[1], b[1]) - edge), math.ceil(max(a[1], b[1]) + edge) + 1):
        for x in range(math.floor(min(a[0], b[0]) - edge), math.ceil(max(a[0], b[0]) + edge) + 1):
            along = min(1.0, max(0.0, ((x - a[0]) * dx + (y - a[1]) * dy) / size))
            off_x, off_y = x - a[0] - along * dx, y - a[1] - along * dy
            half = lerp(thick[0], thick[1], along)
            if off_x * off_x + off_y * off_y <= half * half:
                brush.rect(x, y, 1, 1, dark if 0.6 * off_x + 0.8 * off_y > 0.42 * half else light)


@lru_cache(maxsize=256)
def _arm(joints: tuple[int, ...], wrist: int, palm: str) -> QImage:
    """An arm on a layer of its own; ``joints``: shoulder, elbow and hand in quarter pixels."""
    sx, sy, ex, ey, hx, hy = (value / 4 for value in joints)
    layer = new_canvas()
    brush = _Brush(layer)
    _bone(brush, (sx, sy), (ex, ey), (2.4, 1.9), "T", "t")
    _bone(brush, (ex, ey), (hx, hy), (1.9, 1.5), "T", "t")
    brush.rect(sx - 1, sy - 1, 1, 2, "Q")
    length = max(0.1, math.hypot(hx - ex, hy - ey))
    ux, uy = (hx - ex) / length, (hy - ey) / length
    if length < 2.0:  # the forearm points at us: the hand simply hangs
        ux, uy = lerp(0.0, ux, length / 2.0), lerp(1.0, uy, length / 2.0)
    # Cuff, then the hand, turned at the wrist.
    _bone(brush, (hx + uy * 1.2, hy - ux * 1.2), (hx - uy * 1.2, hy + ux * 1.2), (0.9, 0.9), "4", "p")
    a = math.radians(wrist)
    vx, vy = ux * math.cos(a) - uy * math.sin(a), ux * math.sin(a) + uy * math.cos(a)
    mx, my = hx + 1.9 * vx, hy + 1.9 * vy
    _bone(brush, (mx - 0.4 * vx, my - 0.4 * vy), (mx + 0.5 * vx, my + 0.5 * vy), (1.6, 1.6), "S", "s")
    if palm == "open":
        for degrees in (-38, 0, 38):
            b = math.radians(degrees)
            fx, fy = vx * math.cos(b) - vy * math.sin(b), vx * math.sin(b) + vy * math.cos(b)
            brush.rect(mx + 2.6 * fx, my + 2.6 * fy, 1, 1, "S")
    brush.end()
    return outlined(layer)


def _arm_image(joints: tuple[Point, Point, Point], wrist: float, palm: str) -> QImage:
    return _arm(tuple(round(v * 4) for point in joints for v in point), round(wrist / 4) * 4, palm)


def _layer(paint: Callable[[_Brush], None], dx: float = 0.0, dy: float = 0.0) -> QImage:
    layer = new_canvas()
    brush = _Brush(layer, dx, dy)
    paint(brush)
    brush.end()
    return outlined(layer)


# ----- things he holds ------------------------------------------------------------------------------------


def _held_item(brush: _Brush, pose: Pose) -> None:
    """What is in his right hand (drawn under the hand)."""
    x, y = pose.hand_r
    angle = math.radians(pose.item_angle)
    along = (math.cos(angle), math.sin(angle))
    if pose.item == "book":
        brush.rect(x - 4, y - 9, 10, 11, "B")
        brush.rect(x - 4, y - 9, 2, 11, "b")
        brush.rect(x - 1, y - 7, 5, 1, "g")
        brush.rect(x, y - 5, 3, 3, "g")
        brush.rect(x - 3, y + 1, 9, 1, "P")
    elif pose.item == "hammer":
        tip = (x + along[0] * 9, y + along[1] * 9)
        brush.limb((x - along[0] * 2, y - along[1] * 2), tip, 2, "Y")
        side = (-along[1], along[0])
        brush.limb((tip[0] - side[0] * 3, tip[1] - side[1] * 3), (tip[0] + side[0] * 3, tip[1] + side[1] * 3), 4, "A")
        brush.limb((tip[0] + side[0] * 3, tip[1] + side[1] * 3), (tip[0] + side[0] * 4, tip[1] + side[1] * 4), 4, "a")
    elif pose.item == "magnifier":
        brush.limb((x, y), (x - 1.5, y + 7), 2, "Y")
    elif pose.item == "quill":
        for i in range(12):
            k = i / 11
            width = 1 if i < 3 else 3 if i < 10 else 2
            brush.rect(x + 6 * k - width / 2 + 0.5, y + 3 - i, width, 1, "w" if i >= 3 else "o")


def _tool(brush: _Brush, pose: Pose) -> None:
    """What the 3D printing workshop puts in his right hand."""
    x, y = pose.hand_r
    angle = math.radians(pose.item_angle)
    along = (math.cos(angle), math.sin(angle))
    if pose.item == "wrench":
        end = (x + along[0] * 8, y + along[1] * 8)
        brush.limb((x - along[0] * 3, y - along[1] * 3), end, 2, "A")
        side = (-along[1], along[0])
        for way in (-1, 1):  # the open jaw
            corner = (end[0] + side[0] * 2.4 * way, end[1] + side[1] * 2.4 * way)
            brush.limb(end, corner, 3, "a")
            brush.limb(corner, (corner[0] + along[0] * 3, corner[1] + along[1] * 3), 2, "A")
    elif pose.item == "brush":
        tip = (x + along[0] * 6, y + along[1] * 6)
        brush.limb((x - along[0] * 6, y - along[1] * 6), (x + along[0] * 3, y + along[1] * 3), 1, "Y")
        brush.limb((x + along[0] * 3, y + along[1] * 3), tip, 2, "A")
        brush.limb(tip, (tip[0] + along[0] * 1.5, tip[1] + along[1] * 1.5), 2, "K")
    elif pose.item == "sander":
        brush.rect(x - 6, y - 2, 7, 4, "g")
        brush.rect(x - 7, y - 2, 1, 4, "Y")
    elif pose.item == "tape":
        brush.rect(x - 1, y - 6, 6, 6, "U")
        brush.rect(x + 1, y - 4, 2, 2, "Y")
        brush.rect(x - 3, y - 1, 9, 2, "x")


def _bottle(brush: _Brush, pose: Pose) -> None:
    """A bottle of resin between both hands."""
    x = (pose.hand_l[0] + pose.hand_r[0]) / 2
    y = (pose.hand_l[1] + pose.hand_r[1]) / 2
    slant = pose.item_angle / 14.0
    for row in range(13):
        dx = slant * (6 - row) * 0.28
        if row < 3:
            brush.rect(x - 2 + dx, y - 9 + row, 4, 1, "a")
        else:
            brush.rect(x - 4 + dx, y - 9 + row, 8, 1, "P" if 6 <= row <= 9 else "B")
            brush.rect(x + 3 + dx, y - 9 + row, 1, 1, "p" if 6 <= row <= 9 else "b")


# A little knight on its cork: grey resin first, then its colours from the feet up.
_MINI = ["..11..", ".1111.", ".1SS1.", "..SS..", ".2222.", "322223", "322223", ".2222.", ".4..4.", ".4..4."]
_MINI_COLORS = {"1": "A", "S": "S", "2": "R", "3": "A", "4": "O"}


def _miniature(brush: _Brush, pose: Pose) -> None:
    x, y = pose.hand_l[0] - 3, pose.hand_l[1] - 14
    painted = len(_MINI) * (1 - pose.work)
    for row, line in enumerate(_MINI):
        for column, mark in enumerate(line):
            if mark != ".":
                brush.rect(x + column, y + row, 1, 1, _MINI_COLORS[mark] if row >= painted else "V")
    brush.rect(x, y + len(_MINI), 6, 3, "L")
    brush.rect(x, y + len(_MINI) + 2, 6, 1, "l")


def _box(brush: _Brush) -> None:
    """A parcel hugged against the chest."""
    brush.rect(9, 30, 19, 13, "0")
    brush.rect(9, 30, 19, 2, "U")
    brush.rect(17, 30, 3, 13, "U")
    brush.rect(9, 42, 19, 1, "Y")
    brush.rect(21, 37, 5, 3, "P")


def _ticket(brush: _Brush, pose: Pose) -> None:
    """An order between his hands."""
    x = (pose.hand_l[0] + pose.hand_r[0]) / 2 - 6
    y = min(pose.hand_l[1], pose.hand_r[1]) - 7
    brush.rect(x, y, 13, 10, "w")
    brush.rect(x, y, 13, 2, "F")
    for row in (4, 6):
        brush.rect(x + 2, y + row, 7, 1, "q")
    brush.rect(x + 8, y + 8, 4, 1, "x")


def _broom(brush: _Brush, pose: Pose) -> None:
    top, low = pose.hand_l, pose.hand_r
    dx, dy = low[0] - top[0], low[1] - top[1]
    length = max(0.1, math.hypot(dx, dy))
    ux, uy = dx / length, dy / length
    head = min(1.0, max(0.3, (FEET_Y - 5 - top[1]) / max(1.0, uy * 14)))
    end = (top[0] + ux * 14 * head, FEET_Y - 5.0)
    brush.limb((top[0] - ux * 7, top[1] - uy * 7), end, 2, "Y")
    for row in range(5):
        half = 2 + row * 0.8
        drag = -pose.item_angle / 26.0 * row * 0.7
        brush.rect(end[0] - half + drag, end[1] + row, round(half * 2), 1, "U" if row % 2 else "g")
    brush.rect(end[0] - 2, end[1], 4, 1, "x")


def _carried_book(brush: _Brush) -> None:
    brush.rect(13, 31, 12, 11, "B")
    brush.rect(13, 31, 2, 11, "b")
    brush.rect(17, 33, 6, 1, "g")
    brush.rect(18, 35, 4, 4, "g")
    brush.rect(14, 41, 11, 1, "P")


def _open_book(brush: _Brush, pose: Pose) -> None:
    brush.rect(8, 33, 20, 9, "B")
    brush.rect(8, 41, 20, 1, "b")
    brush.rect(9, 32, 9, 9, "P")
    brush.rect(18, 32, 9, 9, "P")
    brush.rect(17, 32, 2, 9, "p")
    for row in (34, 36, 38):
        brush.rect(11, row, 5, 1, "p")
        brush.rect(20, row, 5, 1, "p")
    if pose.item_angle > 0:  # the page being turned stands up and falls to the other side
        k = pose.item_angle
        x = 18 + 9 * math.cos(math.pi * k)
        lift = 4 * math.sin(math.pi * k)
        for i in range(10):
            brush.rect(lerp(18, x, i / 9), 32 - lift * i / 9, 1, 9, "w")


# ----- all together ------------------------------------------------------------------------------------------


def pose_key(pose: Pose) -> tuple[object, ...]:
    """Poses with the same key look the same: no need to paint again."""
    key: list[object] = []
    for item in fields(Pose):
        value = getattr(pose, item.name)
        if isinstance(value, tuple):
            key += [round(value[0] * 4), round(value[1] * 4)]
        else:
            key.append(round(value * 4) if isinstance(value, float) else value)
    return tuple(key)


def bard_image(pose: Pose, accessory: str | None = None) -> QImage:
    """Bardo in ``pose`` on a CANVAS_W x CANVAS_H canvas (facing right)."""
    canvas = new_canvas()
    painter = QPainter(canvas)
    down = pose.y + pose.crouch  # torso and head; the feet stay where the legs put them
    lean = pose.lean
    rise = 0.4 * pose.breathe
    y = round(pose.y)
    body = (lean * 0.6, down)
    painter.drawImage(0, round(down), _cape(round(lean * 4), round(pose.cape * 4)))
    painter.drawImage(0, y, _legs(pose))
    joints_l, joints_r = arms(pose)
    # What he holds goes where the hand really got to.
    pose = replace(pose, hand_l=joints_l[2], hand_r=joints_r[2])
    right = _arm_image(joints_r, pose.wrist_r, pose.palm_r)
    if pose.far_r:
        painter.drawImage(round(body[0]), round(body[1]), right)
    painter.drawImage(round(body[0]), round(body[1]), _torso(1 if pose.breathe > 0.25 else 0))
    if pose.item == "open_book":
        painter.drawImage(round(body[0]), round(body[1]), _layer(lambda b: _open_book(b, pose)))
    if pose.lute:
        image = _lute(pose.lute_angle)
        cx, cy = ORIGIN_X + pose.lute_at[0] + body[0], ORIGIN_Y + pose.lute_at[1] + body[1]
        painter.drawImage(round(cx) - image.width() // 2, round(cy) - image.height() // 2, image)
    head = (lean + pose.head[0], down + pose.head[1] - rise)
    raised_l = joints_l[2][1] < 32.2  # a hand up beside or on the face goes in front of it
    raised_r = joints_r[2][1] < 29.5
    at = (round(body[0]), round(body[1]))
    left = _arm_image(joints_l, pose.wrist_l, pose.palm_l)
    held = (
        _layer(lambda b: _held_item(b, pose), *body) if pose.item in ("book", "hammer", "magnifier", "quill") else None
    )
    if pose.item in ("wrench", "tape"):
        held = _layer(lambda b: _tool(b, pose), *body)
    if pose.item == "broom":
        painter.drawImage(0, 0, _layer(lambda b: _broom(b, pose), body[0], 0.0))
    elif pose.item == "bottle":
        painter.drawImage(0, 0, _layer(lambda b: _bottle(b, pose), *body))
    if held is not None and not raised_r:
        painter.drawImage(0, 0, held)
    if pose.item == "carried":
        painter.drawImage(round(body[0]), round(body[1]), _layer(_carried_book))
    elif pose.item == "box":
        painter.drawImage(round(body[0]), round(body[1]), _layer(_box))
    near_last = [] if raised_l else [left]
    if not raised_r and not pose.far_r:  # chest turned to the right: his left arm is the far one
        near_last.insert(0 if pose.turn > 0.5 else len(near_last), right)
    for image in near_last:
        painter.drawImage(*at, image)
    _draw_tilted(painter, _head(pose, accessory), head[0], head[1], pose.tilt)
    if raised_l:
        painter.drawImage(*at, left)
    if raised_r:
        if held is not None:
            painter.drawImage(0, 0, held)
        painter.drawImage(*at, right)
    if pose.item == "ticket":
        painter.drawImage(0, 0, _layer(lambda b: _ticket(b, pose), *body))
    if pose.item in ("brush", "sander"):  # held up in front of his face
        painter.drawImage(0, 0, _layer(lambda b: _miniature(b, pose), *body))
        painter.drawImage(0, 0, _layer(lambda b: _tool(b, pose), *body))
    if pose.item == "magnifier":  # the lens is glass: a ring around the big eye
        _lens(painter, pose, head)
    painter.end()
    return canvas


def _lens(painter: QPainter, pose: Pose, head: Point) -> None:
    cx, cy = ORIGIN_X + 22 + head[0] + pose.tilt * 0.3, ORIGIN_Y + 21.5 + head[1]
    for step in range(48):
        a = math.tau * step / 48
        painter.fillRect(round(cx + 6.2 * math.cos(a)), round(cy + 6.2 * math.sin(a)), 1, 1, color("a"))
        painter.fillRect(round(cx + 5.4 * math.cos(a)), round(cy + 5.4 * math.sin(a)), 1, 1, color("A"))
    painter.fillRect(round(cx + 2), round(cy - 4), 2, 1, color("w"))


# ----- putting it on screen -------------------------------------------------------------------------------------


def blit(painter: QPainter, image: QImage, x: float, y: float, scale: float) -> None:
    """Draw ``image`` with its corner at (x, y), ``scale`` screen pixels per sprite pixel.

    Whole scales keep hard pixels. In between (a 125% screen, a narrow window) the sprite is
    first enlarged with hard pixels and then reduced smoothly, so no pixel looks fatter.
    """
    target = QRectF(x, y, image.width() * scale, image.height() * scale)
    device = scale * painter.device().devicePixelRatioF()
    whole = abs(device - round(device)) < 0.02 and device >= 1
    if not whole:
        zoom = max(2, math.ceil(device))
        image = image.scaled(image.width() * zoom, image.height() * zoom)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not whole)
    painter.drawImage(target, image, QRectF(image.rect()))


HEAD_BOX = QRect(ORIGIN_X + 3, ORIGIN_Y - 6, 32, 37)  # beret, feather and face


def head_pixmap(height: int, dpr: float = 1.0, square: bool = False) -> QPixmap:
    """His head, exactly ``height`` logical pixels tall (avatars, window icon)."""
    head = bard_image(Pose(lute=False, hand_r=REST_R)).copy(HEAD_BOX)
    side = max(HEAD_BOX.width(), HEAD_BOX.height()) if square else 0
    width, rows = (side, side) if square else (HEAD_BOX.width(), HEAD_BOX.height())
    scale = height / rows
    pixmap = QPixmap(math.ceil(width * scale * dpr), math.ceil(height * dpr))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    offset = QPointF((width - head.width()) / 2 * scale, (rows - head.height()) / 2 * scale)
    blit(painter, head, offset.x(), offset.y(), scale)
    painter.end()
    return pixmap
