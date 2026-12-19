"""Headless Qt smoke tests verifying Bardo's PySide6 interface launches cleanly."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PySide6 = pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from ai.ollama_client import OllamaClient  # noqa: E402
from config.settings import SettingsStore  # noqa: E402
from core.context import JsonConversationRepository  # noqa: E402
from core.orchestrator import BardoOrchestrator  # noqa: E402
from core.states import BardoState  # noqa: E402
from interface.components.markdown_renderer import MarkdownRenderer  # noqa: E402
from interface.main_window import MainWindow  # noqa: E402


def _get_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_markdown_renderer_formats_headings_and_code() -> None:
    renderer = MarkdownRenderer()
    rendered = renderer.render("# Title\n\n```python\ndef hello():\n    return 42\n```\n")
    assert "Title" in rendered
    assert "python" in rendered
    assert "hello" in rendered


def test_main_window_launches_switches_pages_and_languages(tmp_path: Path) -> None:
    app = _get_qapp()

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline during smoke test", request=request)

    client = OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler)),
    )
    orchestrator = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "settings.json"),
        client=client,
        db_path=tmp_path / "bardo_smoke.db",
    )

    window = MainWindow(orchestrator)
    assert "BARDO" in window.windowTitle()

    # Exercise MemoryPage add & refresh flow
    orchestrator.save_memory_item("Test memory item", category="fact", importance=4, tags=["smoke"])
    window._memory_page.refresh_memories()
    assert orchestrator.long_term.count_memories() == 1

    # Exercise all 5 navigation pages
    for idx in range(5):
        window._switch_page(idx)
        assert window._stack.currentIndex() == idx

    # Exercise live language switching
    orchestrator.i18n.set_language("en_US")
    assert "Local AI Desktop Companion" in window.windowTitle()

    orchestrator.i18n.set_language("pt_BR")
    assert "Companheiro Local" in window.windowTitle()

    # Exercise all 5 operational states
    for state in BardoState:
        orchestrator.set_state(state)
        assert orchestrator.state == state

    window.close()
    app.processEvents()


def test_chat_reports_mascot_moods_in_order(tmp_path: Path) -> None:
    import json
    import time

    app = _get_qapp()
    pieces = [("thinking", "Hmm, "), ("content", "Veja: "), ("content", "```py\n"),
              ("content", "print(1)\n"), ("content", "```"), ("content", " pronto.")]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/chat":
            lines = [json.dumps({"message": {"role": "assistant", kind: text}, "done": False}) for kind, text in pieces]
            lines.append(json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}))
            return httpx.Response(200, content=("\n".join(lines) + "\n").encode())
        raise httpx.ConnectError("offline", request=request)

    client = OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler)),
    )
    orchestrator = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "settings.json"),
        client=client,
        db_path=tmp_path / "moods.db",
    )
    window = MainWindow(orchestrator)
    chat = window._chat_page
    moods: list[object] = []
    chat.mood_changed.connect(lambda mood, _detail: moods.append(mood))

    chat._input_edit.setPlainText("me mostra um print")
    chat._on_send_clicked()
    deadline = time.time() + 10
    while chat._worker is not None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()

    assert moods == ["listening", "thinking", "writing", "coding", "writing", None]
    window.close()
    app.processEvents()
