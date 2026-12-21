"""Crisp stroke icons rendered from inline SVG, tinted on demand."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QIconEngine, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QWidget

from interface.styles.theme import PALETTE

# 24x24 line icons. Each value is the inner SVG markup; stroke colour is injected.
_ICONS: dict[str, str] = {
    "home": '<path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z"/>',
    "chat": '<path d="M20 11.5a7.5 7.5 0 0 1-10.9 6.7L4.5 19.5l1.3-4.2A7.5 7.5 0 1 1 20 11.5z"/>',
    "memory": (
        '<ellipse cx="12" cy="6" rx="7" ry="2.75"/>'
        '<path d="M5 6v12c0 1.5 3.1 2.75 7 2.75s7-1.25 7-2.75V6"/>'
        '<path d="M5 12c0 1.5 3.1 2.75 7 2.75s7-1.25 7-2.75"/>'
    ),
    "tools": ('<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M7.5 9.5 10 12l-2.5 2.5M12.5 14.5h4"/>'),
    "settings": (
        '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1"/>'
        '<circle cx="15" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="17" r="2"/>'
    ),
    "send": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "stop": '<rect x="7" y="7" width="10" height="10" rx="2" fill="{color}"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "trash": (
        '<path d="M4.5 7h15M10 11v6M14 11v6M6.5 7l.8 12a1.5 1.5 0 0 0 1.5 1.4h6.4'
        'a1.5 1.5 0 0 0 1.5-1.4l.8-12M9.5 7V4.5h5V7"/>'
    ),
    "refresh": '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4h-4"/>',
    "shield": '<path d="M12 3.5 19 6v5.5c0 4.2-3 7.9-7 9-4-1.1-7-4.8-7-9V6z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/>',
    "alert": '<path d="M12 4 3 19.5h18z"/><path d="M12 10v4.5M12 17.2v.1"/>',
    "folder": (
        '<path d="M3.5 7a1.5 1.5 0 0 1 1.5-1.5h4l2 2.2h8A1.5 1.5 0 0 1 20.5 9.2V17a1.5 1.5 0 0 1-1.5 1.5H5'
        'A1.5 1.5 0 0 1 3.5 17z"/>'
    ),
    "undo": '<path d="M8.5 5 4.5 9l4 4M4.5 9H14a5.5 5.5 0 0 1 0 11h-3"/>',
    "code": '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/>',
    "think": (
        '<path d="M9.5 17.5h5M10.5 20.5h3"/>'
        '<path d="M12 3.5a5.5 5.5 0 0 0-3.3 9.9c.6.5.8 1.1.8 1.8v.3h5v-.3c0-.7.2-1.3.8-1.8A5.5 5.5 0 0 0 12 3.5z"/>'
    ),
    "book": (
        '<path d="M5 5.5A1.5 1.5 0 0 1 6.5 4H19v14H6.5A1.5 1.5 0 0 0 5 19.5z"/>'
        '<path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19v-3M9 8h6"/>'
    ),
    "image": (
        '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.8"/>'
        '<path d="m4 18 5-5 4 4 3-3 4 4"/>'
    ),
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "mic": '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5"/>',
    "volume": '<path d="M4.5 9.5h3l4-3.5v12l-4-3.5h-3z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>',
    "copy": (
        '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/>'
        '<path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>'
    ),
    "edit": '<path d="M4.5 19.5h4l10-10-4-4-10 10z"/><path d="m13 7 4 4"/>',
    "pin": '<path d="M9 4.5h6l-1 5 3.5 3.5h-11L10 9.5z"/><path d="M12 13v6.5"/>',
    "file": (
        '<path d="M7 3.5h7l4.5 4.5V20a.5.5 0 0 1-.5.5H7a.5.5 0 0 1-.5-.5V4a.5.5 0 0 1 .5-.5z"/>'
        '<path d="M13.5 3.5V8.5h5M9.5 13h6M9.5 16.5h6"/>'
    ),
    "user": '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 19.5a7 7 0 0 1 14 0"/>',
    "chevron-right": '<path d="m9.5 6 6 6-6 6"/>',
    "chevron-down": '<path d="m6 9.5 6 6 6-6"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "sidebar": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15"/>',
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>'
    ),
    "moon": '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/>',
    "more": '<circle cx="6" cy="12" r="1.2" fill="{color}"/><circle cx="12" cy="12" r="1.2" fill="{color}"/>'
    '<circle cx="18" cy="12" r="1.2" fill="{color}"/>',
    "download": '<path d="M12 4.5v11M7 11l5 5 5-5M5 19.5h14"/>',
    "erase": '<path d="M5 7h14M9 7V5h6v2M7 7l1 12.5h8L17 7"/>',
}


def _svg_markup(name: str, color: str, stroke_width: float) -> bytes:
    body = _ICONS[name].replace("{color}", color)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke_width}" stroke-linecap="round" '
        f'stroke-linejoin="round">{body}</svg>'
    ).encode()


@lru_cache(maxsize=512)
def icon_pixmap(name: str, color: str, size: int = 18, stroke_width: float = 1.75) -> QPixmap:
    """Render a named icon into a device-pixel-ratio aware pixmap."""
    app = QGuiApplication.instance()
    dpr = app.devicePixelRatio() if isinstance(app, QGuiApplication) else 1.0
    pixmap = QPixmap(int(size * dpr), int(size * dpr))
    pixmap.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(_svg_markup(name, color, stroke_width)))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def _role_of(color: str) -> str | None:
    """The palette role whose current value is ``color`` (so the icon can follow the theme)."""
    if color in PALETTE:
        return color
    wanted = color.lower()
    return next((role for role, value in PALETTE.items() if value.lower() == wanted), None)


class _ThemedIconEngine(QIconEngine):
    """Draws the SVG in the palette role's *current* colour each time it is painted.

    Buttons keep the same QIcon across a theme change; their next repaint shows the new
    colour. Colours that are no palette role stay as given.
    """

    def __init__(self, name: str, role: str | None, color: str, stroke_width: float) -> None:
        super().__init__()
        self._name = name
        self._role = role
        self._color = color
        self._stroke = stroke_width
        self._cache: dict[tuple[int, int, int, str], QPixmap] = {}

    def _current_color(self) -> str:
        return PALETTE.get(self._role, self._color) if self._role else self._color

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        renderer = QSvgRenderer(QByteArray(_svg_markup(self._name, self._current_color(), self._stroke)))
        if mode == QIcon.Mode.Disabled:
            painter.setOpacity(0.4)
        renderer.render(painter, QRectF(rect))

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        key = (size.width(), size.height(), int(mode.value), self._current_color())
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint(painter, QRect(0, 0, size.width(), size.height()), mode, state)
        painter.end()
        if len(self._cache) > 16:
            self._cache.clear()
        self._cache[key] = pixmap
        return pixmap

    def clone(self) -> QIconEngine:
        return _ThemedIconEngine(self._name, self._role, self._color, self._stroke)


def make_icon(name: str, color: str, size: int = 18, stroke_width: float = 1.75) -> QIcon:
    """A QIcon for buttons that follows the theme when ``color`` is a palette colour."""
    del size  # the engine renders at whatever size the button asks for
    return QIcon(_ThemedIconEngine(name, _role_of(color), color, stroke_width))


_LABEL_ICON = "bardoIcon"


def set_label_icon(label: QLabel, name: str, color: str, size: int = 18, stroke_width: float = 1.75) -> None:
    """Show an icon in a QLabel; ``color`` is a palette role ("accent_text") or a colour.

    The label remembers what it shows, so :func:`refresh_label_icons` can redraw it in
    a new theme.
    """
    role = _role_of(color)
    label.setProperty(_LABEL_ICON, f"{name}|{role or color}|{size}|{stroke_width}")
    label.setPixmap(icon_pixmap(name, PALETTE.get(role, color) if role else color, size, stroke_width))


def refresh_label_icons(root: QWidget) -> None:
    """Redraw every label icon under ``root`` with the current palette."""
    for label in root.findChildren(QLabel):
        spec = label.property(_LABEL_ICON)
        if isinstance(spec, str) and spec:
            name, color, size, stroke = spec.split("|")
            set_label_icon(label, name, color, int(size), float(stroke))


def icon_size(size: int = 18) -> QSize:
    return QSize(size, size)
