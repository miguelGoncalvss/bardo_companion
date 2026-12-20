"""Metric card widget used on the Home and Memory pages."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QVBoxLayout, QWidget

from interface.components.skeleton import SkeletonBar
from interface.components.sparkline import Sparkline
from interface.styles.theme import px, repolish

# Palette roles per usage level (resolved when painting, so a theme change applies).
_LEVEL_ROLES = {"normal": "accent", "warning": "warning", "critical": "danger"}


class MetricCard(QFrame):
    """Card with a label, a large value, an optional thin usage bar and a detail line."""

    WARNING_AT = 75
    CRITICAL_AT = 90

    def __init__(self, show_progress: bool = True, parent: QWidget | None = None, show_history: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("Card")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        self._title_label = QLabel(self)
        self._title_label.setObjectName("CardTitle")
        layout.addWidget(self._title_label)

        self._value_label = QLabel("—", self)
        self._value_label.setObjectName("CardValue")
        layout.addWidget(self._value_label)
        # Placeholders shaped like the value and detail while data loads.
        self._value_skeleton = SkeletonBar(height=px(22), width=px(120), parent=self)
        self._value_skeleton.hide()
        layout.addWidget(self._value_skeleton)

        self._progress = QProgressBar(self)
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(False)
        self._progress.setVisible(show_progress)
        self._progress.setProperty("level", "normal")
        layout.addSpacing(4)
        layout.addWidget(self._progress)

        # Optional history line (last few minutes) under the bar.
        self._history: Sparkline | None = None
        if show_history:
            self._history = Sparkline(parent=self)
            layout.addWidget(self._history)

        self._detail_label = QLabel("", self)
        self._detail_label.setObjectName("CardDetail")
        self._detail_label.setWordWrap(True)
        layout.addWidget(self._detail_label)
        self._detail_skeleton = SkeletonBar(height=px(10), width=px(180), parent=self)
        self._detail_skeleton.hide()
        layout.addWidget(self._detail_skeleton)
        layout.addStretch(1)

    @property
    def loading(self) -> bool:
        return not self._value_skeleton.isHidden()

    def set_loading(self, loading: bool = True) -> None:
        """Skeleton bars instead of value and detail (until set_value/set_detail)."""
        self._value_label.setVisible(not loading)
        self._detail_label.setVisible(not loading)
        self._value_skeleton.setVisible(loading)
        self._detail_skeleton.setVisible(loading)

    def set_title(self, title: str) -> None:
        self._title_label.setText(title)

    def set_value(self, value_text: str, progress_percent: float | None = None) -> None:
        if self.loading:
            self.set_loading(False)
        self._value_label.setText(value_text)
        if progress_percent is not None:
            clamped = max(0, min(100, round(progress_percent)))
            self._progress.setValue(clamped)
            if clamped >= self.CRITICAL_AT:
                level = "critical"
            elif clamped >= self.WARNING_AT:
                level = "warning"
            else:
                level = "normal"
            if self._history is not None:
                self._history.push(progress_percent)
                self._history.set_color(_LEVEL_ROLES[level])
            if self._progress.property("level") != level:
                self._progress.setProperty("level", level)
                repolish(self._progress)

    def set_detail(self, detail: str) -> None:
        if self.loading:
            self.set_loading(False)
        self._detail_label.setText(detail)
