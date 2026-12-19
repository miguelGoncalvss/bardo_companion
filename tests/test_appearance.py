"""Theme and text size: palette swap in place, scaled stylesheets, no dark-only colours."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("PySide6")

from interface.styles import theme


@pytest.fixture(autouse=True)
def _restore_dark():
    yield
    theme.apply_appearance("dark", 1.0)


def test_light_theme_swaps_the_shared_palette_in_place() -> None:
    palette = theme.PALETTE  # what every module imported
    theme.apply_appearance("light", 1.0)
    assert palette is theme.PALETTE
    assert palette["bg_app"] == theme.LIGHT_PALETTE["bg_app"]
    assert theme.STATE_COLORS["idle"] == theme.LIGHT_PALETTE["accent"]
    assert set(theme.LIGHT_PALETTE) == set(theme.DARK_PALETTE)  # no missing keys


def test_light_stylesheet_has_no_white_overlays() -> None:
    theme.apply_appearance("light", 1.0)
    css = theme.build_stylesheet()
    assert "rgba(255, 255, 255" not in css  # invisible on a light background


def test_text_scale_affects_font_sizes_and_fixed_sizes() -> None:
    base = theme.build_stylesheet()
    theme.apply_appearance("dark", 1.25)
    scaled = theme.build_stylesheet()
    first = lambda css: float(re.search(r"font-size:\s*([\d.]+)px", css).group(1))  # noqa: E731
    assert first(scaled) == pytest.approx(first(base) * 1.25, abs=0.1)
    assert theme.px(36) == 45
    theme.apply_appearance("dark", 1.17)  # snaps to the nearest offered size
    assert theme.UI_SCALE == 1.1
    theme.apply_appearance("unknown-theme", 1.0)
    assert theme.CURRENT_THEME == "dark"
