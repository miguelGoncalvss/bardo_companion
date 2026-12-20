"""Keyboard navigation helpers: focus behaviour, region cycling and accessible names."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget


class FocusPolicyFilter(QObject):
    """App-wide: buttons and check boxes take focus from Tab only (not from clicks), so the
    focus ring appears for keyboard users without lingering after mouse clicks. Icon-only
    buttons get their tooltip as accessible name for screen readers."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        kind = event.type()
        if isinstance(obj, QAbstractButton):
            if kind == QEvent.Type.Polish and obj.focusPolicy() == Qt.FocusPolicy.StrongFocus:
                obj.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            if kind in (QEvent.Type.Polish, QEvent.Type.ToolTipChange) and not obj.text().strip():
                obj.setAccessibleName(obj.toolTip())
        return False


def install_focus_policy(app: QApplication) -> FocusPolicyFilter:
    focus_filter = FocusPolicyFilter(app)
    app.installEventFilter(focus_filter)
    return focus_filter


class RegionCycler:
    """F6 / Shift+F6: move focus between the big areas of the window (like browsers)."""

    def __init__(self, regions: Callable[[], list[QWidget]]) -> None:
        self._regions = regions

    def step(self, forward: bool = True) -> QWidget | None:
        regions = [w for w in self._regions() if w.isVisible() and w.isEnabled()]
        if not regions:
            return None
        focused = QApplication.focusWidget()
        index = next(
            (
                i
                for i, region in enumerate(regions)
                if focused is not None and (focused is region or region.isAncestorOf(focused))
            ),
            -1,
        )
        target = regions[(index + (1 if forward else -1)) % len(regions)]
        target.setFocus(Qt.FocusReason.TabFocusReason)
        return target
