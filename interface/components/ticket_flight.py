"""A bill is torn off its pad, carried to the board and hung on the rail.

One scene over two pages: the paper stays in sight while the page behind it changes.
``moment`` is the choreography (pure: a time in, a pose out); ``TicketFlight`` draws it over
the window. A click goes straight to the end.
"""

from __future__ import annotations

import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from interface.components.bard_pose import lerp, smooth
from interface.styles.theme import PALETTE, px

GRIP_S = 0.18  # the hand takes hold of it
RIP_S = 0.52  # three tugs
LIFT_S = 0.32  # it comes loose and up
HOLD_S = 0.42  # in the hand, while the page changes
FLY_S = 0.72
HANG_S = 0.95  # pushed under the rail, and it swings until it is still

SWITCH_AT = GRIP_S + RIP_S + LIFT_S
FLY_AT = SWITCH_AT + HOLD_S
HANG_AT = FLY_AT + FLY_S
TOTAL_S = HANG_AT + HANG_S

TUGS = 3
RIP_ANGLE = -10.0  # degrees it hangs from its last corner
HELD_ANGLE = -3.5


@dataclass(frozen=True)
class Moment:
    """Where the paper is. The angle turns it around its centre, except on the rail (its top)."""

    centre: tuple[float, float]
    size: tuple[float, float]
    angle: float = 0.0
    lift: float = 0.0  # 0 on the table .. 1 in the air: how far away its shadow is
    card: float = 0.0  # 0 the bill .. 1 the small order it becomes
    from_top: bool = False


def tugs(share: float) -> float:
    """0..1 in jerks: pull, stop, pull, stop, pull."""
    share = min(1.0, max(0.0, share)) * TUGS
    whole = min(TUGS - 1, int(share))
    return (whole + smooth(min(1.0, (share - whole) / 0.6))) / TUGS


def _around_corner(start: QRect, angle: float, drop: float) -> tuple[float, float]:
    """The centre of the paper once it turned around its top right corner."""
    corner_x, corner_y = start.x() + start.width(), start.y() + drop
    dx, dy = -start.width() / 2, start.height() / 2
    a = math.radians(angle)
    return corner_x + dx * math.cos(a) - dy * math.sin(a), corner_y + dx * math.sin(a) + dy * math.cos(a)


def moment(t: float, start: QRect, end: QRect | None) -> Moment:
    """The paper ``t`` seconds after the click, from ``start`` to its place on the rail."""
    size = (float(start.width()), float(start.height()))
    step = start.width() / 40  # distances follow the size of the paper
    if t < GRIP_S:
        k = t / GRIP_S
        shake = math.sin(k * math.tau * 2) * 0.5
        return Moment(_around_corner(start, shake, step * 0.6 * smooth(k)), size, shake, 0.05 * k)
    if t < GRIP_S + RIP_S:
        torn = tugs((t - GRIP_S) / RIP_S)
        angle = RIP_ANGLE * torn
        return Moment(_around_corner(start, angle, step * (0.6 + 0.8 * torn)), size, angle, 0.05 + 0.25 * torn)

    loose = _around_corner(start, RIP_ANGLE, step * 1.4)
    held = (loose[0] - step * 2.5, loose[1] - step * 3.0)
    if t < FLY_AT:
        k = smooth((t - GRIP_S - RIP_S) / LIFT_S)
        sway = math.sin(max(0.0, t - SWITCH_AT) * 5.0)
        dip = math.sin(math.pi * k) * step * 0.8  # it gives way before it goes up
        where = (lerp(loose[0], held[0], k), lerp(loose[1], held[1], k) + dip + sway * step * 0.3)
        return Moment(where, size, lerp(RIP_ANGLE, HELD_ANGLE, k) + 1.2 * sway, lerp(0.3, 1.0, k))

    sway = math.sin(HOLD_S * 5.0)
    held = (held[0], held[1] + sway * step * 0.3)
    if end is None:  # nowhere to go: it fades where it is
        return Moment(held, size, HELD_ANGLE, 1.0)
    small = (float(end.width()), float(end.height()))
    under = under_the_rail()
    place = (end.x() + end.width() / 2, end.y() + end.height() / 2)
    if t < HANG_AT:
        k = smooth((t - FLY_AT) / FLY_S)
        goal = (place[0], place[1] + under)
        top = (lerp(held[0], goal[0], 0.55), min(held[1], goal[1]) - step * 4)  # over an arc, not in a line
        x, y = ((1 - k) ** 2 * a + 2 * (1 - k) * k * b + k * k * c for a, b, c in zip(held, top, goal, strict=True))
        shrink = smooth(k * 1.08)
        return Moment(
            (x, y),
            (lerp(size[0], small[0], shrink), lerp(size[1], small[1], shrink)),
            lerp(HELD_ANGLE + 1.2 * sway, 0.0, k) + 7.0 * math.sin(math.pi * k),
            lerp(1.0, 0.25, k),
            smooth((k - 0.5) / 0.38),
        )
    return hanging(t - HANG_AT, end)


def under_the_rail() -> float:
    """It arrives a little below, to be pushed up under the rail."""
    return float(px(16))


def hanging(after: float, end: QRect) -> Moment:
    """``after`` seconds on the rail at ``end``: pushed in, and swinging until it is still."""
    small = (float(end.width()), float(end.height()))
    place, under = (end.x() + end.width() / 2, end.y() + end.height() / 2), under_the_rail()
    pushed = smooth(after / 0.13)
    late = max(0.0, after - 0.1)
    swing = 5.5 * math.exp(-4.6 * late) * math.sin(late * 13.0)
    if after >= HANG_S - 1e-9:
        swing = 0.0
    return Moment((place[0], place[1] + under * (1 - pushed)), small, swing, 0.25 * (1 - pushed), 1.0, True)


def draw_sheet(painter: QPainter, pose: Moment, paper: QPixmap, opacity: float = 1.0, rail: int | None = None) -> None:
    """A paper with its shadow. Nothing shows above ``rail``: its edge is under it."""
    wide, tall = pose.size
    area = QRectF(-wide / 2, -tall / 2, wide, tall)
    turn = QPointF(pose.centre[0], pose.centre[1])
    if pose.from_top:
        area = QRectF(-wide / 2, 0, wide, tall)
        turn = QPointF(pose.centre[0], pose.centre[1] - tall / 2)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if rail is not None:
        painter.setClipRect(0, rail, painter.device().width(), painter.device().height())
    away = min(1.0, pose.lift * 12) * px(4) + pose.lift * px(12)
    painter.save()
    painter.translate(turn.x() + away * 0.6, turn.y() + away)
    painter.rotate(pose.angle)
    painter.fillRect(area, QColor(0, 0, 0, round((70 - 30 * pose.lift) * max(0.0, opacity))))
    painter.restore()
    painter.translate(turn)
    painter.rotate(pose.angle)
    painter.setOpacity(max(0.0, opacity))
    painter.drawPixmap(area, paper, QRectF(paper.rect()))
    painter.restore()


@dataclass
class _Bit:
    """A crumb of paper from the tear."""

    x: float
    y: float
    vx: float
    vy: float
    size: int
    age: float = 0.0


class TicketFlight(QWidget):
    LONGEST_STEP = 0.034  # changing the page takes a moment: the paper waits instead of jumping ahead

    def __init__(
        self,
        window: QWidget,
        slip: QPixmap,
        start: QRect,
        switch: Callable[[], None],
        target: Callable[[], tuple[QRect, QPixmap] | None],
        landed: Callable[[], None],
    ) -> None:
        """``start`` and what ``target`` gives are in the window's coordinates."""
        super().__init__(window)
        self._slip, self._start = slip, start
        self._switch, self._target, self._landed = switch, target, landed
        self._end: QRect | None = None
        self._card: QPixmap | None = None
        self._time = 0.0
        self._switched = self._aimed = self._over = False
        self._bits: list[_Bit] = []
        self._random = random.Random(7)
        self._pulled = 0
        self.setGeometry(window.rect())
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.show()
        self.raise_()
        self._last = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    @property
    def seconds(self) -> float:
        return self._time

    def _tick(self) -> None:
        now = time.perf_counter()
        elapsed, self._last = min(self.LONGEST_STEP, now - self._last), now
        self.advance(elapsed)

    def advance(self, seconds: float) -> None:
        if self._over:
            return
        self._time += seconds
        self._crumbs(seconds)
        if self._time >= SWITCH_AT and not self._switched:
            self._change_page()
        if self._time >= FLY_AT and not self._aimed:
            self._aim()
        if self._time >= TOTAL_S:
            self.finish()
        else:
            self.update()

    def _change_page(self) -> None:
        self._switched = True
        self._switch()
        self.raise_()

    def _aim(self) -> None:
        self._aimed = True
        found = self._target()
        if found is not None:
            self._end, self._card = found
        self.raise_()

    def finish(self) -> None:
        """The end, whatever is still to come: each step happens once, and in its order."""
        if self._over:
            return
        self._over = True
        self._timer.stop()
        if not self._switched:
            self._change_page()
        if not self._aimed:
            self._aim()
        self.hide()
        self._landed()
        self.deleteLater()

    def mousePressEvent(self, _event) -> None:
        self.finish()

    def _crumbs(self, seconds: float) -> None:
        """Every tug lets some paper fall along the tear."""
        share = (self._time - GRIP_S) / RIP_S
        pulled = min(TUGS, int(max(0.0, share) * TUGS) + 1) if share >= 0 else 0
        while self._pulled < pulled:
            self._pulled += 1
            left = self._start.x() + self._start.width() * (self._pulled - 1) / TUGS
            for _ in range(6):
                self._bits.append(
                    _Bit(
                        left + self._random.uniform(0, self._start.width() / TUGS),
                        self._start.y() + self._random.uniform(-2, 4),
                        self._random.uniform(-70, 40),
                        self._random.uniform(-150, -40),
                        px(self._random.choice((3, 3, 4, 5))),
                    )
                )
        for bit in self._bits:
            bit.age += seconds
            bit.vy += 620 * seconds
            bit.x += bit.vx * seconds
            bit.y += bit.vy * seconds
        self._bits = [bit for bit in self._bits if bit.age < 0.9]

    # ----- painting --------------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        pose = moment(self._time, self._start, self._end)
        fading = max(0.0, 1 - (self._time - FLY_AT) / 0.3) if self._aimed and self._end is None else 1.0
        wide, tall = pose.size
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(-wide / 2, -tall / 2, wide, tall)
        turn = QPointF(pose.centre[0], pose.centre[1])
        if pose.from_top:
            area = QRectF(-wide / 2, 0, wide, tall)
            turn = QPointF(pose.centre[0], pose.centre[1] - tall / 2)

        if pose.from_top and self._end is not None:  # its edge is under the rail: nothing shows above it
            painter.setClipRect(0, self._end.y(), self.width(), self.height())
        away = min(1.0, pose.lift * 12) * px(4) + pose.lift * px(12)
        shade = QColor(0, 0, 0, round((70 - 30 * pose.lift) * fading))
        painter.save()
        painter.translate(turn.x() + away * 0.6, turn.y() + away)
        painter.rotate(pose.angle)
        soft = away * 0.25
        painter.fillRect(area, shade)
        painter.fillRect(area.adjusted(-soft, -soft, soft, soft), QColor(0, 0, 0, round(22 * fading)))
        painter.restore()

        painter.save()
        painter.translate(turn)
        painter.rotate(pose.angle)
        painter.setOpacity(fading * (1.0 if pose.card < 1 else 0.0))
        if pose.card < 1:
            painter.drawPixmap(area, self._slip, QRectF(self._slip.rect()))
            edge = QColor(PALETTE["check_line"])  # white paper over white paper
            edge.setAlpha(120)
            for side in (
                QRectF(area.x(), area.y(), wide, 1),
                QRectF(area.x(), area.y(), 1, tall),
                QRectF(area.right() - 1, area.y(), 1, tall),
            ):
                painter.fillRect(side, edge)
        if pose.card > 0 and self._card is not None:
            painter.setOpacity(pose.card)
            painter.drawPixmap(area, self._card, QRectF(self._card.rect()))
        painter.restore()

        for bit in self._bits:
            painter.setOpacity(max(0.0, 1 - bit.age / 0.9))
            spot = QRect(round(bit.x), round(bit.y), bit.size, bit.size)
            painter.fillRect(spot.adjusted(-1, -1, 1, 1), QColor(PALETTE["check_line"]))
            painter.fillRect(spot, QColor(PALETTE["check_paper"]))
        painter.end()
