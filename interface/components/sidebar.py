"""Navigation sidebar for Bardo."""

from __future__ import annotations

from typing import ClassVar

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from config.settings import APP_VERSION
from core.states import BardoState
from interface.components.icons import icon_size, make_icon
from interface.components.mascot import mascot_pixmap
from interface.components.status_indicator import StatusIndicator
from interface.motion import animate_width
from interface.styles.theme import PALETTE, px, repolish
from localization.i18n import TranslationManager


class Sidebar(QFrame):
    """Left navigation rail with brand identity, page buttons, and live AI status."""

    page_selected = Signal(int)
    new_chat_requested = Signal()
    theme_toggle_requested = Signal()
    collapse_toggle_requested = Signal()

    NAV_ITEMS: ClassVar[list[tuple[str, str]]] = [
        ("home", "nav.home"),
        ("chat", "nav.chat"),
        ("memory", "nav.memory"),
        ("book", "nav.knowledge"),
        ("settings", "nav.settings"),
    ]

    FULL_WIDTH = 232
    COMPACT_WIDTH = 68

    def __init__(self, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self._compact = False
        self.setObjectName("Sidebar")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedWidth(self.FULL_WIDTH)

        layout = QVBoxLayout(self)
        self._layout = layout
        layout.setContentsMargins(16, 20, 16, 16)
        layout.setSpacing(4)

        # Brand header: logo mark + name + version
        brand = QHBoxLayout()
        self._brand_layout = brand
        brand.setContentsMargins(8, 0, 0, 0)
        brand.setSpacing(12)
        mark = QLabel(self)
        mark.setPixmap(mascot_pixmap(height=37))
        mark.setFixedSize(32, 37)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand.addWidget(mark)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        self._brand_title = QLabel(self)
        self._brand_title.setObjectName("BrandTitle")
        self._version_badge = QLabel(self)
        self._version_badge.setObjectName("BrandSubtitle")
        brand_text.addWidget(self._brand_title)
        brand_text.addWidget(self._version_badge)
        brand.addLayout(brand_text, stretch=1)
        layout.addLayout(brand)

        layout.addSpacing(24)

        # One click from anywhere: a new chat.
        self._new_chat_btn = QPushButton(self)
        self._new_chat_btn.setObjectName("NewChatButton")
        self._new_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_chat_btn.setIcon(make_icon("plus", PALETTE["accent_text"], 16))
        self._new_chat_btn.setIconSize(icon_size(16))
        self._new_chat_btn.setFixedHeight(px(36))
        self._new_chat_btn.clicked.connect(self.new_chat_requested.emit)
        layout.addWidget(self._new_chat_btn)
        layout.addSpacing(12)

        self._buttons: list[QPushButton] = []
        for idx, (_icon, _key) in enumerate(self.NAV_ITEMS):
            btn = QPushButton(self)
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIconSize(icon_size(18))
            btn.setFixedHeight(px(36))
            btn.clicked.connect(lambda _checked=False, page_idx=idx: self._on_nav_clicked(page_idx))
            layout.addWidget(btn)
            self._buttons.append(btn)

        layout.addStretch(1)

        # Collapse to an icon rail (or expand back), whatever the window width.
        self._collapse_btn = QPushButton(self)
        self._collapse_btn.setObjectName("NavButton")
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.setIconSize(icon_size(18))
        self._collapse_btn.setFixedHeight(px(36))
        self._collapse_btn.clicked.connect(self.collapse_toggle_requested.emit)
        layout.addWidget(self._collapse_btn)

        # One click from anywhere: dark ⇄ light.
        self._theme_btn = QPushButton(self)
        self._theme_btn.setObjectName("NavButton")
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.setIconSize(icon_size(18))
        self._theme_btn.setFixedHeight(px(36))
        self._theme_btn.clicked.connect(self.theme_toggle_requested.emit)
        layout.addWidget(self._theme_btn)
        layout.addSpacing(8)

        status_frame = QFrame(self)
        status_frame.setObjectName("SidebarStatus")
        status_layout = QVBoxLayout(status_frame)
        self._status_frame = status_frame
        self._status_layout = status_layout
        status_layout.setContentsMargins(12, 12, 12, 12)
        self._status_indicator = StatusIndicator(i18n=self._i18n, orb_size=40, parent=status_frame, lute=True)
        status_layout.addWidget(self._status_indicator)
        layout.addWidget(status_frame)

        self._active_index = 0
        self.set_active_index(0)
        self.retranslate()

    def keyPressEvent(self, event) -> None:
        """↑/↓ move between the navigation buttons; Enter/Space opens the page."""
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

    def _on_nav_clicked(self, index: int) -> None:
        self.set_active_index(index)
        self.page_selected.emit(index)

    def set_active_index(self, index: int) -> None:
        self._active_index = index
        for idx, (btn, (icon_name, _key)) in enumerate(zip(self._buttons, self.NAV_ITEMS, strict=True)):
            active = idx == index
            btn.setProperty("active", active)
            color = PALETTE["accent"] if active else PALETTE["text_muted"]
            btn.setIcon(make_icon(icon_name, color, 18))
            repolish(btn)

    def set_compact(self, compact: bool, animate: bool = False) -> None:
        """Icon-only rail for narrow windows (labels move into tooltips).

        ``animate`` slides the edge: collapsing keeps the full layout until the edge has
        passed over the labels; expanding shows them first and reveals them.
        """
        if compact == self._compact:
            return
        self._compact = compact
        width = self.COMPACT_WIDTH if compact else self.FULL_WIDTH
        if not animate:
            self._apply_layout(compact)
            animate_width(self, width, duration=0)
        elif compact:
            animate_width(self, width, content_width=self.FULL_WIDTH, on_done=lambda: self._apply_layout(True))
        else:
            self._apply_layout(False)
            animate_width(self, width, content_width=self.FULL_WIDTH)

    def _apply_layout(self, compact: bool) -> None:
        if compact != self._compact:
            return  # the user changed their mind mid-animation
        self._layout.setContentsMargins(*((12, 20, 12, 16) if compact else (16, 20, 16, 16)))
        self._brand_layout.setContentsMargins(8, 0, 0, 0)
        self._brand_title.setVisible(not compact)
        self._version_badge.setVisible(not compact)
        self._status_layout.setContentsMargins(*((4, 8, 4, 8) if compact else (12, 10, 12, 10)))
        self._status_indicator.set_compact(compact)
        self.retranslate()

    @property
    def compact(self) -> bool:
        return self._compact

    def status_card(self) -> QWidget:
        """The mascot card (anchor for the mascot's speech bubble)."""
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
        name = self._i18n.t("app.name")
        self._brand_title.setText(name[:1].upper() + name[1:].lower())
        self._brand_title.setToolTip(self._i18n.t("app.tagline"))
        self._version_badge.setText(self._i18n.t("app.version_badge", version=APP_VERSION.removesuffix(".0")))
        for btn, (_icon, key) in zip(self._buttons, self.NAV_ITEMS, strict=True):
            label = self._i18n.t(key)
            btn.setText("" if self._compact else f"  {label}")
            btn.setToolTip(label if self._compact else "")
            btn.setProperty("compact", self._compact)
            repolish(btn)
        new_chat = self._i18n.t("chat.new_conversation")
        self._new_chat_btn.setText("" if self._compact else f"  {new_chat}")
        self._new_chat_btn.setToolTip(new_chat if self._compact else "")
        self._new_chat_btn.setAccessibleName(new_chat)
        self._new_chat_btn.setProperty("compact", self._compact)
        repolish(self._new_chat_btn)
        self._refresh_theme_button()
        self._status_indicator.retranslate()

    def _refresh_theme_button(self) -> None:
        from interface.styles import theme

        to_light = theme.CURRENT_THEME == "dark"
        label = self._i18n.t("sidebar.theme_light" if to_light else "sidebar.theme_dark")
        collapse = self._i18n.t("nav.expand" if self._compact else "nav.collapse")
        self._collapse_btn.setIcon(make_icon("sidebar", PALETTE["text_muted"], 18))
        self._collapse_btn.setText("" if self._compact else f"  {collapse}")
        self._collapse_btn.setToolTip(collapse if self._compact else "")
        self._collapse_btn.setAccessibleName(collapse)
        self._collapse_btn.setProperty("compact", self._compact)
        repolish(self._collapse_btn)
        self._theme_btn.setIcon(make_icon("sun" if to_light else "moon", PALETTE["text_muted"], 18))
        self._theme_btn.setText("" if self._compact else f"  {label}")
        self._theme_btn.setToolTip(label if self._compact else "")
        self._theme_btn.setAccessibleName(label)
        self._theme_btn.setProperty("compact", self._compact)
        repolish(self._theme_btn)
