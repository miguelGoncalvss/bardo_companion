"""Short, calm transitions (durations from the design tokens) that respect "Reduzir movimento".

Motion is off when the user turns on Configurações › Aparência › Reduzir movimento, or
when Windows' own animation setting is off (Acessibilidade › Efeitos visuais).
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QPoint, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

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

        enabled = ctypes.c_bool(True)
        SPI_GETCLIENTAREAANIMATION = 0x1042
        if ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0):
            return not enabled.value
    except Exception:
        return False
    return False


def reduced_motion() -> bool:
    return _reduce_by_user or _windows_animations_off()


def _keep(widget: QWidget, animation: QPropertyAnimation) -> None:
    """Hold a reference until the animation ends (Qt would otherwise drop it)."""
    running = widget.property("_bardo_animations") or []
    widget.setProperty("_bardo_animations", [*running, animation])

    def done() -> None:
        current = widget.property("_bardo_animations") or []
        widget.setProperty("_bardo_animations", [a for a in current if a is not animation])

    animation.finished.connect(done)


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
    _keep(widget, animation)
    animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)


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
    _keep(widget, animation)
    animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
