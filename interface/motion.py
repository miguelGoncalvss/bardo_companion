"""Short, calm transitions (durations from the design tokens) that respect "Reduzir movimento".

Motion is off when the user turns on Configurações › Aparência › Reduzir movimento, or
when Windows' own animation setting is off (Acessibilidade › Efeitos visuais).
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QVariantAnimation,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget
from shiboken6 import getCppPointer, isValid

from interface.styles.tokens import MOTION_MS

_reduce_by_user = False


def set_reduce_motion(reduce: bool) -> None:
    global _reduce_by_user
    _reduce_by_user = reduce


def _windows_animations_off() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        enabled = ctypes.c_int(1)  # Windows writes a 4-byte BOOL here
        SPI_GETCLIENTAREAANIMATION = 0x1042
        if ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0):
            return enabled.value == 0
    except Exception:
        return False
    return False


def reduced_motion() -> bool:
    return _reduce_by_user or _windows_animations_off()


# Running animations, by what they do and which object they move. They are kept here, in
# Python, and never in a Qt property: a property holds a bare pointer, and reading it after
# Qt deleted the animation (DeleteWhenStopped) takes the whole program down.
_running: dict[tuple[str, int], QVariantAnimation] = {}


def _current(kind: str, target: QObject) -> QVariantAnimation | None:
    """The animation of ``kind`` still moving ``target``, if any."""
    key = (kind, getCppPointer(target)[0])
    animation = _running.get(key)
    if animation is None:
        return None
    if isValid(animation) and animation.state() == QAbstractAnimation.State.Running:
        return animation
    del _running[key]
    return None


def _start(kind: str, target: QObject, animation: QVariantAnimation) -> None:
    """Run ``animation`` (a child of ``target`` or its widget) and remember it until it ends."""
    key = (kind, getCppPointer(target)[0])
    _running[key] = animation

    def forget() -> None:
        if _running.get(key) is animation:
            del _running[key]

    animation.finished.connect(forget)
    animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)


def slide_in(widget: QWidget, distance: int, duration: int | None = None) -> None:
    """Slide ``widget`` in from the left by ``distance`` px (drawers)."""
    if reduced_motion():
        return
    end = widget.pos()
    animation = QPropertyAnimation(widget, b"pos", widget)
    animation.setDuration(duration or MOTION_MS["panel"])
    animation.setStartValue(QPoint(end.x() - distance, end.y()))
    animation.setEndValue(end)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    _start("slide_in", widget, animation)


def fade_in(widget: QWidget, duration: int | None = None) -> None:
    """Fade ``widget`` from transparent to opaque (pages, toasts, new messages)."""
    if reduced_motion() or widget.graphicsEffect() is not None:
        return
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration or MOTION_MS["page"])
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def clear() -> None:
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)  # type: ignore[arg-type]

    animation.finished.connect(clear)
    _start("fade_in", widget, animation)


def animate_width(
    widget: QWidget,
    end: int,
    *,
    content_width: int | None = None,
    duration: int | None = None,
    on_done: Callable[[], None] | None = None,
) -> None:
    """Slide ``widget``'s edge to ``end`` px wide, smoothly.

    While it moves, the widget's layout is frozen at ``content_width`` (default: the wider
    of the two widths), so buttons and text stay put and the moving edge clips them —
    nothing gets squeezed mid-way. Layouts around it (e.g. the chat) follow every frame.
    A new call on the same widget takes over from where the running one is.
    """
    running = _current("width", widget)
    if running is not None:
        if running.endValue() == end:
            return  # already heading there
        running.stop()
    start = widget.width() if widget.isVisible() else widget.minimumWidth()
    layout = widget.layout()

    def finish() -> None:
        widget.setFixedWidth(end)
        if layout is not None:
            layout.setEnabled(True)
            layout.invalidate()
            layout.activate()
        if on_done is not None:
            on_done()

    if reduced_motion() or start == end or duration == 0:
        finish()
        return
    if layout is not None:
        layout.setEnabled(True)
        layout.setGeometry(QRect(0, 0, content_width or max(start, end), widget.height()))
        layout.setEnabled(False)
    animation = QVariantAnimation(widget)
    animation.setDuration(duration or MOTION_MS["slide"])
    animation.setStartValue(start)
    animation.setEndValue(end)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.valueChanged.connect(lambda value: widget.setFixedWidth(int(value)))
    animation.finished.connect(finish)
    _start("width", widget, animation)


def slide_out(widget: QWidget, distance: int, on_done: Callable[[], None] | None = None) -> None:
    """Slide ``widget`` out to the left by ``distance`` px, then hide it (drawers)."""
    if reduced_motion() or not widget.isVisible():
        widget.hide()
        if on_done is not None:
            on_done()
        return
    start = widget.pos()
    animation = QPropertyAnimation(widget, b"pos", widget)
    animation.setDuration(MOTION_MS["panel"])
    animation.setStartValue(start)
    animation.setEndValue(QPoint(start.x() - distance, start.y()))
    animation.setEasingCurve(QEasingCurve.Type.InCubic)

    def done() -> None:
        widget.hide()
        widget.move(start)
        if on_done is not None:
            on_done()

    animation.finished.connect(done)
    _start("slide_out", widget, animation)


def fade_to(effect: QGraphicsOpacityEffect, value: float, duration: int | None = None) -> None:
    """Animate an existing opacity effect to ``value`` (hover reveals)."""
    running = _current("fade_to", effect)
    if running is not None:
        if running.endValue() == value:
            return
        running.stop()
    if reduced_motion() or abs(effect.opacity() - value) < 0.01:
        effect.setOpacity(value)
        return
    animation = QPropertyAnimation(effect, b"opacity", effect)
    animation.setDuration(duration or MOTION_MS["hover"])
    animation.setStartValue(effect.opacity())
    animation.setEndValue(value)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    _start("fade_to", effect, animation)


def fade_out(widget: QWidget, duration: int | None = None) -> None:
    """Fade ``widget`` out, then hide it."""
    if reduced_motion() or not widget.isVisible() or widget.graphicsEffect() is not None:
        widget.hide()
        return
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration or MOTION_MS["panel"])
    animation.setStartValue(1.0)
    animation.setEndValue(0.0)
    animation.setEasingCurve(QEasingCurve.Type.InCubic)

    def done() -> None:
        widget.hide()
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)  # type: ignore[arg-type]

    animation.finished.connect(done)
    _start("fade_out", widget, animation)


def smooth_scroll(bar, value: int, duration: int | None = None) -> None:
    """Glide a scroll bar to ``value``; a new target retargets the running glide."""
    running = _current("scroll", bar)
    if reduced_motion():
        bar.setValue(value)
        return
    if running is not None:
        running.setEndValue(value)
        return
    animation = QVariantAnimation(bar)
    animation.setDuration(duration or MOTION_MS["panel"])
    animation.setStartValue(bar.value())
    animation.setEndValue(value)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.valueChanged.connect(lambda v: bar.setValue(int(v)))

    def done() -> None:
        bar.setValue(bar.maximum() if value >= bar.maximum() - 2 else value)

    animation.finished.connect(done)
    _start("scroll", bar, animation)
