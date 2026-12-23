"""Bardo's stage: a little scene beside the chat where the mascot acts out what he does.

Asked about code, he tosses his lute, opens a laptop, puts his glasses on and types;
asked about your documents, he walks to the bookshelf, reads and comes back with the
book. ``Performer`` is the pure choreography (steps over time, testable without Qt);
``BardAnimator`` moves his body, ``Effects`` the particles, and ``StageWidget`` draws it
all at the screen's own pace, resting when nothing changes.
"""

from __future__ import annotations

import math
import re
import time
from collections import deque
from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QLinearGradient, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from interface.components import bard_art, bard_pose
from interface.components.particles import SHAPES, Effects
from interface.components.stage_props import ART, prop_picture
from interface.styles.theme import PALETTE as THEME

# Stage size in stage units; one unit is two sprite pixels. The bard is 18 units wide and
# 24 tall; the shelf stands at the left.
UNIT = 2
STAGE_W = 44
STAGE_H = 33
FLOOR_Y = STAGE_H - 2  # the floor line; everything stands on it
COMPACT_X = 8  # without room for the shelf, the stage starts here
HOME_X = 14.0
SHELF_X = 0
BY_SHELF_X = 10.0  # where he stands to read in front of the books
LUTE_REST_X = 0.0  # where a tossed lute lands (in front of the shelf)
LAPTOP_X = 29.0  # close enough for both hands
PROP_SIDE_X = 32.0  # props that stand beside him (telescope, camera...)
WALK_SPEED = 27.0  # stage units per second, at full stride
WALK_ACCELERATION = 95.0


# ----- steps ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Anim:
    """Play ``name`` for ``ms`` milliseconds."""

    name: str
    ms: int


@dataclass(frozen=True)
class Hold:
    """Play ``name`` until the scene is released (e.g. until the answer arrives)."""

    name: str


@dataclass(frozen=True)
class Walk:
    """Walk to ``x`` (stage pixels)."""

    x: float


@dataclass(frozen=True)
class Face:
    direction: int  # 1 = right, -1 = left


@dataclass(frozen=True)
class Lute:
    held: bool


@dataclass(frozen=True)
class Put:
    """Show prop ``sprite`` at ``x`` (standing on the floor), named ``name``."""

    name: str
    sprite: str
    x: float
    lift: int = 0  # pixels above the floor


@dataclass(frozen=True)
class Remove:
    name: str


@dataclass(frozen=True)
class Toss:
    """Throw prop ``name`` in an arc from ``x0`` to ``x1``, spinning."""

    name: str
    sprite: str
    x0: float
    x1: float
    ms: int = 520
    height: int = 9


@dataclass(frozen=True)
class Set:
    """Change how he goes on: ``load`` (what he walks with) or ``hurry`` (times his pace)."""

    name: str
    value: str | float | None


Step = Anim | Hold | Walk | Face | Lute | Put | Remove | Toss | Set


@dataclass
class Scene:
    name: str
    enter: list[Step]
    exit: list[Step] = field(default_factory=list)


@dataclass
class Prop:
    sprite: str
    x: float
    y_lift: float = 0.0
    since: float = 0.0  # ms on stage (for animated props)
    angle: float = 0.0  # degrees (the lute, spinning through the air)
    gone: float = 0.0  # ms since it was put away


LUTE_LYING = -16.0  # how the lute rests on the floor
LUTE_HELD_X = HOME_X + 12


def _go_home() -> list[Step]:
    return [Walk(HOME_X), Face(1)]


def _lute_away() -> list[Step]:
    """Both hands free: the lute flies to its corner."""
    return [Lute(False), Toss("lute", "lute", LUTE_HELD_X, LUTE_REST_X + 6, ms=430, height=8)]


def _lute_back() -> list[Step]:
    """...and comes flying back when he is done."""
    return [Toss("lute", "lute", LUTE_REST_X + 6, LUTE_HELD_X, ms=430, height=9), Remove("lute"), Lute(True)]


def scene(name: str) -> Scene:
    """The scripted scenes, by name."""
    if name == "code":
        return Scene(
            name,
            enter=[
                Face(1),
                Lute(False),
                Toss("lute", "lute", LUTE_HELD_X, LUTE_REST_X),
                Anim("idle_no_lute", 260),
                Put("laptop", "laptop", LAPTOP_X),
                Hold("typing"),
            ],
            exit=[
                Remove("laptop"),
                Walk(LUTE_REST_X + 2),
                Anim("reach", 300),
                Remove("lute"),
                Lute(True),
                *_go_home(),
                Anim("bow", 700),
            ],
        )
    if name == "library":
        return Scene(
            name,
            enter=[
                Lute(False),
                Put("lute", "lute", HOME_X + 2),
                Walk(BY_SHELF_X),
                Face(-1),
                Anim("reach", 450),
                Face(1),
                Hold("reading"),
            ],
            exit=[
                Walk(HOME_X - 2),
                Face(1),
                Anim("present", 900),
                Remove("lute"),
                Lute(True),
                Walk(HOME_X),
            ],
        )
    # A prop beside him and what he does with it, lute in hand...
    with_lute = {
        "telescope": ("telescope", "searching"),
        "hourglass": ("hourglass", "thinking"),
        "camera": ("camera", "searching"),
        "print": ("printer", "searching"),
        "polish": ("frame", "executing"),
        "memory": ("chest", "memory"),
    }
    if name in with_lute:
        sprite, pose = with_lute[name]
        exit_steps: list[Step] = [Remove(name)]
        if name == "camera":
            exit_steps = [Put("flash", "flash", PROP_SIDE_X + 2, 10), Anim("success", 260)]
            exit_steps += [Remove("flash"), Remove(name)]
        if name in ("polish", "memory"):
            exit_steps = [Put("heart", "heart", PROP_SIDE_X + 4, 13), Anim("success", 700)]
            exit_steps += [Remove("heart"), Remove(name)]
        return Scene(name, enter=[Face(1), Put(name, sprite, PROP_SIDE_X), Hold(pose)], exit=exit_steps)
    # ...or with both hands busy.
    hands_free = {
        "quill": ("scroll", "quill"),
        "forge": ("anvil", "hammering"),
        "tests": ("flask", "mixing"),
        "inspect": ("papers", "inspecting"),
        "tidy": ("boxes", "sweeping"),
    }
    if name in hands_free:
        sprite, pose = hands_free[name]
        return Scene(
            name,
            enter=[Face(1), *_lute_away(), Put(name, sprite, PROP_SIDE_X), Hold(pose)],
            exit=[Remove(name), Anim("idle_no_lute", 120), *_lute_back()],
        )
    if name == "rocket":
        enter: list[Step] = [Face(1), Put(name, "rocket", PROP_SIDE_X + 3), Anim("listening", 900), Remove(name)]
        return Scene(name, enter=[*enter, Anim("searching", 800)])
    if name == "celebrate":
        return Scene(name, enter=[*_lute_away(), Anim("celebrate", 1980), *_lute_back()])
    if name == "worried":
        return Scene(name, enter=[*_lute_away(), Anim("worried", 1700), *_lute_back()])
    if name == "wave":
        return Scene(name, enter=[Anim("wave", 1900)])
    if name == "bow":
        return Scene(name, enter=[Anim("bow", 900)])
    if name == "error":
        return Scene(name, enter=[Anim("error", 1400)])
    if name == "jump":
        return Scene(name, enter=[Anim("jump", 640)])
    if name == "dizzy":
        return Scene(name, enter=[Anim("error", 1500)])
    raise KeyError(name)


# ----- what to play ------------------------------------------------------------------------

_CODE_HINTS = re.compile(
    r"```|\b(c[óo]dig\w*|program\w*|python|java(script)?|typescript|c\+\+|c#|rust|golang|kotlin|php|sql|html|css|"
    r"fun[cç][aã]o|fun[cç][oõ]es|classe|m[ée]todo|vari[áa]vel|compil\w*|debug\w*|depur\w*|bug|traceback|"
    r"stack ?trace|script|algoritmo|refator\w*|api|regex|git|docker|pyside|qt|framework|biblioteca|"
    r"code|coding|function|class|method|variable|compile\w*)\b",
    re.IGNORECASE,
)

TOOL_SCENES = {
    # Reading what is yours
    "search_knowledge": "library",
    "list_knowledge_documents": "library",
    "search_conversations": "library",
    "read_file": "library",
    # Looking for files
    "search_files": "inspect",
    "list_project_files": "inspect",
    "read_project_file": "inspect",
    "search_project": "inspect",
    "get_system_info": "inspect",
    "list_processes": "inspect",
    # Building
    "create_project_folder": "forge",
    "write_project_file": "forge",
    "edit_project_file": "forge",
    "run_project_tests": "tests",
    # Tidying up
    "analyze_storage": "tidy",
    "plan_folder_organization": "tidy",
    "organize_folder": "tidy",
    "undo_folder_organization": "tidy",
    # The world outside
    "web_search": "telescope",
    "read_web_page": "telescope",
    "open_application": "rocket",
    # Time and notes
    "set_reminder": "hourglass",
    "list_reminders": "hourglass",
    "cancel_reminder": "hourglass",
    "notebook_list": "hourglass",
    "notebook_add": "quill",
    "notebook_done": "quill",
    "save_note": "quill",
    "read_clipboard": "quill",
    "clipboard_history": "quill",
    # The workshop
    "print_quote": "print",
    "print_jobs": "print",
    "print_job_add": "print",
    "print_job_move": "print",
    # Images
    "capture_screen": "camera",
    "read_screen_text": "camera",
    "clean_image_metadata": "polish",
}


def scene_for_request(text: str) -> str | None:
    """The scene a new message starts ("code" for programming questions)."""
    return "code" if _CODE_HINTS.search(text) else None


def scene_for_tool(tool_name: str) -> str | None:
    return TOOL_SCENES.get(tool_name)


def leaving_ms(sprite: str) -> float:
    return 900.0 if sprite == "rocket" else 220.0


def _hand_height(air: float, catching: bool) -> float:
    """The lute leaves from (or arrives at) his hands, not the floor."""
    return 3.0 * (air if catching else 1 - air)


# ----- the performer -------------------------------------------------------------------------


class Performer:
    """Runs scenes step by step; the widget reads its state to draw a frame."""

    def __init__(self, reduce_motion: bool = False) -> None:
        self.reduce_motion = reduce_motion
        self.x = HOME_X
        self.facing = 1
        self.lute = True
        self.animation = "idle"
        self.anim_started = 0.0  # ms clock when the current animation began
        self.props: dict[str, Prop] = {}
        self.base = "idle"  # what he does when no scene is running
        self.scene: Scene | None = None
        self.holding = False
        self.clock = 0.0
        self.speed = 0.0  # stage units per second, signed
        self.walked = 0.0  # sprite pixels since this walk began (his steps follow it)
        self.leaving: list[Prop] = []  # props fading out
        self.landed: list[float] = []  # where something touched the floor (for the dust)
        self.load: str | None = None  # how he walks while he carries something
        self.hurry = 1.0  # times his usual pace
        self._queue: deque[Step] = deque()
        self._step_left = 0.0
        self._toss: tuple[Toss, float] | None = None

    # -- control --------------------------------------------------------------------

    def play(self, scene_: Scene) -> None:
        """Start a scene; one still on stage first puts its props away."""
        pending: list[Step] = []
        if self.scene is not None and self.scene.name == scene_.name and self.holding:
            return  # already doing it
        if self.scene is not None and (self.holding or self._queue):
            entering = any(isinstance(step, Hold) for step in self._queue)
            if self.holding or entering:
                # Skip the waiting part and put this scene's props away first.
                pending = [step for step in self._queue if not isinstance(step, Hold)]
                pending += self.scene.exit
            else:
                pending = list(self._queue)  # already putting things away: let it finish
        if self._toss is not None:  # land a lute still in the air
            toss, _ = self._toss
            prop = self.props[toss.name]
            prop.x, prop.y_lift, prop.angle = toss.x1, 0.0, LUTE_LYING
            self._toss = None
        self._queue = deque([*pending, *scene_.enter])
        self.scene = scene_
        self.holding = False
        self._step_left = 0.0
        self._start_next()

    def release(self) -> None:
        """End the held part of the scene (the answer is here): play its exit."""
        if self.scene is None:
            return
        if self.holding:
            self.holding = False
            self._queue.extend(self.scene.exit)
            self._start_next()
        elif any(isinstance(step, Hold) for step in self._queue):
            # Released before reaching the waiting part: skip it, then put things away.
            self._queue = deque(step for step in self._queue if not isinstance(step, Hold))
            self._queue.extend(self.scene.exit)

    def drop_everything(self) -> None:
        """Forget what was coming: the next scene starts now."""
        self._queue.clear()
        self.scene, self.holding, self._toss = None, False, None
        self._step_left = self.speed = 0.0
        self.load, self.hurry = None, 1.0

    def set_base(self, animation: str) -> None:
        self.base = animation
        if self.idle:
            self._set_animation(self._resting())

    @property
    def idle(self) -> bool:
        return not self._queue and not self.holding and self._step_left <= 0 and self._toss is None

    @property
    def busy_scene(self) -> str | None:
        return self.scene.name if self.scene is not None and (self.holding or self._queue) else None

    # -- time -------------------------------------------------------------------------

    def tick(self, ms: float) -> None:
        self.clock += ms
        for prop in self.props.values():
            prop.since += ms
        for prop in self.leaving:
            prop.since += ms
            prop.gone += ms
        self.leaving = [prop for prop in self.leaving if prop.gone < leaving_ms(prop.sprite)]
        if self._toss is not None:
            toss, elapsed = self._toss
            elapsed += ms
            t = min(1.0, elapsed / toss.ms)
            prop = self.props[toss.name]
            # The way back ends in his hands; the way out ends with a small bounce.
            catching = toss.x1 >= HOME_X
            flight = 1.0 if catching else 0.82
            air = min(1.0, t / flight)
            prop.x = toss.x0 + (toss.x1 - toss.x0) * (air * 0.93 + t * 0.07)
            prop.y_lift = toss.height * math.sin(math.pi * air) + _hand_height(air, catching)
            if air >= 1.0 and not catching:
                prop.y_lift = 1.2 * math.sin(math.pi * (t - flight) / (1 - flight))
            spin = bard_pose.LUTE_ANGLE - 360.0
            start, end = (LUTE_LYING, spin) if catching else (bard_pose.LUTE_ANGLE, LUTE_LYING - 360.0)
            prop.angle = start + (end - start) * air
            self._toss = None if t >= 1.0 else (toss, elapsed)
            if self._toss is None:
                prop.y_lift = 0
                prop.angle = LUTE_LYING
                if not catching:
                    self.landed.append(prop.x + 6)
                self._start_next()
            return
        current = self._queue[0] if self._queue else None
        if isinstance(current, Walk):
            seconds = ms / 1000.0
            distance = current.x - self.x
            # Speed up, then slow down in time to stop right there.
            push = WALK_ACCELERATION * self.hurry * self.hurry
            pace = min(abs(self.speed) + push * seconds, WALK_SPEED * self.hurry)
            pace = max(4.0, min(pace, math.sqrt(2 * push * abs(distance))))
            step = pace * seconds
            if abs(distance) <= step:
                self.walked += abs(distance) * UNIT
                self.x = current.x
                self.speed = 0.0
                self._queue.popleft()
                self._start_next()
            else:
                self.speed = math.copysign(pace, distance)
                self.walked += step * UNIT
                self.x += math.copysign(step, distance)
            return
        if self._step_left > 0:
            self._step_left -= ms
            if self._step_left <= 0:
                self._queue.popleft()
                self._start_next()

    def _resting(self) -> str:
        if self.lute:
            return self.base
        return "idle_no_lute"

    def _set_animation(self, name: str) -> None:
        if name != self.animation:
            self.animation = name
            self.anim_started = self.clock
            self.walked = 0.0

    def _start_next(self) -> None:
        """Run instant steps until one that takes time (or the queue ends)."""
        while self._queue:
            step = self._queue[0]
            if isinstance(step, Anim):
                self._set_animation(step.name)
                self._step_left = 0.0 if self.reduce_motion and step.name in ("reach",) else float(step.ms)
                if self._step_left > 0:
                    return
                self._queue.popleft()
            elif isinstance(step, Hold):
                self._queue.popleft()
                self._set_animation(step.name)
                self.holding = True
                return
            elif isinstance(step, Walk):
                if self.reduce_motion or abs(step.x - self.x) < 0.01:
                    self.x = step.x
                    self._queue.popleft()
                    continue
                self.facing = 1 if step.x > self.x else -1
                if self.load is not None:
                    walk = self.load
                elif self.lute:
                    walk = "walk"
                elif self.scene is not None and self.scene.name == "library" and self._carrying_book():
                    walk = "carry"
                else:
                    walk = "walk_no_lute"
                self._set_animation(walk)
                return
            elif isinstance(step, Set):
                setattr(self, step.name, step.value)
                self._queue.popleft()
            elif isinstance(step, Face):
                self.facing = step.direction
                self._queue.popleft()
            elif isinstance(step, Lute):
                self.lute = step.held
                self._queue.popleft()
                if self.animation in ("idle", "idle_no_lute", self.base):
                    self._set_animation(self._resting())
            elif isinstance(step, Put):
                self.props[step.name] = Prop(step.sprite, step.x, float(step.lift), angle=LUTE_LYING)
                self._queue.popleft()
            elif isinstance(step, Remove):
                removed = self.props.pop(step.name, None)
                if removed is not None and step.name != "lute" and not self.reduce_motion:
                    self.leaving.append(removed)
                self._queue.popleft()
            elif isinstance(step, Toss):
                self._queue.popleft()
                self.props[step.name] = Prop(step.sprite, step.x0, angle=LUTE_LYING)
                if self.reduce_motion:
                    self.props[step.name].x = step.x1
                    continue
                self._toss = (step, 0.0)
                return
        self._step_left = 0.0
        if not self.holding:
            self._set_animation(self._resting())

    def _carrying_book(self) -> bool:
        """Walking back from the shelf (after reading) he carries the book."""
        return self.animation in ("reading", "carry")


# ----- the widget ------------------------------------------------------------------------------

ENTER_MS = 320.0  # a prop drops in, bounces once and settles


def drop_in(since: float) -> tuple[float, float]:
    """(height above the floor in sprite pixels, opacity) of a prop ``since`` ms after it came."""
    t = min(1.0, since / ENTER_MS)
    if t >= 1.0:
        return 0.0, 1.0
    height = 15.0 * (1 - (t / 0.62) ** 2) if t < 0.62 else 2.2 * math.sin(math.pi * (t - 0.62) / 0.38)
    return height, min(1.0, t / 0.3)


class StageWidget(QWidget):
    """Draws the performer; the chat page cues it as things happen."""

    clicked = Signal()
    files_dropped = Signal(list)  # local paths dropped on the stage (to clean their metadata)
    BUSY_MS = 16  # about 60 pictures a second while something happens...
    CALM_MS = 33  # ...30 while he just breathes...
    SLEEP_MS = 66  # ...and 15 while he sleeps
    SLEEP_AFTER_MS = 120_000
    FADE_MS = 160.0

    def __init__(self, parent: QWidget | None = None, reduce_motion: bool = False) -> None:
        super().__init__(parent)
        self.performer = Performer(reduce_motion=reduce_motion)
        self.animator = bard_pose.BardAnimator(reduce_motion=reduce_motion)
        self.effects = Effects()
        self.effects.enabled = not reduce_motion
        self.scale = 3
        self.compact = False
        self._accessory: str | None = None
        self._clicks: list[float] = []
        self._idle_ms = 0.0
        self._painted: tuple[object, ...] | None = None
        self._last_tick = 0.0
        self._presence = 1.0  # opacity: he steps in and out of view softly
        self._leaving = False
        self._mouse_at = QPoint()
        self._mouse_still = 0.0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(self.CALM_MS)
        self._timer.timeout.connect(self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(True)
        self.set_scale(3)

    # -- cues from the chat ---------------------------------------------------------------

    def request_started(self, text: str) -> None:
        name = scene_for_request(text)
        if name:
            self._play(name)
        self.performer.set_base("thinking")

    def tool_started(self, tool_name: str) -> None:
        name = scene_for_tool(tool_name)
        if name:
            self._play(name)
        else:
            self.performer.set_base("executing")

    def answer_started(self) -> None:
        """The reply began streaming: the bookshelf trip ends; code keeps typing."""
        if self.performer.busy_scene not in ("code",):
            self.performer.release()
        self.performer.set_base("writing")

    def tests_finished(self, passed: bool) -> None:
        """The project's tests ran: a party, or a puff of smoke from the flask."""
        flask = self.performer.props.get("tests")
        if not passed and flask is not None:
            self.effects.smoke(flask.x * UNIT + 9, FLOOR_Y * UNIT - 26)
        self._play("celebrate" if passed else "worried")

    def finished(self, success: bool = True, celebrate: bool = True) -> None:
        self.performer.release()
        self.performer.set_base("idle")
        if not success:
            self._play("error")
        elif celebrate:
            self._after_scene("bow")

    def memory_saved(self) -> None:
        """Reply done and something was remembered: a heart over the chest instead of a bow."""
        self.performer.release()
        self.performer.set_base("idle")
        self._play("memory")
        QTimer.singleShot(1400, self.performer.release)

    def flash_scene(self, name: str, hold_ms: int = 900) -> None:
        """Play a scene that is over on its own (e.g. images cleaned right away)."""
        self._play(name)
        if self.performer.holding or self.performer.busy_scene:
            QTimer.singleShot(hold_ms, self.performer.release)

    def set_listening(self, listening: bool) -> None:
        if self.performer.idle:
            self.performer.set_base("listening" if listening else "idle")
        self._idle_ms = 0

    def set_accessory(self, accessory: str | None) -> None:
        self._accessory = accessory
        self._painted = None
        self.update()

    def set_reduce_motion(self, reduce: bool) -> None:
        self.performer.reduce_motion = reduce
        self.animator.reduce_motion = reduce
        self.effects.enabled = not reduce
        if reduce:
            self.effects.clear()

    # -- geometry ------------------------------------------------------------------------------

    @staticmethod
    def size_for(scale: int, compact: bool) -> tuple[int, int]:
        return (STAGE_W - (COMPACT_X if compact else 0)) * scale, STAGE_H * scale

    def set_scale(self, scale: int, compact: bool = False) -> None:
        """``scale`` screen pixels per stage unit; ``compact`` leaves the bookshelf out."""
        self.scale = max(1, scale)
        self.compact = compact
        self.setFixedSize(*self.size_for(self.scale, compact))
        self._painted = None
        self.update()

    def step_in(self) -> None:
        """Come into view (softly, unless motion is reduced)."""
        self._leaving = False
        if self.isHidden():
            self._presence = 1.0 if self.animator.reduce_motion else 0.0
            self.show()

    def step_out(self) -> None:
        if self.isHidden():
            return
        if self.animator.reduce_motion or not self.isVisible():
            self.hide()
        else:
            self._leaving = True

    def showEvent(self, event) -> None:
        self._last_tick = time.perf_counter()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    # -- internals ------------------------------------------------------------------------------

    def _play(self, name: str) -> None:
        self._idle_ms = 0
        if self.performer.base == "sleeping":
            self.performer.set_base("idle")
        self.performer.play(scene(name))
        self.update()

    def _after_scene(self, name: str) -> None:
        """Queue a short scene to run once the current one is put away."""

        def run() -> None:
            if self.performer.idle:
                self.performer.play(scene(name))
            else:
                QTimer.singleShot(200, run)

        QTimer.singleShot(0, run)

    def _tick(self) -> None:
        now = time.perf_counter()
        elapsed = min(0.1, now - self._last_tick)  # after a hiccup: go on, do not jump ahead
        self._last_tick = now
        if self.window().isMinimized():
            return
        self.advance(elapsed)
        busy = not self.performer.idle or bool(self.effects.particles) or self._presence < 1 or self._leaving
        calm = self.SLEEP_MS if self.performer.base == "sleeping" else self.CALM_MS
        wanted = self.BUSY_MS if busy or self.performer.base not in ("idle", "sleeping") else calm
        if wanted != self._timer.interval():
            self._timer.setInterval(wanted)

    def advance(self, seconds: float) -> None:
        """Move everything on by ``seconds`` and repaint if something looks different."""
        p, before = self.performer, self.performer.x
        p.tick(seconds * 1000.0)
        if p.idle and p.base == "idle":
            self._idle_ms += seconds * 1000.0
            if self._idle_ms >= self.SLEEP_AFTER_MS:
                p.set_base("sleeping")
        self._follow_mouse(seconds)
        self.animator.play(p.animation)
        moving = (p.x - before) * UNIT / max(seconds, 1e-3) * p.facing
        pose = self.animator.step(seconds, p.walked, moving)
        feet = FLOOR_Y * UNIT
        self.effects.step(seconds)
        prop = next(iter(p.props.values()), None) if p.holding else None
        held = p.props.get(p.scene.name) if p.scene is not None else None
        anchor = held or prop
        self.effects.follow(
            self.animator.shown, seconds, p.x * UNIT, feet, p.facing, p.walked, up=-pose.y,
            prop_x=anchor.x * UNIT if anchor is not None else None,
        )  # fmt: skip
        for gone in p.leaving:
            if gone.sprite == "rocket" and gone.gone <= seconds * 1000.0:  # lift-off
                self.effects.smoke(gone.x * UNIT + 8, feet - 3, 9)
        while p.landed:
            self.effects.dust(p.landed.pop() * UNIT, feet, 3)
        if self._leaving:
            self._presence -= seconds * 1000.0 / self.FADE_MS
            if self._presence <= 0:
                self._leaving = False
                self._presence = 0.0
                self.hide()
        elif self._presence < 1:
            self._presence = min(1.0, self._presence + seconds * 1000.0 / self.FADE_MS)
        look = self._look()
        if look != self._painted:
            self._painted = look
            self.update()

    def _look(self) -> tuple[object, ...]:
        """Everything that shows; the same value means the same picture."""
        p = self.performer
        props = tuple(
            (
                q.sprite,
                round(q.x * 4),
                round(q.y_lift * 4),
                round(q.angle),
                self._frame_of(q),
                min(q.since, ENTER_MS),
                q.gone,
            )
            for q in (*p.props.values(), *p.leaving)
        )
        shelf = 0 if self.compact else self._shelf_frame()
        floating = tuple(
            (q.kind, round(q.left * 2), round(q.y * 2), round(q.opacity * 8)) for q in self.effects.particles
        )
        return (
            bard_art.pose_key(self.animator.pose), round(p.x * UNIT * 2), p.facing, props, shelf, floating,
            round(self._presence * 16),
        )  # fmt: skip

    def _shelf_frame(self) -> int:
        return 0 if self.performer.reduce_motion else int(self.performer.clock / 1000.0 * ART["shelf"].fps)

    def _frame_of(self, prop: Prop) -> int:
        art = ART.get(prop.sprite)
        return int(prop.since / 1000.0 * art.fps) if art is not None and not self.performer.reduce_motion else 0

    def _follow_mouse(self, seconds: float) -> None:
        """His eyes follow the mouse while it moves over the window."""
        position = QCursor.pos()
        self._mouse_still = 0.0 if position != self._mouse_at else self._mouse_still + seconds
        self._mouse_at = position
        window = self.window()
        if self._mouse_still > 4.0 or not window.isActiveWindow() or not window.frameGeometry().contains(position):
            self.animator.look_at(None)
            return
        eyes = self.mapToGlobal(self._bard_rect().center())
        dx, dy = position.x() - eyes.x(), position.y() - (eyes.y() - 6 * self.scale)
        self.animator.look_at(
            (max(-1.0, min(1.0, dx / 260.0)) * self.performer.facing, max(-1.0, min(1.0, dy / 220.0)))
        )

    def _bard_rect(self) -> QRect:
        s = self.scale
        left = self.performer.x - (COMPACT_X if self.compact else 0)
        height = bard_pose.FEET_Y // UNIT + 2
        return QRect(int(left * s), (FLOOR_Y - height) * s, bard_pose.WIDTH // UNIT * s, height * s)

    # -- drop files on him to clean their metadata ------------------------------------------

    @staticmethod
    def _droppable(event) -> list[str]:
        from tools.image_metadata import SUPPORTED_SUFFIXES

        mime = event.mimeData()
        paths = [url.toLocalFile() for url in mime.urls()] if mime.hasUrls() else []
        return [p for p in paths if p and p.lower().endswith(tuple(SUPPORTED_SUFFIXES))]

    def dragEnterEvent(self, event) -> None:
        if self._droppable(event):
            event.acceptProposedAction()
            self._before_drag = self.performer.base
            self.performer.set_base("listening")  # he looks at what you are bringing
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.performer.set_base(getattr(self, "_before_drag", "idle"))

    def dropEvent(self, event) -> None:
        paths = self._droppable(event)
        self.performer.set_base(getattr(self, "_before_drag", "idle"))
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self._bard_rect().contains(event.position().toPoint()):
            return super().mousePressEvent(event)
        now = time.monotonic()
        self._clicks = [t for t in self._clicks if now - t < 1.2] + [now]
        self.clicked.emit()
        if self.performer.idle:
            self.performer.play(scene("dizzy" if len(self._clicks) >= 3 else "jump"))
            if len(self._clicks) >= 3:
                self._clicks.clear()
        self._idle_ms = 0
        if self.performer.base == "sleeping":
            self.performer.set_base("idle")

    # -- painting --------------------------------------------------------------------------------

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        self.draw(painter)
        painter.end()

    def draw(self, painter: QPainter) -> None:
        """Paint the scene; positions are sprite pixels, ``k`` screen pixels each."""
        k = self.scale / UNIT
        left = COMPACT_X * UNIT if self.compact else 0
        floor = FLOOR_Y * UNIT
        p, pose = self.performer, self.animator.pose

        def put(image: QImage, x: float, y: float, opacity: float = 1.0) -> None:
            painter.setOpacity(max(0.0, min(1.0, opacity * self._presence)))
            bard_art.blit(painter, image, round((x - left) * k), round(y * k), k)

        self._draw_floor(painter, floor * k)
        if not self.compact:
            shelf = prop_picture("shelf", self._shelf_frame() / ART["shelf"].fps)
            put(shelf, SHELF_X * UNIT, floor - shelf.height() + 1)
        for prop in (*p.leaving, *p.props.values()):
            if prop.sprite == "lute":
                self._shadow(painter, (prop.x + 6) * UNIT - left, floor, 22, prop.y_lift * UNIT, k)
                image = bard_art.lute_image(round(prop.angle / 6) * 6 % 360)
                centre = floor - 7 - prop.y_lift * UNIT
                put(image, (prop.x + 6) * UNIT - image.width() / 2, centre - image.height() / 2)
                continue
            if prop.sprite in SHAPES:  # a heart, a flash: they just float
                pop = bard_pose.out_back(prop.since / 180.0)
                image = bard_art.rows_image(SHAPES[prop.sprite], outline=True)
                fade = 1 - prop.gone / leaving_ms(prop.sprite)
                put(image, prop.x * UNIT, floor - image.height() - (prop.y_lift + 3 * pop) * UNIT + 6, min(pop, fade))
                continue
            height, opacity = (0.0, 1.0) if p.reduce_motion else drop_in(prop.since)
            image = prop_picture(prop.sprite, self._frame_of(prop) / (ART[prop.sprite].fps or 1.0))
            if prop.gone:
                t = prop.gone / leaving_ms(prop.sprite)
                height, opacity = (90.0 * t * t, 1 - t**4) if prop.sprite == "rocket" else (3.0 * t, 1 - t)
            else:
                self._shadow(painter, prop.x * UNIT + image.width() / 2 - left, floor, image.width(), height, k)
            put(image, prop.x * UNIT, floor - image.height() + 1 - height, opacity)
        x = p.x * UNIT
        self._shadow(painter, x + 18 + pose.lean * 0.4 - left, floor, 30, -pose.y, k)
        bard = bard_art.bard_image(pose, self._accessory if p.animation != "typing" else None)
        if p.facing < 0:
            bard = bard_art.mirrored(bard)
            put(bard, x - (bard_art.CANVAS_W - bard_art.ORIGIN_X - bard_pose.WIDTH), floor - bard_art.FEET_ROW)
        else:
            put(bard, x - bard_art.ORIGIN_X, floor - bard_art.FEET_ROW)
        if self.animator.shown == "error":
            self._draw_stars(put, x + 18 + pose.lean, floor - 47)
        for particle in self.effects.particles:
            image = bard_art.shape_image(particle.kind)
            put(image, particle.left - image.width() / 2, particle.y - image.height() / 2, particle.opacity)
        painter.setOpacity(1.0)

    def _draw_floor(self, painter: QPainter, y: float) -> None:
        """A soft line that fades at both ends."""
        line = QLinearGradient(0, 0, self.width(), 0)
        edge = QColor(THEME["border_strong"] if "border_strong" in THEME else THEME["border"])
        clear = QColor(edge)
        clear.setAlpha(0)
        for stop, tone in ((0.0, clear), (0.14, edge), (0.86, edge), (1.0, clear)):
            line.setColorAt(stop, tone)
        painter.setOpacity(self._presence)
        painter.fillRect(QRectF(0, round(y), self.width(), max(1, self.scale // 2)), line)

    def _shadow(self, painter: QPainter, centre: float, floor: float, width: float, height: float, k: float) -> None:
        """The higher something is, the smaller and lighter its shadow."""
        near = max(0.25, 1 - max(0.0, height) / 26.0)
        w = width * near * k
        painter.setOpacity(0.34 * near * self._presence)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#000000"))
        painter.drawEllipse(QRectF(centre * k - w / 2, floor * k - 1.1 * k, w, 2.8 * k))

    def _draw_stars(self, put, x: float, y: float) -> None:
        """Dizzy: three stars circling his head (those behind it are fainter)."""
        turn = self.animator.elapsed * 5.2
        for i in range(3):
            a = turn + i * math.tau / 3
            image = bard_art.shape_image("star")
            put(image, x + 17 * math.cos(a) - 3, y + 3.5 * math.sin(a), 1.0 if math.sin(a) > -0.2 else 0.45)
