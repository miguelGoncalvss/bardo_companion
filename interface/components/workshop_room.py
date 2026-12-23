"""Bardo's 3D printing workshop: the room behind the production board, where he never stops.

``Routine`` is what he does and where (pure, testable without a screen): he goes from bench
to bench, stays longer where there are orders, looks after the printer and now and then
plays his lute. ``WorkshopRoom`` paints the room and moves him through it.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from core.workshop import BOARD_STAGES
from interface.components import bard_art, bard_pose
from interface.components import workshop_art as art
from interface.components.particles import Effects, Particle
from interface.components.stage import UNIT, Anim, Face, Hold, Lute, Performer, Scene, Set, Step, Walk
from interface.motion import reduced_motion
from interface.styles.theme import CHROME_FONT, PALETTE

STAND = art.BENCH_W - 3  # he works at the right of each bench, a little over it
SLOT = STAND + bard_pose.WIDTH - 2  # the least a bench and he need, in sprite pixels


@lru_cache(maxsize=24)
def _cat_image(rows: tuple[str, ...]) -> QImage:
    return bard_art.rows_image(list(rows), outline=True)


@dataclass(frozen=True)
class Act:
    stage: str  # at which bench
    animation: str
    seconds: float


class Routine:
    """What comes next. The order is that of the work; the lengths follow the orders."""

    BUSY_S, QUIET_S = 15.0, 6.5

    def __init__(self) -> None:
        self.counts: dict[str, int] = dict.fromkeys(BOARD_STAGES, 0)
        self.printing = False
        self._step = -1
        self._urgent: list[str] = []

    def visit(self, stage: str) -> None:
        """Something was just put in this column: go there next."""
        if stage in BOARD_STAGES:
            self._urgent = [stage]

    def _seconds(self, stage: str) -> float:
        return self.BUSY_S if self.counts.get(stage) else self.QUIET_S

    def _work(self, stage: str) -> Act:
        animation = {
            "todo": "shaking",
            "doing": "inspecting" if self.printing else "wrench",
            "paint": "painting",
            "finish": "sanding",
            "deliver": "packing",
        }[stage]
        return Act(stage, animation, self._seconds(stage))

    def tour(self) -> list[Act]:
        """One whole round, ending with the machine's upkeep and a song."""
        upkeep = [Act("doing", "wrench", 6.0)] if self.printing else [Act("doing", "sweeping", 5.0)]
        return [*(self._work(stage) for stage in BOARD_STAGES), *upkeep, Act("todo", "executing", 14.0)]

    def next(self) -> Act:
        if self._urgent:
            stage = self._urgent.pop()
            self._step = BOARD_STAGES.index(stage)
            return self._work(stage)
        tour = self.tour()
        self._step = (self._step + 1) % len(tour)
        return tour[self._step]


class Cat:
    """Sleeps, watches, goes for a walk, and comes when there is music."""

    PACE, RUN = 13.0, 30.0  # sprite pixels a second
    WIDTH = 18

    def __init__(self, seed: int | None = None) -> None:
        self._random = random.Random(seed)
        self.x: float | None = None  # sprite pixels, its left side
        self.facing = 1
        self.doing = "sleep"  # sleep, sit, walk
        self.time = 0.0  # seconds in what it is doing
        self._left = 14.0
        self._goal = 0.0
        self._listening = False

    def step(self, seconds: float, spots: list[float], music_at: float | None) -> bool:
        """Go on; True when it just sat down beside the music."""
        if self.x is None:
            self.x = spots[0]
        self.time += seconds
        if music_at is not None and not self._listening:
            self._listening = True
            self._walk_to(music_at)
        elif music_at is None:
            self._listening = False
        if self.doing == "walk":
            distance = self._goal - self.x
            self.facing = 1 if distance > 0 else -1
            stride = (self.RUN if self._listening else self.PACE) * seconds
            if abs(distance) > stride:
                self.x += stride * self.facing
                return False
            self.x = self._goal
            self._begin("sit", self._random.uniform(7, 12))
            return self._listening
        self._left -= seconds
        if self._left <= 0 and not self._listening:
            if self.doing == "sleep":
                self._begin("sit", self._random.uniform(4, 8))
            elif self._random.random() < 0.55:
                self._walk_to(self._random.choice(spots))
            else:
                self._begin("sleep", self._random.uniform(16, 30))
        return False

    def _begin(self, doing: str, seconds: float) -> None:
        self.doing, self.time, self._left = doing, 0.0, seconds

    def _walk_to(self, x: float) -> None:
        self._goal = x
        self._begin("walk", 0.0)

    def pet(self) -> None:
        self._begin("sit", 6.0)

    def rows(self) -> list[str]:
        if self.doing == "sleep":
            return art.CAT_BREATH if math.sin(self.time * 1.9) > 0 else art.CAT_SLEEP
        if self.doing == "walk":
            return art.CAT_WALK[int(self.time * (12 if self._listening else 7)) % len(art.CAT_WALK)]
        return art.CAT_BLINK if self.time % 3.7 < 0.16 else art.CAT_SIT


class WorkshopRoom(QWidget):
    """Fills the board: a wall to hang the orders on and, below, the room itself."""

    clicked = Signal()
    advanced = Signal(float)  # the room went on by these seconds
    BUSY_MS = 33
    BACKGROUND_MS = 110  # another window is in front
    SCENERY_S = 0.125  # lights, window, plants and machines change 8 times a second
    SHOWN = 15  # three pieces over each bench

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.routine = Routine()
        self.performer = Performer(reduce_motion=reduced_motion())
        self.performer.lute = False
        self.animator = bard_pose.BardAnimator(reduce_motion=reduced_motion())
        self.effects = Effects()
        self.act: Act | None = None
        self.cat = Cat()
        self._errand = False  # carrying an order: nothing else calls him
        self._pose = ""  # how he stands while someone talks to him ("" = nobody does)
        self._pointer: QPoint | None = None  # the mouse, when it is over the room
        self.delivered: tuple[int, ...] = ()  # orders on show on the shelf
        self.progress: float | None = None
        self.resin = "grey"
        self.scale = 0  # screen pixels per sprite pixel; 0 = no space for the room, only the wall
        self._seconds = 0.0
        self._last = 0.0
        self._still: QPixmap | None = None  # everything that does not move
        self._still_key: tuple[object, ...] = ()
        self._backdrop: QPixmap | None = None  # the room without him, as it is right now
        self._backdrop_of: QPixmap | None = None
        self._scenery_at = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.BUSY_MS)
        self._timer.timeout.connect(self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)

    # ----- geometry ----------------------------------------------------------------------------

    @staticmethod
    def scale_for(width: int, height: int) -> int:
        """The largest whole scale that leaves most of the height to the orders."""
        for scale, tall in ((4, 760), (3, 500), (2, 330)):
            if height >= tall and width // len(BOARD_STAGES) >= SLOT * scale - 4:
                return scale
        return 0

    def room_height(self) -> int:
        return art.ROOM_H * self.scale

    def _wide(self) -> int:
        return self.width() // self.scale + 1

    def bench_x(self, stage: str) -> int:
        """Where a bench begins, in sprite pixels: centred under its column."""
        slot = self.width() / self.scale / len(BOARD_STAGES)
        return round(slot * BOARD_STAGES.index(stage) + max(1.0, (slot - SLOT) / 2))

    def stand(self, stage: str) -> float:
        """Where he works at a bench, in stage units."""
        return (self.bench_x(stage) + STAND) / UNIT

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        scale = self.scale_for(self.width(), self.height())
        self.scale, self._still, self._backdrop = scale, None, None
        if scale and self.act is not None:  # stay beside the same bench
            self.performer.x = self.stand(self.act.stage)
        self._pace()

    # ----- what goes on ---------------------------------------------------------------------------

    def set_delivered(self, orders: list[int]) -> None:
        """Every order delivered leaves a painted piece on the shelf (the last ones, oldest first)."""
        self.delivered = tuple(orders[-self.SHOWN :])
        self.update()

    def set_orders(self, counts: dict[str, int], progress: float | None, resin: str) -> None:
        self.routine.counts = dict(counts)
        self.routine.printing = progress is not None and progress < 1
        self.progress, self.resin = progress, resin
        self._backdrop = None
        self.update()

    def visit(self, stage: str) -> None:
        """An order was moved: he drops what he is doing and goes there."""
        self.routine.visit(stage)
        if self.act is not None and self.act.stage != stage and not self._errand and not self._pose:
            self._next_act()

    def start_errand(self, steps: list[Step]) -> None:
        self._errand = True
        self._perform(steps)

    def end_errand(self) -> None:
        """The order hangs again; he lands and goes on by himself."""
        self._errand = False

    def drop_errand(self) -> None:
        """Cut short: he is there already."""
        self._errand = False
        self.performer.drop_everything()
        self._next_act()

    def shelf_place(self) -> QRect:
        """Where the next piece delivered will stand (in the room's own pixels)."""
        bench, place = divmod(min(len(self.delivered), self.SHOWN - 1), 3)
        slot, scale = self._slot(), self.scale
        left = round(slot * bench) + 30 + place * 13
        return QRect(left * scale, self.height() - self.room_height() - 15 * scale, 10 * scale, 13 * scale)

    def cheer(self) -> None:
        """Delivered!"""
        self._perform([Lute(False), Anim("celebrate", 1980), *self._standing()])

    # ----- someone talks to him ---------------------------------------------------------------------

    def start_talk(self) -> None:
        """He stops where he is, turns to us and waves."""
        self._pose = "listening"
        self._perform([Set("load", None), Lute(True), Face(1), Anim("wave", 1300), *self._standing()])
        self._refresh_still()

    def talk(self, pose: str) -> None:
        """``pose``: listening, thinking, writing (he explains), idle or worried."""
        if self._pose and pose != self._pose:
            self._pose = pose
            self._perform(self._standing())
            self._refresh_still()

    def end_talk(self) -> None:
        if self._pose:
            self._pose = ""
            self._next_act()
            self._refresh_still()

    def _standing(self) -> list[Step]:
        return [Lute(self._pose != "worried"), Face(1), Hold(self._pose)] if self._pose else []

    def _refresh_still(self) -> None:
        if reduced_motion() and self.scale:
            self.advance(0.5)
            self.update()

    def head(self) -> QPoint:
        """Just over his hat (in the room's own pixels)."""
        s, top = self.scale, self.height() - self.room_height()
        return QPoint(round((self.performer.x * UNIT + bard_pose.WIDTH / 2) * s), top + (art.FEET - 52) * s)

    def _next_act(self) -> None:
        if self._pose:
            self._perform(self._standing())
            return
        before, self.act = self.act, self.routine.next()
        if not self.scale:
            return
        # A finished piece goes to the parcels in a box.
        packed = before is not None and before.stage == "paint" and self.act.stage == "deliver"
        steps: list[Step] = [
            Lute(False),
            Set("load", "carry_box" if packed else None),
            Walk(self.stand(self.act.stage)),
            Face(-1),
        ]
        if self.act.animation == "executing":
            steps += [Lute(True), Face(1)]
        self._perform([*steps, Anim(self.act.animation, round(self.act.seconds * 1000))])

    def _perform(self, steps: list[Step]) -> None:
        self.performer.drop_everything()
        self.performer.play(Scene("workshop", enter=steps))

    def advance(self, seconds: float) -> None:
        """Move the whole room on by ``seconds``."""
        self._seconds += seconds
        performer, animator = self.performer, self.animator
        if performer.idle:
            self._next_act()
        before = performer.x
        performer.tick(seconds * 1000)
        animator.play(performer.animation)
        moving = (performer.x - before) * UNIT / max(seconds, 1e-3) * performer.facing
        pose = animator.step(seconds, performer.walked, moving)
        self.effects.enabled = not reduced_motion()
        self.effects.step(seconds)
        self.effects.follow(
            animator.shown, seconds, performer.x * UNIT, art.FEET, performer.facing, performer.walked, up=-pose.y
        )

        self.advanced.emit(seconds)
        singing = performer.lute and performer.animation == "executing"
        music = performer.x * UNIT + bard_pose.WIDTH + 2 if singing else None
        if self.cat.step(seconds, self._cat_spots(), music):
            self._hearts()

    def _cat_spots(self) -> list[float]:
        """The rug, the warm side of the printer and the parcels."""
        return [self._rug_x() - 8, self.bench_x("doing") + 6.0, self.bench_x("deliver") + 8.0]

    def _rug_x(self) -> float:
        return self.bench_x("finish") + 54.0

    def _hearts(self) -> None:
        for number in range(3):
            where = (self.cat.x or 0.0) + 5 + number * 4
            self.effects.add(Particle("heart", where, art.FEET - 12 - number * 2, 0, -9.0, 1.4, 0, 1.6, number * 2.0))

    def _pace(self) -> None:
        still = reduced_motion()
        self.performer.reduce_motion = self.animator.reduce_motion = still
        if self.isVisible() and self.scale and not still:
            if not self._timer.isActive():
                self._last = time.perf_counter()
                self._timer.start()
            return
        self._timer.stop()
        if self.scale and self.isVisible():  # a quiet picture of him at work
            self._next_act()
            self.advance(0.5)
            self.update()

    def _tick(self) -> None:
        now = time.perf_counter()
        elapsed, self._last = min(0.12, now - self._last), now
        window = self.window()
        if window.isMinimized():
            return
        wanted = self.BUSY_MS if window.isActiveWindow() else self.BACKGROUND_MS
        if self._timer.interval() != wanted:
            self._timer.setInterval(wanted)
        self.advance(elapsed)
        self._point()
        self.update(0, self.height() - self.room_height(), self.width(), self.room_height())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._pace()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def mousePressEvent(self, event) -> None:
        if self.scale and self._cat_rect().contains(event.position().toPoint()):
            self.cat.pet()
            self._hearts()
        elif self.scale and self._bard_rect().contains(event.position().toPoint()):
            self.clicked.emit()
        else:
            event.ignore()

    def mouseMoveEvent(self, event) -> None:
        self._pointer = event.position().toPoint()
        self._point()

    def leaveEvent(self, event) -> None:
        self._pointer = None
        self._point()
        super().leaveEvent(event)

    @property
    def pointed(self) -> bool:
        """The mouse is over him."""
        return bool(self.scale) and self._pointer is not None and self._bard_rect().contains(self._pointer)

    def _point(self) -> None:
        """He and the cat can be clicked: the pointer says so, also when they walk under it."""
        cat = bool(self.scale) and self._pointer is not None and self._cat_rect().contains(self._pointer)
        hand = Qt.CursorShape.PointingHandCursor if cat or self.pointed else Qt.CursorShape.ArrowCursor
        if self.cursor().shape() != hand:
            self.setCursor(hand)
            self.update()

    def _cat_rect(self) -> QRect:
        s, top = self.scale, self.height() - self.room_height()
        return QRect(round((self.cat.x or 0.0) * s), top + (art.FEET - 12) * s, Cat.WIDTH * s, 17 * s)

    def _bard_rect(self) -> QRect:
        s, top = self.scale, self.height() - self.room_height()
        left = round(self.performer.x * UNIT * s)
        return QRect(left, top + (art.FEET - 48) * s, bard_pose.WIDTH * s, 48 * s)

    # ----- painting ---------------------------------------------------------------------------------

    @staticmethod
    def _night() -> bool:
        return QColor(PALETTE["surface"]).lightness() < 128

    def _still_picture(self) -> QPixmap:
        now, night = datetime.now(), self._night()
        key = (self.size(), self.scale, night, now.hour, now.minute, self.devicePixelRatioF(), self.delivered)
        if self._still is not None and key == self._still_key:
            return self._still
        colors = art.NIGHT if night else art.DAY
        ratio = self.devicePixelRatioF()
        picture = QPixmap(self.size() * ratio)
        picture.setDevicePixelRatio(ratio)
        painter = QPainter(picture)
        scale = self.scale or 2
        high = self.room_height()
        painter.scale(scale, scale)
        wall = QRect(0, 0, self.width() // scale + 1, (self.height() - high) // scale + art.FLOOR + 1)
        art.paint_wall(art.Ink(painter), wall, colors)
        if self.scale:
            painter.resetTransform()
            painter.translate(0, self.height() - high)
            painter.scale(scale, scale)
            ink, wide = art.Ink(painter), self._wide()
            slot = wide / len(BOARD_STAGES)
            roomy = slot >= 80
            window = self._window_x()
            art.paint_panelling(ink, wide, colors)
            art.paint_floor(ink, wide, colors)
            art.paint_beam(ink, window, night, colors)
            art.paint_rug(ink, self._rug_x())
            art.paint_shelf(ink, wide, colors)
            self._paint_show(ink, slot)
            if (self.height() - high - 200) / scale >= 48:  # under the first row of orders
                art.paint_blueprint(ink, slot * 1.5 - 15, -48)
                art.paint_map(ink, slot * 3.5 - 15, -48)
                self._paint_neon(painter, slot * 2.5, -48, night)
            art.paint_pegboard(ink, slot * 2 - 33)
            art.paint_window(ink, window, colors)
            art.paint_clock(ink, self._clock_x(), now.hour, now.minute)
            art.paint_calendar(ink, slot * 5 - 23, now.day)
            if roomy:
                art.paint_bin(ink, slot * 2 - 14)
                art.paint_floor_plant(ink, slot * 5 - 21)
            art.paint_rack(ink, self.bench_x("todo"))
            art.paint_print_bench(ink, self.bench_x("doing"))
            art.paint_painting_table(ink, self.bench_x("paint"), night, colors)
            art.paint_cure_bench(ink, self.bench_x("finish"))
            art.paint_parcels(ink, self.bench_x("deliver"))
        painter.end()
        self._still, self._still_key = picture, key
        return picture

    def _slot(self) -> float:
        return self._wide() / len(BOARD_STAGES)

    def _window_x(self) -> int:
        return round(self._slot() * (BOARD_STAGES.index("paint") + 1)) - 31

    def _clock_x(self) -> int:
        return round(self._slot() * (BOARD_STAGES.index("finish") + 1)) - 22

    def _paint_show(self, ink: art.Ink, slot: float) -> None:
        """The shelf: something of his over each bench, and the pieces already delivered."""
        for number, thing in enumerate(art.SHELF_THINGS):
            thing(ink, round(slot * number) + 7)
        for number, order in enumerate(self.delivered):
            bench, place = divmod(number, 3)
            art.paint_mini(ink, round(slot * bench) + 30 + place * 13, order, bard_art.COLORS)

    @staticmethod
    def _paint_neon(painter: QPainter, centre: float, top: float, night: bool) -> None:
        font = QFont(CHROME_FONT)
        font.setPixelSize(18)
        font.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
        painter.setFont(font)
        words = "BARDO 3D"
        wide = painter.fontMetrics().horizontalAdvance(words)
        left = round(centre - wide / 2)
        ink = art.Ink(painter)
        if night:
            for step in range(4):
                ink.box(left - 14 + step * 3, top - 6 + step * 2, wide + 28 - step * 6, 34 - step * 4, "#FF7FB0", 12)
        ink.framed(left - 6, top, wide + 12, 22, "#1E2036")
        for dx, dy, color in ((1, 1, "#8E2F66"), (0, 0, "#FF9CC4")):
            painter.setPen(QColor(color))
            painter.drawText(left + dx, round(top + 17 + dy), words)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        top = self.height() - self.room_height()
        wall = event.rect().intersected(QRect(0, 0, self.width(), top))
        if not wall.isEmpty():
            still = self._still_picture()
            ratio = still.devicePixelRatio()
            source = QRect(*(round(v * ratio) for v in (wall.x(), wall.y(), wall.width(), wall.height())))
            painter.drawPixmap(wall, still, source)
        if self.scale and event.rect().bottom() >= top:
            self._paint_life(painter, top)
        painter.end()

    def _room_picture(self) -> QPixmap:
        """The room with its lights, window, plants and machines, ready to be copied to the screen."""
        still = self._still_picture()
        fresh = 0 <= self._seconds - self._scenery_at < self.SCENERY_S
        if self._backdrop is not None and self._backdrop_of is still and fresh:
            return self._backdrop
        self._scenery_at, self._backdrop_of = self._seconds, still
        ratio, high = still.devicePixelRatio(), self.room_height()
        rows = round(high * ratio)
        picture = still.copy(0, still.height() - rows, still.width(), rows)
        picture.setDevicePixelRatio(ratio)
        painter = QPainter(picture)
        scenery = art.picture(self._wide(), art.ROOM_H, self._paint_scenery)
        bard_art.blit(painter, scenery, 0, 0, self.scale)
        painter.end()
        self._backdrop = picture
        return picture

    def _paint_scenery(self, ink: art.Ink) -> None:
        night, seconds = self._night(), self._seconds
        colors = art.NIGHT if night else art.DAY
        art.paint_lights(ink, self._wide(), seconds, night)
        art.paint_sky(ink, self._window_x(), seconds, night, colors)
        art.paint_motes(ink, self._window_x(), seconds, colors)
        art.paint_second_hand(ink, self._clock_x(), datetime.now().second)
        if self._slot() >= 80:
            art.paint_leaves(ink, round(self._slot() * 5) - 21, seconds)
        art.paint_mug(ink, self.bench_x("doing") + 30, art.FEET - 20, seconds)
        art.paint_bench_printer(
            ink, self.bench_x("doing"), self.progress or 0.0, (seconds % 2.8) / 2.8, self.routine.printing, self.resin
        )
        curing = self.routine.counts.get("finish", 0) > 0 or (self.act is not None and self.act.stage == "finish")
        art.paint_cure_light(ink, self.bench_x("finish"), seconds, curing)

    def _paint_life(self, painter: QPainter, top: int) -> None:
        scale, pose, performer = self.scale, self.animator.pose, self.performer
        painter.drawPixmap(0, top, self._room_picture())

        def put(image, x: float, y: float, opacity: float = 1.0) -> None:
            painter.setOpacity(opacity)
            bard_art.blit(painter, image, round(x * scale), top + round(y * scale), scale)

        if not performer.lute:  # it waits on the wall beside the rack
            lute = bard_art.lute_image(288)
            put(lute, self.bench_x("todo") + 52 - lute.width() / 2, 26 - lute.height() / 2)
        x = performer.x * UNIT
        shade = QColor(art.INK)
        shade.setAlpha(60)
        painter.setOpacity(1.0)
        painter.fillRect(round((x + 5) * scale), top + (art.FEET - 1) * scale, 26 * scale, 3 * scale, shade)
        bard = bard_art.bard_image(pose)
        if performer.facing < 0:
            put(
                bard_art.mirrored(bard),
                x - (bard_art.CANVAS_W - bard_art.ORIGIN_X - bard_pose.WIDTH),
                art.FEET - bard_art.FEET_ROW,
            )
        else:
            put(bard, x - bard_art.ORIGIN_X, art.FEET - bard_art.FEET_ROW)
        if self.pointed and not self._pose and not self._errand:  # "ask me"
            painter.save()
            painter.setOpacity(1.0)
            painter.translate(0, top)
            painter.scale(scale, scale)
            art.paint_question(art.Ink(painter), round(x) + 31, art.FEET - 56)
            painter.restore()
        self._paint_cat(painter, put, top)
        for particle in self.effects.particles:
            image = bard_art.shape_image(particle.kind)
            put(image, particle.left - image.width() / 2, particle.y - image.height() / 2, particle.opacity)
        painter.setOpacity(1.0)

    def _paint_cat(self, painter: QPainter, put, top: int) -> None:
        cat, scale = self.cat, self.scale
        if cat.x is None:
            return
        rows = cat.rows()
        image = _cat_image(tuple(rows))
        if cat.facing < 0:
            image = bard_art.mirrored(image)
        painter.save()
        painter.setOpacity(1.0)
        painter.translate(0, top + 4 * scale)  # nearer to us than he is
        painter.scale(scale, scale)
        ink = art.Ink(painter)
        ink.box(cat.x + 2, art.FEET - 1, len(rows[0]) - 2, 2, art.INK, 60)
        if cat.doing == "sit":
            art.paint_cat_tail(ink, cat.x, self._seconds, cat.facing)
        painter.restore()
        put(image, cat.x, art.FEET + 4 - image.height() + 1)

    def sizeHint(self) -> QSize:
        return QSize(700, 420)
