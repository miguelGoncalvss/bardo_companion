"""The printer on its bench, with Bardo beside it and the resins on a shelf.

What is seen is what is going on: the piece grows with the real print, worn parts look
worn, and he watches, repairs or plays his lute accordingly.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QToolTip, QWidget

from interface.components import bard_art, bard_pose
from interface.components import workshop_art as art
from interface.components.particles import Effects
from interface.components.resin_printer import REHEARSAL_S, ResinPrinter
from interface.components.resin_printer import H as PRINTER_H
from interface.components.resin_printer import W as PRINTER_W
from interface.motion import reduced_motion
from interface.styles.theme import PALETTE, px

SCENE_H = 126
TOP = 106  # the bench's surface
FEET = TOP + 5
PRINTER_X = 14
BARD_X = PRINTER_X + PRINTER_W - 4
SHELF_X = BARD_X + bard_pose.WIDTH + 14
SHELF_Y = 58
STEP = art.BOTTLE_W + 6
WORN = 0.9


@dataclass(frozen=True)
class Bottle:
    id: int
    name: str
    color: str
    level: float | None  # 0 to 1; None = not known


class PrinterScene(ResinPrinter):
    resin_chosen = Signal(int)

    FRAME_MS = 40
    BACKGROUND_MS = 120
    SCENERY_S = 0.125

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.unit = 2
        self.bottles: list[Bottle] = []
        self.chosen = 0
        self.animator = bard_pose.BardAnimator(reduce_motion=reduced_motion())
        self.effects = Effects()
        self._seconds = 0.0
        self._last = time.perf_counter()
        self._cheer_until = 0.0
        self._still: QPixmap | None = None
        self._still_key: tuple[object, ...] = ()
        self._backdrop: QPixmap | None = None
        self._backdrop_at = -1.0
        self._timer.setInterval(self.FRAME_MS)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._fit()

    # ----- size ----------------------------------------------------------------------------------

    def _fit(self) -> None:
        self.unit = max(2, px(2)) if self.width() < px(900) else max(3, px(3))
        self.setFixedHeight(SCENE_H * self.unit)

    def sizeHint(self) -> QSize:
        return QSize(px(560), SCENE_H * self.unit)

    def minimumSizeHint(self) -> QSize:
        return QSize(px(300), SCENE_H * self.unit)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._still = self._backdrop = None
        self._fit()

    # ----- what goes on -----------------------------------------------------------------------------

    def set_bottles(self, bottles: list[Bottle], chosen: int) -> None:
        if (bottles, chosen) != (self.bottles, self.chosen):
            self.bottles, self.chosen, self._backdrop = list(bottles), chosen, None
            self.update()

    def _pace(self) -> None:
        self.animator.reduce_motion = still = reduced_motion()
        self.effects.enabled = not still
        if self.isVisible() and not still:
            if not self._timer.isActive():
                self._last = time.perf_counter()
                self._timer.start()
        else:
            self._timer.stop()
            self.animator.play(self.doing())
            self.animator.step(0.6)

    def doing(self) -> str:
        """What he is busy with, by what there is to do."""
        if self._seconds < self._cheer_until:
            return "celebrate"
        if self._rehearsal is not None:
            return "searching"
        turn = int(self._seconds / 7)
        if self._printing:
            return ("inspecting", "thinking", "reading")[turn % 3]
        if max(self._worn) >= WORN:
            return ("wrench", "worried")[turn % 2]
        return ("idle", "executing", "idle", "inspecting", "sweeping")[turn % 5]

    def _tick(self) -> None:
        now = time.perf_counter()
        elapsed, self._last = min(0.15, now - self._last), now
        window = self.window()
        if window.isMinimized():
            return
        wanted = self.FRAME_MS if window.isActiveWindow() else self.BACKGROUND_MS
        if self._timer.interval() != wanted:
            self._timer.setInterval(wanted)
        before = self._rehearsal
        super()._tick()
        if before is not None and time.monotonic() - before > REHEARSAL_S and self._cheer_until < self._seconds - 4:
            self._cheer_until = self._seconds + 1.98  # the piece came out
        self.advance(elapsed)

    def advance(self, seconds: float) -> None:
        self._seconds += seconds
        self.animator.play(self.doing())
        pose = self.animator.step(seconds)
        self.effects.step(seconds)
        self.effects.follow(self.animator.shown, seconds, BARD_X, FEET, -1, 0.0, up=-pose.y)

    # ----- the mouse -----------------------------------------------------------------------------------

    def bottle_at(self, point: QPoint) -> Bottle | None:
        for number, bottle in enumerate(self.bottles):
            if self.bottle_rect(number).contains(point):
                return bottle
        return None

    def bottle_rect(self, number: int) -> QRect:
        u = self.unit
        if number >= self._fitting():
            return QRect()
        return QRect(
            (SHELF_X + 5 + number * STEP) * u, (SHELF_Y - art.BOTTLE_H - 1) * u, STEP * u, (art.BOTTLE_H + 5) * u
        )

    def _fitting(self) -> int:
        return max(0, (self.width() // self.unit - SHELF_X - 14) // STEP)

    def mouseMoveEvent(self, event) -> None:
        over = self.bottle_at(event.position().toPoint()) is not None
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        bottle = self.bottle_at(event.position().toPoint())
        if bottle is not None:
            self.resin_chosen.emit(bottle.id)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            bottle = self.bottle_at(event.pos())
            QToolTip.showText(event.globalPos(), bottle.name if bottle is not None else "", self)
            return True
        return super().event(event)

    # ----- painting ----------------------------------------------------------------------------------------

    @staticmethod
    def _night() -> bool:
        return QColor(PALETTE["surface"]).lightness() < 128

    def _wide(self) -> int:
        return self.width() // self.unit + 1

    def _still_picture(self) -> QPixmap:
        ratio, night = self.devicePixelRatioF(), self._night()
        key = (self.size(), self.unit, night, ratio, len(self.bottles))
        if self._still is not None and key == self._still_key:
            return self._still
        colors = art.NIGHT if night else art.DAY
        wide = self._wide()

        def room(ink: art.Ink) -> None:
            art.paint_wall(ink, QRect(0, 0, wide, TOP), colors)
            ink.dy = 44.0
            art.paint_panelling(ink, wide, colors)
            ink.dy = 0.0
            ink.box(0, 98, wide, TOP - 98, colors["panel"])
            art.paint_worktop(ink, TOP, wide, colors)
            shelf_end = SHELF_X + max(3, len(self.bottles)) * STEP + 20
            if wide - shelf_end > 44:
                art.paint_blueprint(ink, wide - 44, 30)
            if wide - shelf_end > 90:
                art.paint_map(ink, wide - 86, 34)
            if wide - SHELF_X > 60:
                ink.dy = float(FEET - 1)
                art.paint_toolbox(ink, wide - 38, 0)
                if wide - SHELF_X > 110:
                    art.paint_d20(ink, wide - 64)
                ink.dy = 0.0

        self._still = self._enlarged(art.picture(wide, SCENE_H, room), ratio)
        self._still_key, self._backdrop = key, None
        return self._still

    def _enlarged(self, image: QImage, ratio: float) -> QPixmap:
        picture = QPixmap(self.size() * ratio)
        picture.setDevicePixelRatio(ratio)
        picture.fill(QColor(PALETTE["surface"]))
        painter = QPainter(picture)
        bard_art.blit(painter, image, 0, 0, self.unit)
        painter.end()
        return picture

    def _room(self) -> QPixmap:
        still = self._still_picture()
        if self._backdrop is not None and 0 <= self._seconds - self._backdrop_at < self.SCENERY_S:
            return self._backdrop
        self._backdrop_at = self._seconds
        picture = QPixmap(still)
        painter = QPainter(picture)
        bard_art.blit(painter, art.picture(self._wide(), SCENE_H, self._paint_scenery), 0, 0, self.unit)
        painter.end()
        self._backdrop = picture
        return picture

    def _paint_scenery(self, ink: art.Ink) -> None:
        night, wide, seconds = self._night(), self._wide(), self._seconds
        colors = art.NIGHT if night else art.DAY
        ink.dy = -4.0
        art.paint_lights(ink, wide, seconds, night)
        ink.dy = 0.0
        ink.box(PRINTER_X + 8, TOP - 1, PRINTER_W - 16, 4, art.INK, 70)
        fitting = self._fitting()
        if fitting:
            art.paint_board(ink, SHELF_X, SHELF_Y, max(1, min(fitting, max(3, len(self.bottles)))) * STEP + 8, colors)
        for number, bottle in enumerate(self.bottles[:fitting]):
            x = SHELF_X + 8 + number * STEP
            low = bottle.level is not None and bottle.level < 0.15
            if bottle.id == self.chosen:
                ink.box(x - 2, SHELF_Y - art.BOTTLE_H - 1, art.BOTTLE_W + 4, art.BOTTLE_H + 2, colors["glow"], 120)
            if not low or seconds % 1.2 < 0.8:
                art.paint_bottle(ink, x, SHELF_Y, bottle.color, bottle.level, seconds)
        art.paint_mug(ink, SHELF_X + 4, FEET, seconds)
        if max(self._worn) >= WORN:
            art.paint_warning(ink, PRINTER_X + 84, 20, seconds)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._room())
        unit = self.unit

        def put(image: QImage, x: float, y: float, opacity: float = 1.0) -> None:
            painter.setOpacity(opacity)
            bard_art.blit(painter, image, round(x * unit), round(y * unit), unit)

        put(self._picture(), PRINTER_X, TOP + 2 - PRINTER_H)
        shade = QColor(art.INK)
        shade.setAlpha(70)
        painter.setOpacity(1.0)
        painter.fillRect((BARD_X + 5) * unit, (FEET - 1) * unit, 26 * unit, 3 * unit, shade)
        bard = bard_art.mirrored(bard_art.bard_image(self.animator.pose))
        put(bard, BARD_X - (bard_art.CANVAS_W - bard_art.ORIGIN_X - bard_pose.WIDTH), FEET - bard_art.FEET_ROW)
        for particle in self.effects.particles:
            image = bard_art.shape_image(particle.kind)
            put(image, particle.left - image.width() / 2, particle.y - image.height() / 2, particle.opacity)
        painter.end()
