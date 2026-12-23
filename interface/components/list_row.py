"""Rows of a list that open something, with columns that line up under their headings."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from interface.components.pixel import PixelIcon
from interface.styles.theme import px, repolish


class ElidedLabel(QLabel):
    """A label that gives way: long texts end in "…" instead of widening the window."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = text
        self.setMinimumWidth(px(24))
        self.setAccessibleName(text)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setAccessibleName(text)
        self.updateGeometry()
        self.update()

    def full_text(self) -> str:
        return self._full

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self._full) + 4, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(px(24), super().minimumSizeHint().height())

    def paintEvent(self, _event) -> None:
        """Painted, not set as text: setting it while the row is being laid out loses it."""
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown)
        painter.end()


def list_head(names: list[str], widths: list[int], parent: QWidget | None = None) -> tuple[QFrame, list[QLabel]]:
    """Headings; ``widths`` (px) are those of every column after the first."""
    head = QFrame(parent)
    head.setObjectName("PaneHeader")
    row = QHBoxLayout(head)
    row.setContentsMargins(16, 4, 16, 4)
    row.setSpacing(12)
    labels = []
    for number, name in enumerate(names):
        label = QLabel(name, head)
        label.setObjectName("ColumnHead")
        if number:
            label.setFixedWidth(px(widths[number - 1]))
        row.addWidget(label, stretch=0 if number else 1)
        labels.append(label)
    return head, labels


class ListRow(QPushButton):
    """An icon, a name and quieter columns."""

    def __init__(
        self,
        icon: str,
        name: str,
        columns: list[str],
        widths: list[int],
        parent: QWidget | None = None,
        indent: int = 0,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ListRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(". ".join([name, *(c for c in columns if c)]))
        self.setToolTip(name)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(16 + indent, 0, 16, 0)
        self.row.setSpacing(12)
        self.picture = PixelIcon(icon, px(16), self)
        self.row.addWidget(self.picture)
        self.name = ElidedLabel(name, self)
        self.name.setObjectName("StatusTitle")
        self.row.addWidget(self.name, stretch=1)
        self.columns = []
        for text, width in zip(columns, widths, strict=True):
            label = ElidedLabel(text, self)
            label.setObjectName("CardDetail")
            label.setFixedWidth(px(width))
            self.row.addWidget(label)
            self.columns.append(label)
        for child in self.findChildren(QWidget):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        repolish(self)
        for label in (self.name, *self.columns):
            repolish(label)

    def sizeHint(self) -> QSize:
        return QSize(px(260), px(36))

    def minimumSizeHint(self) -> QSize:
        return QSize(px(140), px(36))
