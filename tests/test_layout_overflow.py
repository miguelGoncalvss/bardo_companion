"""No page is cut at the window widths and text sizes people use."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from tests.layout_audit import demo_window, page_cuts, pump
from tests.test_ui_smoke import _get_qapp

WIDTHS = (760, 820, 1100, 1440)


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5], ids=["100%", "125%", "150%"])
def test_no_cuts_on_any_page(tmp_path: Path, scale: float) -> None:
    from interface.styles.theme import apply_appearance

    _get_qapp()
    window = demo_window(tmp_path, "dark", scale)
    try:
        pages = sorted({value for name, value in vars(type(window)).items() if name.startswith("PAGE_")})
        problems = []
        for width in WIDTHS:
            window.resize(width, 720)
            pump(30)
            for index in pages:
                problems += [f"{width}px page {index}: {p}" for p in page_cuts(window, index)]
        assert not problems, "\n".join(problems)
    finally:
        window.close()
        apply_appearance("dark", 1.0)
