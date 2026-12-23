"""Top of the window: the striped title with the window buttons, and the menu bar."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMenuBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from interface.components.icons import icon_size, make_icon
from interface.components.mascot import mascot_pixmap
from interface.components.pane import TitleStrip
from interface.styles.theme import PALETTE, px


class _WindowButton(QAbstractButton):
    """A small square: minimize, maximize or close."""

    def __init__(self, kind: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.kind = kind
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(QSize(px(42), px(31)))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        line = QColor(PALETTE["border_strong"])
        side = px(15)
        box = QRect((self.width() - side) // 2, (self.height() - side) // 2, side, side)
        if self.underMouse():
            painter.fillRect(self.rect(), QColor(PALETTE["danger" if self.kind == "close" else "surface_hover"]))
        painter.fillRect(box, line if self.isDown() else QColor(PALETTE["surface"]))
        painter.setPen(PALETTE["surface"] if self.isDown() else line)
        painter.drawRect(box.adjusted(0, 0, -1, -1))
        middle = box.center()
        if self.kind == "minimize":
            painter.drawLine(box.left(), middle.y(), box.right(), middle.y())
        elif self.kind == "maximize":
            inner = side * 2 // 3
            painter.drawLine(box.left(), box.top() + inner, box.left() + inner, box.top() + inner)
            painter.drawLine(box.left() + inner, box.top(), box.left() + inner, box.top() + inner)
        else:
            for step in range(3, side - 3):
                painter.drawPoint(box.left() + step, box.top() + step)
                painter.drawPoint(box.right() - step, box.top() + step)
        painter.end()

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)


class TopBar(QFrame):
    """``title_bar`` is hidden where the system draws its own."""

    search_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        self.title_bar = QWidget(self)
        self.title_bar.setFixedHeight(px(32))
        row = QHBoxLayout(self.title_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.strip = TitleStrip("Bardo", parent=self.title_bar)
        self.strip.setFixedHeight(px(32))
        self.strip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.strip, stretch=1)
        self.minimize, self.maximize, self.close_button = (
            _WindowButton(kind, self.title_bar) for kind in ("minimize", "maximize", "close")
        )
        host = QFrame(self.title_bar)
        host.setObjectName("WindowButtons")
        buttons = QHBoxLayout(host)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(0)
        for button in (self.minimize, self.maximize, self.close_button):
            buttons.addWidget(button)
        row.addWidget(host)
        column.addWidget(self.title_bar)

        bar = QFrame(self)
        bar.setObjectName("MenuRow")
        bar.setFixedHeight(px(36))
        line = QHBoxLayout(bar)
        line.setContentsMargins(12, 0, 12, 0)
        line.setSpacing(4)
        self.mark = QLabel(bar)
        self.mark.setPixmap(mascot_pixmap(height=24))
        line.addWidget(self.mark)
        self.menus = QMenuBar(bar)
        self.menus.setNativeMenuBar(False)
        line.addWidget(self.menus, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.search = QPushButton(bar)
        self.search.setObjectName("SearchEverywhere")
        self.search.setCursor(Qt.CursorShape.IBeamCursor)
        self.search.setIcon(make_icon("search", PALETTE["text_muted"], 15))
        self.search.setIconSize(icon_size(15))
        self.search.setFixedSize(px(250), px(28))
        self.search.clicked.connect(self.search_requested.emit)
        line.addWidget(self.search)
        column.addWidget(bar)

    # ----- window buttons -----------------------------------------------------------------

    def drive(self, window: QWidget) -> None:
        """Connect the squares to ``window``."""
        self.minimize.clicked.connect(window.showMinimized)

        def toggle() -> None:
            window.showNormal() if window.isMaximized() else window.showMaximized()

        self.maximize.clicked.connect(toggle)
        self.close_button.clicked.connect(window.close)

    def is_caption(self, point: QPoint) -> bool:
        """``point`` (in this bar) is on the empty title: dragging it moves the window."""
        return self.title_bar.isVisible() and self.strip.geometry().contains(point)

    def set_narrow(self, narrow: bool) -> None:
        """Little room: the search shrinks to its icon."""
        self.search.setFixedWidth(px(36) if narrow else px(250))
        self.search.setText("" if narrow else self.search.toolTip())

    def set_search_text(self, text: str) -> None:
        self.search.setToolTip(text)
        self.search.setAccessibleName(text)
        self.search.setText(text if self.search.width() > px(100) else "")

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.EnabledChange:
            self.update()
        super().changeEvent(event)


class MenuBuilder:
    """Adds menus whose texts can be set again when the language changes."""

    def __init__(self, bar: QMenuBar, t: Callable[..., str]) -> None:
        self._bar, self._t = bar, t
        self._menus: list[tuple[QMenu, str]] = []
        self._actions: list[tuple[QAction, str, str]] = []
        self.by_key: dict[str, QAction] = {}

    def menu(self, key: str) -> QMenu:
        menu = self._bar.addMenu(self._t(key))
        self._menus.append((menu, key))
        return menu

    def add(self, menu: QMenu, key: str, run: Callable[[], object], keys: str = "") -> QAction:
        action = menu.addAction("")
        action.triggered.connect(partial(self._run, run))
        self._actions.append((action, key, keys))
        self.by_key[key] = action
        self._label(action, key, keys)
        return action

    def choices(self, menu: QMenu, options: list[tuple[str, str]], pick: Callable[[str], None]) -> dict[str, QAction]:
        """Exclusive options: (value, text key)."""
        group = QActionGroup(menu)
        made: dict[str, QAction] = {}
        for value, key in options:
            action = self.add(menu, key, partial(pick, value))
            action.setCheckable(True)
            group.addAction(action)
            made[value] = action
        return made

    @staticmethod
    def _run(run: Callable[[], object], _checked: bool = False) -> None:
        run()

    def _label(self, action: QAction, key: str, keys: str) -> None:
        action.setText(self._t(key) + (f"\t{keys}" if keys else ""))

    def retranslate(self) -> None:
        for menu, key in self._menus:
            menu.setTitle(self._t(key))
        for action, key, keys in self._actions:
            self._label(action, key, keys)
