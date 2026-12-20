"""Find layout cuts: widgets past the visible area and texts with less room than they need.

Used by ``test_layout_overflow.py`` (every page, several window widths and text sizes) and
handy from a script while working on the UI::

    window = demo_window(tmp_path)
    for problem in page_cuts(window, window.PAGE_SETTINGS): print(problem)
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractScrollArea,
    QApplication,
    QLabel,
    QWidget,
)


def _ollama(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/api/version":
        return httpx.Response(200, json={"version": "0.12.0"})
    if path == "/api/tags":
        models = [{"name": "qwen3.5:4b", "model": "qwen3.5:4b", "size": 3_300_000_000}]
        return httpx.Response(200, json={"models": models})
    if path == "/api/ps":
        models = [{"name": "qwen3.5:4b", "model": "qwen3.5:4b", "size": 4_100_000_000, "size_vram": 3_000_000_000}]
        return httpx.Response(200, json={"models": models})
    if path == "/api/show":
        return httpx.Response(200, json={"capabilities": ["completion", "vision", "thinking", "tools"]})
    return httpx.Response(404)


def pump(rounds: int = 20) -> None:
    app = QApplication.instance()
    for _ in range(rounds):
        if app is not None:
            app.processEvents()
        time.sleep(0.005)


def demo_window(tmp_path: Path, theme: str = "dark", scale: float = 1.0):
    """A MainWindow over a throw-away profile with a conversation, memories and reminders."""
    from ai.ollama_client import OllamaClient
    from ai.schemas import ChatMessage
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.styles.theme import apply_appearance

    apply_appearance(theme, scale)
    from interface.main_window import MainWindow

    client = OllamaClient(
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(_ollama))
    )
    orch = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "settings.json"), client=client, db_path=tmp_path / "bardo.db"
    )
    orch.update_settings(
        first_run_done=True, theme=theme, ui_scale=scale, last_briefing_date=datetime.now().date().isoformat()
    )
    orch.embedder = None
    for text in (
        "Meu nome é Miguel",
        "Moro em São Paulo",
        "Moro em Campinas",
        "Trabalho como desenvolvedor Python",
        "Prefiro respostas curtas e diretas",
        "Sou alérgico a camarão",
    ):
        orch.save_memory_item(text)
    orch.reminders.add("Reunião com o time", datetime.now(UTC) + timedelta(hours=2))
    orch.context.append_message(ChatMessage(role="user", content="Como eu uso decorators em Python? Um exemplo curto."))
    orch.context.append_message(
        ChatMessage(
            role="assistant",
            content="Um **decorator** recebe uma função e devolve outra.\n\n```python\n@cronometro\ndef somar(a, b):\n"
            "    return a + b\n```",
        )
    )
    window = MainWindow(orch)
    window.show()
    pump(40)
    return window


def _clip_width(widget: QWidget, window: QWidget) -> tuple[int, int]:
    """(left edge, width) of the area that clips ``widget``: a scroll viewport or the window."""
    parent = widget.parentWidget()
    while parent is not None and parent is not window:
        grand = parent.parentWidget()
        if isinstance(grand, QAbstractScrollArea) and grand.viewport() is parent:
            return parent.mapTo(window, QPoint(0, 0)).x(), parent.width()
        parent = grand
    return 0, window.width()


def _label_text(widget: QWidget) -> str:
    if isinstance(widget, QLabel):
        return "" if widget.wordWrap() or (widget.pixmap() is not None and not widget.text()) else widget.text()
    if isinstance(widget, QAbstractButton):
        return widget.text()
    return ""


def find_cuts(window: QWidget, tolerance: int = 2) -> list[str]:
    """Visible widgets that leave their clip area, and texts squeezed below their size hint."""
    problems: list[str] = []
    for widget in window.findChildren(QWidget):
        if not widget.isVisibleTo(window) or widget.width() <= 0 or widget.window() is not window:
            continue
        name = widget.objectName() or type(widget).__name__
        left, width = _clip_width(widget, window)
        x = widget.mapTo(window, QPoint(0, 0)).x()
        if x + widget.width() > left + width + tolerance:
            problems.append(f"{name} '{_label_text(widget)[:40]}': right edge {x + widget.width()} > {left + width}")
            continue
        text = _label_text(widget)
        if text and isinstance(widget, (QLabel, QAbstractButton)):
            need = widget.sizeHint().width()
            if need > widget.width() + tolerance:
                problems.append(f"{name} '{text[:40]}': needs {need}px, has {widget.width()}px")
    return problems


def page_cuts(window, index: int) -> list[str]:
    window._switch_page(index)
    pump(30)
    return find_cuts(window)
