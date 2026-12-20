"""Design tokens and the global Qt stylesheet for Bardo.

A calm, neutral dark theme with a single accent colour. Components pick styles via
``objectName`` and a few dynamic properties (``tone``, ``severity``, ``level``,
``active``, ``category``); call :func:`repolish` after changing a property at runtime.
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtWidgets import QWidget

_ASSETS = (Path(__file__).resolve().parent / "assets").as_posix()

DARK_PALETTE = {
    # Surfaces (darkest → lightest)
    "bg_app": "#0E1015",
    "bg_sidebar": "#0A0C10",
    "surface": "#15181F",
    "surface_raised": "#1B1F28",
    "surface_hover": "#20242E",
    "input": "#101318",
    # Lines
    "border": "#242833",
    "border_strong": "#323746",
    # Text
    "text_primary": "#E8EAEF",
    "text_secondary": "#A3A9B7",
    "text_muted": "#6C7384",
    # Accent
    "accent": "#6D8BFF",
    "accent_hover": "#829BFF",
    "accent_pressed": "#5A78F0",
    "accent_soft": "rgba(109, 139, 255, 0.14)",
    "accent_text": "#AEBFFF",
    # Semantic
    "success": "#3FB27F",
    "success_text": "#6FD3A4",
    "warning": "#E0A43A",
    "warning_text": "#F0C46E",
    "danger": "#E5566B",
    "danger_text": "#F2899A",
    "violet": "#A78BFA",
    "violet_text": "#C9B8FC",
    # Overlays and extras
    "overlay": "rgba(255, 255, 255, 0.05)",
    "overlay_strong": "rgba(255, 255, 255, 0.07)",
    "border_hover": "#3D4354",
    "code_bg": "#0B0D12",
    "code_text": "#D4D8E0",
    "scrollbar": "rgba(255, 255, 255, 0.10)",
    "scrollbar_hover": "rgba(255, 255, 255, 0.18)",
}

LIGHT_PALETTE = {
    "bg_app": "#F5F6F9",
    "bg_sidebar": "#ECEEF3",
    "surface": "#FFFFFF",
    "surface_raised": "#F1F3F7",
    "surface_hover": "#E8EBF1",
    "input": "#FFFFFF",
    "border": "#E1E4EA",
    "border_strong": "#CBD0DA",
    "text_primary": "#1B1E26",
    "text_secondary": "#4A5162",
    "text_muted": "#778092",
    "accent": "#4A68E8",
    "accent_hover": "#3D5BDB",
    "accent_pressed": "#3450C7",
    "accent_soft": "rgba(74, 104, 232, 0.12)",
    "accent_text": "#3451C7",
    "success": "#1F9D63",
    "success_text": "#16784A",
    "warning": "#C98410",
    "warning_text": "#8F5C05",
    "danger": "#D9344D",
    "danger_text": "#B32238",
    "violet": "#7C5CE0",
    "violet_text": "#5F40C8",
    "overlay": "rgba(0, 0, 0, 0.04)",
    "overlay_strong": "rgba(0, 0, 0, 0.07)",
    "border_hover": "#B5BCC9",
    "code_bg": "#F6F7FA",
    "code_text": "#1F2330",
    "scrollbar": "rgba(0, 0, 0, 0.16)",
    "scrollbar_hover": "rgba(0, 0, 0, 0.28)",
}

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
UI_SCALES = (0.9, 1.0, 1.1, 1.25)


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
    return scale_css(f"""
    /* ---------- Base ---------- */
    QMainWindow, QWidget#RootWindow {{
        background-color: {p['bg_app']};
        color: {p['text_primary']};
        font-family: {FONT_FAMILY};
        font-size: 13px;
    }}
    QWidget {{
        color: {p['text_primary']};
        background-color: transparent;
        font-family: {FONT_FAMILY};
    }}
    /* Dialogs are top-level: give them the app background (after the generic rule). */
    QDialog {{
        background-color: {p['bg_app']};
    }}
    QToolTip {{
        background-color: {p['surface_raised']};
        color: {p['text_primary']};
        border: 1px solid {p['border_strong']};
        border-radius: 6px;
        padding: 5px 8px;
    }}

    /* ---------- Sidebar ---------- */
    QFrame#Sidebar {{
        background-color: {p['bg_sidebar']};
        border-right: 1px solid {p['border']};
    }}
    QLabel#BrandMark {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border-radius: 8px;
        font-size: 15px;
        font-weight: 700;
    }}
    QLabel#BrandTitle {{
        font-size: 15px;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#BrandSubtitle {{
        font-size: 11.5px;
        color: {p['text_muted']};
    }}
    QLabel#SidebarCaption {{
        font-size: 11px;
        font-weight: 600;
        color: {p['text_muted']};
        padding-left: 10px;
    }}
    QPushButton#NavButton {{
        text-align: left;
        padding: 8px 10px;
        border-radius: 7px;
        border: none;
        background-color: transparent;
        color: {p['text_secondary']};
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton#NavButton:hover {{
        background-color: {p['overlay']};
        color: {p['text_primary']};
    }}
    QPushButton#NavButton[active="true"] {{
        background-color: {p['overlay_strong']};
        color: {p['text_primary']};
        font-weight: 600;
    }}
    QFrame#SidebarStatus {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
    }}

    /* ---------- Page typography ---------- */
    QLabel#PageTitle {{
        font-size: 21px;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#PageSubtitle {{
        font-size: 13px;
        color: {p['text_secondary']};
    }}
    QLabel#SectionTitle {{
        font-size: 13px;
        font-weight: 600;
        color: {p['text_primary']};
        padding-top: 4px;
    }}
    QLabel#SectionHint, QLabel#MutedText {{
        font-size: 12px;
        color: {p['text_muted']};
    }}
    QLabel#BodyText {{
        font-size: 13px;
        color: {p['text_secondary']};
    }}
    QLabel#FieldLabel {{
        font-size: 13px;
        color: {p['text_secondary']};
    }}
    QLabel#EmptyTitle {{
        font-size: 15px;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#EmptyBody {{
        font-size: 13px;
        color: {p['text_secondary']};
    }}
    QLabel#WelcomeTitle {{
        font-size: 22px;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#ToolName {{
        font-family: {MONO_FAMILY};
        font-size: 13px;
        font-weight: 600;
        color: {p['text_primary']};
    }}

    /* ---------- Cards & panels ---------- */
    QFrame#Card, QFrame#Panel {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
    }}
    QFrame#Divider {{
        background-color: {p['border']};
        border: none;
        max-height: 1px;
        min-height: 1px;
    }}
    QLabel#CardTitle {{
        font-size: 12px;
        font-weight: 500;
        color: {p['text_secondary']};
    }}
    QLabel#CardValue {{
        font-size: 22px;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#CardDetail {{
        font-size: 11.5px;
        color: {p['text_muted']};
    }}
    QLabel#ActivityText {{
        font-size: 13px;
        color: {p['text_primary']};
    }}
    QLabel#ActivityTime {{
        font-size: 11.5px;
        color: {p['text_muted']};
        font-family: {MONO_FAMILY};
    }}

    /* ---------- Alerts ---------- */
    QFrame#AlertBanner {{
        background-color: rgba(229, 86, 107, 0.08);
        border: 1px solid rgba(229, 86, 107, 0.35);
        border-radius: 10px;
    }}
    QFrame#AlertBanner[severity="warning"] {{
        background-color: rgba(224, 164, 58, 0.08);
        border: 1px solid rgba(224, 164, 58, 0.35);
    }}
    QLabel#AlertTitle {{
        font-weight: 600;
        font-size: 13px;
        color: {p['danger_text']};
    }}
    QLabel#AlertTitle[severity="warning"] {{
        color: {p['warning_text']};
    }}
    QLabel#AlertBody {{
        font-size: 12.5px;
        color: {p['text_secondary']};
    }}

    /* ---------- Feedback text ---------- */
    QLabel#Feedback {{ font-size: 12.5px; color: {p['text_secondary']}; }}
    QLabel#Feedback[tone="success"] {{ color: {p['success_text']}; }}
    QLabel#Feedback[tone="danger"] {{ color: {p['danger_text']}; }}
    QLabel#Feedback[tone="warning"] {{ color: {p['warning_text']}; }}
    QLabel#Feedback[tone="info"] {{ color: {p['accent_text']}; }}

    /* ---------- Badges & pills ---------- */
    QLabel#Badge, QLabel#BadgeCyan, QLabel#BadgeAccent,
    QLabel#BadgeOnline, QLabel#BadgeOffline, QLabel#BadgeWarning {{
        border-radius: 6px;
        font-size: 11.5px;
        font-weight: 500;
        padding: 3px 8px;
        background-color: {p['overlay']};
        border: 1px solid {p['border']};
        color: {p['text_secondary']};
    }}
    QLabel#BadgeCyan, QLabel#BadgeAccent {{
        background-color: {p['accent_soft']};
        border: 1px solid rgba(109, 139, 255, 0.28);
        color: {p['accent_text']};
    }}
    QLabel#BadgeOnline {{
        background-color: rgba(63, 178, 127, 0.10);
        border: 1px solid rgba(63, 178, 127, 0.30);
        color: {p['success_text']};
    }}
    QLabel#BadgeOffline {{
        background-color: rgba(229, 86, 107, 0.10);
        border: 1px solid rgba(229, 86, 107, 0.30);
        color: {p['danger_text']};
    }}
    QLabel#BadgeWarning {{
        background-color: rgba(224, 164, 58, 0.10);
        border: 1px solid rgba(224, 164, 58, 0.28);
        color: {p['warning_text']};
    }}
    QLabel#Pill {{
        border-radius: 5px;
        font-size: 11px;
        font-weight: 600;
        padding: 2px 7px;
        background-color: {p['overlay']};
        color: {p['text_secondary']};
    }}
    QLabel#Pill[category="explicit"] {{ background-color: {p['accent_soft']}; color: {p['accent_text']}; }}
    QLabel#Pill[category="preference"] {{ background-color: rgba(167, 139, 250, 0.14); color: {p['violet_text']}; }}
    QLabel#Pill[category="fact"] {{ background-color: rgba(63, 178, 127, 0.14); color: {p['success_text']}; }}
    QLabel#Tag {{
        font-size: 11.5px;
        color: {p['text_muted']};
    }}
    QLabel#Importance {{
        font-size: 11px;
        color: {p['warning_text']};
        letter-spacing: 1px;
    }}

    /* ---------- Buttons ---------- */
    QPushButton {{
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton#PrimaryButton {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: 7px;
        padding: 8px 16px;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{ background-color: {p['accent_hover']}; }}
    QPushButton#PrimaryButton:pressed {{ background-color: {p['accent_pressed']}; }}
    QPushButton#PrimaryButton:disabled {{
        background-color: {p['surface_raised']};
        color: {p['text_muted']};
    }}
    QPushButton#SecondaryButton {{
        background-color: {p['surface_raised']};
        color: {p['text_primary']};
        border: 1px solid {p['border_strong']};
        border-radius: 7px;
        padding: 7px 14px;
    }}
    QPushButton#SecondaryButton:hover {{
        background-color: {p['surface_hover']};
        border-color: {p['border_hover']};
    }}
    QPushButton#SecondaryButton:disabled {{ color: {p['text_muted']}; }}
    QPushButton#GhostButton {{
        background-color: transparent;
        color: {p['text_secondary']};
        border: none;
        border-radius: 7px;
        padding: 7px 10px;
    }}
    QPushButton#GhostButton:hover {{
        background-color: {p['overlay']};
        color: {p['text_primary']};
    }}
    QPushButton#GhostButton:disabled {{ color: {p['text_muted']}; }}
    QPushButton#DangerButton {{
        background-color: rgba(229, 86, 107, 0.12);
        color: {p['danger_text']};
        border: 1px solid rgba(229, 86, 107, 0.35);
        border-radius: 7px;
        padding: 7px 14px;
    }}
    QPushButton#DangerButton:hover {{
        background-color: rgba(229, 86, 107, 0.22);
        color: #FFFFFF;
    }}
    QPushButton#IconButton {{
        background-color: transparent;
        border: none;
        border-radius: 7px;
        padding: 6px;
    }}
    QPushButton#IconButton:hover {{ background-color: {p['overlay']}; }}
    QPushButton#IconButton[danger="true"]:hover {{ background-color: rgba(229, 86, 107, 0.16); }}
    QPushButton#SendButton {{
        background-color: {p['accent']};
        border: none;
        border-radius: 8px;
    }}
    QPushButton#SendButton:hover {{ background-color: {p['accent_hover']}; }}
    QPushButton#SendButton:disabled {{ background-color: {p['surface_hover']}; }}
    QPushButton#ToggleChip {{
        background-color: transparent;
        color: {p['text_secondary']};
        border: 1px solid {p['border_strong']};
        border-radius: 12px;  /* must stay below half the fixed 28px height or Qt draws it square */
        padding: 0px 11px 0px 8px;
        font-size: 12.5px;
    }}
    QPushButton#ToggleChip:hover {{
        background-color: {p['overlay']};
        color: {p['text_primary']};
    }}
    QPushButton#ToggleChip:checked {{
        background-color: {p['accent_soft']};
        border-color: rgba(109, 139, 255, 0.55);
        color: {p['accent_text']};
    }}
    QPushButton#ToggleChip:disabled {{
        color: {p['text_muted']};
        border-color: {p['border']};
    }}
    QPushButton#ToggleChip:checked:disabled {{
        background-color: rgba(109, 139, 255, 0.07);
        color: {p['text_secondary']};
    }}
    QPushButton#StopButton {{
        background-color: {p['surface_hover']};
        border: 1px solid {p['border_strong']};
        border-radius: 8px;
    }}
    QPushButton#StopButton:hover {{ background-color: {p['surface_hover']}; }}

    /* ---------- Inputs ---------- */
    QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {p['input']};
        color: {p['text_primary']};
        border: 1px solid {p['border_strong']};
        border-radius: 7px;
        padding: 7px 10px;
        min-height: 18px;
        selection-background-color: rgba(109, 139, 255, 0.45);
        selection-color: #FFFFFF;
    }}
    QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
        border-color: {p['border_hover']};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {p['accent']};
    }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {p['text_muted']}; }}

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
        background-color: {p['surface_raised']};
        color: {p['text_primary']};
        border: 1px solid {p['border_strong']};
        border-radius: 8px;
        padding: 4px;
        outline: none;
        selection-background-color: {p['surface_hover']};
        selection-color: {p['text_primary']};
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
        background-color: {p['overlay']};
        border-radius: 4px;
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
        color: {p['text_primary']};
        spacing: 9px;
        font-size: 13px;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {p['border_strong']};
        background-color: {p['input']};
    }}
    QCheckBox::indicator:hover {{ border-color: {p['accent']}; }}
    QCheckBox::indicator:checked {{
        background-color: {p['accent']};
        border-color: {p['accent']};
        image: url({a}/check.svg);
    }}

    /* ---------- Chat ---------- */
    QFrame#Composer {{
        background-color: {p['surface']};
        border: 1px solid {p['border_strong']};
        border-radius: 12px;
    }}
    QFrame#Composer[focused="true"] {{
        border-color: {p['accent']};
    }}
    QPlainTextEdit#ComposerInput, QLineEdit#ComposerInput {{
        background-color: transparent;
        border: none;
        padding: 4px 2px;
        font-size: 13.5px;
    }}
    QFrame#UserBubble {{
        background-color: {p['surface_raised']};
        border: 1px solid {p['border']};
        border-radius: 12px;
    }}
    QLabel#Avatar {{
        background-color: {p['accent_soft']};
        color: {p['accent_text']};
        border-radius: 7px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#MessageRole {{
        font-size: 12.5px;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#MessageTime {{
        font-size: 11px;
        color: {p['text_muted']};
    }}
    QLabel#ImageThumb {{
        border: 1px solid {p['border_strong']};
        border-radius: 6px;
    }}
    QPushButton#ThumbRemove {{
        background-color: rgba(0, 0, 0, 0.65);
        border: none;
        border-radius: 10px;
    }}
    QPushButton#ThumbRemove:hover {{ background-color: {p['danger']}; }}
    QPushButton#IconButton[recording="true"] {{ background-color: {p['danger']}; }}
    QPushButton#IconButton[speaking="true"] {{ background-color: {p['accent_soft']}; }}
    QFrame#SuggestionBar {{
        background-color: {p['accent_soft']};
        border: 1px solid rgba(109, 139, 255, 0.35);
        border-radius: 10px;
    }}
    QFrame#FileChip {{
        background-color: {p['surface_raised']};
        border: 1px solid {p['border_strong']};
        border-radius: 10px;
    }}
    QFrame#FileChip:hover {{ border-color: {p['accent']}; }}
    QLabel#FileChipText {{ font-size: 12px; color: {p['text_primary']}; }}
    QPushButton#SourceChip {{
        background-color: {p['surface_raised']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        padding: 2px 9px 2px 6px;
        font-size: 11.5px;
        color: {p['text_secondary']};
    }}
    QPushButton#SourceChip:hover {{ color: {p['text_primary']}; border-color: {p['border_strong']}; }}
    QLabel#ContextLabel {{
        color: {p['text_muted']};
        font-family: {MONO_FAMILY};
        font-size: 11px;
    }}
    QProgressBar#ContextBar {{
        background-color: {p['border']};
        border: none;
        border-radius: 2px;
    }}
    QProgressBar#ContextBar::chunk {{ background-color: {p['accent']}; border-radius: 2px; }}
    QProgressBar#ContextBar[level="warning"]::chunk {{ background-color: {p['warning']}; }}
    QProgressBar#ContextBar[level="critical"]::chunk {{ background-color: {p['danger']}; }}
    QFrame#SpeechBubble {{
        background-color: {p['surface_raised']};
        border: 1px solid {p['accent']};
        border-radius: 12px;
    }}
    QLabel#SpeechText {{ color: {p['text_primary']}; font-size: 13px; }}
    QFrame#QuickPanel {{
        background-color: {p['surface']};
        border: 1px solid {p['border_strong']};
        border-radius: 14px;
    }}
    QLineEdit#QuickInput {{
        background-color: transparent;
        border: none;
        font-size: 16px;
        padding: 6px 2px;
    }}
    QPushButton#ThinkingToggle {{
        background-color: transparent;
        border: none;
        padding: 2px 4px 2px 0px;
        color: {p['text_muted']};
        font-size: 12.5px;
        font-weight: 500;
        text-align: left;
    }}
    QPushButton#ThinkingToggle:hover {{ color: {p['text_secondary']}; }}
    QPushButton#ThinkingToggle[live="true"] {{ color: {p['accent_text']}; }}
    QFrame#ThinkingBody {{
        border: none;
        border-left: 2px solid {p['border_strong']};
        background-color: transparent;
    }}
    QTextBrowser#ThinkingText {{
        background-color: transparent;
        border: none;
        color: {p['text_muted']};
        font-size: 12.5px;
    }}
    QLabel#MessageStats {{
        font-family: {MONO_FAMILY};
        font-size: 11px;
        color: {p['text_muted']};
        padding-top: 2px;
    }}
    QTextBrowser#MessageContent {{
        background-color: transparent;
        border: none;
        color: {p['text_primary']};
        font-size: 13.5px;
    }}
    QListWidget#ConversationList {{
        background-color: transparent;
        border: none;
        outline: none;
    }}
    QListWidget#ConversationList::item {{
        padding: 8px 10px;
        margin: 1px 0px;
        border-radius: 7px;
        color: {p['text_secondary']};
        border: none;
    }}
    QListWidget#ConversationList::item:hover {{
        background-color: {p['overlay']};
        color: {p['text_primary']};
    }}
    QListWidget#ConversationList::item:selected {{
        background-color: {p['overlay_strong']};
        color: {p['text_primary']};
    }}

    /* ---------- Progress ---------- */
    QProgressBar {{
        background-color: {p['overlay']};
        border: none;
        border-radius: 2px;
        max-height: 4px;
        min-height: 4px;
    }}
    QProgressBar::chunk {{
        border-radius: 2px;
        background-color: {p['accent']};
    }}
    QProgressBar[level="warning"]::chunk {{ background-color: {p['warning']}; }}
    QProgressBar[level="critical"]::chunk {{ background-color: {p['danger']}; }}

    /* ---------- Dialogs ---------- */
    QMessageBox {{ background-color: {p['surface']}; }}
    QMessageBox QLabel {{ color: {p['text_primary']}; font-size: 13px; }}
    QMessageBox QPushButton {{
        background-color: {p['surface_raised']};
        border: 1px solid {p['border_strong']};
        border-radius: 7px;
        padding: 6px 16px;
        min-width: 72px;
    }}
    QMessageBox QPushButton:hover {{ background-color: {p['surface_hover']}; }}

    /* ---------- Scrollbars ---------- */
    QScrollArea {{ border: none; background-color: transparent; }}
    QScrollArea > QWidget > QWidget {{ background-color: transparent; }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p['scrollbar']};
        border-radius: 3px;
        min-height: 32px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {p['scrollbar_hover']}; }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {p['scrollbar']};
        border-radius: 3px;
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
        border: 1px solid {p['accent']};
    }}
    QCheckBox:focus {{ color: {p['accent_text']}; }}
    QListWidget:focus, QScrollArea#MessagesScroll:focus {{ border: 1px solid {p['accent_soft']}; }}
    """)
