"""The lute in the sidebar card: Bardo's instrument, with reactions of its own.

It hangs there swaying a little; the strings really vibrate while he answers, notes rise
from it, a string snaps on an error and it dozes when he sleeps. Same interface as
``MascotWidget`` (set_state / flash / set_accessory) so the status card can use either.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from core.states import BardoState
from interface.components import bard_art
from interface.components.bard_pose import Spring, wave
from interface.components.particles import Effects, Particle
from interface.motion import reduced_motion

CANVAS_W = 40  # sprite pixels
CANVAS_H = 40
CENTRE = (17.0, 27.0)  # middle of the lute's body
ZOOM = 1.28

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


@dataclass(frozen=True)
class LutePose:
    angle: float = -90.0  # degrees; -90 = neck straight up
    lift: float = 0.0
    vibration: float = 0.0  # how far the strings swing, in sprite pixels
    snapped: bool = False
    glint: float | None = None  # 0..1: a shine running down the strings
    waves: float | None = None  # 0..1: sound waves coming in


def pose_at(mode: str, t: float) -> LutePose:
    """How the lute looks ``t`` seconds into ``mode``."""
    if mode == "thinking":
        return LutePose(-90 + 6 * wave(t, 2.6), vibration=0.5 * max(0.0, wave(t, 1.3)))
    if mode == "playing":
        strum = (t % 0.56) / 0.56
        return LutePose(-90 + 5 * wave(t, 2.24), 0.8 * abs(wave(t, 1.12)), 1.7 * math.exp(-3.0 * strum))
    if mode == "success":
        return LutePose(-90 + 13 * math.exp(-2.2 * t) * wave(t, 0.42), 2.5 * math.exp(-3 * t), 2.0 * math.exp(-1.2 * t))
    if mode == "error":
        return LutePose(-90 + 14 + 10 * math.exp(-2.5 * t) * wave(t, 0.5), snapped=True)
    if mode == "listening":
        return LutePose(-94 + 1.5 * wave(t, 1.6), vibration=0.35, waves=(t % 1.1) / 1.1)
    if mode == "memory":
        return LutePose(-90 + 4 * wave(t, 1.6), 1.0 * max(0.0, wave(t, 0.8)))
    if mode == "sleeping":
        return LutePose(-90 + 12 + 1.5 * wave(t, 4.6), -0.5 + 0.5 * wave(t, 4.6))
    shine = (t % 5.0) / 0.8
    return LutePose(-90 + 2.4 * wave(t, 4.2), glint=shine if shine < 1 else None)


class LuteWidget(QWidget):
    """Animated lute; click it to hear (well, see) a strum."""

    clicked = Signal()

    def __init__(self, height: int = 40, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scale = max(1.0, height / CANVAS_H)
        self.setFixedSize(math.ceil(CANVAS_W * self._scale), math.ceil(CANVAS_H * self._scale))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode = "idle"
        self.pose = pose_at("idle", 0.0)
        self.effects = Effects()
        self._random = random.Random()
        self._swing = Spring(190.0, 16.0)  # one mode's tilt melts into the next
        self._flash_mode: str | None = None
        self._time = 0.0
        self._last_tick = 0.0
        self._painted: object = None
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._end_flash)

    def set_state(self, state: BardoState | str) -> None:
        mode = mode_for(state)
        if mode != self.mode:
            self.mode = mode
            if self._flash_mode is None:
                self._time = 0.0

    def flash(self, animation: str, duration_ms: int = 1500) -> None:
        self._flash_mode = mode_for(animation)
        self._time = 0.0
        self._flash_timer.start(duration_ms)

    def _end_flash(self) -> None:
        self._flash_mode = None
        self._time = 0.0

    def set_accessory(self, _accessory: str | None) -> None:
        """Topic accessories are for the bard himself; the lute keeps its look."""

    @property
    def shown_mode(self) -> str:
        return self._flash_mode or self.mode

    def mousePressEvent(self, event) -> None:
        self.clicked.emit()
        self.flash("success", 1300)  # a strum
        super().mousePressEvent(event)

    def showEvent(self, event) -> None:
        self.effects.enabled = not reduced_motion()
        self._last_tick = time.perf_counter()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        now = time.perf_counter()
        seconds = min(0.1, now - self._last_tick)
        self._last_tick = now
        if not self.window().isMinimized():
            self.advance(seconds)
            lively = self.shown_mode not in ("idle", "sleeping") or bool(self.effects.particles)
            self._timer.setInterval(16 if lively else 33)

    def advance(self, seconds: float) -> None:
        mode, before = self.shown_mode, self._time
        still = not self.effects.enabled  # "Reduzir movimento"
        self._time += seconds
        self.pose = pose_at(mode, 0.0 if still else self._time)
        self._swing.step(self.pose.angle + 90, seconds)
        if still:
            self._swing.value = self.pose.angle + 90
        self.effects.step(seconds)
        self._let_go(mode, before)
        look = (
            mode, round(self._swing.value), round(self.pose.lift * 2), self.pose.snapped,
            round(self._time * 60) if self.pose.vibration > 0.1 or self.pose.glint or self.pose.waves else 0,
            tuple((p.kind, round(p.left * 2), round(p.y * 2), round(p.opacity * 8)) for p in self.effects.particles),
        )  # fmt: skip
        if look != self._painted:
            self._painted = look
            self.update()

    def _let_go(self, mode: str, before: float) -> None:
        def every(period: float, offset: float = 0.0) -> bool:
            return math.floor((before - offset) / period) < math.floor((self._time - offset) / period)

        rnd = self._random
        x, y = CENTRE
        if mode == "playing" and every(0.56, 0.05):
            kind = "notes" if rnd.random() < 0.3 else "note"
            self.effects.add(Particle(kind, x + 14, y - 2, 2.5, -14.0, 1.7, 0, 1.8, rnd.uniform(0, 6)))
        elif mode == "success" and self._time < 0.6 and every(0.12):
            side = rnd.choice((-1, 1))
            self.effects.add(
                Particle("note", x + side * 11, y - 8, side * 7.0, -17.0, 1.2, 8.0, 1.2, rnd.uniform(0, 6))
            )
        elif mode == "thinking" and every(1.7, 0.4):
            self.effects.add(Particle("question", x + 14, y - 11, 1.0, -5.0, 1.5, 0, 0.8))
        elif mode == "memory" and every(0.7, 0.1):
            self.effects.add(Particle("heart", x + 13, y - 6, 1.5, -9.0, 1.3, 0, 1.2, rnd.uniform(0, 6)))
        elif mode == "sleeping" and every(1.8, 0.3):
            self.effects.add(Particle("zed", x + 14, y - 12, 1.2, -4.5, 2.4, 0, 1.2, rnd.uniform(0, 6)))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        k = self._scale
        cx, cy = CENTRE[0], CENTRE[1] - self.pose.lift
        angle = -90 + self._swing.value
        image = bard_art.lute_image(round(angle / 2) * 2 % 360, ZOOM)
        bard_art.blit(painter, image, (cx - image.width() // 2) * k, round(cy - image.height() // 2) * k, k)
        self._strings(painter, cx, cy, math.radians(angle), k)
        if self.pose.waves is not None:  # sound coming in from the right
            for ring in (0.0, 0.5):
                t = (self.pose.waves + ring) % 1.0
                self._arc(painter, 36 - 9 * t, cy - 6, 3.0 + 2 * (1 - t), 1 - t, k)
        for particle in self.effects.particles:
            shape = bard_art.shape_image(particle.kind)
            painter.setOpacity(particle.opacity)
            left, top = particle.left - shape.width() / 2, particle.y - shape.height() / 2
            bard_art.blit(painter, shape, round(left * k), round(top * k), k)
        painter.end()

    def _strings(self, painter: QPainter, cx: float, cy: float, angle: float, k: float) -> None:
        """Vibrating strings (a standing wave), the running glint, or the snapped one."""
        cos, sin = math.cos(angle), math.sin(angle)

        def dot(u: float, v: float, key: str) -> None:
            x, y = cx + (u * cos - v * sin) * ZOOM, cy + (u * sin + v * cos) * ZOOM
            painter.fillRect(round(round(x) * k), round(round(y) * k), math.ceil(k), math.ceil(k), bard_art.color(key))

        if self.pose.snapped:
            for i in range(9):  # the loose end curls away from the neck
                dot(13 - i * 0.5, -2 - 3.2 * math.sin(i * 0.42) - i * 0.25, "x")
            return
        if self.pose.vibration > 0.1:
            swing = self.pose.vibration * math.cos(self._time * math.tau * 11)
            for i in range(24):
                u = -4 + i * 0.75
                dot(u, swing * math.sin(math.pi * i / 23), "w" if i % 3 else "q")
        if self.pose.glint is not None:
            for tail in range(3):
                dot(13 - 17 * self.pose.glint + tail * 0.8, 0, "w")

    @staticmethod
    def _arc(painter: QPainter, x: float, y: float, radius: float, opacity: float, k: float) -> None:
        painter.setOpacity(max(0.0, min(1.0, opacity)))
        for step in range(-4, 5):
            a = math.pi + step * 0.22
            px, py = x + radius * 2 * math.cos(a), y + radius * 2 * math.sin(a)
            painter.fillRect(round(px * k), round(py * k), math.ceil(k), math.ceil(k), bard_art.color("q"))
        painter.setOpacity(1.0)
