"""One line of "Sobre este computador": a name, a bar (or a value) and a quiet detail."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QProgressBar, QWidget

from interface.styles.theme import px, repolish


class MeterRow(QWidget):
    WARNING_AT = 75
    CRITICAL_AT = 90

    def __init__(self, bar: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bar = bar
        self._loading = False
        self._shown = ("—", "")
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        self._title_label = QLabel(self)
        self._title_label.setObjectName("StatusTitle")
        self._title_label.setMinimumWidth(px(76))
        grid.addWidget(self._title_label, 0, 0)
        self._value_label = QLabel("—", self)
        self._value_label.setObjectName("StatusTitle")
        self._value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._progress = QProgressBar(self)
        self._progress.setTextVisible(False)
        self._progress.setVisible(bar)
        if bar:
            grid.addWidget(self._progress, 0, 1, alignment=Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(self._value_label, 0, 2)
            self._value_label.setMinimumWidth(px(36))
        else:
            grid.addWidget(self._value_label, 0, 1, 1, 2)
        self._detail_label = QLabel(self)
        self._detail_label.setObjectName("CardDetail")
        self._detail_label.setWordWrap(True)
        grid.addWidget(self._detail_label, 1, 0 if not bar else 1, 1, 3 if not bar else 2)

    @property
    def loading(self) -> bool:
        return self._loading

    def set_loading(self, loading: bool = True) -> None:
        """ "…" instead of a value that is not known yet."""
        self._loading = loading
        self._value_label.setText("…" if loading else self._shown[0])
        self._detail_label.setText("" if loading else self._shown[1])

    def set_title(self, title: str) -> None:
        self._title_label.setText(title)

    def set_value(self, value: str, percent: float | None = None) -> None:
        self._shown = (value, self._shown[1])
        if self._loading:
            self.set_loading(False)
        self._value_label.setText(value)
        if percent is None:
            return
        amount = max(0, min(100, round(percent)))
        self._progress.setValue(amount)
        level = "critical" if amount >= self.CRITICAL_AT else "warning" if amount >= self.WARNING_AT else "normal"
        if self._progress.property("level") != level:
            self._progress.setProperty("level", level)
            repolish(self._progress)

    def set_detail(self, detail: str) -> None:
        self._shown = (self._shown[0], detail)
        if self._loading:
            self.set_loading(False)
        self._detail_label.setText(detail)
