"""Design tokens: the one place for Bardo's colours, type sizes, radii, spacing and motion.

Everything visual reads from here (through the global stylesheet in ``theme.py``), so
both themes stay consistent and a theme can be swapped while the app runs.

Contrast: every text colour is at least 4.5:1 on the surfaces it sits on (WCAG AA);
``tests/test_tokens.py`` checks it.
"""

from __future__ import annotations

# ----- type ---------------------------------------------------------------------------
# Five steps. caption: hints, timestamps, badges · body: text, buttons, fields ·
# subtitle: section titles, card names · title: metric values · display: page titles.
FONT_SIZE: dict[str, int] = {"caption": 12, "body": 13, "subtitle": 15, "title": 18, "display": 24}
FONT_WEIGHT: dict[str, int] = {"regular": 400, "medium": 500, "semibold": 600}

# ----- shape --------------------------------------------------------------------------
# sm: chips, badges, checkboxes · md: buttons, fields, cards' inner parts · lg: cards,
# panels, dialogs. Pills (progress bars, round chips) use half their height instead.
RADIUS: dict[str, int] = {"sm": 6, "md": 10, "lg": 14}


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
        "border_hover": "#3D4354",
        # Text
        "text_primary": "#E8EAEF",
        "text_secondary": "#A3A9B7",
        "text_muted": "#868D9C",  # was #6C7384 (3.7:1); now 5.3:1 on surface
        # Accent
        "accent": "#6D8BFF",
        "accent_hover": "#829BFF",
        "accent_pressed": "#5A78F0",
        "accent_text": "#AEBFFF",
        # Filled buttons: white text needs a deeper blue than the accent (4.7:1).
        "accent_fill": "#516BDA",
        "accent_fill_hover": "#4A63CC",
        "accent_fill_pressed": "#4058BC",
        "on_accent": "#FFFFFF",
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
        "scrim": "rgba(0, 0, 0, 0.65)",
        "shadow": "rgba(0, 0, 0, 0.45)",
        "code_bg": "#0B0D12",
        "code_text": "#D4D8E0",
        "scrollbar": "rgba(255, 255, 255, 0.10)",
        "scrollbar_hover": "rgba(255, 255, 255, 0.18)",
        "skeleton": "#20242E",
    }
)

LIGHT_PALETTE: dict[str, str] = _with_tints(
    {
        "bg_app": "#F5F6F9",
        "bg_sidebar": "#ECEEF3",
        "surface": "#FFFFFF",
        "surface_raised": "#F1F3F7",
        "surface_hover": "#E8EBF1",
        "input": "#FFFFFF",
        "border": "#E1E4EA",
        "border_strong": "#CBD0DA",
        "border_hover": "#B5BCC9",
        "text_primary": "#1B1E26",
        "text_secondary": "#4A5162",
        "text_muted": "#60687A",  # was #778092 (4.0:1); now 5.2:1 on the app background
        "accent": "#4A68E8",
        "accent_hover": "#3D5BDB",
        "accent_pressed": "#3450C7",
        "accent_text": "#3451C7",
        "accent_fill": "#4A68E8",
        "accent_fill_hover": "#3D5BDB",
        "accent_fill_pressed": "#3450C7",
        "on_accent": "#FFFFFF",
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
        "scrim": "rgba(0, 0, 0, 0.55)",
        "shadow": "rgba(20, 24, 40, 0.18)",
        "code_bg": "#F6F7FA",
        "code_text": "#1F2330",
        "scrollbar": "rgba(0, 0, 0, 0.16)",
        "scrollbar_hover": "rgba(0, 0, 0, 0.28)",
        "skeleton": "#E8EBF1",
    }
)

# Text colours and the surfaces they are drawn on (checked for 4.5:1 in both themes).
TEXT_ROLES: tuple[str, ...] = ("text_primary", "text_secondary", "text_muted", "accent_text")
SURFACE_ROLES: tuple[str, ...] = ("bg_app", "surface", "surface_raised", "surface_hover")


def luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    channels = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(foreground: str, background: str) -> float:
    """WCAG contrast ratio between two ``#RRGGBB`` colours."""
    high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)
