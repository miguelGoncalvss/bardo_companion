"""Design tokens: contrast in both themes, and styles that come only from the tokens."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from interface.styles.tokens import (
    DARK_PALETTE,
    FONT_SIZE,
    LIGHT_PALETTE,
    RADIUS,
    SURFACE_ROLES,
    TEXT_ROLES,
    contrast,
    pill,
    snap,
)

INTERFACE = Path(__file__).resolve().parents[1] / "interface"


@pytest.mark.parametrize("palette", [DARK_PALETTE, LIGHT_PALETTE], ids=["dark", "light"])
def test_text_reaches_4_5_to_1_on_every_surface(palette: dict[str, str]) -> None:
    low = [
        f"{text} on {surface}: {contrast(palette[text], palette[surface]):.2f}"
        for text in TEXT_ROLES
        for surface in SURFACE_ROLES
        if contrast(palette[text], palette[surface]) < 4.5
    ]
    assert not low
    assert contrast(palette["on_accent"], palette["accent_fill"]) >= 4.5  # primary buttons


def test_no_hand_written_colours_outside_the_tokens() -> None:
    offenders = []
    for path in INTERFACE.rglob("*.py"):
        if path.parent.name == "styles":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "setStyleSheet(" in line and "build_stylesheet()" not in line:
                offenders.append(f"{path.name}:{number}")
    assert not offenders


def test_stylesheet_uses_only_token_sizes_and_radii() -> None:
    pytest.importorskip("PySide6")
    from interface.styles.theme import apply_appearance, build_stylesheet

    apply_appearance("dark", 1.0)
    css = build_stylesheet()
    sizes = {float(v) for v in re.findall(r"font-size:\s*([\d.]+)px", css)}
    assert sizes <= set(map(float, FONT_SIZE.values()))
    radii = {int(v) for v in re.findall(r"border-radius:\s*(\d+)px", css)}
    pills = {pill(h) for h in (16, 20)}  # radio buttons, the × on thumbnails
    assert radii - {0} <= set(RADIUS.values()) | pills  # 0 = square on purpose (the drawer scrim)


def test_spacing_snaps_to_the_4px_grid() -> None:
    assert [snap(v) for v in (0, 2, 3, 6, 10, 13, 14, 18, 30)] == [0, 4, 4, 8, 12, 12, 16, 20, 32]
    literal = re.compile(r"\.(?:setContentsMargins|setSpacing|addSpacing)\(([\d,\s]+)\)")
    off_grid = []
    for path in INTERFACE.rglob("*.py"):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for args in literal.findall(line):
                if any(int(a) % 4 for a in args.split(",") if a.strip()):
                    off_grid.append(f"{path.name}:{number}")
    assert not off_grid
