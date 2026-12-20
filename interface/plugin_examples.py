"""Where the bundled example plugin lives (source tree or the PyInstaller bundle)."""

from __future__ import annotations

import sys
from pathlib import Path


def example_plugin_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "plugins" / "examples" / "roll_dice.py"
