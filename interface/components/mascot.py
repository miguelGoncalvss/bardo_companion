"""Bardo outside the stage: the animated mascot widget, his avatar and the window icon."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from core.states import BardoState
from interface.components import bard_art, bard_pose
from interface.components.particles import Effects
from interface.motion import reduced_motion

_STATE_TO_ANIMATION = {
    BardoState.IDLE: "idle",
    BardoState.THINKING: "thinking",
    BardoState.EXECUTING: "executing",
    BardoState.SUCCESS: "success",
    BardoState.ERROR: "error",
}
BODY_ROWS = 54  # feather to boots
_FULL_BOX = QRect(0, 0, bard_art.CANVAS_W, bard_art.FEET_ROW + 3)
# The head with a little room for the feather, the tilt and a jump.
_HEAD_BOX = bard_art.HEAD_BOX.adjusted(-2, -5, 2, 0)


def _dpr() -> float:
    app = QGuiApplication.instance()
    return app.devicePixelRatio() if isinstance(app, QGuiApplication) else 1.0


def mascot_pixmap(height: int = 40) -> QPixmap:
    """Bardo's face, ``height`` logical pixels tall (avatars)."""
    return bard_art.head_pixmap(height, _dpr())


def mascot_icon() -> QIcon:
    """Window/taskbar icon: his head at the sizes Windows asks for."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(bard_art.head_pixmap(size, square=True))
    return icon


class MascotWidget(QWidget):
    """Animated mascot reflecting Bardo's state (breathing, thinking, singing...).

    ``flash`` shows a short reaction (wave, jump, heart...) and then returns to whatever
    state it should be in; clicking the mascot makes him jump.
    """

    clicked = Signal()

    def __init__(self, height: int = 40, head_only: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._head_only = head_only
        self._box = _HEAD_BOX if head_only else _FULL_BOX
        scale = height / (bard_art.HEAD_BOX.height() if head_only else BODY_ROWS)
        # Close to a whole number of screen pixels: use it, the pixels stay perfectly even.
        device = scale * _dpr()
        if round(device) >= 1 and abs(device - round(device)) < 0.2:
            scale = round(device) / _dpr()
        self._scale = scale
        self.setFixedSize(math.ceil(self._box.width() * scale), math.ceil(self._box.height() * scale))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.animator = bard_pose.BardAnimator(reduce_motion=reduced_motion())
        self.effects = Effects()
        self._accessory: str | None = None
        self._restore: str | None = None  # animation to return to after a flash
        self._painted: object = None
        self._last_tick = 0.0
        self._mouse_at = QPoint()
        self._mouse_still = 0.0
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._end_flash)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    @property
    def animation(self) -> str:
        return self.animator.name

    def set_state(self, state: BardoState | str) -> None:
        name = _STATE_TO_ANIMATION.get(state, "idle") if isinstance(state, BardoState) else state
        if name not in bard_pose.ANIMATIONS:
            return
        if self._restore is not None:  # a reaction is playing: switch when it ends
            self._restore = name
            return
        self.animator.play(name)

    def flash(self, animation: str, duration_ms: int = 1500) -> None:
        """Play a short reaction, then go back to the current state."""
        if animation not in bard_pose.ANIMATIONS:
            return
        if self._restore is None:
            self._restore = self.animator.name
        self.animator.play(animation)
        self._flash_timer.start(duration_ms)

    def _end_flash(self) -> None:
        target, self._restore = self._restore or "idle", None
        self.animator.play(target)

    def set_accessory(self, accessory: str | None) -> None:
        """Topic accessory (sunglasses, chef hat, headphones, grad cap) or None."""
        if accessory != self._accessory:
            self._accessory = accessory
            self._painted = None
            self.update()

    def mousePressEvent(self, event) -> None:
        self.flash("jump", 700)
        self.clicked.emit()
        super().mousePressEvent(event)

    def showEvent(self, event) -> None:
        self.animator.reduce_motion = reduced_motion()
        self.effects.enabled = not self.animator.reduce_motion
        self._last_tick = time.perf_counter()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()  # out of sight, no work
        super().hideEvent(event)

    def _tick(self) -> None:
        now = time.perf_counter()
        seconds = min(0.1, now - self._last_tick)
        self._last_tick = now
        window = self.window()
        if window.isMinimized():
            return
        position = QCursor.pos()
        self._mouse_still = 0.0 if position != self._mouse_at else self._mouse_still + seconds
        self._mouse_at = position
        if self._mouse_still < 4.0 and window.isActiveWindow() and window.frameGeometry().contains(position):
            eyes = self.mapToGlobal(QPoint(self.width() // 2, self.height() // 2))
            dx, dy = position.x() - eyes.x(), position.y() - eyes.y()
            self.animator.look_at((max(-1.0, min(1.0, dx / 260.0)), max(-1.0, min(1.0, dy / 220.0))))
        else:
            self.animator.look_at(None)
        self.advance(seconds)
        name = self.animator.shown
        self._timer.setInterval(16 if self.effects.particles or name != "idle" else 33)

    def advance(self, seconds: float) -> None:
        pose = self.animator.step(seconds)
        self.effects.step(seconds)
        self.effects.follow(self.animator.shown, seconds, bard_art.ORIGIN_X, bard_art.FEET_ROW, up=-pose.y)
        look = (
            bard_art.pose_key(pose),
            tuple((p.kind, round(p.left * 2), round(p.y * 2), round(p.opacity * 8)) for p in self.effects.particles),
        )
        if look != self._painted:
            self._painted = look
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        k, box = self._scale, self._box
        accessory = self._accessory if self.animator.name not in ("coding", "typing") else None
        if not self._head_only:
            near = max(0.3, 1 + self.animator.pose.y / 24.0)
            width = 30 * near * k
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(Qt.GlobalColor.black)
            painter.setOpacity(0.3 * near)
            centre = (bard_art.ORIGIN_X + 18 - box.x()) * k
            painter.drawEllipse(
                round(centre - width / 2), round((bard_art.FEET_ROW - 1.2 - box.y()) * k), round(width), round(2.8 * k)
            )
            painter.setOpacity(1.0)
        image = bard_art.bard_image(self.animator.pose, accessory)
        bard_art.blit(painter, image, -box.x() * k, -box.y() * k, k)
        for particle in self.effects.particles:
            shape = bard_art.shape_image(particle.kind)
            painter.setOpacity(particle.opacity)
            x, y = particle.left - shape.width() / 2 - box.x(), particle.y - shape.height() / 2 - box.y()
            bard_art.blit(painter, shape, round(x * k), round(y * k), k)
        painter.end()
