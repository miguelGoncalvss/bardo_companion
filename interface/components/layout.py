"""Shared layout helpers so every page uses the same margins, widths and header."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

PAGE_MARGIN_X = 36
PAGE_MARGIN_TOP = 32
PAGE_MARGIN_BOTTOM = 36
SECTION_SPACING = 28


def scroll_page(page: QWidget, max_width: int = 1080) -> QVBoxLayout:
    """Turn ``page`` into a scrollable page with a width-capped content column.

    Returns the vertical layout content should be added to.
    """
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)

    scroll = QScrollArea(page)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    outer.addWidget(scroll)

    viewport = QWidget()
    scroll.setWidget(viewport)
    row = QHBoxLayout(viewport)
    row.setContentsMargins(PAGE_MARGIN_X, PAGE_MARGIN_TOP, PAGE_MARGIN_X, PAGE_MARGIN_BOTTOM)
    row.setSpacing(0)

    column = QWidget(viewport)
    column.setMaximumWidth(max_width)
    row.addWidget(column, stretch=1)
    row.addStretch(0)

    layout = QVBoxLayout(column)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(12)
    return layout


class PageHeader(QWidget):
    """Title + subtitle on the left, optional trailing widgets on the right."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 8)
        row.setSpacing(12)

        text = QVBoxLayout()
        text.setSpacing(4)
        self.title = QLabel(self)
        self.title.setObjectName("PageTitle")
        self.subtitle = QLabel(self)
        self.subtitle.setObjectName("PageSubtitle")
        self.subtitle.setWordWrap(True)
        text.addWidget(self.title)
        text.addWidget(self.subtitle)
        row.addLayout(text, stretch=1)

        self._trailing = QHBoxLayout()
        self._trailing.setSpacing(8)
        row.addLayout(self._trailing)

    def add_trailing(self, widget: QWidget) -> None:
        self._trailing.addWidget(widget, alignment=Qt.AlignmentFlag.AlignTop)


def section_title(parent: QWidget, layout: QVBoxLayout, spacing_before: int = SECTION_SPACING) -> QLabel:
    """Add vertical rhythm plus a section heading; returns the label for retranslation."""
    layout.addSpacing(spacing_before - layout.spacing())
    label = QLabel(parent)
    label.setObjectName("SectionTitle")
    layout.addWidget(label)
    return label


def divider(parent: QWidget | None = None) -> QFrame:
    line = QFrame(parent)
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.Shape.NoFrame)
    return line


def card(parent: QWidget | None = None, margins: tuple[int, int, int, int] = (18, 16, 18, 16)) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame(parent)
    frame.setObjectName("Card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(*margins)
    lay.setSpacing(10)
    return frame, lay


class ResponsiveGrid(QWidget):
    """Lays children out in as many equal columns as fit (each at least ``min_column_width``).

    Three cards side by side on a wide window become 2 + 1, then a single column,
    as the window narrows.
    """

    def __init__(
        self,
        min_column_width: int = 220,
        max_columns: int | None = None,
        spacing: int = 12,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._min_col = min_column_width
        self._max_cols = max_columns
        self._items: list[QWidget] = []
        self._columns = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(spacing)
        self._grid.setVerticalSpacing(spacing)

    def add_widget(self, widget: QWidget) -> None:
        widget.setParent(self)
        self._items.append(widget)
        self._relayout(force=True)

    def columns_for(self, width: int) -> int:
        spacing = self._grid.horizontalSpacing()
        fit = max(1, (width + spacing) // (self._min_col + spacing))
        limit = len(self._items) or 1
        if self._max_cols:
            limit = min(limit, self._max_cols)
        return max(1, min(fit, limit))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self, force: bool = False) -> None:
        columns = self.columns_for(self.width() or self._min_col * len(self._items))
        if columns == self._columns and not force:
            return
        self._columns = columns
        for widget in self._items:
            self._grid.removeWidget(widget)
        for col in range(self._grid.columnCount()):
            self._grid.setColumnStretch(col, 0)
        for index, widget in enumerate(self._items):
            self._grid.addWidget(widget, index // columns, index % columns)
        for col in range(columns):
            self._grid.setColumnStretch(col, 1)
