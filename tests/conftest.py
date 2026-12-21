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


import pytest


@pytest.fixture(autouse=True)
def _destroy_windows_after_each_test():
    """Destroy every window a test opened (closing alone keeps it, its timers and its
    backing store alive; hundreds of them can exhaust memory late in the suite)."""
    yield
    try:
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
