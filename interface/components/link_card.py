"""A card that opens something: an icon, a title and a quiet second line."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from interface.components.icons import set_label_icon
from interface.styles.theme import px


class LinkCard(QPushButton):
    """Clickable (and reachable with Tab) card; long titles are cut with "…"."""

    def __init__(self, icon: str, title: str, detail: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("LinkCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{title}. {detail}")
        self.setToolTip(title)
        self._full_title = title
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(12)
        mark = QLabel(self)
        set_label_icon(mark, icon, "accent_text", 18)
        row.addWidget(mark, alignment=Qt.AlignmentFlag.AlignVCenter)
        column = QVBoxLayout()
        column.setSpacing(4)
        self._title = QLabel(title, self)
        self._title.setObjectName("LinkCardTitle")
        self._detail = QLabel(detail, self)
        self._detail.setObjectName("CardDetail")
        column.addWidget(self._title)
        column.addWidget(self._detail)
        row.addLayout(column, stretch=1)
        for label in (mark, self._title, self._detail):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._title.setMinimumWidth(1)

    def sizeHint(self) -> QSize:
        layout = self.layout()
        assert layout is not None
        return QSize(px(220), max(px(62), layout.sizeHint().height()))

    def minimumSizeHint(self) -> QSize:
        return QSize(px(120), self.sizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        metrics = self._title.fontMetrics()
        room = max(20, self.width() - px(68))
        self._title.setText(metrics.elidedText(self._full_title, Qt.TextElideMode.ElideRight, room))
