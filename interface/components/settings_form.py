"""The inside of a control panel: one setting per row, its name on the left, the control on the right."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from interface.components.layout import divider
from interface.components.wrap_check import WrappingCheckBox
from interface.styles.theme import px


class SettingsForm:
    """``addRow`` like Qt's form layout, so a panel reads as a list of (name, control).

    A hint added with an empty name explains the row above it; a check box takes a row of
    its own. In a narrow panel the controls go under the names.
    """

    CONTROL_WIDTH = 320

    def __init__(self, host: QWidget) -> None:
        self._host = host
        self._column = QVBoxLayout(host)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(0)
        self._rows: list[tuple[QBoxLayout, QWidget | None]] = []
        self._texts: QVBoxLayout | None = None  # where a hint for the last row goes
        self._stacked = False

    def addRow(self, name: QLabel | str, control: QWidget | QLayout, wide: bool = False) -> None:
        if not isinstance(name, QLabel):
            self._add_alone(control)
            return
        if self._rows:
            self._column.addWidget(divider(self._host))
        name.setObjectName("SettingTitle")
        name.setWordWrap(True)
        row = QWidget(self._host)
        across = QBoxLayout(QBoxLayout.Direction.LeftToRight, row)
        across.setContentsMargins(0, 12, 0, 12)
        across.setSpacing(24 if not wide else 8)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addWidget(name)
        across.addLayout(texts, stretch=1)
        if isinstance(control, QLayout):
            holder = QWidget(row)
            control.setContentsMargins(0, 0, 0, 0)
            holder.setLayout(control)
            control = holder
        if wide:
            across.setDirection(QBoxLayout.Direction.TopToBottom)
            across.addWidget(control)
        else:
            control.setMaximumWidth(px(self.CONTROL_WIDTH))
            if isinstance(control, QLineEdit):
                control.setMinimumWidth(px(self.CONTROL_WIDTH - 60))
            elif isinstance(control, QComboBox):
                control.setMinimumWidth(px(190))
            across.addWidget(control, alignment=Qt.AlignmentFlag.AlignVCenter)
        self._column.addWidget(row)
        self._rows.append((across, None if wide else control))
        self._texts = texts

    def _add_alone(self, control: QWidget | QLayout) -> None:
        if isinstance(control, QLabel) and self._texts is not None:
            self._texts.addWidget(control)
            return
        if isinstance(control, QLayout):
            self._column.addLayout(control)
            return
        row = QWidget(self._host)
        across = QHBoxLayout(row)
        across.setContentsMargins(0, 8, 0, 8)
        across.addWidget(control)
        first_check = isinstance(control, WrappingCheckBox) and self._texts is not None
        if self._rows and first_check:
            self._column.addWidget(divider(self._host))
        self._column.addWidget(row)
        # A hint after a check box explains the check box.
        texts = QVBoxLayout()
        texts.setContentsMargins(28 if isinstance(control, WrappingCheckBox) else 0, 0, 0, 0)
        self._column.addLayout(texts)
        self._texts = None if isinstance(control, WrappingCheckBox) else texts
        self._after_check = texts

    def hint(self, label: QLabel) -> None:
        """Explain the check box just added."""
        self._after_check.addWidget(label)

    def set_stacked(self, stacked: bool) -> None:
        if stacked == self._stacked:
            return
        self._stacked = stacked
        way = QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight
        for across, control in self._rows:
            if control is not None:
                across.setDirection(way)
                across.setSpacing(8 if stacked else 24)
