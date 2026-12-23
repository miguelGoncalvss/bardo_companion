"""Bardo takes an order from one rail to the next: fetches it, carries it and hangs it.

``Courier`` lies over the board. It draws the paper while it is in the air (in his hands it is
part of him) and tells the board when the order leaves a rail and when it hangs again. The
order itself was already moved: this only shows it, and may be cut short at any time.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from interface.components import workshop_art as art
from interface.components.bard_pose import CATCH_AT, THROW_AT, WIDTH, lerp, smooth
from interface.components.particles import Particle
from interface.components.stage import UNIT, Anim, Face, Lute, Set, Step, Walk
from interface.components.ticket_flight import Moment, draw_sheet, hanging, under_the_rail
from interface.components.workshop_room import WorkshopRoom

RUN = 2.6  # times his usual pace, to fetch it...
CARRY = 1.9  # ...and with it in his hands
CATCH_MS, HANG_MS = 900, 860
THROW_S = 0.5
TOSS_S = 0.85  # all the way to the shelf
SWING_S = 0.9
HELD = (13, 10)  # the paper in his hands, in sprite pixels


@dataclass
class Errand:
    job_id: int
    origin: str
    goal: str  # a stage of the board, or "delivered"
    take: Callable[[], tuple[QRect, QPixmap] | None]  # off the first rail: where it was, how it looks
    place: Callable[[], tuple[QRect, QPixmap] | None]  # makes room on the second one
    done: Callable[[], None]


def falling(k: float, start: QRect, hands: tuple[float, float], small: tuple[float, float]) -> Moment:
    """From the rail to his hands: slowly at first, swaying as paper does."""
    down = k * k * (1.6 - 0.6 * k)
    sway = math.sin(k * math.pi * 2.5) * (1 - k)
    x = lerp(start.x() + start.width() / 2, hands[0], smooth(k)) + sway * start.width() * 0.16
    y = lerp(start.y() + start.height() / 2, hands[1], down)
    size = (lerp(start.width(), small[0], smooth(k)), lerp(start.height(), small[1], smooth(k)))
    return Moment((x, y), size, sway * 11.0, 0.7 * math.sin(math.pi * min(1.0, k * 1.2)) + 0.05, 1.0)


def rising(
    k: float, hands: tuple[float, float], small: tuple[float, float], end: QRect, under: float, arc: float = 0.0
) -> Moment:
    """From his hands to just below the rail, growing back (or, over an ``arc``, to the shelf)."""
    up = 1 - (1 - k) ** 2.2
    x = lerp(hands[0], end.x() + end.width() / 2, smooth(k))
    y = lerp(hands[1], end.y() + end.height() / 2 + under, up) - arc * math.sin(math.pi * k)
    size = (lerp(small[0], end.width(), smooth(k)), lerp(small[1], end.height(), smooth(k)))
    turn = -9.0 if not arc else -24.0
    return Moment((x, y), size, turn * math.sin(math.pi * k), 0.7 * (1 - k) + 0.1, 1.0)


class Courier(QWidget):
    def __init__(self, room: WorkshopRoom, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._room, self._board = room, parent
        room.advanced.connect(self.advance)
        self.errand: Errand | None = None
        self._paper: QPixmap | None = None
        self._from, self._to = QRect(), QRect()
        self._hands = (0.0, 0.0)
        self._phase = ""  # fetching, falling, carrying, rising, swinging
        self._time = 0.0
        self.hide()

    @property
    def busy(self) -> bool:
        return self.errand is not None

    @property
    def phase(self) -> str:
        return self._phase

    # ----- the errand ---------------------------------------------------------------------------

    def send(self, errand: Errand) -> None:
        self.finish()
        self.errand = errand
        self._enter("fetching")
        self.setGeometry(self._board.rect())
        self.show()
        self.raise_()
        room = self._room
        steps: list[Step] = [Lute(False), Set("hurry", RUN), Walk(room.stand(errand.origin)), Face(1)]
        steps += [Anim("catch", CATCH_MS), Set("load", "carry_ticket"), Set("hurry", CARRY)]
        if errand.goal != "delivered":
            steps += [Walk(room.stand(errand.goal)), Face(1)]
        steps += [Anim("hang", HANG_MS), Set("load", None), Set("hurry", 1.0)]
        if errand.goal == "delivered":
            steps.append(Anim("celebrate", 1980))
        room.start_errand(steps)

    def _enter(self, phase: str) -> None:
        self._phase, self._time = phase, 0.0

    def advance(self, seconds: float) -> None:
        """Follow him: the paper goes by what his body is doing."""
        if self.errand is None:
            return
        self._time += seconds
        doing, spent = self._room.performer.animation, self._room.animator.elapsed
        if self._phase == "fetching" and doing == "catch":
            self._take()
        elif self._phase == "falling" and self._time >= CATCH_AT:
            self._paper = None  # he has it: it is drawn with him
            self._enter("carrying")
        elif self._phase == "carrying" and doing == "hang" and spent >= THROW_AT:
            self._throw()
        elif self._phase == "rising" and self._time >= self._way_up():
            self._enter("swinging")
            if self.errand is not None and self.errand.goal == "delivered":
                self._sparkle()
                self._end()
        elif self._phase == "swinging" and self._time >= SWING_S:
            self._end()
        if self.errand is not None:
            self.update()

    def _way_up(self) -> float:
        return TOSS_S if self.errand is not None and self.errand.goal == "delivered" else THROW_S

    def _take(self) -> None:
        assert self.errand is not None
        found = self.errand.take()
        if found is None:
            self.finish()
            return
        self._from, self._paper = self._here(found[0]), found[1]
        self._hands = self._over_his_head()
        self._enter("falling")

    def _throw(self) -> None:
        assert self.errand is not None
        found = self.errand.place()
        if found is None:
            self.finish()
            return
        self._to, self._paper = self._here(found[0]), found[1]
        self._hands = self._over_his_head()
        self._enter("rising")

    def _end(self) -> None:
        errand, self.errand = self.errand, None
        self._phase, self._paper = "", None
        self.hide()
        self._room.end_errand()
        if errand is not None:
            errand.done()

    def finish(self) -> None:
        """Go straight to how it will be."""
        if self.errand is None:
            return
        self._room.drop_errand()
        self._end()

    # ----- where things are -------------------------------------------------------------------------

    def _here(self, on_screen: QRect) -> QRect:
        return QRect(self.mapFromGlobal(on_screen.topLeft()), on_screen.size())

    def _over_his_head(self) -> tuple[float, float]:
        room = self._room
        top = room.height() - room.room_height()
        spot = QPoint(
            round((room.performer.x * UNIT + WIDTH / 2) * room.scale), round(top + (art.FEET - 44) * room.scale)
        )
        here = room.mapTo(self._board, spot)
        return float(here.x()), float(here.y())

    def _sparkle(self) -> None:
        room = self._room
        x = self._to.center().x() / room.scale
        y = (self._to.center().y() - (room.height() - room.room_height())) / room.scale
        for dx, dy in ((-7, -3), (6, -6), (1, 5)):
            room.effects.add(Particle("glint", x + dx, max(3.0, y + dy + 14), life=0.7, fade=0.6))

    def paintEvent(self, _event) -> None:
        if self._paper is None:
            return
        scale = self._room.scale
        small = (float(HELD[0] * scale), float(HELD[1] * scale))
        painter = QPainter(self)
        if self._phase == "falling":
            draw_sheet(painter, falling(min(1.0, self._time / CATCH_AT), self._from, self._hands, small), self._paper)
        elif self._phase == "rising":
            delivered = self.errand is not None and self.errand.goal == "delivered"
            under = 0.0 if delivered else under_the_rail()
            k = min(1.0, self._time / self._way_up())
            pose = rising(k, self._hands, small, self._to, under, 26.0 * scale if delivered else 0.0)
            draw_sheet(painter, pose, self._paper, 1.0 - max(0.0, k - 0.75) * 3 if delivered else 1.0)
        elif self._phase == "swinging":
            draw_sheet(painter, hanging(self._time, self._to), self._paper, rail=self._to.y())
        painter.end()
