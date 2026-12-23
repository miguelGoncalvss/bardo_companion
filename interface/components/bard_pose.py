"""How Bardo moves: poses as numbers that change over time (pure, no Qt).

He is a puppet made of parts (legs, torso, arms, head, feather, cape, lute). A ``Pose``
says where each part is, in sprite pixels; ``pose_at`` gives the pose of an animation at
any instant, so there are no "frames" to run out of. ``BardAnimator`` adds what makes him
look alive: it blends one animation into the next, blinks at irregular times, looks at the
mouse, fidgets when idle, and lets the feather and the cape follow the body like springs.

Coordinates: x 0-36 across the body, y down, the soles of his boots at ``FEET_Y``.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from dataclasses import dataclass, fields, replace

WIDTH = 36
FEET_Y = 48
BLEND_MS = 230.0  # one animation melts into the next over this long

Point = tuple[float, float]

# Arms: bones of a fixed length, so they bend and swing but never stretch.
SHOULDER_L: Point = (10.5, 33.5)
SHOULDER_R: Point = (25.5, 33.5)
UPPER_ARM = 5.4
FOREARM = 5.8

# Hands at rest (hanging beside the hips), and holding the lute.
REST_L: Point = (7.6, 41.0)
REST_R: Point = (28.4, 41.0)
LUTE_AT: Point = (23.0, 38.0)
LUTE_ANGLE = -42.0


def on_neck(along: float, angle: float = LUTE_ANGLE) -> Point:
    """The point of the lute's neck ``along`` pixels from the middle of its body."""
    a = math.radians(angle)
    return LUTE_AT[0] + along * math.cos(a), LUTE_AT[1] + along * math.sin(a)


NECK_HAND: Point = on_neck(8.8)


@dataclass(frozen=True)
class Pose:
    # Body
    y: float = 0.0  # whole body; negative = off the floor
    crouch: float = 0.0  # knees bent by this many pixels
    lean: float = 0.0  # torso and head shifted sideways over the feet
    breathe: float = 0.0  # -1..1
    head: Point = (0.0, 0.0)
    tilt: float = 0.0  # top of the head shifted sideways
    foot_l: Point = (0.0, 0.0)  # offset from standing; y = lift
    foot_r: Point = (0.0, 0.0)
    hand_l: Point = REST_L
    hand_r: Point = NECK_HAND  # on the neck of the lute
    # The elbows find their own place (see ``arm``); an animation may hold one still (plant = 1).
    elbow_l: Point = SHOULDER_L
    elbow_r: Point = SHOULDER_R
    plant_l: float = 0.0
    plant_r: float = 0.0
    wrist_l: float = 0.0  # degrees the hand turns from the line of the forearm
    wrist_r: float = 0.0
    palm_l: str = "fist"  # fist, open
    palm_r: str = "fist"
    far_r: bool = False  # walking: the arm on the far side passes behind the body
    turn: float = 0.0  # chest turned to the right (0..1): that shoulder goes back, the other comes forward
    # Face
    look: Point = (0.0, 0.0)
    lid: float = 0.0  # 0 open .. 1 closed
    eyes: str = "open"  # open, happy, dizzy
    brow: float = 0.0  # up (positive) or worried/focused (negative)
    mouth: str = "smile"  # smile, grin, flat, o, wobbly, sad
    open: float = 0.0  # how open the mouth is (talking, singing, yawning)
    glasses: bool = False
    # What he holds
    lute: bool = True
    lute_at: Point = LUTE_AT
    lute_angle: float = LUTE_ANGLE
    item: str | None = None  # book, hammer, quill... (see bard_art)
    item_angle: float = 0.0
    work: float = 0.0  # how far along the piece in his hands is (0..1)
    # Follow-through (filled in by the animator)
    feather: float = 0.0
    cape: float = 0.0


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smooth(t: float) -> float:
    """Ease in and out, 0..1."""
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def out_back(t: float) -> float:
    """Arrive a little past the end and settle (things that pop in)."""
    t = min(1.0, max(0.0, t)) - 1
    return 1 + 2.70158 * t**3 + 1.70158 * t**2


def wave(t: float, period: float, phase: float = 0.0) -> float:
    return math.sin(math.tau * (t / period + phase))


def swing(a: Point, b: Point, t: float, shoulder: Point, out: int) -> Point:
    """A hand going from ``a`` to ``b`` the way arms do: around the shoulder, not in a straight line."""

    def polar(p: Point) -> tuple[float, float]:
        x, y = (p[0] - shoulder[0]) * out, p[1] - shoulder[1]
        return math.atan2(x, y), math.hypot(x, y)  # 0 = hanging, positive = away from the body

    (from_angle, from_reach), (to_angle, to_reach) = polar(a), polar(b)
    angle, reach = lerp(from_angle, to_angle, t), lerp(from_reach, to_reach, t)
    return shoulder[0] + out * reach * math.sin(angle), shoulder[1] + reach * math.cos(angle)


def swing_l(a: Point, b: Point, t: float) -> Point:
    return swing(a, b, t, SHOULDER_L, -1)


def swing_r(a: Point, b: Point, t: float) -> Point:
    return swing(a, b, t, SHOULDER_R, 1)


def arm(
    shoulder: Point, hand: Point, out: int, elbow: Point = (0.0, 0.0), plant: float = 0.0
) -> tuple[Point, Point, Point]:
    """Where shoulder, elbow and hand end up when he wants his hand at ``hand``.

    Solved in three dimensions and seen from the front: a hand close to the chest means a
    forearm coming towards us, not an elbow sticking out. The elbow hangs down and back, the
    shoulder rises with a raised arm, and a target out of reach leaves the arm straight.
    """
    up = min(1.0, max(0.0, (shoulder[1] - hand[1]) / 10.0))
    sx, sy = shoulder[0] + out * 0.6 * up, shoulder[1] - 2.4 * up
    dx, dy = hand[0] - sx, hand[1] - sy
    distance = max(0.01, math.hypot(dx, dy))
    longest = (UPPER_ARM + FOREARM) * 0.985
    if distance > longest:
        dx, dy = dx * longest / distance, dy * longest / distance
        distance = longest
    span = max(distance, 8.4)
    ax, ay, az = dx / span, dy / span, math.sqrt(max(0.0, span**2 - distance**2)) / span
    along = (UPPER_ARM**2 - FOREARM**2 + span**2) / (2 * span)
    rise = math.sqrt(max(0.0, UPPER_ARM**2 - along**2))
    px, py, pz = 0.45 * out, 1.0, -0.6  # where an elbow wants to point
    dot = px * ax + py * ay + pz * az
    px, py, pz = px - dot * ax, py - dot * ay, pz - dot * az
    size = max(0.01, math.sqrt(px * px + py * py + pz * pz))
    joint = (sx + ax * along + px * rise / size, sy + ay * along + py * rise / size)
    if plant > 0:
        joint = (lerp(joint[0], elbow[0], plant), lerp(joint[1], elbow[1], plant))
        for _ in range(3):  # halfway between two poses the bones still keep their length
            joint = _within(joint, (sx + dx, sy + dy), FOREARM)
            joint = _within(joint, (sx, sy), UPPER_ARM)
    return (sx, sy), joint, (sx + dx, sy + dy)


def _within(point: Point, centre: Point, reach: float) -> Point:
    distance = math.dist(point, centre)
    if distance <= reach:
        return point
    k = reach / distance
    return centre[0] + (point[0] - centre[0]) * k, centre[1] + (point[1] - centre[1]) * k


def arms(pose: Pose) -> tuple[tuple[Point, Point, Point], tuple[Point, Point, Point]]:
    """Both arms of ``pose`` as (shoulder, elbow, hand)."""
    rise = 0.4 * pose.breathe
    left = (SHOULDER_L[0] + 4.5 * pose.turn, SHOULDER_L[1] - rise)
    right = (SHOULDER_R[0] - 1.5 * pose.turn, SHOULDER_R[1] - rise)
    return (
        arm(left, pose.hand_l, -1, pose.elbow_l, pose.plant_l),
        arm(right, pose.hand_r, 1, pose.elbow_r, pose.plant_r),
    )


def _hanging(shoulder: Point, angle: float, bend: float) -> tuple[Point, Point]:
    """(elbow, hand) of an arm swinging like a pendulum; degrees from straight down, forwards."""
    a, b = math.radians(angle), math.radians(angle + bend)
    upper, fore = UPPER_ARM * 0.9, FOREARM * 0.8  # held a little away from the body: seen shorter
    elbow = (shoulder[0] + upper * math.sin(a), shoulder[1] + upper * math.cos(a))
    return elbow, (elbow[0] + fore * math.sin(b), elbow[1] + fore * math.cos(b))


def blend(a: Pose, b: Pose, t: float) -> Pose:
    """``a`` melting into ``b``: hands travel in arcs, and what is not a number switches halfway."""
    if t >= 1.0:
        return b
    if t <= 0.0:
        return a
    values: dict[str, object] = {}
    for item in fields(Pose):
        if item.name in ("hand_l", "hand_r"):
            along = swing_l if item.name == "hand_l" else swing_r
            values[item.name] = along(getattr(a, item.name), getattr(b, item.name), t)
            continue
        if item.name in ("elbow_l", "elbow_r"):  # a free elbow has no place of its own to come from
            plant = item.name.replace("elbow", "plant")
            if not getattr(a, plant) or not getattr(b, plant):
                values[item.name] = getattr(a if getattr(a, plant) else b, item.name)
                continue
        x, y = getattr(a, item.name), getattr(b, item.name)
        if isinstance(x, tuple):
            values[item.name] = (lerp(x[0], y[0], t), lerp(x[1], y[1], t))
        elif isinstance(x, float) and isinstance(y, float):
            values[item.name] = lerp(x, y, t)
        else:
            values[item.name] = y if t >= 0.35 else x
    return Pose(**values)  # type: ignore[arg-type]


# ----- the animations: seconds since it began (and distance walked) -> pose -----------------


def _breathing(t: float, period: float = 3.4) -> dict[str, object]:
    breath = wave(t, period)
    return {"breathe": breath, "head": (0.0, 0.7 * wave(t, period, -0.12))}


def _idle(t: float, walked: float) -> Pose:
    b = wave(t, 3.4)
    lean = 0.7 * wave(t, 7.0)
    # Weight goes from foot to foot; a loose arm keeps hanging straight down, a little late.
    hang = (REST_L[0] - 0.8 * wave(t, 7.0, -0.06), REST_L[1] - 0.3 * b)
    return Pose(**_breathing(t), hand_l=hang, lean=lean)  # type: ignore[arg-type]


def _idle_no_lute(t: float, walked: float) -> Pose:
    hang = (REST_R[0] - 0.8 * wave(t, 7.0, -0.06), REST_R[1] - 0.3 * wave(t, 3.4))
    return replace(_idle(t, walked), lute=False, hand_r=hang)


def _thinking(t: float, walked: float) -> Pose:
    # A hand on the chin, eyes wandering up, one foot tapping.
    tap = max(0.0, wave(t, 0.62)) if (t % 3.2) < 1.9 else 0.0
    side = smooth((wave(t, 5.0) + 1) / 2) * 2 - 1
    return replace(
        _idle(t, walked),
        hand_l=(14.5 + 0.5 * side, 31.4 + 0.4 * wave(t, 1.6)),
        wrist_l=20.0,
        tilt=1.6 * side,
        look=(1.6 * side, -1.0),
        brow=1.0,
        mouth="flat",
        foot_r=(0.8, 1.6 * tap),
    )


def _chord(t: float, length: float) -> float:
    """How far along the neck the left hand presses: it holds a chord, then slips to the next."""
    places = (8.8, 10.4, 7.8, 9.6)
    number = int(t / length)
    settle = smooth((t - number * length) / 0.13)
    return lerp(places[(number - 1) % 4] if number else places[0], places[number % 4], settle)


def _executing(t: float, walked: float) -> Pose:
    # Strumming and singing: the body keeps the beat.
    beat = 0.56
    # Down through the strings quickly, back up more gently, from the elbow.
    stroke = math.sin(math.tau * t / beat + 0.45 * math.sin(math.tau * t / beat))
    phrase = (t % 4.5) < 3.0
    angle = LUTE_ANGLE + 2.5 * wave(t, beat * 4)
    return Pose(
        breathe=0.5 * wave(t, beat * 2),
        lean=1.6 * wave(t, beat * 4),
        head=(0.6 * wave(t, beat * 4, -0.08), 0.9 * abs(wave(t, beat * 2))),
        tilt=1.4 * wave(t, beat * 4, -0.1),
        hand_l=(19.9 + 1.5 * stroke, 37.4 + 1.9 * stroke),
        wrist_l=18.0 * math.cos(math.tau * t / beat),
        hand_r=on_neck(_chord(t, beat * 2), angle),
        lute_angle=angle,
        foot_r=(0.0, 1.8 * max(0.0, wave(t, beat * 2))),
        lid=0.55 if phrase else 0.0,
        mouth="smile",
        open=(0.45 + 0.4 * wave(t, 0.47)) if phrase else 0.0,
        brow=0.8 if phrase else 0.0,
    )


def _writing(t: float, walked: float) -> Pose:
    # Telling the answer: the mouth follows made-up syllables, a hand explains.
    talk = abs(math.sin(8.7 * t) * math.sin(5.1 * t + 1.0))
    pause = (t % 5.2) > 4.5
    gesture = wave(t, 1.7)
    return replace(
        _idle(t, walked),
        open=0.0 if pause else min(1.0, talk * 1.15),
        head=(0.5 * wave(t, 2.3), 0.6 * abs(wave(t, 1.15))),
        tilt=0.9 * wave(t, 3.1),
        # The forearm opens from the elbow, palm up, as if offering the words.
        hand_l=(3.9 - 1.6 * gesture, 36.4 - 2.2 * gesture),
        wrist_l=-14.0 * wave(t, 1.7, 0.12),
        palm_l="open",
        brow=0.9 if (t % 2.6) < 0.7 else 0.0,
        look=(0.7 * wave(t, 4.0), 0.0),
    )


def _typing(t: float, walked: float) -> Pose:
    # Bursts of typing with short pauses to read what is on the screen.
    typing = (t % 3.4) < 2.7
    a, b = (max(0.0, wave(t, 0.23)), max(0.0, wave(t, 0.23, 0.5))) if typing else (0.0, 0.0)
    return Pose(
        **_breathing(t, 2.8),  # type: ignore[arg-type]
        lean=2.2,
        turn=1.0,
        tilt=0.0 if typing else 1.4,
        # Hands stay over the keys; the fingers do the work.
        hand_l=(24.6 + 0.7 * wave(t, 1.1), 39.6 - 1.0 * a),
        hand_r=(32.6 + 0.7 * wave(t, 1.3), 37.6 - 1.0 * b),
        wrist_l=14.0 * a,
        wrist_r=-14.0 * b,
        look=(1.7, 0.8 if typing else 0.0),
        glasses=True,
        lute=False,
        brow=-0.6 if typing else 0.8,
        mouth="flat" if typing else "smile",
    )


def _coding(t: float, walked: float) -> Pose:
    return replace(_typing(t, walked), hand_l=(13.5, 38.5), hand_r=(22.5, 38.5), lean=0.0, turn=0.0, look=(0.0, 0.9))


def _listening(t: float, walked: float) -> Pose:
    # Leaning in, a hand cupped behind the ear.
    return replace(
        _idle(t, walked),
        lean=-1.6,
        tilt=-2.0 + 0.5 * wave(t, 2.4),
        hand_l=(5.6, 26.0 + 0.4 * wave(t, 1.2)),
        wrist_l=14.0,
        brow=1.4,
        look=(-0.6, -0.2),
    )


def _sleeping(t: float, walked: float) -> Pose:
    b = wave(t, 4.6)
    return Pose(
        breathe=b,
        crouch=1.0,
        lean=0.8 * wave(t, 9.2),
        head=(0.0, 2.6 + 1.1 * b),
        tilt=2.4 + 0.6 * b,
        lid=1.0,
        mouth="o",
        open=0.1 + 0.12 * (b + 1),
        hand_l=(8.4, 42.0),
        lute_angle=LUTE_ANGLE + 9,
    )


def _wave(t: float, walked: float) -> Pose:
    # A small dip first; the arm swings up; then only the forearm waves, the hand trailing it.
    raised = out_back((t - 0.07) / 0.3) if t > 0.07 else 0.0
    dip = math.sin(math.pi * min(1.0, t / 0.14)) if t < 0.14 else 0.0
    wag = max(0.0, t - 0.3)
    angle = math.radians(12.0 + 24.0 * wave(wag, 0.5))
    elbow = (5.0, 32.6)
    hand = (elbow[0] - FOREARM * math.sin(angle), elbow[1] - FOREARM * math.cos(angle))
    return replace(
        _idle(t, walked),
        eyes="happy",
        mouth="grin",
        crouch=0.8 * dip,
        lean=0.7 * raised,
        tilt=1.2 * wave(t, 1.0, -0.1),
        hand_l=swing_l((REST_L[0], REST_L[1] + 0.6 * dip), hand, raised),
        elbow_l=elbow,
        plant_l=smooth((t - 0.2) / 0.16),
        wrist_l=20.0 * wave(wag, 0.5, -0.2),
        palm_l="open",
    )


def _memory(t: float, walked: float) -> Pose:
    beat = max(0.0, wave(t, 0.8)) ** 3
    return Pose(
        breathe=beat,
        eyes="happy",
        mouth="grin",
        tilt=1.8 * wave(t, 2.4),
        lean=1.0 * wave(t, 2.4),
        hand_l=(16.0, 35.8 - 0.6 * beat),
        wrist_l=10.0,
        lute=True,
    )


def _searching(t: float, walked: float) -> Pose:
    # Scanning the horizon with a hand over the eyes.
    scan = smooth((wave(t, 3.6) + 1) / 2) * 2 - 1
    return Pose(
        breathe=wave(t, 2.6),
        lean=1.2 + 0.8 * scan,
        tilt=1.2 * scan,
        look=(1.8 * scan, -0.4),
        head=(0.0, 3.4),
        hand_l=(8.6, 21.4),
        wrist_l=54.0,
        brow=-0.5,
        mouth="flat",
        foot_l=(-0.8, 0.0),
        foot_r=(1.2, 0.0),
    )


def _hop(t: float, length: float, height: float) -> tuple[float, float]:
    """(y, crouch) of one jump: bend, fly, land softly."""
    bend = 0.18
    if t < bend * length:
        return 0.0, 3.0 * smooth(t / (bend * length))
    air = (t - bend * length) / (length * 0.64)
    if air < 1.0:
        return -height * 4 * air * (1 - air), 3.0 * max(0.0, 1 - air * 6)
    land = min(1.0, (t - 0.82 * length) / (0.18 * length))
    return 0.0, 2.6 * math.sin(math.pi * land)


def _jump(t: float, walked: float) -> Pose:
    y, crouch = _hop(min(t, 0.62), 0.62, 9.0)
    up = min(1.0, -y / 6)
    # The arm winds up behind him while he bends, throws him up, and floats down last.
    ready = swing_l(REST_L, (4.0, 41.0), math.sin(math.pi * min(1.0, t / 0.22)))
    arm_up = smooth((t - 0.1) / 0.17) * (1 - smooth((t - 0.42) / 0.36))
    return Pose(
        y=y,
        crouch=crouch,
        eyes="happy",
        mouth="grin",
        hand_l=swing_l(ready, (3.6, 23.5), arm_up),
        palm_l="open" if arm_up > 0.4 else "fist",
        foot_l=(-1.4 * up, 1.2 * up),
        foot_r=(1.4 * up, 0.6 * up),
    )


def _success(t: float, walked: float) -> Pose:
    after = blend(_jump(t, walked), _idle(t, walked), smooth((t - 0.6) / 0.3))
    return replace(after, eyes="happy", mouth="grin")


def _celebrate(t: float, walked: float) -> Pose:
    y, crouch = _hop(t % 0.66, 0.66, 10.0)
    side = wave(t, 1.32)
    # Arms pull in with the knees and shoot up with the jump.
    up = smooth(min(1.0, max(0.0, -y / 7)))
    return Pose(
        y=y,
        crouch=crouch,
        eyes="happy",
        mouth="grin",
        open=0.7,
        tilt=1.8 * side,
        hand_l=swing_l((4.6, 29.5), (4.0 + side, 22.0), up),
        hand_r=swing_r((31.4, 29.5), (32.0 + side, 22.0), up),
        wrist_l=-12.0 * side,
        wrist_r=-12.0 * side,
        palm_l="open",
        palm_r="open",
        foot_l=(-1.2, max(0.0, -y / 6)),
        foot_r=(1.2, max(0.0, -y / 8)),
        lute=False,
    )


def _error(t: float, walked: float) -> Pose:
    fade = max(0.25, 1 - t / 1.8)
    return Pose(
        lean=2.6 * fade * wave(t, 0.62),
        tilt=3.0 * fade * wave(t, 0.62, -0.15),
        head=(0.0, 1.0),
        crouch=1.0,
        eyes="dizzy",
        mouth="wobbly",
        # The free arm paddles for balance.
        hand_l=(2.6 + 1.2 * fade * wave(t, 0.62, 0.3), 37.0 + 3.0 * fade * wave(t, 0.62, 0.05)),
        palm_l="open",
    )


def _worried(t: float, walked: float) -> Pose:
    return Pose(
        **_breathing(t, 1.8),  # type: ignore[arg-type]
        lean=0.5 * wave(t, 0.5) * max(0.0, 1 - t),
        tilt=-1.6,
        look=(1.4, 0.9),
        brow=-1.4,
        mouth="sad",
        # Both hands on his cheeks.
        hand_l=(8.0, 30.2),
        hand_r=(28.0, 30.2),
        wrist_l=16.0,
        wrist_r=-16.0,
        lute=False,
    )


STRIDE = 7.5  # sprite pixels per step


def _step(walked: float, carrying: bool = False) -> dict[str, object]:
    """Legs, bounce and arm swing at ``walked`` pixels from the start: the feet never slip."""
    phase = math.pi * walked / STRIDE
    stride = math.sin(phase)
    # Each arm goes against the leg on its side, a touch late, bending as it comes forward.
    late = math.sin(phase - 0.3)
    elbow, hand = _hanging(SHOULDER_L, -15.0 - 19.0 * late, 16.0 - 12.0 * late)
    return {
        "foot_l": (STRIDE / 2 * stride, 2.4 * max(0.0, math.cos(phase))),
        "foot_r": (-STRIDE / 2 * stride, 2.4 * max(0.0, -math.cos(phase))),
        "y": -1.3 * abs(math.cos(phase)),
        "lean": 1.0,
        "head": (0.0, 0.7 * abs(math.sin(phase))),
        "hand_l": hand,
        "elbow_l": elbow,
        "plant_l": 1.0,
        "look": (1.2, 0.0),
    }


def _walk(t: float, walked: float) -> Pose:
    return Pose(**_step(walked))  # type: ignore[arg-type]


def _walk_no_lute(t: float, walked: float) -> Pose:
    late = math.sin(math.pi * walked / STRIDE - 0.3)
    elbow, hand = _hanging(SHOULDER_R, 11.0 + 17.0 * late, 16.0 + 12.0 * late)
    return replace(_walk(t, walked), lute=False, hand_r=hand, elbow_r=elbow, plant_r=1.0, far_r=True)


# Elbows at his sides, forearms coming in to hold something against the chest.
_HUGGING: dict[str, object] = {"elbow_l": (7.6, 38.2), "elbow_r": (28.4, 38.2), "plant_l": 1.0, "plant_r": 1.0}


def _carry(t: float, walked: float) -> Pose:
    return replace(_walk(t, walked), lute=False, item="carried", hand_l=(13.2, 39.6), hand_r=(24.4, 39.6), **_HUGGING)  # type: ignore[arg-type]


def _reading(t: float, walked: float) -> Pose:
    # The eyes run along the lines; every few seconds a page turns (item_angle 0..1).
    line = (t % 1.3) / 1.3
    turn = (t % 3.9) - 3.3
    leaf = math.sin(math.pi * min(1.0, turn / 0.6)) if turn > 0 else 0.0
    return Pose(
        **_breathing(t, 3.0),  # type: ignore[arg-type]
        tilt=0.6 * wave(t, 3.9),
        look=(lerp(-1.6, 1.6, line), 1.4),
        lid=0.25,
        mouth="flat" if turn < 0 else "smile",
        # He holds it by the edges; one hand lifts to turn the page and goes back.
        hand_l=(10.6, 38.8),
        hand_r=(25.4 - 6.0 * leaf, 38.8 - 3.0 * leaf),
        **_HUGGING,  # type: ignore[arg-type]
        lute=False,
        item="open_book",
        item_angle=max(0.0, turn / 0.6),
    )


def _present(t: float, walked: float) -> Pose:
    raised = out_back(t / 0.3)
    return Pose(
        **_breathing(t, 1.6),  # type: ignore[arg-type]
        eyes="happy",
        mouth="grin",
        open=0.4,
        tilt=-1.4,
        hand_r=swing_r((29.0, 39.0), (31.0, 25.0), raised),
        lute=False,
        item="book",
    )


def _reach(t: float, walked: float) -> Pose:
    # Bend a little, then stretch up on his toes; the fingers feel along the shelf.
    ready = math.sin(math.pi * min(1.0, t / 0.12)) if t < 0.12 else 0.0
    up = smooth((t - 0.06) / 0.26)
    return Pose(
        y=-2.4 * up,
        crouch=1.0 * ready,
        lean=0.8 * up,
        tilt=1.4 * up,
        look=(1.6, -1.4),
        hand_l=swing_l(REST_L, (5.4, 41.0), up),
        hand_r=swing_r(REST_R, (31.6 + 0.7 * wave(t, 0.5), 21.0), up),
        wrist_r=10.0 * wave(t, 0.5, 0.2),
        palm_r="open",
        lute=False,
        mouth="o",
        open=0.2,
    )


def _bow(t: float, walked: float) -> Pose:
    # The arm opens wide and then sweeps across the waist as he bends.
    down = smooth(t / 0.28) * (1 - smooth((t - 0.6) / 0.3))
    wide = swing_l(REST_L, (1.5, 33.0), math.sin(math.pi * min(1.0, t / 0.34)))
    return Pose(
        lean=1.6 * down,
        head=(1.6 * down, 6.5 * down),
        crouch=1.4 * down,
        tilt=2.6 * down,
        lid=1.0 if down > 0.45 else 0.0,
        mouth="grin",
        hand_l=swing_l(wide, (17.0, 38.0), smooth((t - 0.12) / 0.24) * (1 - smooth((t - 0.6) / 0.3))),
        foot_l=(-1.6 * down, 0.0),
    )


HAMMER_PERIOD = 0.62
HAMMER_HIT = 0.62  # fraction of the swing where the hammer meets the anvil


def _hammering(t: float, walked: float) -> Pose:
    # Slow lift, fast strike, a little recoil. The hammer's head trails the hand.
    def lifted(p: float) -> float:
        p %= 1.0
        if p < 0.48:
            return smooth(p / 0.48)
        fall = 1 - min(1.0, (p - 0.48) / (HAMMER_HIT - 0.48)) ** 2
        recoil = math.sin(math.pi * (p - HAMMER_HIT) / (1 - HAMMER_HIT)) if p > HAMMER_HIT else 0.0
        return max(fall, 0.16 * recoil)

    p = (t % HAMMER_PERIOD) / HAMMER_PERIOD
    up = lifted(p)
    late = lifted(p - 0.05) if p < HAMMER_HIT else up
    return Pose(
        lean=2.4 - 3.0 * up,
        head=(0.0, 1.0 - 1.4 * up),
        crouch=1.2 * (1 - up),
        hand_r=swing_r((35.0, 38.0), (31.5, 24.0), up),
        hand_l=(7.2, 40.6 + 0.6 * up),
        item="hammer",
        item_angle=lerp(10.0, -112.0, late),
        look=(1.7, 0.9),
        lid=0.7 if HAMMER_HIT - 0.04 < p < HAMMER_HIT + 0.12 else 0.0,
        brow=-0.8,
        mouth="flat",
        lute=False,
    )


def _sweeping(t: float, walked: float) -> Pose:
    s = wave(t, 0.95)
    return Pose(
        lean=1.6 * s,
        tilt=0.9 * wave(t, 0.95, -0.12),
        hand_l=(17.0 + 2.2 * s, 32.5),
        hand_r=(21.0 + 3.6 * s, 38.0),
        item="broom",
        item_angle=26.0 * s,
        look=(1.4 * s, 1.2),
        mouth="o",
        open=0.15,
        foot_l=(-1.0, 0.0),
        foot_r=(1.0, 0.8 * max(0.0, s)),
        lute=False,
    )


def _inspecting(t: float, walked: float) -> Pose:
    # Peering through a magnifying glass, going over every corner.
    scan = smooth((wave(t, 2.8) + 1) / 2) * 2 - 1
    return Pose(
        **_breathing(t, 2.4),  # type: ignore[arg-type]
        lean=1.4 * scan,
        tilt=1.0 * scan,
        hand_r=(26.5 + 0.8 * scan, 26.5 + 0.8 * wave(t, 1.4)),
        item="magnifier",
        look=(1.5 * scan, 0.5 + 0.6 * wave(t, 1.9)),
        brow=0.9,
        mouth="flat",
        lute=False,
    )


def _mixing(t: float, walked: float) -> Pose:
    # Watching the potion: up on his toes, hands together.
    bounce = abs(wave(t, 1.1))
    return Pose(
        y=-1.0 * bounce,
        lean=1.6,
        hand_l=(17.0, 36.0),
        hand_r=(21.0, 36.0),
        look=(1.8, 0.4 + 0.5 * wave(t, 1.7)),
        brow=1.3,
        mouth="o",
        open=0.12 + 0.12 * bounce,
        tilt=0.8 * wave(t, 2.2),
        lute=False,
    )


def _quill(t: float, walked: float) -> Pose:
    s = wave(t, 0.36)
    return Pose(
        **_breathing(t, 3.0),  # type: ignore[arg-type]
        lean=1.6,
        hand_r=(33.0 + 1.6 * s + 0.8 * wave(t, 2.4), 36.0 + 0.8 * wave(t, 0.18)),
        item="quill",
        item_angle=-20 + 8 * s,
        look=(1.8, 0.9),
        lute=False,
        mouth="flat",
        brow=-0.4,
    )


# ----- the 3D printing workshop -----------------------------------------------------------------


def _shaking(t: float, walked: float) -> Pose:
    # Resin settles: shake the bottle hard, then hold it up to the light.
    p = t % 3.2
    look = smooth((p - 2.1) / 0.25) * (1 - smooth((p - 2.95) / 0.25))
    s = wave(t, 0.24) * (1 - look)
    return Pose(
        **_breathing(t, 1.6),  # type: ignore[arg-type]
        lean=0.5 * s,
        tilt=-0.5 * s + 1.4 * look,
        hand_l=(12.4, 39.6 + 2.2 * s - 1.4 * look),
        hand_r=(24.2, 38.6 + 2.4 * s - 1.6 * look),
        item="bottle",
        item_angle=14.0 * wave(t, 0.24, -0.1) * (1 - look),
        look=(0.4, 0.9),
        lid=0.45 * (1 - look),
        brow=1.2 * look - 0.5,
        mouth="flat" if look < 0.5 else "smile",
        lute=False,
    )


WRENCH_PERIOD = 1.3
WRENCH_BOLT: Point = (40.5, 37.0)


def _wrench(t: float, walked: float) -> Pose:
    # A ratchet: a slow, heavy pull down and a quick way back.
    p = (t % WRENCH_PERIOD) / WRENCH_PERIOD
    pull = smooth(p / 0.62) if p < 0.62 else 1 - smooth((p - 0.62) / 0.38)
    effort = math.sin(math.pi * min(1.0, p / 0.62))
    angle = lerp(34.0, -30.0, pull)
    a = math.radians(angle)
    return Pose(
        lean=2.0 + 0.9 * effort,
        crouch=1.4 * effort,
        head=(0.0, 0.8 * effort),
        hand_l=(8.0, 40.6),
        hand_r=(WRENCH_BOLT[0] - 9.0 * math.cos(a), WRENCH_BOLT[1] - 9.0 * math.sin(a)),
        item="wrench",
        item_angle=angle,
        look=(1.8, 0.7),
        lid=0.35 * effort,
        brow=-1.0 * effort,
        mouth="flat",
        foot_l=(-1.0, 0.0),
        lute=False,
    )


PAINT_LOOP = 5.2


def _painting(t: float, walked: float) -> Pose:
    # Small strokes on the miniature, a trip to the paint pot, and a look from further away.
    p = t % PAINT_LOOP
    dip = smooth((p - 2.4) / 0.35) * (1 - smooth((p - 3.0) / 0.4))
    far = smooth((p - 4.2) / 0.25) * (1 - smooth((p - 4.9) / 0.25))
    stroke = 1 - max(dip, far)
    return Pose(
        breathe=wave(t, 3.2),
        head=(0.0, 1.0 * stroke + 0.5 * wave(t, 3.2, -0.12)),
        tilt=0.8 * wave(t, 4.1) - 1.6 * far,
        # The piece is held up on its cork, beside his face.
        hand_l=(7.6 - 0.8 * far, 36.8 - 0.8 * far),
        hand_r=swing_r(
            (16.0 + 0.9 * wave(t, 0.52) * stroke + 3.0 * far, 33.0 + 1.5 * wave(t, 0.26) * stroke), (33.4, 38.4), dip
        ),
        item="brush",
        item_angle=lerp(200.0 + 8.0 * wave(t, 0.52), 80.0, dip),
        work=min(1.0, (t % (PAINT_LOOP * 3)) / (PAINT_LOOP * 2.6)),
        look=(lerp(-1.6, 1.8, dip), 1.0 - 0.5 * far),
        glasses=True,
        brow=-0.5 * stroke + 1.2 * far,
        mouth="smile" if far > 0.5 else "flat",
        lute=False,
    )


def _sanding(t: float, walked: float) -> Pose:
    # Quick strokes back and forth, then blow the dust away.
    p = t % 3.6
    blow = smooth((p - 2.6) / 0.2) * (1 - smooth((p - 3.3) / 0.2))
    s = wave(t, 0.34) * (1 - blow)
    return Pose(
        lean=0.5 * s,
        head=(0.0, 0.8 + 0.8 * blow),
        hand_l=(7.6 - 0.3 * s, 36.8 - 1.2 * blow),
        hand_r=(16.4 + 1.6 * s + 3.0 * blow, 32.8 - 1.8 * s),
        wrist_r=10.0 * s,
        item="sander",
        work=1.0,
        look=(-1.6, 0.9),
        lid=0.2,
        brow=-0.6,
        mouth="o" if blow > 0.4 else "flat",
        open=0.25 * blow,
        lute=False,
    )


PACK_LOOP = 2.8


def _packing(t: float, walked: float) -> Pose:
    # One long pull of tape across the lid, a pat on the box, and again.
    p = (t % PACK_LOOP) / PACK_LOOP
    pull = smooth(p / 0.5) if p < 0.5 else 1 - smooth((p - 0.72) / 0.28)
    pat = max(0.0, wave(t, 0.28)) if 0.5 < p < 0.72 else 0.0
    return Pose(
        **_breathing(t, 2.6),  # type: ignore[arg-type]
        lean=1.4 + 1.2 * pull,
        turn=1.0,
        hand_l=(25.0, 38.6 - 1.8 * pat),
        hand_r=(lerp(28.6, 35.0, pull), 35.4),
        item="tape",
        look=(1.7, 0.9),
        brow=-0.3 if p < 0.5 else 0.7,
        mouth="flat" if p < 0.5 else "smile",
        lute=False,
    )


def _carry_box(t: float, walked: float) -> Pose:
    return replace(_carry(t, walked), item="box", hand_l=(11.4, 40.4), hand_r=(25.4, 40.4))


CATCH_AT = 0.6  # seconds into "catch" when the paper reaches his hands
THROW_AT = 0.36  # and into "hang" when it leaves them


def _catch(t: float, walked: float) -> Pose:
    # Eyes on the paper coming down, arms up, on his toes; then it goes to his chest.
    up = smooth(t / 0.26) * (1 - smooth((t - CATCH_AT) / 0.28))
    ready = 0.8 * wave(t, 0.5) * up  # he steps from side to side under it
    given = max(0.0, 1 - abs(t - CATCH_AT - 0.06) / 0.12)
    return Pose(
        y=-1.8 * up,
        crouch=1.8 * given,
        lean=ready,
        head=(0.0, -0.8 * up + 1.2 * given),
        hand_l=swing_l((13.2, 39.6), (7.6 + ready, 21.6), up),
        hand_r=swing_r((24.4, 39.6), (28.4 + ready, 21.6), up),
        palm_l="open" if t < CATCH_AT else "fist",
        palm_r="open" if t < CATCH_AT else "fist",
        look=(0.4 * ready, -1.6 * up),
        brow=1.2 * up,
        mouth="o" if t < CATCH_AT else "grin",
        open=0.2 if t < CATCH_AT else 0.0,
        item="ticket" if t >= CATCH_AT else None,
        lute=False,
    )


def _carry_ticket(t: float, walked: float) -> Pose:
    return replace(_carry(t, walked), item="ticket", mouth="grin")


def _hang(t: float, walked: float) -> Pose:
    # Bend with it in his hands, jump, let go at the top, land and look at it.
    y, crouch = _hop(min(t, 0.62), 0.62, 8.0)
    up = smooth((t - 0.13) / 0.23) * (1 - smooth((t - 0.5) / 0.32))
    return Pose(
        y=y,
        crouch=crouch,
        hand_l=swing_l((13.2, 39.6), (9.0, 21.4), up),
        hand_r=swing_r((24.4, 39.6), (27.0, 21.4), up),
        palm_l="open" if t > THROW_AT else "fist",
        palm_r="open" if t > THROW_AT else "fist",
        look=(0.0, -1.4 if t > 0.12 else 0.0),
        brow=0.9,
        mouth="grin",
        item="ticket" if t < THROW_AT else None,
        item_angle=up,
        foot_l=(-1.0, max(0.0, -y / 6)),
        foot_r=(1.0, max(0.0, -y / 9)),
        lute=False,
    )


# Small things he does when nobody asks for anything (name, seconds).
FIDGETS: tuple[tuple[str, float], ...] = (("strum", 2.3), ("hat", 1.5), ("stretch", 2.0), ("look", 1.9), ("tap", 2.0))


def _strum(t: float, walked: float) -> Pose:
    amount = smooth(t / 0.25) * (1 - smooth((t - 1.9) / 0.35))
    return blend(_idle(t, walked), replace(_executing(t, walked), lid=0.0, open=0.0), amount)


def _hat(t: float, walked: float) -> Pose:
    amount = smooth(t / 0.3) * (1 - smooth((t - 1.1) / 0.35))
    fix = 0.9 * wave(t, 0.3) * amount
    base = _idle(t, walked)
    return replace(
        base,
        head=(0.0, 2.6 * amount),
        hand_l=swing_l(base.hand_l, (7.0 + fix, 21.4), amount),
        wrist_l=24.0 * amount,
        tilt=-1.6 * amount + fix,
        look=(-0.8 * amount, -1.2 * amount),
        brow=amount,
    )


def _stretch(t: float, walked: float) -> Pose:
    amount = smooth(t / 0.55) * (1 - smooth((t - 1.4) / 0.5))
    return replace(
        _idle(t, walked),
        y=-1.2 * amount,
        hand_l=swing_l(REST_L, (4.6 + 0.6 * wave(t, 0.9), 21.6), amount),
        palm_l="open" if amount > 0.5 else "fist",
        lid=amount,
        mouth="o",
        open=0.75 * amount,
        head=(0.0, -0.8 * amount),
        tilt=-1.2 * amount,
    )


def _look(t: float, walked: float) -> Pose:
    side = -smooth(t / 0.2) if t < 0.9 else lerp(-1.0, 1.0, smooth((t - 0.9) / 0.25))
    amount = 1 - smooth((t - 1.6) / 0.3)
    return replace(_idle(t, walked), look=(2.0 * side * amount, 0.0), tilt=1.0 * side * amount)


def _tap(t: float, walked: float) -> Pose:
    amount = smooth(t / 0.2) * (1 - smooth((t - 1.7) / 0.3))
    tap = abs(wave(t, 0.7)) * amount
    return replace(
        _idle(t, walked), foot_r=(0.8 * amount, 1.8 * tap), head=(0.0, 0.9 * tap), tilt=amount * wave(t, 1.4)
    )


ANIMATIONS: dict[str, Callable[[float, float], Pose]] = {
    "idle": _idle,
    "idle_no_lute": _idle_no_lute,
    "thinking": _thinking,
    "executing": _executing,
    "writing": _writing,
    "coding": _coding,
    "typing": _typing,
    "listening": _listening,
    "sleeping": _sleeping,
    "wave": _wave,
    "memory": _memory,
    "searching": _searching,
    "success": _success,
    "celebrate": _celebrate,
    "error": _error,
    "worried": _worried,
    "jump": _jump,
    "walk": _walk,
    "walk_no_lute": _walk_no_lute,
    "carry": _carry,
    "reading": _reading,
    "present": _present,
    "reach": _reach,
    "bow": _bow,
    "hammering": _hammering,
    "sweeping": _sweeping,
    "inspecting": _inspecting,
    "mixing": _mixing,
    "quill": _quill,
    "shaking": _shaking,
    "wrench": _wrench,
    "painting": _painting,
    "sanding": _sanding,
    "packing": _packing,
    "carry_box": _carry_box,
    "catch": _catch,
    "carry_ticket": _carry_ticket,
    "hang": _hang,
    "strum": _strum,
    "hat": _hat,
    "stretch": _stretch,
    "look": _look,
    "tap": _tap,
}

# Animations whose eyes are free to follow the mouse.
_FREE_EYES = {"idle", "idle_no_lute", "writing", "listening", "strum", "tap", "wave", "coding"}


def pose_at(name: str, seconds: float, walked: float = 0.0) -> Pose:
    """The pose of animation ``name`` ``seconds`` after it began (unknown names rest)."""
    return ANIMATIONS.get(name, _idle)(max(0.0, seconds), walked)


# ----- what makes him look alive -------------------------------------------------------------


class Spring:
    """A value that chases a target and overshoots a little, like cloth or a feather."""

    def __init__(self, stiffness: float, damping: float) -> None:
        self.stiffness, self.damping = stiffness, damping
        self.value = 0.0
        self.speed = 0.0

    def step(self, target: float, seconds: float) -> float:
        left = min(seconds, 0.25)
        while left > 1e-6:  # small steps: a long pause must not make it explode
            dt = min(left, 0.012)
            self.speed += (self.stiffness * (target - self.value) - self.damping * self.speed) * dt
            self.value += self.speed * dt
            left -= dt
        return self.value


class BardAnimator:
    """Plays animations over real time and returns the pose to draw."""

    BLINK_S = 0.17

    def __init__(self, seed: int | None = None, reduce_motion: bool = False) -> None:
        self.reduce_motion = reduce_motion
        self.fidgets = True
        self.name = "idle"
        self.elapsed = 0.0  # seconds in the current animation
        self.pose = pose_at("idle", 0.0)
        self._from = self.pose
        self._random = random.Random(seed)
        self._feather = Spring(130.0, 7.0)
        self._cape = Spring(70.0, 7.5)
        self._look_x, self._look_y = Spring(260.0, 30.0), Spring(260.0, 30.0)
        self._gaze: Point | None = None
        self._next_blink = self._random.uniform(1.0, 3.0)
        self._blinking = 0.0
        self._fidget: tuple[str, float] | None = None
        self._next_fidget = self._random.uniform(6.0, 12.0)
        self._clock = 0.0
        self._last = (0.0, 0.0)  # where the head was, for the springs

    def play(self, name: str) -> None:
        if name == self.name or name not in ANIMATIONS:
            return
        self._from = self.pose
        self.name = name
        self.elapsed = 0.0
        self._fidget = None
        self._next_fidget = self._random.uniform(6.0, 12.0)

    def look_at(self, gaze: Point | None) -> None:
        """Where the mouse is, from his eyes (-1..1 each way), or None to look ahead."""
        self._gaze = gaze

    @property
    def shown(self) -> str:
        """The animation on screen (an idle fidget included)."""
        return self._fidget[0] if self._fidget else self.name

    def step(self, seconds: float, walked: float = 0.0, moving: float = 0.0) -> Pose:
        """Advance real time; ``moving`` is his speed across the stage (pixels per second)."""
        self._clock += seconds
        self.elapsed += seconds
        if self.reduce_motion:
            self.pose = replace(pose_at(self.name, self._still_time(), walked), feather=0.0, cape=0.0)
            return self.pose
        target = self._target(walked, seconds)
        target = self._with_eyes(target, seconds)
        target = blend(self._from, target, smooth(self.elapsed * 1000.0 / BLEND_MS))
        # The feather and the cape trail behind whatever the head and the body do.
        head = (target.lean + target.head[0] + target.tilt, target.y + target.head[1])
        dt = max(seconds, 1e-3)
        push_x = (head[0] - self._last[0]) / dt + moving
        push_y = (head[1] - self._last[1]) / dt
        self._last = head
        breeze = 0.5 * wave(self._clock, 4.3) + 0.3 * wave(self._clock, 2.9)
        feather = self._feather.step(max(-5.0, min(5.0, -0.10 * push_x + 0.03 * push_y)) + breeze, seconds)
        cape = self._cape.step(max(-5.0, min(5.0, -0.09 * push_x)) + 0.4 * breeze, seconds)
        self.pose = replace(target, feather=feather, cape=cape)
        return self.pose

    def _still_time(self) -> float:
        """With "Reduzir movimento": one telling instant of the animation, held still."""
        return {"wave": 0.35, "present": 0.4, "reach": 0.3, "bow": 0.45, "typing": 0.05}.get(self.name, 0.0)

    def _target(self, walked: float, seconds: float) -> Pose:
        if self.name == "idle" and self.fidgets:
            if self._fidget is not None:
                name, started = self._fidget
                length = dict(FIDGETS)[name]
                if self._clock - started < length:
                    return pose_at(name, self._clock - started)
                self._fidget = None
                self._from, self.elapsed = self.pose, 0.0
            elif self.elapsed > self._next_fidget:
                self._fidget = (self._random.choice(FIDGETS)[0], self._clock)
                self._next_fidget = self._random.uniform(7.0, 15.0)
                self._from, self.elapsed = self.pose, 0.0
        return pose_at(self.name, self.elapsed, walked)

    def _with_eyes(self, target: Pose, seconds: float) -> Pose:
        gaze = self._gaze if self.shown in _FREE_EYES and self._gaze is not None else None
        x = self._look_x.step((gaze[0] * 2.0) if gaze else 0.0, seconds)
        y = self._look_y.step((gaze[1] * 1.6) if gaze else 0.0, seconds)
        look = (max(-2.2, min(2.2, target.look[0] + x)), max(-1.6, min(1.8, target.look[1] + y)))
        self._next_blink -= seconds
        if self._next_blink <= 0:
            self._blinking = self.BLINK_S
            # Now and then he blinks twice in a row, as people do.
            self._next_blink = 0.28 if self._random.random() < 0.16 else self._random.uniform(2.0, 5.5)
        lid = target.lid
        if self._blinking > 0:
            self._blinking -= seconds
            closing = 1 - abs(2 * max(0.0, self._blinking) / self.BLINK_S - 1)
            lid = max(lid, min(1.0, closing * 1.6))
        return replace(target, look=look, lid=lid)
