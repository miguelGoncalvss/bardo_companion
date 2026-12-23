"""A form of small numbered boxes: a name over each control, as many side by side as fit."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from interface.components.guest_check import DurationBox
from interface.components.layout import ResponsiveGrid
from interface.styles.theme import px


@dataclass(frozen=True)
class Field:
    """``kind``: "number", "duration" (minutes, written 4h30), "text" or "choice"."""

    key: str
    kind: str = "number"
    suffix: str = ""
    prefix: str = ""
    decimals: int = 0
    top: float = 1_000_000
    bottom: float = 0
    step: float = 1


class _Number(QDoubleSpinBox):
    """The wheel scrolls the page unless the box was clicked first."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class _Duration(DurationBox):
    """The same, for a time."""

    wheelEvent = _Number.wheelEvent


class FieldGrid(ResponsiveGrid):
    changed = Signal()

    def __init__(self, fields: list[Field], width: int = 168, parent: QWidget | None = None) -> None:
        super().__init__(min_column_width=px(width), max_columns=4, spacing=16, parent=parent)
        self._names: dict[str, QLabel] = {}
        self._controls: dict[str, QWidget] = {}
        self._quiet = False
        for field in fields:
            cell = QWidget(self)
            column = QVBoxLayout(cell)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(4)
            name = QLabel(cell)
            name.setObjectName("SettingTitle")
            name.setWordWrap(True)
            column.addStretch(1)
            column.addWidget(name)
            control = self._make(field, cell)
            name.setBuddy(control)
            column.addWidget(control)
            self._names[field.key], self._controls[field.key] = name, control
            self.add_widget(cell)

    def minimumSizeHint(self) -> QSize:
        """One column: four side by side must not keep the page from getting narrower."""
        return QSize(self._min_col, super().minimumSizeHint().height())

    def _make(self, field: Field, cell: QWidget) -> QWidget:
        if field.kind == "text":
            edit = QLineEdit(cell)
            edit.setMaxLength(200)
            edit.textChanged.connect(self._tell)
            return edit
        if field.kind == "choice":
            combo = QComboBox(cell)
            combo.setMinimumContentsLength(8)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.currentIndexChanged.connect(self._tell)
            return combo
        box = _Duration(cell) if field.kind == "duration" else _Number(cell)
        box.setDecimals(field.decimals)
        box.setRange(field.bottom, field.top)
        box.setSingleStep(field.step)
        box.setSuffix(field.suffix)
        box.setPrefix(field.prefix)
        box.setGroupSeparatorShown(True)
        box.valueChanged.connect(self._tell)
        return box

    def _tell(self, *_args: object) -> None:
        if not self._quiet:
            self.changed.emit()

    def has(self, key: str) -> bool:
        return key in self._controls

    def control(self, key: str) -> QWidget:
        return self._controls[key]

    def combo(self, key: str) -> QComboBox:
        control = self._controls[key]
        assert isinstance(control, QComboBox)
        return control

    def set_name(self, key: str, name: str, hint: str = "") -> None:
        self._names[key].setText(name)
        self._controls[key].setAccessibleName(name)
        self._controls[key].setToolTip(hint)

    def set_choices(self, key: str, choices: list[tuple[str, object]]) -> None:
        """(name, value) pairs; the chosen value stays if it is still there."""
        combo, before = self.combo(key), self.combo(key).currentData()
        self._quiet = True
        combo.clear()
        for name, value in choices:
            combo.addItem(name, userData=value)
        combo.setCurrentIndex(max(0, combo.findData(before)))
        self._quiet = False

    def number(self, key: str) -> float:
        control = self._controls[key]
        assert isinstance(control, QDoubleSpinBox)
        return control.value()

    def values(self) -> dict[str, object]:
        found: dict[str, object] = {}
        for key, control in self._controls.items():
            if isinstance(control, QDoubleSpinBox):
                found[key] = control.value()
            elif isinstance(control, QComboBox):
                found[key] = control.currentData()
            elif isinstance(control, QLineEdit):
                found[key] = control.text().strip()
        return found

    def set_values(self, values: dict[str, object]) -> None:
        """Fill in, telling nobody until it is done."""
        self._quiet = True
        for key, value in values.items():
            control = self._controls.get(key)
            if isinstance(control, QDoubleSpinBox):
                control.setValue(float(str(value)))
            elif isinstance(control, QComboBox):
                control.setCurrentIndex(max(0, control.findData(value)))
            elif isinstance(control, QLineEdit):
                control.setText(str(value))
        self._quiet = False
        self.changed.emit()


class FieldForm(QObject):
    """Several grids that are one form: a field is found by its name, wherever it is."""

    changed = Signal()

    def __init__(self, grids: list[FieldGrid], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._grids = grids
        self._quiet = False
        for grid in grids:
            grid.changed.connect(self._tell)

    def _tell(self) -> None:
        if not self._quiet:
            self.changed.emit()

    def _of(self, key: str) -> FieldGrid:
        return next(grid for grid in self._grids if grid.has(key))

    def control(self, key: str) -> QWidget:
        return self._of(key).control(key)

    def combo(self, key: str) -> QComboBox:
        return self._of(key).combo(key)

    def number(self, key: str) -> float:
        return self._of(key).number(key)

    def set_name(self, key: str, name: str, hint: str = "") -> None:
        self._of(key).set_name(key, name, hint)

    def set_choices(self, key: str, choices: list[tuple[str, object]]) -> None:
        self._of(key).set_choices(key, choices)

    def values(self) -> dict[str, object]:
        return {key: value for grid in self._grids for key, value in grid.values().items()}

    def set_values(self, values: dict[str, object]) -> None:
        self._quiet = True
        for grid in self._grids:
            grid.set_values(values)
        self._quiet = False
        self.changed.emit()
