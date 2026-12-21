"""Smooth panels: the edge slides, the content never squeezes, and reduced motion is instant."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from interface import motion
from interface.motion import animate_width, set_reduce_motion
from tests.test_ui_smoke import _get_qapp


@pytest.fixture(autouse=True)
def _windows_animations_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Measure the animations even where Windows' own animations are turned off."""
    monkeypatch.setattr(motion, "_windows_animations_off", lambda: False)


def _pump(seconds: float) -> None:
    app = _get_qapp()
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def _sample(read, until, timeout: float = 3.0) -> list[int]:
    """Values of ``read()`` every few ms until ``until()`` (or the timeout)."""
    values: list[int] = []
    end = time.time() + timeout
    while not until() and time.time() < end:
        _pump(0.01)
        values.append(read())
    assert until(), "the animation never settled"
    return values


def test_edge_slides_while_content_keeps_its_width() -> None:
    _get_qapp()
    set_reduce_motion(False)
    panel = QWidget()
    row = QHBoxLayout(panel)
    button = QPushButton("Nova conversa", panel)
    row.addWidget(button)
    panel.setFixedWidth(232)
    panel.resize(232, 60)
    panel.show()
    _pump(0.05)
    full = button.width()
    widths: list[int] = []
    done: list[bool] = []
    animate_width(panel, 68, content_width=232, on_done=lambda: done.append(True))
    end = time.time() + 1.0
    while not done and time.time() < end:
        _pump(0.02)
        widths.append(panel.width())
        if not done:
            assert button.width() == full  # clipped by the edge, never squeezed
    assert done and panel.width() == 68
    assert len(set(widths)) > 3  # it moved through several widths, not in one jump
    assert panel.layout().isEnabled()
    panel.close()


def test_reduced_motion_is_instant() -> None:
    _get_qapp()
    set_reduce_motion(True)
    try:
        panel = QWidget()
        panel.setFixedWidth(200)
        panel.show()
        animate_width(panel, 50)
        assert panel.width() == 50
        panel.close()
    finally:
        set_reduce_motion(False)


def test_sidebar_and_history_slide_and_settle(tmp_path: Path) -> None:
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.main_window import MainWindow

    _get_qapp()
    set_reduce_motion(False)
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "m.db")
    window = MainWindow(orch)
    window.resize(1500, 900)
    window.show()
    _pump(0.3)
    sidebar, page = window._sidebar, window._chat_page
    window._sidebar._collapse_btn.click()
    seen = _sample(lambda: sidebar.width(), until=lambda: sidebar.width() == sidebar.COMPACT_WIDTH)
    assert any(sidebar.COMPACT_WIDTH < w < sidebar.FULL_WIDTH for w in seen)  # it slid there

    window._switch_page(window.PAGE_CHAT)
    _pump(0.3)
    panel = page._history_panel
    assert panel.isVisible()
    page._toggle_history()
    seen = _sample(lambda: panel.width() if panel.isVisible() else -1, until=lambda: not panel.isVisible())
    assert any(0 < w < panel.WIDTH for w in seen)
    assert panel.width() == panel.WIDTH  # ready to open again
    page._toggle_history()
    page._toggle_history()  # changed their mind mid-way
    page._toggle_history()
    _pump(0.5)
    assert panel.isVisible() and panel.width() == panel.WIDTH
    window.close()


def test_changing_your_mind_mid_fade_does_not_crash() -> None:
    """The mouse crossing a message used to leave a deleted animation behind; touching it
    again killed the whole program (seen for real on 2026-12-21). Runs apart: a crash there
    cannot be caught here."""
    import subprocess
    import sys

    script = """
import time
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QGraphicsOpacityEffect, QWidget
from interface import motion
app = QApplication([])
motion._windows_animations_off = lambda: False
def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
for _ in range(40):
    widget = QWidget()
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    widget.show()
    motion.fade_to(effect, 1.0)
    motion.fade_to(effect, 0.0)
    pump(0.01)
    others = [QWidget() for _ in range(30)]
    motion.fade_to(effect, 1.0)
    pump(0.01)
print("vivo")
"""
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "vivo", f"exit {done.returncode}"
