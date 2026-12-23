"""An empty list is a chance to help: Bardo, one sentence and (sometimes) a button."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from interface.components.mascot import MascotWidget


def empty_state(
    title: str,
    body: str = "",
    animation: str = "idle",
    action: tuple[str, Callable[[], None]] | None = None,
    parent: QWidget | None = None,
) -> QWidget:
    """Bardo doing ``animation`` beside what is missing here and how to fix it."""
    widget = QWidget(parent)
    row = QHBoxLayout(widget)
    row.setContentsMargins(4, 12, 4, 12)
    row.setSpacing(16)
    mascot = MascotWidget(height=108, parent=widget)
    mascot.set_state(animation)
    row.addWidget(mascot, alignment=Qt.AlignmentFlag.AlignVCenter)
    column = QVBoxLayout()
    column.setSpacing(4)
    column.addStretch(1)
    heading = QLabel(title, widget)
    heading.setObjectName("EmptyTitle")
    heading.setWordWrap(True)
    column.addWidget(heading)
    if body:
        text = QLabel(body, widget)
        text.setObjectName("EmptyBody")
        text.setWordWrap(True)
        column.addWidget(text)
    if action is not None:
        label, run = action
        button = QPushButton(label, widget)
        button.setObjectName("SecondaryButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False: run())
        column.addSpacing(8)
        column.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
    column.addStretch(1)
    row.addLayout(column, stretch=1)
    return widget
