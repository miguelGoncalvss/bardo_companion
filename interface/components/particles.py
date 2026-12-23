"""Small things that float around Bardo: notes, sparks, dust, confetti, "z"s (pure, no Qt).

``Effects`` watches what he is doing and lets go of particles at the right moments (a note
per strum, sparks when the hammer lands, dust under his boots). Coordinates are sprite
pixels, with y growing down.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from interface.components.bard_pose import (
    FEET_Y,
    HAMMER_HIT,
    HAMMER_PERIOD,
    PACK_LOOP,
    PAINT_LOOP,
    STRIDE,
    WIDTH,
    WRENCH_BOLT,
    WRENCH_PERIOD,
)

SHAPES: dict[str, list[str]] = {
    "note": ["..qq", "..q.", "..q.", "qqq.", "qq.."],
    "notes": [".qqqqq", ".q...q", ".q...q", "qq..qq", "qq..qq"],
    "heart": [".kk.kk.", "kkwkkkk", "kkkkkkk", ".kkkkk.", "..kkk..", "...k..."],
    "zed": ["qqqq", "..q.", ".q..", "qqqq"],
    "zed_big": ["qqqqqq", "....qq", "..qq..", "qq....", "qqqqqq"],
    "dot": ["qq", "qq"],
    "dot_big": [".qq.", "qqqq", "qqqq", ".qq."],
    "question": [".qqq.", "q...q", "...q.", "..q..", ".....", "..q.."],
    "spark": ["g"],
    "spark_big": [".N.", "NwN", ".N."],
    "glint": ["..w..", "..w..", "wwqww", "..w..", "..w.."],
    "star": ["..F..", ".FFF.", "FFNFF", ".FFF.", ".F.F."],
    "dust": [".V.", "VVV", ".V."],
    "smoke": [".VVV.", "VVVVV", "VVVVV", ".VVV."],
    "bubble": [".II.", "I..I", "I..I", ".II."],
    "brace_l": [".qq", "q..", "q..", ".qq"],
    "brace_r": ["qq.", "..q", "..q", "qq."],
    "confetti_a": ["kk", "k."],
    "confetti_b": ["FF", ".F"],
    "confetti_c": ["TT", "T."],
    "confetti_d": ["HH", ".H"],
    "paper": ["PPPP", "PppP", "PPPP", "PppP", "PPPP"],
    "flash": ["...w...", ".w.w.w.", "..www..", "wwwwwww", "..www..", ".w.w.w.", "...w..."],
}


@dataclass
class Particle:
    kind: str
    x: float
    y: float
    vx: float = 0.0  # sprite pixels per second
    vy: float = 0.0
    life: float = 1.2  # seconds
    gravity: float = 0.0
    sway: float = 0.0  # sideways drift, in pixels
    phase: float = 0.0
    age: float = 0.0
    fade: float = 0.45  # share of its life spent fading out
    floor: float | None = None

    def step(self, seconds: float) -> None:
        self.age += seconds
        self.vy += self.gravity * seconds
        self.x += self.vx * seconds
        self.y += self.vy * seconds
        if self.floor is not None and self.y > self.floor:
            self.y, self.vy, self.vx = self.floor, -self.vy * 0.35, self.vx * 0.5

    @property
    def left(self) -> float:
        return self.x + self.sway * math.sin(self.phase + self.age * 4.2)

    @property
    def opacity(self) -> float:
        k = self.age / self.life
        return max(0.0, min(1.0, k / 0.08, (1 - k) / self.fade))


class Effects:
    """Particles alive right now, born from what the bard is doing."""

    LIMIT = 90

    def __init__(self, seed: int | None = None) -> None:
        self.particles: list[Particle] = []
        self.enabled = True
        self._random = random.Random(seed)
        self._name = ""
        self._time = 0.0
        self._steps = 0
        self._was_up = False

    def add(self, particle: Particle) -> None:
        if self.enabled and len(self.particles) < self.LIMIT:
            self.particles.append(particle)

    def clear(self) -> None:
        self.particles.clear()

    def step(self, seconds: float) -> None:
        for particle in self.particles:
            particle.step(seconds)
        self.particles = [p for p in self.particles if p.age < p.life]

    # -- bursts --------------------------------------------------------------------------

    def dust(self, x: float, y: float, amount: int = 2, spread: float = 9.0) -> None:
        for i in range(amount):
            side = 1 if i % 2 else -1
            speed = side * self._random.uniform(0.4, 1.0) * spread
            self.add(Particle("dust", x + side * 2, y - 2, speed, self._random.uniform(-7, -3), 0.42, 6.0, fade=0.8))

    def confetti(self, x: float, y: float, amount: int = 16) -> None:
        for i in range(amount):
            angle = self._random.uniform(-2.7, -0.45)
            speed = self._random.uniform(26, 52)
            self.add(
                Particle(
                    f"confetti_{'abcd'[i % 4]}", x, y, math.cos(angle) * speed, math.sin(angle) * speed,
                    self._random.uniform(1.1, 1.7), 62.0, 1.4, self._random.uniform(0, 6), fade=0.3,
                )
            )  # fmt: skip

    def sparks(self, x: float, y: float, amount: int = 7) -> None:
        self.add(Particle("spark_big", x - 1, y - 2, 0, 0, 0.16))
        for _ in range(amount):
            angle = self._random.uniform(-2.9, -0.2)
            speed = self._random.uniform(22, 46)
            self.add(
                Particle("spark", x, y, math.cos(angle) * speed, math.sin(angle) * speed, 0.5, 110.0, floor=y + 13)
            )

    def smoke(self, x: float, y: float, amount: int = 7) -> None:
        for _ in range(amount):
            self.add(
                Particle(
                    "smoke", x + self._random.uniform(-5, 3), y, self._random.uniform(-6, 6),
                    self._random.uniform(-17, -7), self._random.uniform(0.7, 1.2), sway=1.0, fade=0.8,
                )
            )  # fmt: skip

    # -- what he is doing ------------------------------------------------------------------

    def follow(self, name: str, seconds: float, x: float, feet: float, facing: int = 1, walked: float = 0.0,
               up: float = 0.0, prop_x: float | None = None) -> None:  # fmt: skip
        """Let go of what goes with animation ``name``; (x, feet) is where he stands."""
        if name != self._name:
            self._name, self._time = name, 0.0
        before, self._time = self._time, self._time + seconds
        top = feet - FEET_Y

        def at(px: float) -> float:
            return x + (px if facing > 0 else WIDTH - px)

        def every(period: float, offset: float = 0.0) -> bool:
            return math.floor((before - offset) / period) < math.floor((self._time - offset) / period)

        rnd = self._random
        if name in ("executing", "strum") and every(0.56, 0.2):
            kind = "notes" if rnd.random() < 0.3 else "note"
            self.add(
                Particle(
                    kind, at(33) + rnd.uniform(-2, 2), top + 27, 4.0 * facing, -13.0, 1.7, 0, 2.0, rnd.uniform(0, 6)
                )
            )
        elif name == "thinking" and every(0.85, 0.3):
            count = int(self._time / 0.85)
            kind = "question" if count % 4 == 0 else "dot_big" if count % 2 else "dot"
            self.add(Particle(kind, at(35), top + 7, 3.0 * facing, -7.0, 1.6, 0, 1.0, rnd.uniform(0, 6)))
        elif name == "sleeping" and every(1.5, 0.4):
            kind = "zed_big" if int(self._time / 1.5) % 2 else "zed"
            self.add(Particle(kind, at(32), top + 10, 4.0 * facing, -6.5, 2.6, 0, 1.8, rnd.uniform(0, 6)))
        elif name == "memory" and every(0.8, 0.2):
            self.add(Particle("heart", at(16) + rnd.uniform(-8, 8), top + 2, 0, -9.0, 1.5, 0, 1.6, rnd.uniform(0, 6)))
        elif name == "searching" and every(0.6, 0.2):
            self.add(Particle("glint", at(rnd.uniform(34, 50)), top + rnd.uniform(-2, 12), life=0.55, fade=0.6))
        elif name == "typing" and every(0.75, 0.5):
            kind = rnd.choice(["brace_l", "brace_r", "dot"])
            self.add(Particle(kind, at(rnd.uniform(38, 54)), top + 16, 0, -9.0, 1.3, 0, 1.0, rnd.uniform(0, 6)))
        elif name == "reading" and every(1.3, 0.6):
            self.add(Particle("glint", at(rnd.uniform(8, 26)), top + 28, 0, -8.0, 0.9, fade=0.6))
        elif name == "sweeping" and every(0.24):
            self.dust(at(rnd.uniform(20, 34)), feet, 1, 12.0)
            if rnd.random() < 0.18:
                self.add(Particle("paper", at(30), feet - 5, 16.0 * facing, -20.0, 0.9, 48.0, 1.0, floor=feet - 5))
        elif name == "hammering" and prop_x is not None and every(HAMMER_PERIOD, HAMMER_PERIOD * HAMMER_HIT):
            self.sparks(prop_x + 9, feet - 15)
        elif name == "mixing" and prop_x is not None and every(0.32):
            self.add(
                Particle("bubble", prop_x + 7 + rnd.uniform(-2, 2), feet - 27, 0, -11.0, 1.1, 0, 1.8, rnd.uniform(0, 6))
            )
        elif name == "sanding" and every(0.2):
            self.add(
                Particle("dot", at(9) + rnd.uniform(-3, 3), top + 32, rnd.uniform(-9, 9), 4.0, 0.7, 40.0, fade=0.8)
            )
        elif name == "wrench" and every(WRENCH_PERIOD, WRENCH_PERIOD * 0.6):
            self.add(Particle("glint", at(WRENCH_BOLT[0]), top + 33, life=0.4, fade=0.6))
        elif name == "painting" and every(PAINT_LOOP, 4.4):
            self.add(Particle("glint", at(8), top + 18, 0, -5.0, 0.8, fade=0.6))
        elif name == "shaking" and every(0.5):
            self.add(Particle("bubble", at(18) + rnd.uniform(-5, 5), top + 24, 0, -9.0, 0.8, 0, 1.2, fade=0.7))
        elif name == "packing" and every(PACK_LOOP, PACK_LOOP * 0.6):
            self.add(Particle("heart", at(38), top + 26, 0, -9.0, 1.2, 0, 1.4, rnd.uniform(0, 6)))
        elif name == "celebrate" and every(0.66, 0.2):
            self.confetti(at(18), top + 6)
        if name in ("walk", "walk_no_lute", "carry", "carry_box", "carry_ticket"):
            steps = int(abs(walked) / STRIDE)
            if steps != self._steps:
                self.dust(at(14), feet, 1, 7.0)
            self._steps = steps
        if self._was_up and up < 0.5:  # back on the floor
            self.dust(at(18), feet, 4, 14.0)
        self._was_up = up > 2.5
