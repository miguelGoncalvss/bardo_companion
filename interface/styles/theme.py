"""The global Qt stylesheet for Bardo, built from the design tokens in ``tokens.py``.

A calm, neutral dark theme with a single accent colour. Components pick styles via
``objectName`` and a few dynamic properties (``tone``, ``severity``, ``level``,
``active``, ``category``); call :func:`repolish` after changing a property at runtime.
"""

from __future__ import annotations

import re
from pathlib import Path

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
MONO_FAMILY = '"Cascadia Code", "JetBrains Mono", Consolas, monospace'


# ----- appearance: theme + text size --------------------------------------------------

UI_SCALE = 1.0
CURRENT_THEME = "dark"
UI_SCALES = (0.9, 1.0, 1.1, 1.25, 1.5)


def _palettes() -> dict[str, dict[str, str]]:
    return {"dark": DARK_PALETTE, "light": LIGHT_PALETTE}


def apply_appearance(theme: str = "dark", scale: float = 1.0) -> None:
    """Choose theme and text size. Call before any widget is created (applies at start-up)."""
    global UI_SCALE, CURRENT_THEME
    CURRENT_THEME = theme if theme in _palettes() else "dark"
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
    p = PALETTE
    a = _ASSETS
    fs = FONT_SIZE
    r = RADIUS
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
    QDialog {{
        background-color: {p["bg_app"]};
    }}
    QToolTip {{
        background-color: {p["surface_raised"]};
        color: {p["text_primary"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["sm"]}px;
        padding: 5px 8px;
    }}

    /* ---------- Sidebar ---------- */
    QFrame#Sidebar {{
        background-color: {p["bg_sidebar"]};
        border-right: 1px solid {p["border"]};
    }}
    QLabel#BrandMark {{
        background-color: {p["accent_fill"]};
        color: {p["on_accent"]};
        border-radius: {r["md"]}px;
        font-size: {fs["subtitle"]}px;
        font-weight: 600;
    }}
    QLabel#BrandTitle {{
        font-size: {fs["subtitle"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#BrandSubtitle {{
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
    }}
    QLabel#SidebarCaption {{
        font-size: {fs["caption"]}px;
        font-weight: 600;
        color: {p["text_muted"]};
        padding-left: 10px;
    }}
    QPushButton#NavButton {{
        text-align: left;
        padding: 8px 10px;
        border-radius: {r["md"]}px;
        border: none;
        background-color: transparent;
        color: {p["text_secondary"]};
        font-size: {fs["body"]}px;
        font-weight: 500;
    }}
    QPushButton#NavButton:hover {{
        background-color: {p["overlay"]};
        color: {p["text_primary"]};
    }}
    QPushButton#NewChatButton {{
        text-align: left;
        padding: 8px 12px;
        border-radius: {r["md"]}px;
        border: 1px solid {p["accent_border"]};
        background-color: {p["accent_soft"]};
        color: {p["accent_text"]};
        font-size: {fs["body"]}px;
        font-weight: 600;
    }}
    QPushButton#NewChatButton:hover {{ background-color: {p["accent_strong"]}; }}
    QPushButton#NewChatButton[compact="true"] {{ text-align: center; padding: 8px 0px; }}
    QPushButton#NewChatButton:focus {{ border: 1px solid {p["accent"]}; }}
    QPushButton#NavButton[compact="true"] {{
        text-align: center;
        padding: 8px 0px;
    }}
    QPushButton#NavButton[active="true"] {{
        background-color: {p["overlay_strong"]};
        color: {p["text_primary"]};
        font-weight: 600;
    }}
    QFrame#SidebarStatus {{
        background-color: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: {r["md"]}px;
    }}

    /* ---------- Page typography ---------- */
    QLabel#PageTitle {{
        font-size: {fs["display"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#PageSubtitle {{
        font-size: {fs["body"]}px;
        color: {p["text_secondary"]};
    }}
    QLabel#SectionTitle {{
        font-size: {fs["body"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
        padding-top: 4px;
    }}
    QLabel#SectionHint, QLabel#MutedText {{
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
    }}
    QLabel#BodyText {{
        font-size: {fs["body"]}px;
        color: {p["text_secondary"]};
    }}
    QLabel#FieldLabel {{
        font-size: {fs["body"]}px;
        color: {p["text_secondary"]};
    }}
    QLabel#EmptyTitle {{
        font-size: {fs["subtitle"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#EmptyBody {{
        font-size: {fs["body"]}px;
        color: {p["text_secondary"]};
    }}
    QLabel#WelcomeTitle {{
        font-size: {fs["display"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#ToolName {{
        font-family: {MONO_FAMILY};
        font-size: {fs["body"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}

    QLabel#ChatTitle {{
        font-size: {fs["subtitle"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#CardHeading {{
        font-size: {fs["body"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#ComposerHint, QLabel#StatusDesc {{
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
    }}
    QLabel#StatusTitle {{
        font-size: {fs["body"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#MemoryText {{
        font-size: {fs["body"]}px;
        color: {p["text_primary"]};
    }}
    QLabel#SecurityTitle {{
        font-size: {fs["body"]}px;
        font-weight: 600;
        color: {p["success_text"]};
    }}
    QLabel#PathText, QLabel#PathTextMuted, QLabel#AliasText, QLabel#AuditTool, QLabel#AuditArgs {{
        font-family: {MONO_FAMILY};
        font-size: {fs["caption"]}px;
        color: {p["text_primary"]};
    }}
    QLabel#PathTextMuted, QLabel#AuditArgs {{ color: {p["text_secondary"]}; }}
    QLabel#AliasText, QLabel#AuditTool {{ font-weight: 600; color: {p["accent_text"]}; }}
    QLabel#AuditSummary {{ font-size: {fs["caption"]}px; color: {p["text_primary"]}; }}
    QFrame#AuditItem {{
        background-color: {p["surface_raised"]};
        border: 1px solid {p["border"]};
        border-radius: {r["md"]}px;
    }}
    QLabel#ActivityDot {{ background-color: {p["accent"]}; border-radius: {pill(8)}px; }}
    QLabel#ActivityDot[state="thinking"] {{ background-color: {p["violet"]}; }}
    QLabel#ActivityDot[state="executing"] {{ background-color: {p["warning"]}; }}
    QLabel#ActivityDot[state="success"] {{ background-color: {p["success"]}; }}
    QLabel#ActivityDot[state="error"] {{ background-color: {p["danger"]}; }}
    QFrame#HistoryPanel {{ border-right: 1px solid {p["border"]}; background-color: {p["bg_app"]}; }}
    QPushButton#Scrim {{ background-color: {p["scrim"]}; border: none; border-radius: 0px; }}
    QPushButton#Scrim:focus {{ border: none; }}

    QPushButton#ChatTitleButton {{
        background-color: transparent;
        border: none;
        border-radius: {r["md"]}px;
        padding: 4px 8px;
        text-align: left;
        font-size: {fs["subtitle"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QPushButton#ChatTitleButton:hover {{ background-color: {p["overlay"]}; }}
    QPushButton#ChatTitleButton:disabled {{ color: {p["text_primary"]}; }}

    /* ---------- Segmented tabs ---------- */
    QFrame#Segmented {{
        background-color: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: {r["md"]}px;
    }}
    QPushButton#SegmentButton {{
        background-color: transparent;
        border: none;
        border-radius: {r["sm"]}px;
        padding: 6px 14px;
        color: {p["text_secondary"]};
        font-size: {fs["body"]}px;
        font-weight: 500;
    }}
    QPushButton#SegmentButton:hover {{ color: {p["text_primary"]}; background-color: {p["overlay"]}; }}
    QPushButton#SegmentButton:checked {{
        background-color: {p["surface_hover"]};
        color: {p["text_primary"]};
        font-weight: 600;
    }}
    QPushButton#SegmentButton:focus {{ border: 1px solid {p["accent"]}; }}

    /* ---------- Switches, stars, tool rows ---------- */
    QCheckBox#Switch {{ spacing: 8px; color: {p["text_secondary"]}; font-size: {fs["caption"]}px; }}
    QCheckBox#Switch::indicator {{
        width: 34px;
        height: 20px;
        border: none;
        background: transparent;
        image: url({a}/switch-off.svg);
    }}
    QCheckBox#Switch::indicator:checked {{ image: url({a}/switch-on.svg); background: transparent; }}
    QCheckBox#Switch::indicator:disabled {{ image: url({a}/switch-off.svg); }}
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
    QLabel#ToolTitle {{
        font-size: {fs["body"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#GroupLabel {{
        font-size: {fs["caption"]}px;
        font-weight: 600;
        color: {p["text_muted"]};
        padding: 8px 0px 0px 4px;
    }}
    QLabel#SavedIndicator {{ font-size: {fs["caption"]}px; color: {p["success_text"]}; }}

    QLabel#CheckText {{ font-size: {fs["body"]}px; color: {p["text_primary"]}; }}
    QLabel#DaySeparator {{ font-size: {fs["caption"]}px; font-weight: 600; color: {p["text_muted"]}; }}

    /* ---------- Command palette ---------- */
    QFrame#PaletteFrame {{
        background-color: {p["surface_raised"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["lg"]}px;
    }}
    QLineEdit#PaletteInput {{ font-size: {fs["subtitle"]}px; padding: 8px 10px; }}
    QListWidget#PaletteList {{ background: transparent; border: none; outline: none; }}
    QListWidget#PaletteList::item {{
        padding: 8px 10px;
        border-radius: {r["sm"]}px;
        color: {p["text_primary"]};
    }}
    QListWidget#PaletteList::item:selected {{ background-color: {p["surface_hover"]}; color: {p["text_primary"]}; }}
    QListWidget#PaletteList::item:hover {{ background-color: {p["overlay"]}; }}

    /* ---------- Toast ---------- */
    QFrame#Toast {{
        background-color: {p["surface_raised"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["md"]}px;
    }}
    QLabel#ToastText {{ color: {p["text_primary"]}; font-size: {fs["body"]}px; }}
    QPushButton#ToastAction {{
        background-color: transparent;
        border: none;
        border-radius: {r["sm"]}px;
        padding: 6px 10px;
        color: {p["accent_text"]};
        font-weight: 600;
    }}
    QPushButton#ToastAction:hover {{ background-color: {p["accent_soft"]}; }}
    QPushButton#ToastAction:focus {{ border: 1px solid {p["accent"]}; }}

    /* ---------- Menus ---------- */
    QMenu {{
        background-color: {p["surface_raised"]};
        color: {p["text_primary"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["md"]}px;
        padding: 4px;
        font-size: {fs["body"]}px;
    }}
    QMenu::item {{
        padding: 8px 16px 8px 12px;
        border-radius: {r["sm"]}px;
        background-color: transparent;
    }}
    QMenu::item:selected {{ background-color: {p["surface_hover"]}; }}
    QMenu::item:disabled {{ color: {p["text_muted"]}; }}
    QMenu::separator {{
        height: 1px;
        background-color: {p["border"]};
        margin: 4px 8px;
    }}
    QMenu::indicator {{
        width: 14px;
        height: 14px;
        margin-left: 4px;
    }}
    QMenu::indicator:checked {{ image: url({a}/check-accent.svg); }}

    /* ---------- Cards & panels ---------- */
    QFrame#Card, QFrame#Panel {{
        background-color: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: {r["md"]}px;
    }}
    QPushButton#LinkCard {{
        background-color: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: {r["md"]}px;
        text-align: left;
        padding: 0;
    }}
    QPushButton#LinkCard:hover {{ border-color: {p["accent"]}; background-color: {p["surface_hover"]}; }}
    QPushButton#LinkCard:pressed {{ background-color: {p["surface"]}; }}
    QPushButton#LinkCard:focus {{ border-color: {p["accent"]}; }}
    QLabel#LinkCardTitle {{
        font-size: {fs["body"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QFrame#Divider {{
        background-color: {p["border"]};
        border: none;
        max-height: 1px;
        min-height: 1px;
    }}
    QLabel#CardTitle {{
        font-size: {fs["caption"]}px;
        font-weight: 500;
        color: {p["text_secondary"]};
    }}
    QLabel#CardValue {{
        font-size: {fs["title"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#CardDetail {{
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
    }}
    QLabel#ActivityText {{
        font-size: {fs["body"]}px;
        color: {p["text_primary"]};
    }}
    QLabel#ActivityTime {{
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
        font-family: {MONO_FAMILY};
    }}

    /* ---------- Alerts ---------- */
    QFrame#AlertBanner {{
        background-color: {p["danger_soft"]};
        border: 1px solid {p["danger_border"]};
        border-radius: {r["md"]}px;
    }}
    QFrame#AlertBanner[severity="warning"] {{
        background-color: {p["warning_soft"]};
        border: 1px solid {p["warning_border"]};
    }}
    QLabel#AlertTitle {{
        font-weight: 600;
        font-size: {fs["body"]}px;
        color: {p["danger_text"]};
    }}
    QLabel#AlertTitle[severity="warning"] {{
        color: {p["warning_text"]};
    }}
    QLabel#AlertBody {{
        font-size: {fs["caption"]}px;
        color: {p["text_secondary"]};
    }}

    /* ---------- Feedback text ---------- */
    QLabel#Feedback {{ font-size: {fs["caption"]}px; color: {p["text_secondary"]}; }}
    QLabel#Feedback[tone="success"] {{ color: {p["success_text"]}; }}
    QLabel#Feedback[tone="danger"] {{ color: {p["danger_text"]}; }}
    QLabel#Feedback[tone="warning"] {{ color: {p["warning_text"]}; }}
    QLabel#Feedback[tone="info"] {{ color: {p["accent_text"]}; }}

    /* ---------- Badges & pills ---------- */
    QLabel#Badge, QLabel#BadgeCyan, QLabel#BadgeAccent,
    QLabel#BadgeOnline, QLabel#BadgeOffline, QLabel#BadgeWarning {{
        border-radius: {r["sm"]}px;
        font-size: {fs["caption"]}px;
        font-weight: 500;
        padding: 3px 8px;
        background-color: {p["overlay"]};
        border: 1px solid {p["border"]};
        color: {p["text_secondary"]};
    }}
    QLabel#BadgeCyan, QLabel#BadgeAccent {{
        background-color: {p["accent_soft"]};
        border: 1px solid {p["accent_border"]};
        color: {p["accent_text"]};
    }}
    QLabel#BadgeOnline {{
        background-color: {p["success_soft"]};
        border: 1px solid {p["success_border"]};
        color: {p["success_text"]};
    }}
    QLabel#BadgeOffline {{
        background-color: {p["danger_soft"]};
        border: 1px solid {p["danger_border"]};
        color: {p["danger_text"]};
    }}
    QLabel#BadgeWarning {{
        background-color: {p["warning_soft"]};
        border: 1px solid {p["warning_border"]};
        color: {p["warning_text"]};
    }}
    QLabel#Badge[tone="success"] {{
        background-color: {p["success_soft"]};
        border-color: {p["success_border"]};
        color: {p["success_text"]};
    }}
    QLabel#Badge[tone="warning"] {{
        background-color: {p["warning_soft"]};
        border-color: {p["warning_border"]};
        color: {p["warning_text"]};
    }}
    QLabel#Badge[tone="danger"] {{
        background-color: {p["danger_soft"]};
        border-color: {p["danger_border"]};
        color: {p["danger_text"]};
    }}
    QLabel#Badge[tone="info"] {{
        background-color: {p["accent_soft"]};
        border-color: {p["accent_border"]};
        color: {p["accent_text"]};
    }}
    QLabel#Pill {{
        border-radius: {r["sm"]}px;
        font-size: {fs["caption"]}px;
        font-weight: 600;
        padding: 2px 7px;
        background-color: {p["overlay"]};
        color: {p["text_secondary"]};
    }}
    QLabel#Pill[category="explicit"] {{ background-color: {p["accent_soft"]}; color: {p["accent_text"]}; }}
    QLabel#Pill[category="preference"] {{ background-color: {p["violet_soft"]}; color: {p["violet_text"]}; }}
    QLabel#Pill[category="fact"] {{ background-color: {p["success_soft"]}; color: {p["success_text"]}; }}
    QLabel#Tag {{
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
    }}
    QLabel#Importance {{
        font-size: {fs["caption"]}px;
        color: {p["warning_text"]};
        letter-spacing: 1px;
    }}

    /* ---------- Buttons ---------- */
    QPushButton {{
        font-size: {fs["body"]}px;
        font-weight: 500;
    }}
    QPushButton#PrimaryButton {{
        background-color: {p["accent_fill"]};
        color: {p["on_accent"]};
        border: none;
        border-radius: {r["md"]}px;
        padding: 8px 16px;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{ background-color: {p["accent_fill_hover"]}; }}
    QPushButton#PrimaryButton:pressed {{ background-color: {p["accent_fill_pressed"]}; }}
    QPushButton#PrimaryButton:disabled {{
        background-color: {p["surface_raised"]};
        color: {p["text_muted"]};
    }}
    QPushButton#SecondaryButton {{
        background-color: {p["surface_raised"]};
        color: {p["text_primary"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["md"]}px;
        padding: 7px 14px;
    }}
    QPushButton#SecondaryButton:hover {{
        background-color: {p["surface_hover"]};
        border-color: {p["border_hover"]};
    }}
    QPushButton#SecondaryButton:disabled {{ color: {p["text_muted"]}; }}
    QPushButton#GhostButton {{
        background-color: transparent;
        color: {p["text_secondary"]};
        border: none;
        border-radius: {r["md"]}px;
        padding: 7px 10px;
    }}
    QPushButton#GhostButton:hover {{
        background-color: {p["overlay"]};
        color: {p["text_primary"]};
    }}
    QPushButton#GhostButton:disabled {{ color: {p["text_muted"]}; }}
    QPushButton#DangerButton {{
        background-color: {p["danger_soft"]};
        color: {p["danger_text"]};
        border: 1px solid {p["danger_border"]};
        border-radius: {r["md"]}px;
        padding: 7px 14px;
    }}
    QPushButton#DangerButton:hover {{
        background-color: {p["danger_strong"]};
        color: {p["on_accent"]};
    }}
    QPushButton#IconButton {{
        background-color: transparent;
        border: none;
        border-radius: {r["md"]}px;
        padding: 6px;
    }}
    QPushButton#IconButton:hover {{ background-color: {p["overlay"]}; }}
    QPushButton#IconButton[danger="true"]:hover {{ background-color: {p["danger_strong"]}; }}
    QPushButton#SendButton {{
        background-color: {p["accent"]};
        border: none;
        border-radius: {r["md"]}px;
    }}
    QPushButton#SendButton:hover {{ background-color: {p["accent_hover"]}; }}
    QPushButton#SendButton:disabled {{ background-color: {p["surface_hover"]}; }}
    QPushButton#ToggleChip {{
        background-color: transparent;
        color: {p["text_secondary"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {pill(28)}px;  /* a pill: below half the fixed 28px height */
        padding: 0px 11px 0px 8px;
        font-size: {fs["caption"]}px;
    }}
    QPushButton#ToggleChip:hover {{
        background-color: {p["overlay"]};
        color: {p["text_primary"]};
    }}
    QPushButton#ToggleChip:checked {{
        background-color: {p["accent_soft"]};
        border-color: {p["accent_ring"]};
        color: {p["accent_text"]};
    }}
    QPushButton#ToggleChip:disabled {{
        color: {p["text_muted"]};
        border-color: {p["border"]};
    }}
    QPushButton#ToggleChip:checked:disabled {{
        background-color: {p["accent_faint"]};
        color: {p["text_secondary"]};
    }}
    QPushButton#StopButton {{
        background-color: {p["surface_hover"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["md"]}px;
    }}
    QPushButton#StopButton:hover {{ background-color: {p["surface_hover"]}; }}

    /* ---------- Inputs ---------- */
    QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {p["input"]};
        color: {p["text_primary"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["md"]}px;
        padding: 7px 10px;
        min-height: 18px;
        selection-background-color: {p["accent_selection"]};
        selection-color: {p["on_accent"]};
    }}
    QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
        border-color: {p["border_hover"]};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {p["accent"]};
    }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {p["text_muted"]}; }}

    QComboBox {{ padding-right: 28px; }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        width: 26px;
        border: none;
    }}
    QComboBox::down-arrow {{
        image: url({a}/chevron-down.svg);
        width: 14px;
        height: 14px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p["surface_raised"]};
        color: {p["text_primary"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["md"]}px;
        padding: 4px;
        outline: none;
        selection-background-color: {p["surface_hover"]};
        selection-color: {p["text_primary"]};
    }}

    QSpinBox, QDoubleSpinBox {{ padding-right: 24px; }}
    QSpinBox::up-button, QDoubleSpinBox::up-button,
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        width: 22px;
        border: none;
        background: transparent;
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-position: top right;
        margin-top: 3px;
        margin-right: 3px;
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-position: bottom right;
        margin-bottom: 3px;
        margin-right: 3px;
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
        background-color: {p["overlay"]};
        border-radius: {r["sm"]}px;
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: url({a}/chevron-up.svg);
        width: 11px;
        height: 11px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: url({a}/chevron-down.svg);
        width: 11px;
        height: 11px;
    }}

    QCheckBox {{
        color: {p["text_primary"]};
        spacing: 9px;
        font-size: {fs["body"]}px;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: {r["sm"]}px;
        border: 1px solid {p["border_strong"]};
        background-color: {p["input"]};
    }}
    QCheckBox::indicator:hover {{ border-color: {p["accent"]}; }}
    QCheckBox::indicator:checked {{
        background-color: {p["accent"]};
        border-color: {p["accent"]};
        image: url({a}/check.svg);
    }}

    /* ---------- Chat ---------- */
    QFrame#Composer {{
        background-color: {p["surface"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["lg"]}px;
    }}
    QFrame#Composer[focused="true"] {{
        border-color: {p["accent"]};
    }}
    QPlainTextEdit#ComposerInput, QLineEdit#ComposerInput {{
        background-color: transparent;
        border: none;
        padding: 4px 2px;
        font-size: {fs["body"]}px;
    }}
    QFrame#UserBubble {{
        background-color: {p["surface_raised"]};
        border: 1px solid {p["border"]};
        border-radius: {r["lg"]}px;
    }}
    QLabel#Avatar {{
        background-color: {p["accent_soft"]};
        color: {p["accent_text"]};
        border-radius: {r["md"]}px;
        font-size: {fs["caption"]}px;
        font-weight: 600;
    }}
    QLabel#MessageRole {{
        font-size: {fs["caption"]}px;
        font-weight: 600;
        color: {p["text_primary"]};
    }}
    QLabel#MessageTime {{
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
    }}
    QLabel#ImageThumb {{
        border: 1px solid {p["border_strong"]};
        border-radius: {r["sm"]}px;
    }}
    QPushButton#ThumbRemove {{
        background-color: {p["scrim"]};
        border: none;
        border-radius: {pill(20)}px;
    }}
    QPushButton#ThumbRemove:hover {{ background-color: {p["danger"]}; }}
    QPushButton#IconButton[recording="true"] {{ background-color: {p["danger"]}; }}
    QPushButton#IconButton[speaking="true"] {{ background-color: {p["accent_soft"]}; }}
    QFrame#ConfirmCard {{
        background-color: {p["surface"]};
        border: 1px solid {p["accent"]};
        border-radius: {r["md"]}px;
    }}
    QFrame#ConfirmCard[settled="true"] {{ background-color: transparent; border-color: {p["border"]}; }}
    QLabel#ConfirmTitle {{ color: {p["text_primary"]}; font-size: {fs["body"]}px; font-weight: 600; }}
    QLabel#ConfirmWhat {{
        color: {p["text_primary"]};
        background-color: {p["bg_app"]};
        border: 1px solid {p["border"]};
        border-radius: {r["sm"]}px;
        padding: 8px;
        font-family: "Cascadia Mono", Consolas, monospace;
        font-size: {fs["caption"]}px;
    }}
    QFrame#ChangesCard {{
        background-color: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: {r["md"]}px;
    }}
    QLabel#DiffCount {{ font-size: {fs["caption"]}px; font-weight: 600; }}
    QLabel#DiffCount[tone="success"] {{ color: {p["success_text"]}; }}
    QLabel#DiffCount[tone="danger"] {{ color: {p["danger_text"]}; }}
    QPushButton#DiffFile {{
        background-color: transparent;
        color: {p["text_secondary"]};
        border: 1px solid transparent;
        border-radius: {r["sm"]}px;
        padding: 4px;
        text-align: left;
    }}
    QPushButton#DiffFile:hover, QPushButton#DiffFile:checked {{
        background-color: {p["overlay"]};
        color: {p["text_primary"]};
    }}
    QPlainTextEdit#DiffView {{
        background-color: {p["code_bg"]};
        color: {p["code_text"]};
        border: 1px solid {p["border"]};
        border-radius: {r["sm"]}px;
        padding: 4px;
        font-family: "Cascadia Mono", Consolas, monospace;
        font-size: {fs["caption"]}px;
    }}
    QFrame#SuggestionBar {{
        background-color: {p["accent_soft"]};
        border: 1px solid {p["accent_border"]};
        border-radius: {r["md"]}px;
    }}
    QFrame#FileChip {{
        background-color: {p["surface_raised"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["md"]}px;
    }}
    QFrame#FileChip:hover {{ border-color: {p["accent"]}; }}
    QLabel#FileChipText {{ font-size: {fs["caption"]}px; color: {p["text_primary"]}; }}
    QPushButton#SourceChip {{
        background-color: {p["surface_raised"]};
        border: 1px solid {p["border"]};
        border-radius: {r["md"]}px;
        padding: 2px 9px 2px 6px;
        font-size: {fs["caption"]}px;
        color: {p["text_secondary"]};
    }}
    QPushButton#SourceChip:hover {{ color: {p["text_primary"]}; border-color: {p["border_strong"]}; }}
    QLabel#ContextLabel {{
        color: {p["text_muted"]};
        font-family: {MONO_FAMILY};
        font-size: {fs["caption"]}px;
    }}
    QProgressBar#ContextBar {{
        background-color: {p["border"]};
        border: none;
        border-radius: {pill(4)}px;
    }}
    QProgressBar#ContextBar::chunk {{ background-color: {p["accent"]}; border-radius: {pill(4)}px; }}
    QProgressBar#ContextBar[level="warning"]::chunk {{ background-color: {p["warning"]}; }}
    QProgressBar#ContextBar[level="critical"]::chunk {{ background-color: {p["danger"]}; }}
    QFrame#SpeechBubble {{
        background-color: {p["surface_raised"]};
        border: 1px solid {p["accent"]};
        border-radius: {r["lg"]}px;
    }}
    QLabel#SpeechText {{ color: {p["text_primary"]}; font-size: {fs["body"]}px; }}
    QFrame#QuickPanel {{
        background-color: {p["surface"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["lg"]}px;
    }}
    QLineEdit#QuickInput {{
        background-color: transparent;
        border: none;
        font-size: {fs["subtitle"]}px;
        padding: 6px 2px;
    }}
    QPushButton#ThinkingToggle {{
        background-color: transparent;
        border: none;
        padding: 2px 4px 2px 0px;
        color: {p["text_muted"]};
        font-size: {fs["caption"]}px;
        font-weight: 500;
        text-align: left;
    }}
    QPushButton#ThinkingToggle:hover {{ color: {p["text_secondary"]}; }}
    QPushButton#ThinkingToggle[live="true"] {{ color: {p["accent_text"]}; }}
    QFrame#ThinkingBody {{
        border: none;
        border-left: 2px solid {p["border_strong"]};
        background-color: transparent;
    }}
    QTextBrowser#ThinkingText {{
        background-color: transparent;
        border: none;
        color: {p["text_muted"]};
        font-size: {fs["caption"]}px;
    }}
    QLabel#MessageStats {{
        font-family: {MONO_FAMILY};
        font-size: {fs["caption"]}px;
        color: {p["text_muted"]};
        padding-top: 2px;
    }}
    QTextBrowser#MessageContent {{
        background-color: transparent;
        border: none;
        color: {p["text_primary"]};
        font-size: {fs["body"]}px;
    }}
    QListWidget#ConversationList {{
        background-color: transparent;
        border: none;
        outline: none;
    }}
    QListWidget#ConversationList::item {{
        padding: 8px 10px;
        margin: 1px 0px;
        border-radius: {r["md"]}px;
        color: {p["text_secondary"]};
        border: none;
    }}
    QListWidget#ConversationList::item:hover {{
        background-color: {p["overlay"]};
        color: {p["text_primary"]};
    }}
    QListWidget#ConversationList::item:selected {{
        background-color: {p["overlay_strong"]};
        color: {p["text_primary"]};
    }}

    /* ---------- Progress ---------- */
    QProgressBar {{
        background-color: {p["overlay"]};
        border: none;
        border-radius: {pill(4)}px;
        max-height: 4px;
        min-height: 4px;
    }}
    QProgressBar::chunk {{
        border-radius: {pill(4)}px;
        background-color: {p["accent"]};
    }}
    QProgressBar[level="warning"]::chunk {{ background-color: {p["warning"]}; }}
    QProgressBar[level="critical"]::chunk {{ background-color: {p["danger"]}; }}

    /* ---------- Dialogs ---------- */
    QMessageBox {{ background-color: {p["surface"]}; }}
    QMessageBox QLabel {{ color: {p["text_primary"]}; font-size: {fs["body"]}px; }}
    QMessageBox QPushButton {{
        background-color: {p["surface_raised"]};
        border: 1px solid {p["border_strong"]};
        border-radius: {r["md"]}px;
        padding: 6px 16px;
        min-width: 72px;
    }}
    QMessageBox QPushButton:hover {{ background-color: {p["surface_hover"]}; }}

    /* ---------- Scrollbars ---------- */
    QScrollArea {{ border: none; background-color: transparent; }}
    QScrollArea > QWidget > QWidget {{ background-color: transparent; }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p["scrollbar"]};
        border-radius: {pill(8)}px;
        min-height: 32px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {p["scrollbar_hover"]}; }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {p["scrollbar"]};
        border-radius: {pill(8)}px;
        min-width: 32px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        background: none;
        width: 0px;
        height: 0px;
    }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

    /* ---------- Keyboard focus (buttons only take focus from Tab) ---------- */
    /* ID rules outrank a bare :focus, so every styled button needs its own focus selector. */
    QPushButton:focus,
    QToolButton:focus,
    QPushButton#DangerButton:focus,
    QPushButton#DiffFile:focus,
    QPushButton#GhostButton:focus,
    QPushButton#IconButton:focus,
    QPushButton#NavButton:focus,
    QPushButton#PrimaryButton:focus,
    QPushButton#SecondaryButton:focus,
    QPushButton#SendButton:focus,
    QPushButton#SourceChip:focus,
    QPushButton#StopButton:focus,
    QPushButton#ThinkingToggle:focus,
    QPushButton#ThumbRemove:focus,
    QPushButton#ToggleChip:focus {{
        border: 1px solid {p["accent"]};
    }}
    QCheckBox:focus {{ color: {p["accent_text"]}; }}
    QListWidget:focus, QScrollArea#MessagesScroll:focus {{ border: 1px solid {p["accent_soft"]}; }}
    """)
