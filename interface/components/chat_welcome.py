"""Empty-chat welcome view: animated mascot, title and a short description."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from interface.components.mascot import MascotWidget


def build_welcome(parent: QWidget, title: str, body: str) -> QWidget:
    """Return a widget that fills the chat area and centres its content.

    QScrollArea ignores the height-for-width of wrapped labels, so a size-hint-based
    welcome could be squeezed and overlap on some DPI/font setups; this one expands and
    reserves the body's real wrapped height instead.
    """
    welcome = QWidget(parent)
    welcome.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
    layout = QVBoxLayout(welcome)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(0)
    layout.addStretch(2)

    mascot = MascotWidget(height=100, parent=welcome)  # multiple of 20 rows = crisp pixels
    mascot.flash("wave", 2600)  # say hello
    layout.addWidget(mascot, alignment=Qt.AlignmentFlag.AlignHCenter)
    layout.addSpacing(18)

    title_label = QLabel(title, welcome)
    title_label.setObjectName("WelcomeTitle")
    title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(title_label)
    layout.addSpacing(8)

    body_label = QLabel(body, welcome)
    body_label.setObjectName("EmptyBody")
    body_label.setWordWrap(True)
    body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    body_width = 480
    body_label.setFixedWidth(body_width)
    body_label.setMinimumHeight(body_label.heightForWidth(body_width))
    layout.addWidget(body_label, alignment=Qt.AlignmentFlag.AlignHCenter)
    layout.addStretch(3)
    return welcome
