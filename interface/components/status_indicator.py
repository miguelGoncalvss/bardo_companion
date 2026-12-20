"""Animated AI status indicator: a soft pulsing dot (idle) or spinning arc (busy)."""

from __future__ import annotations

import math
from typing import ClassVar

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core.states import BardoState
from interface.components.mascot import MascotWidget
from interface.styles.theme import PALETTE, STATE_COLORS, scale_css
from localization.i18n import TranslationManager

_STATE_COLORS: dict[BardoState, str] = {
    BardoState.IDLE: STATE_COLORS["idle"],
    BardoState.THINKING: STATE_COLORS["thinking"],
    BardoState.EXECUTING: STATE_COLORS["executing"],
    BardoState.SUCCESS: STATE_COLORS["success"],
    BardoState.ERROR: STATE_COLORS["error"],
}

_BUSY_STATES = (BardoState.THINKING, BardoState.EXECUTING)


def state_color(state: BardoState) -> str:
    return _STATE_COLORS.get(state, STATE_COLORS["idle"])


class StatusOrb(QWidget):
    """Custom-painted status mark reflecting Bardo's state."""

    def __init__(self, diameter: int = 28, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = BardoState.IDLE
        self._phase = 0.0
        self.setFixedSize(diameter, diameter)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: BardoState) -> None:
        if state != self._state:
            self._state = state
            self.update()

    def _tick(self) -> None:
        speed = 0.16 if self._state in _BUSY_STATES else 0.05
        self._phase = (self._phase + speed) % (math.tau * 100)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        color = QColor(state_color(self._state))
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) / 2.0 - 1.5

        # Faint track
        track = QColor(color)
        track.setAlpha(40)
        painter.setPen(QPen(track, 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        ring = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        painter.drawEllipse(ring)

        if self._state in _BUSY_STATES:
            arc_pen = QPen(color, 2.0)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            start = int((-self._phase * 57.3) % 360)
            painter.drawArc(ring, start * 16, 100 * 16)
            core_r = radius * 0.28
        else:
            pulse = 0.5 + 0.5 * math.sin(self._phase)
            halo = QColor(color)
            halo.setAlpha(int(30 + 45 * pulse))
            halo_r = radius * (0.55 + 0.15 * pulse)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QRectF(cx - halo_r, cy - halo_r, halo_r * 2, halo_r * 2))
            core_r = radius * 0.32

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(cx - core_r, cy - core_r, core_r * 2, core_r * 2))


class StatusIndicator(QWidget):
    """Combines the StatusOrb with a localized state title and description."""

    def __init__(
        self,
        i18n: TranslationManager,
        orb_size: int = 28,
        show_description: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self._state = BardoState.IDLE
        self._show_description = show_description
        self._compact = False
        self._mood: str | None = None
        self._mood_detail = ""
        # Short-lived moods (e.g. "Anotado!") fall back to the previous one by themselves.
        self._mood_timer = QTimer(self)
        self._mood_timer.setSingleShot(True)
        self._mood_timer.timeout.connect(self._end_temporary_mood)
        self._mood_before: tuple[str | None, str] = (None, "")
        self._sleep_timer = QTimer(self)
        self._sleep_timer.setSingleShot(True)
        self._sleep_timer.timeout.connect(self._fall_asleep)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # The animated mascot replaces the old orb; it reacts to every state.
        self._orb = MascotWidget(height=orb_size, parent=self)
        layout.addWidget(self._orb, alignment=Qt.AlignmentFlag.AlignVCenter)

        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(1)

        self._title_label = QLabel(self)
        text_box.addWidget(self._title_label)

        self._desc_label = QLabel(self)
        self._desc_label.setStyleSheet(scale_css(f"font-size: 11.5px; color: {PALETTE['text_muted']};"))
        self._desc_label.setVisible(show_description)
        text_box.addWidget(self._desc_label)

        layout.addLayout(text_box)
        layout.addStretch(1)

        self.set_state(BardoState.IDLE)

    def set_compact(self, compact: bool) -> None:
        """Mascot only (state shown as tooltip) for the narrow sidebar rail."""
        self._title_label.setVisible(not compact)
        self._desc_label.setVisible(self._show_description and not compact)
        self._compact = compact
        self.retranslate()

    # After this long idle with no chat activity the mascot dozes off.
    SLEEP_AFTER_MS = 3 * 60 * 1000

    def set_state(self, state: BardoState) -> None:
        self._state = state
        if self._mood is None:
            self._orb.set_state(state)
        self._title_label.setStyleSheet(
            scale_css(f"font-size: 12.5px; font-weight: 600; color: {PALETTE['text_primary']};")
        )
        self._restart_sleep_timer()
        self.retranslate()

    def set_mood(self, mood: str | None, detail: str = "") -> None:
        """Show what Bardo is doing in the chat right now (overrides the general state).

        Moods: listening, thinking, writing, coding, tool, sleeping. ``None`` returns to
        the general state (ready / done / error).
        """
        if mood == self._mood and detail == self._mood_detail:
            return
        duration = self.TEMPORARY_MOODS.get(mood or "")
        if duration:
            if not self._mood_timer.isActive():
                self._mood_before = (self._mood, self._mood_detail)
            self._mood_timer.start(duration)
        elif self._mood_timer.isActive():
            # A real activity started: it replaces the temporary mood when that ends.
            self._mood_before = (mood, detail)
            return
        self._mood = mood
        self._mood_detail = detail
        if mood:
            self._orb.set_state({"tool": "executing"}.get(mood, mood))
        else:
            self._orb.set_state(self._state)
        if mood != "sleeping":
            self._restart_sleep_timer()
        self.retranslate()

    TEMPORARY_MOODS: ClassVar[dict[str, int]] = {"memory": 3000}

    def _end_temporary_mood(self) -> None:
        self._mood_timer.stop()
        mood, detail = self._mood_before
        self._mood_before = (None, "")
        self._mood = None  # force the update below
        self.set_mood(mood, detail)

    def set_accessory(self, accessory: str | None) -> None:
        self._orb.set_accessory(accessory)

    def wave(self) -> None:
        """Say hello (app start)."""
        self._orb.flash("wave", 2600)

    def _restart_sleep_timer(self) -> None:
        self._sleep_timer.stop()
        if self._state == BardoState.IDLE and self._mood in (None, "sleeping"):
            self._sleep_timer.start(self.SLEEP_AFTER_MS)

    def _fall_asleep(self) -> None:
        if self._state == BardoState.IDLE and self._mood is None:
            self.set_mood("sleeping")

    def _labels(self) -> tuple[str, str]:
        if self._mood:
            title = self._i18n.t(f"mood.{self._mood}.title")
            desc = self._mood_detail or self._i18n.t(f"mood.{self._mood}.desc")
            return title, desc
        title = self._i18n.t(self._state.label_key)
        # Older locale strings were uppercase ("OCIOSO"); present them in sentence case.
        if title.isupper():
            title = title[:1].upper() + title[1:].lower()
        return title, self._i18n.t(self._state.description_key)

    def retranslate(self) -> None:
        title, desc = self._labels()
        self._title_label.setText(title)
        if self._show_description:
            metrics = self._desc_label.fontMetrics()
            self._desc_label.setText(metrics.elidedText(desc, Qt.TextElideMode.ElideRight, 132))
            self._desc_label.setToolTip(desc)
        self.setToolTip(f"{title} — {desc}" if self._compact else "")
