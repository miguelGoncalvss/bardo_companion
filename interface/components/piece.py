"""The picture of a piece as pixel art: its shape from the slicer, its colour from the resin."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, cast

import numpy as np
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from interface.components.resin_printer import RESINS
from interface.components.workshop_art import INK


def _pixels(image: QImage) -> np.ndarray:
    grid = (image.height(), image.bytesPerLine() // 4, 4)
    flat: Any = np.frombuffer(cast(Any, image.constBits()), dtype=np.uint8)
    return flat.reshape(grid)[:, : image.width()].astype(np.float32)


@lru_cache(maxsize=128)
def _shape(picture: bytes, wide: int, tall: int, close: bool = False) -> tuple[np.ndarray, np.ndarray] | None:
    """(tones 0..1 of the piece, where its supports are) on a grid within ``wide`` x ``tall``.

    A tone of -1 means that the piece is not there. ``close`` leaves out what only the supports use.
    """
    image = QImage()
    if not picture or not image.loadFromData(picture):
        return None
    image = image.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
    if close:
        body = _pixels(image)[..., 0] > 127
        rows, columns = np.flatnonzero(body.any(axis=1)), np.flatnonzero(body.any(axis=0))
        if rows.size and columns.size:
            left, top = int(columns[0]), int(rows[0])
            image = image.copy(left, top, int(columns[-1]) - left + 1, int(rows[-1]) - top + 1)
    image = image.scaled(wide, tall, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    raw = _pixels(image)
    drawn = raw[..., 3]
    tone = raw[..., 1] / np.maximum(drawn, 1)
    body = raw[..., 0] >= 118
    if not body.any():
        return None
    low, high = (float(np.percentile(tone[body], share)) for share in (4, 97))
    tone = np.clip((tone - low) / max(0.05, high - low), 0, 1)
    return np.where(body, tone, -1.0), (drawn >= 90) & ~body


def _mix(a: str, b: str, k: float) -> QColor:
    one, two = QColor(a), QColor(b)
    pairs = ((one.red(), two.red()), (one.green(), two.green()), (one.blue(), two.blue()))
    return QColor(*(round(x + (y - x) * k) for x, y in pairs))


@lru_cache(maxsize=128)
def piece_image(picture: bytes, resin: str, size: int, close: bool = False, rods: bool = True) -> QImage | None:
    """The piece in at most ``size`` x ``size`` sprite pixels, outlined (None without a picture).

    ``rods``: its supports too, pale behind it.
    """
    shape = _shape(picture, size - 2, size - 2, close)
    if shape is None:
        return None
    base, light, dark = RESINS.get(resin, RESINS["grey"])
    steps = [_mix(dark, "#14161F", 0.35), QColor(dark), _mix(dark, base, 0.6), QColor(base), QColor(light)]
    steps.append(_mix(light, "#FFFFFF", 0.55))
    tones, supports = shape
    tall, wide = tones.shape
    image = QImage(wide + 2, tall + 2, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    ink, pale = QColor(INK), QColor(base)
    pale.setAlpha(85)
    for y, x in zip(*np.nonzero(supports & rods), strict=True):
        image.setPixelColor(int(x) + 1, int(y) + 1, pale)
    cells = [(int(x), int(y)) for y, x in zip(*np.nonzero(tones >= 0), strict=True)]
    for x, y in cells:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            image.setPixelColor(x + 1 + dx, y + 1 + dy, ink)
    for x, y in cells:
        image.setPixelColor(x + 1, y + 1, steps[min(len(steps) - 1, int(tones[y, x] * len(steps)))])
    return image


def _soften(values: np.ndarray, size: int) -> np.ndarray:
    """Twice the mean of ``size`` neighbours, along both sides."""
    for axis in (0, 1, 0, 1):
        ends = [(0, 0), (0, 0)]
        ends[axis] = (size // 2 + 1, size // 2)
        total = np.pad(values, ends, mode="edge").cumsum(axis=axis)
        first, last = [slice(None)] * 2, [slice(None)] * 2
        first[axis], last[axis] = slice(None, -size), slice(size, None)
        values = (total[tuple(last)] - total[tuple(first)]) / size
    return values


def _enlarged(values: np.ndarray, times: int) -> np.ndarray:
    tall, wide = values.shape
    data = np.ascontiguousarray(np.clip(values, 0, 255).astype(np.uint8))
    image = QImage(cast(Any, data.data), wide, tall, wide, QImage.Format.Format_Grayscale8)
    big = image.scaled(
        wide * times, tall * times, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    flat: Any = np.frombuffer(cast(Any, big.constBits()), dtype=np.uint8)
    return flat.reshape(tall * times, big.bytesPerLine())[:, : wide * times].astype(np.float64)


@lru_cache(maxsize=8)
def piece_photo(picture: bytes, resin: str) -> QImage | None:
    """The piece as the slicer drew it, in the resin's colour, with a smooth edge and no supports."""
    image = QImage()
    if not picture or not image.loadFromData(picture):
        return None
    raw = _pixels(image.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied))
    body = raw[..., 0] > 127
    rows, columns = np.flatnonzero(body.any(axis=1)), np.flatnonzero(body.any(axis=0))
    if rows.size < 4 or columns.size < 4:
        return None
    room = 6
    raw = np.pad(raw[rows[0] : rows[-1] + 1, columns[0] : columns[-1] + 1], ((room, room), (room, room), (0, 0)))
    body = raw[..., 0] > 127
    tone = raw[..., 1]
    low, high = (float(np.percentile(tone[body], share)) for share in (3, 98))
    tone = np.clip((tone - low) / max(12.0, high - low), 0, 1)
    known = body.copy()  # its tones go on a little past the edge, so that the edge has no dark rim
    for _ in range(room):
        around = [np.roll(known, step, (0, 1)) for step in ((0, 1), (0, -1), (1, 0), (-1, 0))]
        tones = [np.roll(tone * known, step, (0, 1)) for step in ((0, 1), (0, -1), (1, 0), (-1, 0))]
        near = np.sum(around, axis=0)
        new = (near > 0) & ~known
        tone = np.where(new, np.sum(tones, axis=0) / np.maximum(near, 1), tone)
        known |= new
    times = max(1, min(4, 1200 // max(tone.shape)))
    edge = np.clip((_soften(_enlarged(body * 255.0, times), 2 * times - 1) / 255 - 0.5) * 3.2 + 0.5, 0, 1)
    tone = _soften(_enlarged(tone * 255, times), 3) / 255
    inks = [QColor(color) for color in RESINS.get(resin, RESINS["grey"])]
    base, light, dark = (np.array((c.red(), c.green(), c.blue()), np.float64) for c in inks)
    colors = np.stack((dark * 0.55, dark * 0.6 + base * 0.4, base, light, light / 2 + 127))
    out = np.zeros((*tone.shape, 4), np.uint8)
    for channel in range(3):
        out[..., channel] = np.interp(tone, (0.0, 0.35, 0.65, 0.88, 1.0), colors[:, channel])
    out[..., 3] = edge * 255
    tall, wide = tone.shape
    out = np.ascontiguousarray(out)
    photo = QImage(cast(Any, out.data), wide, tall, wide * 4, QImage.Format.Format_RGBA8888)
    margin = (room - 1) * times
    return photo.copy(margin, margin, wide - 2 * margin, tall - 2 * margin)


def piece_rows(picture: bytes, wide: int = 18, tall: int = 24) -> tuple[str, ...] | None:
    """The piece as the printer draws it: L light, # plain, D dark (or a support), standing on its last row."""
    shape = _shape(picture, wide, tall)
    if shape is None:
        return None
    tones, supports = shape
    left = (wide - tones.shape[1]) // 2

    def mark(x: int, y: int) -> str:
        tone = tones[y, x]
        if tone < 0:
            return "D" if supports[y, x] and x % 3 == 0 else "."  # a few rods are enough
        return "L" if tone > 0.66 else "D" if tone < 0.3 else "#"

    rows = ["".join(mark(x, y) for x in range(tones.shape[1])) for y in range(tones.shape[0])]
    return tuple(("." * left + row).ljust(wide, ".") for row in rows)


def paint_photo(
    painter: QPainter, where: QRect, picture: bytes, resin: str, paper: str, ground: str, line: str
) -> bool:
    """A square photo clipped to the paper; False when there is nothing to show."""
    inside = where.adjusted(5, 5, -5, -5)
    cell = 1 if inside.width() < 60 else 2
    image = piece_image(picture, resin, max(12, inside.width() // cell - 2), where.width() < 80)
    if image is None:
        return False
    painter.fillRect(where.translated(3, 3), QColor(0, 0, 0, 80))
    painter.fillRect(where, QColor(line))
    painter.fillRect(where.adjusted(1, 1, -1, -1), QColor(paper))
    painter.fillRect(inside, QColor(ground))
    size = QRect(0, 0, image.width() * cell, image.height() * cell)
    size.moveCenter(inside.center())
    size.moveBottom(inside.bottom() - 1)
    painter.drawImage(size, image)
    clip = QRect(where.left() + where.width() // 2 - 4, where.top() - 4, 9, 12)
    painter.fillRect(clip, QColor(INK))
    painter.fillRect(clip.adjusted(1, 1, -1, -1), QColor("#9AA3B5"))
    painter.fillRect(clip.adjusted(3, 3, -3, -3), QColor(INK))
    return True
