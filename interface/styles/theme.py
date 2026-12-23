"""The global Qt stylesheet for Bardo, built from the design tokens in ``tokens.py``.

The look is System 7's: white panes with a black outline on a grey-blue desk, pixel
titles, buttons with a thick outline when Enter presses them. Components pick styles via
``objectName`` and a few dynamic properties (``tone``, ``severity``, ``level``,
``active``, ``category``); call :func:`repolish` after changing a property at runtime.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import QWidget

from interface.styles.tokens import DARK_PALETTE, FONT_SIZE, LIGHT_PALETTE, RADIUS, pill

_ASSETS = (Path(__file__).resolve().parent / "assets").as_posix()

# The active palette. Modules import this dict object; apply_appearance() swaps its
# contents in place at start-up, so everything built afterwards uses the chosen theme.
PALETTE: dict[str, str] = dict(DARK_PALETTE)

# Semantic colours used by painted widgets (status orb, activity dots, progress).
STATE_COLORS = {
    "idle": PALETTE["accent"],
    "thinking": PALETTE["violet"],
    "executing": PALETTE["warning"],
    "success": PALETTE["success"],
    "error": PALETTE["danger"],
}

FONT_FAMILY = '"Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", sans-serif'
CHROME_FONT = "Jersey 20"  # titles, menus and buttons (OFL, in styles/assets)
MONO_FAMILY = '"Cascadia Code", "JetBrains Mono", Consolas, monospace'


# ----- appearance: theme + text size --------------------------------------------------

UI_SCALE = 1.0
CURRENT_THEME = "dark"
THEME_CHOICE = "dark"  # what the user picked: "dark", "light" or "auto" (as Windows)
UI_SCALES = (0.9, 1.0, 1.1, 1.25, 1.5)


def _palettes() -> dict[str, dict[str, str]]:
    return {"dark": DARK_PALETTE, "light": LIGHT_PALETTE}


def system_theme() -> str:
    """The theme Windows uses for apps."""
    if sys.platform == "win32":
        import winreg

        try:
            path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
        except OSError:
            pass
    return "light"


_fonts_loaded = False


def load_fonts() -> None:
    """Register the pixel font (once the application exists)."""
    global _fonts_loaded
    if not _fonts_loaded and QGuiApplication.instance() is not None:
        _fonts_loaded = QFontDatabase.addApplicationFont(f"{_ASSETS}/Jersey20-Regular.ttf") >= 0


def apply_appearance(theme: str = "dark", scale: float = 1.0) -> None:
    """Choose theme and text size. Call before any widget is created (applies at start-up)."""
    global UI_SCALE, CURRENT_THEME, THEME_CHOICE
    THEME_CHOICE = theme if theme in (*_palettes(), "auto") else "dark"
    CURRENT_THEME = system_theme() if THEME_CHOICE == "auto" else THEME_CHOICE
    UI_SCALE = min(UI_SCALES, key=lambda value: abs(value - scale))
    PALETTE.clear()
    PALETTE.update(_palettes()[CURRENT_THEME])
    STATE_COLORS.update(
        idle=PALETTE["accent"],
        thinking=PALETTE["violet"],
        executing=PALETTE["warning"],
        success=PALETTE["success"],
        error=PALETTE["danger"],
    )


def px(value: float) -> int:
    """A size in pixels scaled with the text size (for fixed heights next to text)."""
    return round(value * UI_SCALE)


_FONT_SIZE = re.compile(r"font-size:\s*([\d.]+)px")


def scale_css(css: str) -> str:
    """Scale every ``font-size: Npx`` in a stylesheet by the chosen text size."""
    if UI_SCALE == 1.0:
        return css
    return _FONT_SIZE.sub(lambda m: f"font-size: {float(m.group(1)) * UI_SCALE:.1f}px", css)


def repolish(widget: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def set_tone(widget: QWidget, tone: str) -> None:
    """Set the ``tone`` property (success, danger, warning, info, muted) and repolish."""
    widget.setProperty("tone", tone)
    repolish(widget)


def build_stylesheet() -> str:
    """Return the global Qt stylesheet."""
    load_fonts()
    p = PALETTE
    a = _ASSETS
    fs = FONT_SIZE
    r = RADIUS
    mark = CURRENT_THEME  # the drawings inside check boxes and pop-up menus come in two colours
    line = f"1px solid {p['border_strong']}"
    rule = f"1px solid {p['border']}"
    chrome = f'font-family: "{CHROME_FONT}"; font-weight: 400;'
    return scale_css(f"""
    /* ---------- Base ---------- */
    QMainWindow, QWidget#RootWindow {{
        background-color: {p["bg_app"]};
        color: {p["text_primary"]};
        font-family: {FONT_FAMILY};
        font-size: {fs["body"]}px;
    }}
    QWidget {{
        color: {p["text_primary"]};
        background-color: transparent;
        font-family: {FONT_FAMILY};
    }}
    /* Dialogs are top-level: give them the app background (after the generic rule). */
    QDialog {{ background-color: {p["surface"]}; }}
    QToolTip {{
        background-color: {p["note"]};
        color: {p["note_text"]};
        border: {line};
        padding: 4px 8px;
    }}

    /* ---------- Top of the window ---------- */
    QFrame#TopBar {{ background-color: {p["bg_app"]}; border: none; }}
    QFrame#WindowButtons {{ border-bottom: {line}; background-color: {p["bg_app"]}; }}
    QFrame#MenuRow {{ background-color: {p["surface"]}; border-bottom: {line}; }}
    QMenuBar {{ background-color: transparent; {chrome} font-size: {fs["chrome"]}px; spacing: 0px; }}
    QMenuBar::item {{ {chrome} padding: 4px 10px; background-color: transparent; color: {p["text_primary"]}; }}
    QMenuBar::item:selected, QMenuBar::item:pressed {{
        background-color: {p["accent_fill"]};
        color: {p["on_accent"]};
    }}
    QPushButton#SearchEverywhere {{
        background-color: {p["surface"]};
        color: {p["text_muted"]};
        border: {line};
        padding: 2px 8px;
        text-align: left;
        font-family: {FONT_FAMILY};
        font-size: {fs["body"]}px;
    }}
    QPushButton#SearchEverywhere:hover {{ background-color: {p["surface_raised"]}; }}

    /* ---------- Side menu ---------- */
    QFrame#Sidebar {{ background-color: {p["bg_sidebar"]}; border-right: {line}; }}
    QLabel#ShelfStatus {{ {chrome} font-size: {fs["title"]}px; color: {p["text_muted"]}; }}

    /* ---------- Text ---------- */
    QLabel#PageTitle, QLabel#WelcomeTitle {{ font-size: {fs["display"]}px; font-weight: 600; }}
    QLabel#PageSubtitle, QLabel#EmptyBody, QLabel#BodyText, QLabel#FieldLabel {{
        font-size: {fs["body"]}px;
        color: {p["text_secondary"]};
    }}
    QLabel#SectionTitle, QLabel#CardHeading, QLabel#GroupLabel {{
        {chrome}
        font-size: {fs["chrome"]}px;
        color: {p["text_primary"]};
    }}
    QLabel#GroupLabel {{ font-size: {fs["title"]}px; color: {p["text_muted"]}; }}
    QLabel#ColumnHead {{ {chrome} font-size: {fs["title"]}px; color: {p["text_muted"]}; }}
    QLabel#SectionHint, QLabel#MutedText, QLabel#ComposerHint, QLabel#StatusDesc, QLabel#CardDetail,
    QLabel#MessageTime, QLabel#ActivityTime, QLabel#MessageStats, QLabel#ContextLabel {{
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
    }}
    QLabel#EmptyTitle {{ font-size: {fs["subtitle"]}px; font-weight: 600; }}
    QLabel#MemoryText, QLabel#CheckText, QLabel#ActivityText, QLabel#StatusTitle {{ font-size: {fs["body"]}px; }}
    QLabel#ToolTitle, QLabel#ToolName, QLabel#LinkCardTitle, QLabel#ConfirmTitle, QLabel#SettingTitle,
    QLabel#AlertTitle, QLabel#SecurityTitle {{ font-size: {fs["body"]}px; font-weight: 600; }}
    QLabel#ConfirmTitle {{ font-size: {fs["subtitle"]}px; }}
    QLabel#SecurityTitle {{ color: {p["success_text"]}; }}
    QLabel#MessageStats {{ padding-top: 2px; }}
    QLabel#PathText, QLabel#PathTextMuted, QLabel#AliasText, QLabel#AuditTool, QLabel#AuditArgs {{
        font-family: {MONO_FAMILY};
        font-size: {fs["caption"]}px;
    }}
    QLabel#PathTextMuted, QLabel#AuditArgs {{ color: {p["text_secondary"]}; }}
    QLabel#AliasText, QLabel#AuditTool {{ font-weight: 600; color: {p["accent_text"]}; }}
    QLabel#AuditSummary {{ font-size: {fs["caption"]}px; }}
    QLabel#DaySeparator {{ {chrome} font-size: {fs["title"]}px; color: {p["text_muted"]}; }}
    QLabel#SavedIndicator {{ font-size: {fs["caption"]}px; color: {p["success_text"]}; }}
    QLabel#CardTitle {{ font-size: {fs["caption"]}px; color: {p["text_secondary"]}; }}
    QLabel#CardValue {{ font-size: {fs["title"]}px; font-weight: 600; }}
    QLabel#Importance {{ font-size: {fs["caption"]}px; color: {p["warning_text"]}; }}
    QLabel#ActivityDot {{ background-color: {p["accent"]}; }}
    QLabel#ActivityDot[state="thinking"] {{ background-color: {p["violet"]}; }}
    QLabel#ActivityDot[state="executing"] {{ background-color: {p["warning"]}; }}
    QLabel#ActivityDot[state="success"] {{ background-color: {p["success"]}; }}
    QLabel#ActivityDot[state="error"] {{ background-color: {p["danger"]}; }}

    /* ---------- Boxes ---------- */
    QFrame#Card, QFrame#AuditItem, QFrame#ChangesCard, QFrame#Toast {{
        background-color: {p["surface"]};
        border: {line};
    }}
    QFrame#Divider {{ background-color: {p["border"]}; border: none; max-height: 1px; min-height: 1px; }}
    QFrame#PaneFooter {{ background-color: {p["bg_app"]}; border-top: {line}; }}
    QFrame#PaneHeader {{ background-color: {p["surface_raised"]}; border-bottom: {line}; }}
    QFrame#SuggestionBar {{ background-color: {p["note"]}; border: {line}; }}
    QLabel#LateTime {{ font-size: {fs["caption"]}px; font-weight: 700; }}
    QFrame#StickyNote QLabel#LateTime {{ color: {p["danger_text"]}; }}
    QLabel#JobTitle {{ font-size: {fs["body"]}px; font-weight: 600; color: {p["check_ink"]}; }}
    QLabel#JobText, QLabel#JobWho {{ font-size: {fs["caption"]}px; color: {p["check_ink"]}; }}
    QLabel#JobWho[late="true"] {{ font-weight: 700; color: {p["check_red"]}; }}
    QLabel#JobNumber {{ {chrome} font-size: {fs["title"]}px; color: {p["note_text"]}; }}
    QLabel#JobPrice {{ {chrome} font-size: {fs["chrome"]}px; color: {p["check_red"]}; }}
    QScrollArea#OverRoom, QScrollArea#OverRoom > QWidget, QScrollArea#OverRoom > QWidget > QWidget {{
        background: transparent;
    }}
    QPushButton#JobNext {{
        {chrome}
        font-size: {fs["title"]}px;
        color: {p["check_line"]};
        background: transparent;
        border: none;
        padding: 0px 4px;
        text-align: left;
    }}
    QPushButton#JobNext:hover {{ background-color: {p["overlay_strong"]}; }}
    QPlainTextEdit#StickyText, QPlainTextEdit#StickyText:focus {{
        background-color: transparent;
        color: {p["note_text"]};
        border: none;
        padding: 0px;
    }}
    QPushButton#StickyWhen {{
        font-family: {FONT_FAMILY};
        font-size: {fs["caption"]}px;
        background-color: transparent;
        color: {p["note_text"]};
        border: 1px solid transparent;
        padding: 1px 4px;
        text-align: left;
    }}
    QPushButton#StickyWhen[late="true"] {{ font-weight: 700; color: {p["danger_text"]}; }}
    QPushButton#StickyWhen:hover {{ background-color: {p["overlay_strong"]}; }}
    QFrame#StickyNote QCheckBox {{ color: {p["note_text"]}; }}
    QFrame#StickyNote QLabel, QFrame#SuggestionBar QLabel {{ color: {p["note_text"]}; }}
    QFrame#DropArea {{ border: 2px dashed {p["text_muted"]}; background-color: transparent; }}
    QFrame#IndexCard {{ background-color: {p["surface"]}; border: {line}; }}
    QFrame#IndexCardHead {{ border: none; border-bottom: 2px solid {p["accent"]}; }}
    QPushButton#Scrim {{ background-color: {p["scrim"]}; border: none; border-radius: 0px; }}
    QPushButton#Scrim:focus {{ border: none; }}

    /* ---------- Rows that open something ---------- */
    QPushButton#ListRow {{ background-color: transparent; border: none; padding: 0; text-align: left; }}
    QPushButton#ListRow:hover {{ background-color: {p["surface_hover"]}; }}
    QPushButton#ListRow[selected="true"] {{ background-color: {p["accent_fill"]}; }}
    QPushButton#ListRow[selected="true"] QLabel {{ color: {p["on_accent"]}; }}
    QPushButton#ListRow:focus {{ border: 1px solid {p["accent"]}; }}

    /* ---------- Tabs of a card file ---------- */
    QFrame#Segmented {{ background-color: transparent; border: none; }}
    QPushButton#SegmentButton {{
        {chrome}
        font-size: {fs["chrome"]}px;
        background-color: {p["bg_app"]};
        color: {p["text_primary"]};
        border: {line};
        border-top-left-radius: {r["md"]}px;
        border-top-right-radius: {r["md"]}px;
        padding: 5px 16px;
    }}
    QPushButton#SegmentButton:hover {{ background-color: {p["surface_hover"]}; }}
    QPushButton#SegmentButton:checked {{
        background-color: {p["surface"]};
        border-bottom: 1px solid {p["surface"]};
    }}
    QPushButton#SegmentButton:focus {{ color: {p["accent_text"]}; }}

    /* ---------- Control panels ---------- */
    QPushButton#StarButton {{
        background: transparent;
        border: none;
        padding: 0px 2px;
        font-size: {fs["subtitle"]}px;
        color: {p["text_muted"]};
        min-width: 20px;
    }}
    QPushButton#StarButton[filled="true"] {{ color: {p["warning_text"]}; }}
    QPushButton#StarButton:hover {{ color: {p["warning"]}; }}

    /* ---------- Search everywhere ---------- */
    QFrame#PaletteFrame {{ background-color: {p["surface"]}; border: 2px solid {p["border_strong"]}; }}
    QLineEdit#PaletteInput {{ font-size: {fs["subtitle"]}px; padding: 8px 10px; }}
    QListWidget#PaletteList {{ background: transparent; border: none; outline: none; }}
    QListWidget#PaletteList::item {{ padding: 8px 10px; color: {p["text_primary"]}; }}
    QListWidget#PaletteList::item:selected {{ background-color: {p["accent_fill"]}; color: {p["on_accent"]}; }}
    QListWidget#PaletteList::item:hover:!selected {{ background-color: {p["surface_hover"]}; }}

    /* ---------- Toast ---------- */
    QLabel#ToastText {{ font-size: {fs["body"]}px; }}
    QPushButton#ToastAction {{
        {chrome}
        font-size: {fs["chrome"]}px;
        background-color: transparent;
        border: none;
        padding: 4px 10px;
        color: {p["accent_text"]};
    }}
    QPushButton#ToastAction:hover {{ background-color: {p["surface_hover"]}; }}

    /* ---------- Menus ---------- */
    QMenu {{
        background-color: {p["surface"]};
        color: {p["text_primary"]};
        border: 1px solid {p["border_strong"]};
        border-right-width: 3px;
        border-bottom-width: 3px;
        padding: 4px 0px;
        {chrome}
        font-size: {fs["chrome"]}px;
    }}
    QMenu::item {{ padding: 5px 24px 5px 28px; background-color: transparent; }}
    QMenu::item:selected {{ background-color: {p["accent_fill"]}; color: {p["on_accent"]}; }}
    QMenu::item:disabled {{ color: {p["text_muted"]}; background-color: transparent; }}
    QMenu::separator {{ height: 1px; background-color: {p["border"]}; margin: 4px 0px; }}
    QMenu::indicator {{ width: 14px; height: 14px; margin-left: 8px; }}
    QMenu::indicator:checked {{ image: url({a}/dot-{mark}.svg); }}

    /* ---------- Alerts and feedback ---------- */
    QFrame#AlertBanner {{ background-color: {p["surface"]}; border: 3px double {p["danger"]}; }}
    QFrame#AlertBanner[severity="warning"] {{ background-color: {p["note"]}; border: {line}; }}
    QLabel#AlertTitle {{ color: {p["danger_text"]}; }}
    QLabel#AlertTitle[severity="warning"] {{ color: {p["note_text"]}; }}
    QLabel#AlertBody {{ font-size: {fs["caption"]}px; color: {p["text_secondary"]}; }}
    QFrame#AlertBanner[severity="warning"] QLabel {{ color: {p["note_text"]}; }}
    QLabel#Feedback {{ font-size: {fs["caption"]}px; color: {p["text_secondary"]}; }}
    QLabel#Feedback[tone="success"] {{ color: {p["success_text"]}; }}
    QLabel#Feedback[tone="danger"] {{ color: {p["danger_text"]}; }}
    QLabel#Feedback[tone="warning"] {{ color: {p["warning_text"]}; }}
    QLabel#Feedback[tone="info"] {{ color: {p["accent_text"]}; }}

    /* ---------- Labels with an outline ---------- */
    QLabel#Badge {{
        font-size: {fs["caption"]}px;
        padding: 2px 8px;
        background-color: {p["surface"]};
        border: {rule};
        color: {p["text_secondary"]};
    }}
    QLabel#Badge[tone="success"] {{
        border-color: {p["success"]};
        color: {p["success_text"]};
    }}
    QLabel#Badge[tone="warning"] {{ border-color: {p["warning"]}; color: {p["warning_text"]}; }}
    QLabel#Badge[tone="danger"] {{ border-color: {p["danger"]}; color: {p["danger_text"]}; }}
    QLabel#Badge[tone="info"] {{
        border-color: {p["accent"]};
        color: {p["accent_text"]};
    }}

    /* ---------- Buttons ---------- */
    QPushButton {{ {chrome} font-size: {fs["chrome"]}px; }}
    QPushButton#PrimaryButton, QPushButton#SecondaryButton, QPushButton#ToggleChip,
    QPushButton#SendButton, QPushButton#StopButton, QMessageBox QPushButton, QDialogButtonBox QPushButton {{
        {chrome}
        font-size: {fs["chrome"]}px;
        background-color: {p["surface"]};
        color: {p["text_primary"]};
        border: {line};
        border-radius: {r["md"]}px;
        padding: 4px 14px;
    }}
    /* The button Enter presses has the thick outline. */
    QPushButton#PrimaryButton, QPushButton#SendButton, QMessageBox QPushButton:default,
    QDialogButtonBox QPushButton:default {{
        border: 3px solid {p["border_strong"]};
        border-radius: {r["lg"]}px;
        padding: 3px 14px;
    }}
    QMessageBox QPushButton, QDialogButtonBox QPushButton {{ min-width: 72px; }}
    QPushButton#PrimaryButton:hover, QPushButton#SecondaryButton:hover, QPushButton#ToggleChip:hover,
    QPushButton#SendButton:hover, QPushButton#StopButton:hover, QMessageBox QPushButton:hover,
    QDialogButtonBox QPushButton:hover {{ background-color: {p["surface_hover"]}; }}
    QPushButton#PrimaryButton:pressed, QPushButton#SecondaryButton:pressed, QPushButton#ToggleChip:pressed,
    QPushButton#SendButton:pressed, QPushButton#StopButton:pressed,
    QMessageBox QPushButton:pressed, QDialogButtonBox QPushButton:pressed {{
        background-color: {p["border_strong"]};
        color: {p["surface"]};
    }}
    QPushButton#PrimaryButton:disabled, QPushButton#SecondaryButton:disabled, QPushButton#ToggleChip:disabled,
    QPushButton#SendButton:disabled {{ color: {p["text_muted"]}; border-color: {p["border"]}; }}
    QPushButton#ToggleChip:checked {{ background-color: {p["user"]}; color: {p["accent_text"]}; }}
    QPushButton#GhostButton, QPushButton#IconButton {{
        background-color: transparent;
        color: {p["text_secondary"]};
        border: 1px solid transparent;
        border-radius: {r["sm"]}px;
        padding: 4px 8px;
    }}
    QPushButton#IconButton {{ padding: 4px; }}
    QPushButton#GhostButton:hover, QPushButton#IconButton:hover {{
        background-color: {p["overlay_strong"]};
        color: {p["text_primary"]};
    }}
    QPushButton#GhostButton:disabled {{ color: {p["text_muted"]}; }}
    QPushButton#IconButton[danger="true"]:hover {{ background-color: {p["danger_strong"]}; }}
    QPushButton#IconButton[recording="true"], QPushButton#ToggleChip[recording="true"] {{
        background-color: {p["danger"]};
    }}
    QPushButton#IconButton[speaking="true"] {{ background-color: {p["accent_soft"]}; }}
    QPushButton#TextAction, QPushButton#ThinkingToggle {{
        font-family: {FONT_FAMILY};
        font-size: {fs["caption"]}px;
        background-color: transparent;
        border: 1px solid transparent;
        color: {p["text_muted"]};
        padding: 3px 6px;
        text-align: left;
    }}
    QPushButton#TextAction:hover, QPushButton#ThinkingToggle:hover {{ color: {p["text_primary"]}; }}
    QPushButton#ThinkingToggle[live="true"] {{ color: {p["accent_text"]}; }}
    QPushButton#TextAction[speaking="true"] {{ color: {p["accent_text"]}; }}
    QPushButton#ThumbRemove {{ background-color: {p["scrim"]}; border: none; border-radius: {pill(20)}px; }}
    QPushButton#ThumbRemove:hover {{ background-color: {p["danger"]}; }}

    /* ---------- Fields ---------- */
    QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QDateTimeEdit {{
        background-color: {p["input"]};
        color: {p["text_primary"]};
        border: {line};
        padding: 6px 8px;
        min-height: 18px;
        font-size: {fs["body"]}px;
        selection-background-color: {p["accent_fill"]};
        selection-color: {p["on_accent"]};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
    QDateTimeEdit:focus {{
        border: 2px solid {p["accent"]};
        padding: 5px 7px;
    }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {p["text_muted"]}; }}
    /* Pop-up menus: a hard shadow and a triangle. */
    QComboBox {{
        {chrome}
        font-size: {fs["title"]}px;
        background-color: {p["surface"]};
        color: {p["text_primary"]};
        border: 1px solid {p["border_strong"]};
        border-right-width: 3px;
        border-bottom-width: 3px;
        padding: 3px 28px 3px 10px;
        min-height: 20px;
    }}
    QComboBox:hover {{ background-color: {p["surface_hover"]}; }}
    QComboBox:focus {{ border-color: {p["accent"]}; }}
    QComboBox QLineEdit {{ border: none; background: transparent; padding: 0px; }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        width: 24px;
        border: none;
    }}
    QComboBox::down-arrow {{ image: url({a}/caret-down-{mark}.svg); width: 11px; height: 11px; }}
    QComboBox QAbstractItemView {{
        background-color: {p["surface"]};
        color: {p["text_primary"]};
        border: {line};
        outline: none;
        selection-background-color: {p["accent_fill"]};
        selection-color: {p["on_accent"]};
    }}
    QSpinBox, QDoubleSpinBox {{ padding-right: 24px; }}
    QDateTimeEdit::drop-down, QDateEdit::drop-down {{ subcontrol-position: center right; width: 24px; border: none; }}
    QDateTimeEdit::down-arrow, QDateEdit::down-arrow {{
        image: url({a}/caret-down-{mark}.svg);
        width: 11px;
        height: 11px;
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        width: 20px;
        border: none;
        border-left: {line};
        background: {p["surface_raised"]};
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-position: top right;
        margin: 1px 1px 0px 0px;
        border-bottom: {line};
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-position: bottom right;
        margin: 0px 1px 1px 0px;
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background-color: {p["surface_hover"]}; }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({a}/caret-up-{mark}.svg); width: 9px; height: 9px; }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: url({a}/caret-down-{mark}.svg);
        width: 9px;
        height: 9px;
    }}
    /* Written on the lines of a guest check. */
    QLineEdit#CheckField, QDoubleSpinBox#CheckField, QDateEdit#CheckField, QDoubleSpinBox#CheckTotal {{
        background: transparent;
        border: none;
        color: {p["check_ink"]};
        padding: 0px 8px;
        min-height: 0px;
        font-weight: 600;
    }}
    QDoubleSpinBox#CheckTotal {{ {chrome} font-size: {fs["display"]}px; font-weight: 400; color: {p["check_red"]}; }}
    QLineEdit#CheckField:hover, QDoubleSpinBox#CheckField:hover, QDateEdit#CheckField:hover,
    QDoubleSpinBox#CheckTotal:hover {{ background-color: {p["overlay"]}; }}
    QLineEdit#CheckField:focus, QDoubleSpinBox#CheckField:focus, QDateEdit#CheckField:focus,
    QDoubleSpinBox#CheckTotal:focus {{
        background-color: {p["check_paper"]};
        border: 2px solid {p["check_line"]};
        padding: 0px 6px;
    }}
    QDateEdit#CheckField, QDateEdit#CheckField:focus {{ padding: 0px 2px; }}
    FieldGrid QLineEdit, FieldGrid QDoubleSpinBox {{ min-height: {px(24)}px; }}
    FieldGrid QComboBox {{ min-height: {px(28)}px; }}
    QFrame#StepCard {{ background-color: {p["surface"]}; border: {line}; }}
    QLabel#StepNumber {{
        {chrome}
        font-size: {fs["title"]}px;
        color: {p["on_accent"]};
        background-color: {p["accent_fill"]};
    }}
    QLabel#CheckPrice {{ {chrome} font-size: {fs["figure"]}px; color: {p["check_red"]}; }}
    QLabel#CheckDetails {{ font-size: {fs["body"]}px; color: {p["check_ink"]}; }}
    QPushButton#CheckLink {{
        font-size: {fs["caption"]}px;
        color: {p["check_red"]};
        background: transparent;
        border: none;
        padding: 0px;
        text-align: left;
        text-decoration: underline;
    }}
    QCheckBox#CheckBox {{ color: {p["check_ink"]}; }}
    QCheckBox, QRadioButton {{ spacing: 10px; font-size: {fs["body"]}px; }}
    QCheckBox::indicator, QRadioButton::indicator {{
        width: 14px;
        height: 14px;
        border: {line};
        background-color: {p["input"]};
    }}
    QRadioButton::indicator {{ border-radius: 7px; }}
    QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ background-color: {p["surface_hover"]}; }}
    QCheckBox::indicator:checked {{ image: url({a}/cross-{mark}.svg); }}
    QRadioButton::indicator:checked {{ image: url({a}/dot-{mark}.svg); }}
    QSlider::groove:horizontal {{ height: 4px; border: {line}; background: {p["bg_app"]}; }}
    QSlider::handle:horizontal {{
        width: 12px;
        margin: -8px 0px;
        border: {line};
        background: {p["surface"]};
    }}

    /* ---------- Chat ---------- */
    QFrame#Composer {{ background-color: transparent; border: none; }}
    QPlainTextEdit#ComposerInput, QLineEdit#ComposerInput {{ padding: 8px 10px; font-size: {fs["body"]}px; }}
    QPlainTextEdit#ComposerInput:focus, QLineEdit#ComposerInput:focus {{ padding: 7px 9px; }}
    QFrame#UserBubble {{ background-color: {p["user"]}; border: {line}; }}
    QLabel#MessageRole {{ font-size: {fs["caption"]}px; font-weight: 600; }}
    QLabel#ImageThumb {{ border: {line}; }}
    QFrame#ConfirmCard {{ background-color: {p["surface"]}; border: 5px double {p["border_strong"]}; }}
    QFrame#ConfirmCard[settled="true"] {{ background-color: transparent; border: {rule}; }}
    QLabel#ConfirmWhat {{
        background-color: {p["surface_raised"]};
        border: {rule};
        padding: 8px;
        font-family: {MONO_FAMILY};
        font-size: {fs["caption"]}px;
    }}
    QLabel#DiffCount {{ font-size: {fs["caption"]}px; font-weight: 600; }}
    QLabel#DiffCount[tone="success"] {{ color: {p["success_text"]}; }}
    QLabel#DiffCount[tone="danger"] {{ color: {p["danger_text"]}; }}
    QPushButton#DiffFile {{
        font-family: {FONT_FAMILY};
        font-size: {fs["body"]}px;
        background-color: transparent;
        color: {p["text_secondary"]};
        border: 1px solid transparent;
        padding: 4px;
        text-align: left;
    }}
    QPushButton#DiffFile:hover, QPushButton#DiffFile:checked {{
        background-color: {p["surface_hover"]};
        color: {p["text_primary"]};
    }}
    QPlainTextEdit#DiffView {{
        background-color: {p["code_bg"]};
        color: {p["code_text"]};
        border: {rule};
        padding: 4px;
        font-family: {MONO_FAMILY};
        font-size: {fs["caption"]}px;
    }}
    QFrame#FileChip {{ background-color: {p["surface"]}; border: {line}; }}
    QFrame#FileChip:hover {{ background-color: {p["surface_hover"]}; }}
    QLabel#FileChipText {{ font-size: {fs["caption"]}px; }}
    QPushButton#SourceChip {{
        font-family: {FONT_FAMILY};
        font-size: {fs["caption"]}px;
        background-color: {p["surface"]};
        border: {line};
        padding: 2px 9px 2px 6px;
        color: {p["text_secondary"]};
    }}
    QPushButton#SourceChip:hover {{ background-color: {p["surface_hover"]}; color: {p["text_primary"]}; }}
    QFrame#SpeechBubble {{ background-color: {p["surface"]}; border: {line}; border-radius: {r["lg"]}px; }}
    QLabel#SpeechText {{ font-size: {fs["body"]}px; }}
    QFrame#ThinkingBody {{ border: none; border-left: 2px solid {p["border"]}; background-color: transparent; }}
    QTextBrowser#ThinkingText {{
        background-color: transparent;
        border: none;
        color: {p["text_muted"]};
        font-size: {fs["caption"]}px;
    }}
    QTextBrowser#MessageContent {{ background-color: transparent; border: none; font-size: {fs["body"]}px; }}
    QListWidget#ConversationList {{
        background-color: transparent;
        border: none;
        outline: none;
        font-size: {fs["body"]}px;
    }}
    QListWidget#ConversationList::item {{ padding: 8px 12px; color: {p["text_primary"]}; border: none; }}
    QListWidget#ConversationList::item:hover {{ background-color: {p["surface_hover"]}; }}
    QListWidget#ConversationList::item:selected {{ background-color: {p["accent_fill"]}; color: {p["on_accent"]}; }}
    QListWidget#ConversationList::item:disabled {{
        background-color: transparent;
        color: {p["text_muted"]};
        {chrome}
        font-size: {fs["title"]}px;
    }}

    /* ---------- Bars ---------- */
    QProgressBar {{
        background-color: {p["surface"]};
        border: {line};
        max-height: 11px;
        min-height: 11px;
    }}
    QProgressBar::chunk {{ background-color: {p["accent"]}; width: 6px; margin-right: 2px; }}
    QProgressBar[level="warning"]::chunk {{ background-color: {p["warning"]}; }}
    QProgressBar[level="critical"]::chunk {{ background-color: {p["danger"]}; }}

    /* ---------- Dialogs ---------- */
    QMessageBox {{ background-color: {p["surface"]}; }}
    QMessageBox QLabel {{ font-size: {fs["body"]}px; }}

    /* ---------- Scroll bars ---------- */
    QScrollArea {{ border: none; background-color: transparent; }}
    QScrollArea > QWidget > QWidget {{ background-color: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {p["scrollbar"]}; min-height: 32px; }}
    QScrollBar::handle:vertical:hover {{ background: {p["scrollbar_hover"]}; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {p["scrollbar"]}; min-width: 32px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ background: none; width: 0px; height: 0px; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

    /* ---------- Keyboard focus (buttons only take focus from Tab) ---------- */
    /* ID rules outrank a bare :focus, so every styled button needs its own focus selector. */
    QPushButton#DiffFile:focus, QPushButton#GhostButton:focus,
    QPushButton#IconButton:focus, QPushButton#PrimaryButton:focus, QPushButton#SecondaryButton:focus,
    QPushButton#SendButton:focus, QPushButton#SourceChip:focus, QPushButton#StopButton:focus,
    QPushButton#ThinkingToggle:focus, QPushButton#TextAction:focus, QPushButton#ToastAction:focus,
    QPushButton#ToggleChip:focus, QPushButton#SearchEverywhere:focus, QToolButton:focus {{
        border-color: {p["accent"]};
    }}
    QCheckBox:focus, QRadioButton:focus {{ color: {p["accent_text"]}; }}
    QScrollArea#MessagesScroll:focus {{ border: 1px solid {p["accent_soft"]}; }}
    """)
