"""Design tokens: the one place for Bardo's colours, type sizes, radii, spacing and motion.

Everything visual reads from here (through the global stylesheet in ``theme.py``), so
both themes stay consistent and a theme can be swapped while the app runs.

Contrast: every text colour is at least 4.5:1 on the surfaces it sits on (WCAG AA);
``tests/test_tokens.py`` checks it.
"""

from __future__ import annotations

# ----- type ---------------------------------------------------------------------------
# Reading text is modern; titles, menus and buttons use the pixel font, drawn at 20 px (one
# font pixel per screen pixel) or 18 px. caption: hints, times · body: text, fields ·
# subtitle: names · title: numbers · display: greetings.
FONT_SIZE: dict[str, int] = {
    "caption": 13,
    "body": 14,
    "subtitle": 16,
    "title": 18,
    "chrome": 20,
    "display": 22,
    "figure": 40,  # the price of a print
}
FONT_WEIGHT: dict[str, int] = {"regular": 400, "medium": 500, "semibold": 600}

# ----- shape --------------------------------------------------------------------------
# Panes, fields and lists are square. sm: chips and tags · md: buttons · lg: the button
# that Enter presses (a thick outline).
RADIUS: dict[str, int] = {"sm": 4, "md": 8, "lg": 10}


def pill(height: int) -> int:
    """Corner radius for a pill of ``height`` (Qt draws a square when it reaches half)."""
    return max(1, height // 2 - 1)


# ----- spacing ------------------------------------------------------------------------
# A 4 px grid. Layout margins and gaps use only these values.
SPACE: tuple[int, ...] = (0, 4, 8, 12, 16, 24, 32, 48)


def snap(value: float) -> int:
    """The nearest step of the 4 px grid (halves round up)."""
    return int(value // 4 * 4 + (4 if value % 4 >= 2 else 0))


# ----- motion -------------------------------------------------------------------------
# hover: small state changes · panel: drawers, toasts, popovers · page: page changes.
MOTION_MS: dict[str, int] = {"hover": 120, "panel": 180, "slide": 220, "page": 240}

# ----- icons --------------------------------------------------------------------------
ICON_SIZE: dict[str, int] = {"inline": 16, "nav": 20}


# ----- colour -------------------------------------------------------------------------


def rgba(hex_color: str, alpha: float) -> str:
    """``#RRGGBB`` + opacity → ``rgba(r, g, b, a)`` for the stylesheet."""
    value = hex_color.lstrip("#")
    r, g, b = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {alpha:g})"


def _with_tints(base: dict[str, str]) -> dict[str, str]:
    """Add the translucent variants every theme derives from its own base colours."""
    palette = dict(base)
    for name in ("accent", "danger", "warning", "success", "violet"):
        palette[f"{name}_soft"] = rgba(base[name], 0.12)
        palette[f"{name}_strong"] = rgba(base[name], 0.22)
        palette[f"{name}_border"] = rgba(base[name], 0.34)
    palette["accent_faint"] = rgba(base["accent"], 0.07)
    palette["accent_ring"] = rgba(base["accent"], 0.55)
    palette["accent_selection"] = rgba(base["accent"], 0.45)
    return palette


DARK_PALETTE: dict[str, str] = _with_tints(
    {
        # Panes: grey chrome, white paper
        "bg_app": "#2B2D3C",
        "bg_sidebar": "#2B2D3C",
        "surface": "#1C1D28",
        "surface_raised": "#242633",
        "surface_hover": "#343749",
        "input": "#1C1D28",
        # Lines: a quiet rule, and the outline of windows and controls
        "border": "#3E4157",
        "border_strong": "#7F84A6",
        "border_hover": "#B0B4CB",
        # Text
        "text_primary": "#ECECF5",
        "text_secondary": "#D0D3E4",
        "text_muted": "#B0B4CB",
        # Selection
        "accent": "#9DABFF",
        "accent_hover": "#B4BFFF",
        "accent_pressed": "#8594F2",
        "accent_text": "#B4BFFF",
        "accent_fill": "#9DABFF",
        "accent_fill_hover": "#B4BFFF",
        "accent_fill_pressed": "#8594F2",
        "on_accent": "#12131B",
        # Meaning
        "success": "#4FC08D",
        "success_text": "#7FDDB0",
        "warning": "#E5AE4C",
        "warning_text": "#F3CB7C",
        "danger": "#E8667A",
        "danger_text": "#F79DAB",
        "violet": "#A78BFA",
        "violet_text": "#CDBDFD",
        # The desk, the title stripes, the user's messages and the sticky note
        "desk": "#12131B",
        "desk_dot": "#1D1F2C",
        "stripe": "#5B5F7E",
        "user": "#2C3358",
        "note": "#4A4420",
        "note_text": "#FBEFB4",
        "note_line": "#7F84A6",
        "note_blue": "#27405E",
        "note_green": "#294A35",
        "note_pink": "#5A3040",
        # A guest check on its red tray
        "check_paper": "#1F2740",
        "check_tint": "#263152",
        "check_line": "#8FA8F5",
        "check_ink": "#E6ECFF",
        "check_red": "#FF8F98",
        "check_tray": "#6B1D27",
        "check_shine": "#93404B",
        "check_edge": "#7F84A6",
        # Overlays and extras
        "overlay": "rgba(255, 255, 255, 0.06)",
        "overlay_strong": "rgba(255, 255, 255, 0.10)",
        "scrim": "rgba(0, 0, 0, 0.55)",
        "shadow": "rgba(0, 0, 0, 0.55)",
        "code_bg": "#14151D",
        "code_text": "#DDE0F0",
        "scrollbar": "#5B5F7E",
        "scrollbar_hover": "#7F84A6",
        "skeleton": "#343749",
    }
)

LIGHT_PALETTE: dict[str, str] = _with_tints(
    {
        # Panes: grey chrome, white paper
        "bg_app": "#DFDFE8",
        "bg_sidebar": "#DFDFE8",
        "surface": "#FFFFFF",
        "surface_raised": "#F1F1F6",
        "surface_hover": "#E6E7F1",
        "input": "#FFFFFF",
        # Lines: a quiet rule, and the outline of windows and controls
        "border": "#C4C6D4",
        "border_strong": "#15151C",
        "border_hover": "#15151C",
        # Text
        "text_primary": "#15151C",
        "text_secondary": "#3A3D4E",
        "text_muted": "#54576A",
        # Selection
        "accent": "#3346B0",
        "accent_hover": "#26379A",
        "accent_pressed": "#1C2A7E",
        "accent_text": "#3346B0",
        "accent_fill": "#3346B0",
        "accent_fill_hover": "#26379A",
        "accent_fill_pressed": "#1C2A7E",
        "on_accent": "#FEFEFE",
        # Meaning
        "success": "#1F7A50",
        "success_text": "#14633F",
        "warning": "#C07A0C",
        "warning_text": "#7A4B04",
        "danger": "#C22B43",
        "danger_text": "#9F1B31",
        "violet": "#6B4BD0",
        "violet_text": "#5434B5",
        # The desk, the title stripes, the user's messages and the sticky note
        "desk": "#9AA3C7",
        "desk_dot": "#8790B6",
        "stripe": "#9A9DB4",
        "user": "#E3E7FB",
        "note": "#FFF3A6",
        "note_text": "#3B3510",
        "note_line": "#15151C",
        "note_blue": "#CFE2FF",
        "note_green": "#D2F0C8",
        "note_pink": "#FFD6E0",
        # A guest check on its red tray
        "check_paper": "#F7F9FE",
        "check_tint": "#E4ECFB",
        "check_line": "#2F4FAE",
        "check_ink": "#1B2450",
        "check_red": "#B8232F",
        "check_tray": "#A82A35",
        "check_shine": "#D8737B",
        "check_edge": "#15151C",
        # Overlays and extras
        "overlay": "rgba(21, 21, 28, 0.06)",
        "overlay_strong": "rgba(21, 21, 28, 0.10)",
        "scrim": "rgba(21, 21, 28, 0.45)",
        "shadow": "rgba(21, 21, 28, 0.34)",
        "code_bg": "#F4F4F9",
        "code_text": "#1B1C26",
        "scrollbar": "#9A9DB4",
        "scrollbar_hover": "#54576A",
        "skeleton": "#E6E7F1",
    }
)

# Text colours and the surfaces they are drawn on (checked for 4.5:1 in both themes).
TEXT_ROLES: tuple[str, ...] = ("text_primary", "text_secondary", "text_muted", "accent_text")
SURFACE_ROLES: tuple[str, ...] = ("bg_app", "surface", "surface_raised", "surface_hover", "user")


def luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    channels = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(foreground: str, background: str) -> float:
    """WCAG contrast ratio between two ``#RRGGBB`` colours."""
    high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)
