"""A resin printer in pixels: the plate dips, the display glows and the piece grows upside down.

It shows a real print (``show_progress``) or, when a file is opened, a quick rehearsal
(``rehearse``). At rest it does nothing, so it costs nothing.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from interface.motion import reduced_motion
from interface.styles.theme import px

W, H = 100, 104

# (base, light, dark) of each resin.
RESINS: dict[str, tuple[str, str, str]] = {
    "grey": ("#8E94A8", "#B4B9C9", "#686E84"),
    "white": ("#E4E6EE", "#FFFFFF", "#B9BDCC"),
    "black": ("#3A3D4C", "#5A5E72", "#23252F"),
    "green": ("#4FA866", "#7ED08F", "#2F7A45"),
    "blue": ("#4B78D8", "#83A6F2", "#2E519F"),
    "purple": ("#8A63D2", "#B295EE", "#6040A0"),
    "red": ("#CF4A55", "#EE808A", "#972D3A"),
    "orange": ("#E48A3A", "#FFB778", "#AE611C"),
    "skin": ("#E3AE8C", "#F9D2B8", "#B98062"),
    "clear": ("#B8E0EA", "#E2F7FC", "#86B7C5"),
}

# A knight, as it will stand once it is taken off the plate.
_PIECE = (
    "......##..........",
    ".....####.#.......",
    "....########......",
    "...##########.....",
    "..####o#######....",
    ".##############...",
    "################..",
    "#######..#######..",
    ".####...########..",
    "........#########.",
    ".......##########.",
    "......###########.",
    ".....###########..",
    ".....###########..",
    "......#########...",
    "......#########...",
    ".......#######....",
    ".......#######....",
    "......#########...",
    ".....###########..",
    "....#############.",
    "....#############.",
    "...###############",
    "...###############",
)
CELL = 2

FLOOR = 72  # the display, under the vat
LIFT = 7.0  # how far the plate goes up between layers
REHEARSAL_S = 4.5


def _phase(cycle: float) -> tuple[float, bool]:
    """(how high the plate is, 0–1; whether the light is on) at a moment of one layer."""
    if cycle < 0.45:
        return 0.0, True
    if cycle < 0.65:
        return (cycle - 0.45) / 0.2, False
    if cycle < 0.8:
        return 1.0, False
    return 1.0 - (cycle - 0.8) / 0.2, False


def paint_printer(
    progress: float,
    cycle: float,
    printing: bool,
    resin: str,
    raised: float = 0.0,
    display: float = 0.0,
    film: float = 0.0,
    piece: tuple[str, ...] = _PIECE,
) -> QImage:
    """One picture. ``raised`` (0–1) takes the finished piece out of the vat.

    ``display`` and ``film`` are how worn those parts are (0 new, 1 at the end of their life):
    the light gets dimmer and spotted, the bottom of the vat milky and scratched.
    """
    image = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    base, light, dark = RESINS.get(resin, RESINS["grey"])

    def box(x: float, y: float, w: float, h: float, color: str, alpha: int = 255) -> None:
        if w > 0 and h > 0:
            shade = QColor(color)
            shade.setAlpha(alpha)
            painter.fillRect(round(x), round(y), round(w), round(h), shade)

    up, glowing = _phase(cycle) if printing else (0.0, False)
    grown = round(len(piece) * progress) * CELL
    # The piece touches the bottom of the vat; the plate hangs above it.
    plate = FLOOR - 2 - grown - up * LIFT
    plate -= raised * max(0.0, plate - 14)

    # The tower with its screw.
    box(43, 1, 14, FLOOR - 6, "#15151C")
    box(44, 2, 12, FLOOR - 8, "#4A4E63")
    box(48, 4, 4, FLOOR - 12, "#23252F")
    for y in range(5, FLOOR - 9, 3):
        box(48, y + (round(plate) % 3), 4, 1, "#9BA0B8")

    # Plate and arm.
    box(46, plate - 14, 8, 9, "#15151C")
    box(47, plate - 13, 6, 8, "#C9CCD9")
    box(29, plate - 6, 42, 6, "#15151C")
    box(30, plate - 5, 40, 4, "#AEB3C6")
    box(30, plate - 5, 40, 1, "#E4E6EE")

    # The piece, its base stuck to the plate.
    rows = list(reversed(piece))[: grown // CELL]
    for number, row in enumerate(rows):
        for column, mark in enumerate(row):
            if mark == ".":
                continue
            edge = column == 0 or row[column - 1] == "."
            last = column + 1 == len(row) or row[column + 1] == "."
            own = {"o": "#15151C", "L": light, "D": dark}.get(mark)  # a real piece brings its own light
            shade = own or (light if edge else dark if last else base)
            box(32 + column * CELL, plate + number * CELL, CELL, CELL, shade)

    # The vat, half see-through so the piece shows inside.
    box(20, FLOOR - 12, 60, 13, "#15151C", 60)
    box(22, FLOOR - 9, 56, 9, base, 170)
    box(22, FLOOR - 9, 56, 1, light)
    if glowing:
        dim = 1 - 0.6 * min(1.0, display)
        box(26, FLOOR - 4, 48, 4, "#B79BFF", round(190 * dim))
        box(30, FLOOR - 7, 40, 3, "#B79BFF", round(80 * dim))
    if film > 0.35:  # a tired film: cloudy, then scratched
        box(23, FLOOR - 2, 54, 2, "#F4F4F9", round(150 * min(1.0, film)))
        for number in range(round(9 * min(1.0, film))):
            box(27 + number * 23 % 47, FLOOR - 3, 4, 1, "#F4F4F9", 200)
    for x in (19, 78):
        box(x, FLOOR - 13, 3, 14, "#15151C")
        box(x + 1, FLOOR - 12, 1, 12, "#9BA0B8")
    box(19, FLOOR, 62, 2, "#15151C")

    # The body, its light and its little screen.
    box(12, FLOOR + 2, 76, 28, "#15151C")
    box(13, FLOOR + 3, 74, 26, "#5B6079")
    box(13, FLOOR + 3, 74, 2, "#83889F")
    box(13, FLOOR + 25, 74, 4, "#454960")
    box(24, FLOOR + 2, 52, 1, "#D9C8FF" if glowing else "#2B2D3C")
    for number in range(round(12 * max(0.0, min(1.0, display) - 0.3))):  # pixels that no longer light up
        box(26 + number * 19 % 48, FLOOR + 2, 2, 1, "#15151C")
    box(36, FLOOR + 9, 28, 13, "#15151C")
    box(37, FLOOR + 10, 26, 11, "#1D2B3A")
    box(39, FLOOR + 17, 22, 2, "#3A4A5E")
    box(39, FLOOR + 17, 22 * progress, 2, "#7FDDB0")
    if printing:
        box(39, FLOOR + 12, 3, 3, "#7FDDB0" if glowing else "#3A4A5E")
        box(44, FLOOR + 13, 12, 1, "#83A6F2")
    else:
        box(39, FLOOR + 12, 14, 1, "#83A6F2")
    box(74, FLOOR + 13, 6, 6, "#15151C")
    box(75, FLOOR + 14, 4, 4, "#7FDDB0" if printing else "#C9CCD9")
    for x in (18, 76):
        box(x, FLOOR + 30, 6, 2, "#15151C")
    painter.end()
    return image


class ResinPrinter(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._progress = 0.0
        self._printing = False
        self._resin = "grey"
        self._rehearsal: float | None = None  # when it began
        self._worn = (0.0, 0.0)  # display, film
        self._piece: tuple[str, ...] = _PIECE
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self._scale() * H + 8)

    @staticmethod
    def _scale() -> int:
        return max(2, px(2))

    def sizeHint(self) -> QSize:
        return QSize(self._scale() * W, self._scale() * H + 8)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    @property
    def rehearsing(self) -> bool:
        return self._rehearsal is not None

    def set_resin(self, color: str) -> None:
        if color != self._resin:
            self._resin = color
            self.update()

    def show_progress(self, progress: float | None) -> None:
        """A real print at this point (None = the printer is free)."""
        self._printing = progress is not None and progress < 1
        self._progress = progress or 0.0
        self._pace()
        self.update()

    def set_piece(self, rows: tuple[str, ...] | None) -> None:
        """What comes out of the vat (None = the knight)."""
        if (rows or _PIECE) != self._piece:
            self._piece = rows or _PIECE
            self.update()

    def set_wear(self, display: float, film: float) -> None:
        if (display, film) != self._worn:
            self._worn = (display, film)
            self.update()

    def rehearse(self) -> None:
        """Print the piece in a few seconds, then rest."""
        if self._printing or reduced_motion():
            return
        self._rehearsal = time.monotonic()
        self._pace()

    def _pace(self) -> None:
        wanted = self.isVisible() and (self._rehearsal is not None or (self._printing and not reduced_motion()))
        if wanted and not self._timer.isActive():
            self._timer.start()
        elif not wanted:
            self._timer.stop()

    def _tick(self) -> None:
        if self._rehearsal is not None and time.monotonic() - self._rehearsal > REHEARSAL_S + 2.6:
            self._rehearsal = None
            self._pace()
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._pace()

    def hideEvent(self, event) -> None:
        self._rehearsal = None
        self._timer.stop()
        super().hideEvent(event)

    def _picture(self) -> QImage:
        now = time.monotonic()
        if self._rehearsal is not None:
            spent = now - self._rehearsal
            done = min(1.0, spent / REHEARSAL_S)
            after = max(0.0, spent - REHEARSAL_S)
            raised = min(1.0, after / 0.7) if after < 1.9 else max(0.0, 1 - (after - 1.9) / 0.6)
            return paint_printer(done, (spent % 0.45) / 0.45, done < 1, self._resin, raised, *self._worn, self._piece)
        still = reduced_motion()
        cycle = 0.0 if still else (now % 3.2) / 3.2
        finished = 1.0 if self._progress >= 1 else 0.0
        return paint_printer(self._progress, cycle, self._printing, self._resin, finished, *self._worn, self._piece)

    def paintEvent(self, _event) -> None:
        scale = self._scale()
        painter = QPainter(self)
        where = QRect((self.width() - W * scale) // 2, 4, W * scale, H * scale)
        painter.drawPixmap(where, QPixmap.fromImage(self._picture()))
        painter.end()
