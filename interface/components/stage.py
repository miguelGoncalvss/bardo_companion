"""Bardo's stage: a little scene beside the chat where the mascot acts out what he does.

Asked about code, he tosses his lute, opens a laptop, puts his glasses on and types;
asked about your documents, he walks to the bookshelf, reads and comes back with the
book. ``Performer`` is the pure choreography (steps over time, testable without Qt);
``StageWidget`` draws it with crisp pixels.
"""

from __future__ import annotations

import math
import re
import time
from collections import deque
from dataclasses import dataclass, field

from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from interface.components import mascot_sprites, stage_sprites
from interface.styles.theme import PALETTE as THEME

# Stage size in sprite pixels. The bard is 18 x 20; the shelf stands at the left.
STAGE_W = 44
STAGE_H = 24
FLOOR_Y = STAGE_H - 1  # row of the floor line; everything stands on it
HOME_X = 14.0
SHELF_X = 0
BY_SHELF_X = 10.0  # where he stands to read in front of the books
LUTE_REST_X = 0.0  # where a tossed lute lands (in front of the shelf)
LAPTOP_X = 32.0
PROP_SIDE_X = 32.0  # props that stand beside him (telescope, camera...)
WALK_SPEED = 22.0  # stage pixels per second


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
    """Throw prop ``name`` in an arc from ``x0`` to ``x1``."""

    name: str
    sprite: str
    x0: float
    x1: float
    ms: int = 520
    height: int = 9


Step = Anim | Hold | Walk | Face | Lute | Put | Remove | Toss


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


def _go_home() -> list[Step]:
    return [Walk(HOME_X), Face(1)]


def scene(name: str) -> Scene:
    """The scripted scenes, by name."""
    if name == "code":
        return Scene(
            name,
            enter=[
                Face(1),
                Lute(False),
                Toss("lute", "lute", HOME_X + 4, LUTE_REST_X),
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
    props = {
        "telescope": ("telescope", "searching"),
        "hourglass": ("hourglass", "thinking"),
        "quill": ("scroll", "writing"),
        "camera": ("camera", "searching"),
        "polish": ("frame", "executing"),
        "memory": ("chest", "memory"),
    }
    if name in props:
        sprite, pose = props[name]
        exit_steps: list[Step] = [Remove(name)]
        if name == "camera":
            exit_steps = [Put("flash", "flash", PROP_SIDE_X + 2, 10), Anim("success", 200)]
            exit_steps += [Remove("flash"), Remove(name)]
        if name in ("polish", "memory"):
            exit_steps = [Put("heart", "heart", PROP_SIDE_X + 2, 11), Anim("success", 700)]
            exit_steps += [Remove("heart"), Remove(name)]
        return Scene(name, enter=[Face(1), Put(name, sprite, PROP_SIDE_X), Hold(pose)], exit=exit_steps)
    if name == "bow":
        return Scene(name, enter=[Anim("bow", 900)])
    if name == "error":
        return Scene(name, enter=[Anim("error", 1400)])
    if name == "jump":
        return Scene(name, enter=[Anim("jump", 450)])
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
    "search_knowledge": "library",
    "list_knowledge_documents": "library",
    "search_conversations": "library",
    "read_file": "library",
    "web_search": "telescope",
    "set_reminder": "hourglass",
    "list_reminders": "hourglass",
    "cancel_reminder": "hourglass",
    "save_note": "quill",
    "capture_screen": "camera",
    "clean_image_metadata": "polish",
}


def scene_for_request(text: str) -> str | None:
    """The scene a new message starts ("code" for programming questions)."""
    return "code" if _CODE_HINTS.search(text) else None


def scene_for_tool(tool_name: str) -> str | None:
    return TOOL_SCENES.get(tool_name)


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
            self.props[toss.name].x, self.props[toss.name].y_lift = toss.x1, 0.0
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
        if self._toss is not None:
            toss, elapsed = self._toss
            elapsed += ms
            t = min(1.0, elapsed / toss.ms)
            prop = self.props[toss.name]
            prop.x = toss.x0 + (toss.x1 - toss.x0) * t
            prop.y_lift = toss.height * math.sin(math.pi * t)
            self._toss = None if t >= 1.0 else (toss, elapsed)
            if self._toss is None:
                prop.y_lift = 0
                self._start_next()
            return
        current = self._queue[0] if self._queue else None
        if isinstance(current, Walk):
            step = WALK_SPEED * ms / 1000.0
            distance = current.x - self.x
            if abs(distance) <= step:
                self.x = current.x
                self._queue.popleft()
                self._start_next()
            else:
                self.x += step if distance > 0 else -step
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
                if self.lute:
                    walk = "walk"
                elif self.scene is not None and self.scene.name == "library" and self._carrying_book():
                    walk = "carry"
                else:
                    walk = "walk_no_lute"
                self._set_animation(walk)
                return
            elif isinstance(step, Face):
                self.facing = step.direction
                self._queue.popleft()
            elif isinstance(step, Lute):
                self.lute = step.held
                self._queue.popleft()
                if self.animation in ("idle", "idle_no_lute", self.base):
                    self._set_animation(self._resting())
            elif isinstance(step, Put):
                self.props[step.name] = Prop(step.sprite, step.x, float(step.lift))
                self._queue.popleft()
            elif isinstance(step, Remove):
                self.props.pop(step.name, None)
                self._queue.popleft()
            elif isinstance(step, Toss):
                self._queue.popleft()
                self.props[step.name] = Prop(step.sprite, step.x0)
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


class StageWidget(QWidget):
    """Draws the performer; the chat page cues it as things happen."""

    clicked = Signal()
    files_dropped = Signal(list)  # local paths dropped on the stage (to clean their metadata)
    TICK_MS = 50
    SLEEP_AFTER_MS = 120_000

    def __init__(self, parent: QWidget | None = None, reduce_motion: bool = False) -> None:
        super().__init__(parent)
        self.performer = Performer(reduce_motion=reduce_motion)
        self.scale = 3
        self._accessory: str | None = None
        self._clicks: list[float] = []
        self._idle_ms = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.TICK_MS)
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
        QTimer.singleShot(900, self.performer.release)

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
        self.update()

    def set_reduce_motion(self, reduce: bool) -> None:
        self.performer.reduce_motion = reduce

    # -- geometry ------------------------------------------------------------------------------

    def set_scale(self, scale: int) -> None:
        self.scale = max(1, scale)
        self.setFixedSize(STAGE_W * self.scale, STAGE_H * self.scale)
        self.update()

    def showEvent(self, event) -> None:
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
        self.performer.tick(self.TICK_MS)
        if self.performer.idle and self.performer.base == "idle":
            self._idle_ms += self.TICK_MS
            if self._idle_ms >= self.SLEEP_AFTER_MS:
                self.performer.set_base("sleeping")
        self.update()

    def _mascot_rect(self) -> QRect:
        s = self.scale
        top = FLOOR_Y - mascot_sprites.HEIGHT
        return QRect(int(self.performer.x * s), top * s, mascot_sprites.WIDTH * s, mascot_sprites.HEIGHT * s)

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
        if not self._mascot_rect().contains(event.position().toPoint()):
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

    def current_rows(self) -> list[str]:
        p = self.performer
        frames = stage_sprites.all_frames().get(p.animation) or mascot_sprites.FRAMES["idle"]
        index = int((p.clock - p.anim_started) // stage_sprites.frame_ms(p.animation)) % len(frames)
        rows = mascot_sprites.with_accessory(frames[index], self._accessory if p.animation != "typing" else None)
        return stage_sprites.mirrored(rows) if p.facing < 0 else rows

    def _bob(self) -> int:
        p = self.performer
        if p.animation in ("walk", "walk_no_lute", "carry"):
            return -1 if int(p.clock // 160) % 2 else 0
        if p.animation == "jump":
            elapsed = p.clock - p.anim_started
            return -round(4 * math.sin(math.pi * min(1.0, elapsed / 450)))
        return 0

    def paintEvent(self, _event: QPaintEvent) -> None:
        s = self.scale
        painter = QPainter(self)
        colors = {key: QColor(value) for key, value in stage_sprites.PALETTE.items()}

        def draw(rows: list[str], x: float, top: float) -> None:
            ox, oy = round(x * s), round(top * s)
            for y, row in enumerate(rows):
                for col, char in enumerate(row):
                    if char != ".":
                        painter.fillRect(ox + col * s, oy + y * s, s, s, colors[char])

        # Floor: a soft line the scene stands on.
        floor = QColor(THEME["border"])
        painter.fillRect(0, FLOOR_Y * s, STAGE_W * s, max(1, s // 2), floor)
        shelf = stage_sprites.PROPS["shelf"][0]
        draw(shelf, SHELF_X, FLOOR_Y - len(shelf))
        for prop in self.performer.props.values():
            frames = stage_sprites.PROPS[prop.sprite]
            rows = frames[int(prop.since // 300) % len(frames)]
            draw(rows, prop.x, FLOOR_Y - len(rows) - prop.y_lift)
        draw(self.current_rows(), self.performer.x, FLOOR_Y - mascot_sprites.HEIGHT + self._bob())
        painter.end()
