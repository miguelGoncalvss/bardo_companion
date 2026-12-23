"""A desk top where notes are laid in rows and can be dragged to another place."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QSize, Signal
from PySide6.QtWidgets import QWidget

from interface.motion import reduced_motion
from interface.styles.theme import px


class Board(QWidget):
    """Children all have the same size; the others make room while one is dragged."""

    moved = Signal(object, object)  # the widget dragged, the widget now after it (None = last)

    GAP = 16
    MIN_WIDTH = 224
    MAX_WIDTH = 300
    HEIGHT = 160

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[QWidget] = []
        self._dragged: QWidget | None = None
        self._grab = QPoint()
        self._slides: dict[QWidget, QPropertyAnimation] = {}

    @property
    def dragging(self) -> bool:
        return self._dragged is not None

    def items(self) -> list[QWidget]:
        return list(self._items)

    def set_items(self, items: list[QWidget], animate: bool = True) -> None:
        for gone in [w for w in self._items if w not in items]:
            self._stop(gone)
            gone.hide()
        fresh = [w for w in items if w not in self._items]
        self._items = list(items)
        if self._dragged is not None and self._dragged not in items:
            self._dragged = None
        for widget in fresh:
            widget.setParent(self)
        self._arrange(animate, fresh)
        for widget in fresh:
            widget.show()

    # ----- geometry --------------------------------------------------------------------------

    def _columns(self) -> int:
        gap = self.GAP
        return max(1, (self.width() + gap) // (px(self.MIN_WIDTH) + gap))

    def _place(self, index: int) -> QRect:
        columns, gap = self._columns(), self.GAP
        width = min(px(self.MAX_WIDTH), (self.width() - gap * (columns - 1)) // columns)
        row, column = divmod(index, columns)
        return QRect(column * (width + gap), row * (px(self.HEIGHT) + gap), width, px(self.HEIGHT))

    def _arrange(self, animate: bool, fresh: list[QWidget] | None = None) -> None:
        for index, widget in enumerate(self._items):
            if widget is self._dragged:
                continue
            place = self._place(index)
            widget.resize(place.size())
            if not animate or widget in (fresh or []) or reduced_motion() or not self.isVisible():
                self._stop(widget)
                widget.move(place.topLeft())
            else:
                self._slide(widget, place.topLeft())
        rows = -(-len(self._items) // self._columns())
        self.setMinimumHeight(rows * (px(self.HEIGHT) + self.GAP))
        self.updateGeometry()

    def _slide(self, widget: QWidget, to: QPoint) -> None:
        running = self._slides.get(widget)
        if running is not None and running.endValue() == to:
            return
        self._stop(widget)
        if widget.pos() == to:
            return
        slide = QPropertyAnimation(widget, b"pos", self)
        slide.setDuration(180)
        slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        slide.setEndValue(to)
        slide.finished.connect(lambda: self._slides.pop(widget, None))
        self._slides[widget] = slide
        slide.start()

    def _stop(self, widget: QWidget) -> None:
        slide = self._slides.pop(widget, None)
        if slide is not None:
            slide.stop()
            slide.deleteLater()

    def sizeHint(self) -> QSize:
        return QSize(px(self.MIN_WIDTH) * 3, self.minimumHeight())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange(animate=False)

    # ----- dragging ------------------------------------------------------------------------------

    def grab_item(self, widget: QWidget, at: QPoint) -> None:
        """Start dragging ``widget``, held at ``at`` (its own coordinates)."""
        self._stop(widget)
        self._dragged, self._grab = widget, at
        widget.raise_()

    def drag_to(self, point: QPoint) -> None:
        """The mouse is at ``point`` (board coordinates)."""
        widget = self._dragged
        if widget is None:
            return
        widget.move(point - self._grab)
        centre = widget.geometry().center()
        distance = [(self._place(i).center() - centre).manhattanLength() for i in range(len(self._items))]
        nearest = distance.index(min(distance))
        if self._items.index(widget) != nearest:
            self._items.remove(widget)
            self._items.insert(nearest, widget)
            self._arrange(animate=True)

    def drop(self) -> None:
        widget, self._dragged = self._dragged, None
        if widget is None:
            return
        self._arrange(animate=True)
        after = self._items.index(widget) + 1
        self.moved.emit(widget, self._items[after] if after < len(self._items) else None)
