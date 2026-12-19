"""Test-wide Qt setup: headless rendering that still has real fonts.

Offscreen Qt has no fonts of its own; without them text is not drawn (e.g. PDF exports
come out empty), which the real app never sees.
"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
if os.name == "nt" and _windows_fonts.is_dir():
    os.environ.setdefault("QT_QPA_FONTDIR", str(_windows_fonts))
