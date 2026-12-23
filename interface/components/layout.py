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

# Desk left visible around the panes (a pane draws its own 3 px shadow).
DESK_MARGIN = 16
PAGE_MARGIN_TOP = 20
PAGE_MARGIN_BOTTOM = 24
SECTION_SPACING = 28


# Window widths that separate the compact, medium and wide layouts (see ``band``).
COMPACT_BELOW = 900
WIDE_FROM = 1280
# Page content never grows wider than this (comfortable to scan on big screens).
CONTENT_MAX_WIDTH = 1040


def band(window_width: int) -> str:
    """ "compact" (760–899 px), "medium" (900–1279 px) or "wide" (1280 px or more)."""
    if window_width < COMPACT_BELOW:
        return "compact"
    return "medium" if window_width < WIDE_FROM else "wide"


def page_margin_x(window_width: int) -> int:
    """Side margin of what is inside a pane: 12 px when compact, 24 px otherwise."""
    return 12 if band(window_width) == "compact" else 24


class _PageViewport(QWidget):
    """Page content whose side margins follow the window's width band."""

    def __init__(self, top: int = PAGE_MARGIN_TOP, bottom: int = PAGE_MARGIN_BOTTOM) -> None:
        super().__init__()
        self._top = top
        self._bottom = bottom
        self.row = QHBoxLayout(self)
        self.row.setSpacing(0)
        self._margin = -1
        self._apply()

    def _apply(self) -> None:
        window = self.window()
        margin = page_margin_x(window.width() if window is not self else 1240)
        if margin != self._margin:
            self._margin = margin
            self.row.setContentsMargins(margin, self._top, margin, self._bottom)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply()


def _centred_column(viewport: _PageViewport, max_width: int) -> QVBoxLayout:
    column = QWidget(viewport)
    column.setMaximumWidth(max_width)
    viewport.row.addStretch(0)
    viewport.row.addWidget(column, stretch=1)
    viewport.row.addStretch(0)
    layout = QVBoxLayout(column)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(12)
    return layout


def on_desk(page: QWidget) -> QHBoxLayout:
    """The row where ``page`` puts its panes, with the desk showing around them."""
    row = QHBoxLayout(page)
    row.setContentsMargins(DESK_MARGIN, DESK_MARGIN, DESK_MARGIN, DESK_MARGIN)
    row.setSpacing(DESK_MARGIN)
    return row


def scroll_area(parent: QWidget | None = None) -> QScrollArea:
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    return scroll


def scroll_page(page: QWidget, max_width: int = CONTENT_MAX_WIDTH, top: int = PAGE_MARGIN_TOP) -> QVBoxLayout:
    """Turn ``page`` (the inside of a pane) into a scrollable, width-capped, centred column.

    Returns the vertical layout content should be added to. ``top`` is the space above
    the content.
    """
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)

    scroll = scroll_area(page)
    outer.addWidget(scroll)

    viewport = _PageViewport(top=top)
    scroll.setWidget(viewport)
    return _centred_column(viewport, max_width)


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


def clear_layout(layout) -> None:
    """Remove every item from ``layout`` now.

    Widgets are hidden and detached before ``deleteLater``: otherwise they stay on screen
    (and in the layout's place) until the event loop deletes them, so a list refilled in
    the same turn briefly shows old and new rows side by side.
    """
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def divider(parent: QWidget | None = None) -> QFrame:
    line = QFrame(parent)
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.Shape.NoFrame)
    return line


def card(
    parent: QWidget | None = None,
    margins: tuple[int, int, int, int] = (18, 16, 18, 16),
) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame(parent)
    frame.setObjectName("Card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(*margins)
    lay.setSpacing(12)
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

    def clear(self) -> None:
        for item in self._items:
            self._grid.removeWidget(item)
            item.hide()
            item.setParent(None)
            item.deleteLater()
        self._items.clear()

    def columns_for(self, width: int) -> int:
        """As many columns as fit, balanced: 4 cards become 2 × 2 rather than 3 + 1."""
        spacing = self._grid.horizontalSpacing()
        fit = max(1, (width + spacing) // (self._min_col + spacing))
        count = len(self._items) or 1
        limit = min(count, self._max_cols) if self._max_cols else count
        fit = max(1, min(fit, limit))
        rows = -(-count // fit)
        # Fewest rows first; among those, the fewest empty cells.
        return min(range(1, fit + 1), key=lambda c: (-(-count // c), -(-count // c) * c - count, -c)) if rows else fit

    def resizeEvent(self, event) -> None:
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
