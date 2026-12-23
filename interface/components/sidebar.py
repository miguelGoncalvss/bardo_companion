"""The side menu: pixel pictures of the pages, and Bardo's lute telling how he is."""

from __future__ import annotations

from typing import ClassVar

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from core.states import BardoState
from interface.components.shelf import ShelfButton
from interface.components.status_indicator import StatusIndicator
from interface.motion import animate_width
from interface.styles.theme import px
from localization.i18n import TranslationManager


class Sidebar(QFrame):
    """Pages at the top; the lute and the settings at the bottom."""

    page_selected = Signal(int)

    NAV_ITEMS: ClassVar[list[tuple[str, str]]] = [
        ("ic-home", "nav.home"),
        ("ic-chat", "nav.chat"),
        ("ic-note", "nav.notebook"),
        ("ic-print", "nav.print"),
        ("ic-memory", "nav.memory"),
        ("ic-know", "nav.knowledge"),
        ("ic-settings", "nav.settings"),
    ]

    FULL_WIDTH = 124
    COMPACT_WIDTH = 56

    def __init__(self, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self._compact = False
        self.setObjectName("Sidebar")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedWidth(px(self.FULL_WIDTH))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 8, 4, 8)
        layout.setSpacing(4)
        self._buttons: list[ShelfButton] = []
        for index, (picture, _key) in enumerate(self.NAV_ITEMS):
            button = ShelfButton(picture, self)
            button.clicked.connect(lambda _checked=False, i=index: self._on_nav_clicked(i))
            self._buttons.append(button)
        for button in self._buttons[:-1]:
            layout.addWidget(button)
        layout.addStretch(1)

        self._status_frame = QWidget(self)
        status = QVBoxLayout(self._status_frame)
        status.setContentsMargins(4, 0, 0, 8)
        status.setSpacing(4)
        self._status_indicator = StatusIndicator(i18n=i18n, orb_size=40, parent=self._status_frame, lute=True)
        self._status_indicator.set_compact(True)
        self._status_indicator.title_changed.connect(self._show_status)
        status.addWidget(self._status_indicator, alignment=Qt.AlignmentFlag.AlignHCenter)
        self._status_label = QLabel(self._status_frame)
        self._status_label.setObjectName("ShelfStatus")
        self._status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status.addWidget(self._status_label)
        layout.addWidget(self._status_frame)
        layout.addWidget(self._buttons[-1])

        self._active_index = 0
        self.set_active_index(0)
        self.retranslate()

    def _show_status(self, title: str) -> None:
        room = px(self.FULL_WIDTH) - 12
        self._status_label.setText(
            self._status_label.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, room)
        )

    # ----- keyboard ----------------------------------------------------------------------

    def keyPressEvent(self, event) -> None:
        """↑/↓ move between the pages; Enter/Space opens the page."""
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self._buttons:
            focused = next((i for i, b in enumerate(self._buttons) if b.hasFocus()), self._active_index)
            step = -1 if event.key() == Qt.Key.Key_Up else 1
            self._buttons[(focused + step) % len(self._buttons)].setFocus(Qt.FocusReason.TabFocusReason)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            chosen = next((i for i, b in enumerate(self._buttons) if b.hasFocus()), None)
            if chosen is not None:
                self._on_nav_clicked(chosen)
                return
        super().keyPressEvent(event)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.focus_navigation()  # F6 lands here: put focus on the active page button

    def focus_navigation(self) -> None:
        self._buttons[self._active_index].setFocus(Qt.FocusReason.TabFocusReason)

    # ----- pages ---------------------------------------------------------------------------

    def _on_nav_clicked(self, index: int) -> None:
        self.set_active_index(index)
        self.page_selected.emit(index)

    def set_active_index(self, index: int) -> None:
        self._active_index = index
        for number, button in enumerate(self._buttons):
            button.set_selected(number == index)

    def set_compact(self, compact: bool, animate: bool = False) -> None:
        """Pictures only (names move into tooltips), for narrow windows or by choice."""
        if compact == self._compact:
            return
        self._compact = compact
        width = px(self.COMPACT_WIDTH if compact else self.FULL_WIDTH)
        if not animate:
            self._apply_layout(compact)
            animate_width(self, width, duration=0)
        elif compact:
            animate_width(self, width, content_width=px(self.FULL_WIDTH), on_done=lambda: self._apply_layout(True))
        else:
            self._apply_layout(False)
            animate_width(self, width, content_width=px(self.FULL_WIDTH))

    def _apply_layout(self, compact: bool) -> None:
        if compact != self._compact:
            return  # the user changed their mind mid-animation
        for button in self._buttons:
            button.set_compact(compact)
        self._status_label.setVisible(not compact)

    @property
    def compact(self) -> bool:
        return self._compact

    # ----- Bardo ------------------------------------------------------------------------------

    def status_card(self) -> QWidget:
        """The lute (anchor for Bardo's speech bubble)."""
        return self._status_frame

    def set_mood(self, mood: str | None, detail: str = "") -> None:
        self._status_indicator.set_mood(mood, detail)

    def set_accessory(self, accessory: str | None) -> None:
        self._status_indicator.set_accessory(accessory)

    def wave(self) -> None:
        self._status_indicator.wave()

    def set_state(self, state: BardoState) -> None:
        self._status_indicator.set_state(state)

    def retranslate(self) -> None:
        for button, (_picture, key) in zip(self._buttons, self.NAV_ITEMS, strict=True):
            button.set_label(self._i18n.t(key))
        self._status_indicator.retranslate()
