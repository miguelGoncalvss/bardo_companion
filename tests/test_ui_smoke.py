"""Headless Qt smoke tests verifying Bardo's PySide6 interface launches cleanly."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PySide6 = pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from ai.ollama_client import OllamaClient
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from core.states import BardoState
from interface.components.markdown_renderer import MarkdownRenderer
from interface.main_window import MainWindow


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
    for idx in range(window._stack.count()):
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
    pieces = [
        ("thinking", "Hmm, "),
        ("content", "Veja: "),
        ("content", "```py\n"),
        ("content", "print(1)\n"),
        ("content", "```"),
        ("content", " pronto."),
    ]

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


def test_quick_window_streams_the_answer_and_skips_notification(tmp_path: Path) -> None:
    import json
    import time

    app = _get_qapp()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/chat":
            lines = [
                json.dumps({"message": {"role": "assistant", "content": t}, "done": False}) for t in ["8 + 8 ", "= 16"]
            ]
            lines.append(json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}))
            return httpx.Response(200, content=("\n".join(lines) + "\n").encode())
        raise httpx.ConnectError("offline", request=request)

    client = OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler)),
    )
    orchestrator = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "settings.json"), client=client, db_path=tmp_path / "q.db"
    )
    window = MainWindow(orchestrator)
    notifications: list[tuple[str, str]] = []
    window.notify = lambda title, body: notifications.append((title, body))  # type: ignore[method-assign]

    window._quick.summon()
    window._quick.input.setText("quanto é 8 + 8?")
    window._quick._submit()
    # A second question while the first is running is refused politely.
    window._on_quick_ask("outra pergunta")
    assert "ainda está respondendo" in window._quick.answer.toPlainText()

    # Generous deadline: under the pre-commit hook the whole suite shares the CPU.
    deadline = time.time() + 30
    while time.time() < deadline and (
        window._chat_page._worker is not None or "= 16" not in window._quick.answer.toPlainText()
    ):
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()

    assert "= 16" in window._quick.answer.toPlainText()
    # Asked from the quick box: no "reply ready" notification. (A resource alert may
    # still fire when the test machine itself is short of RAM; that is not about the reply.)
    resource_title = orchestrator.i18n.t("notify.resource_title")
    assert [n for n in notifications if n[0] != resource_title] == []
    window.close()
    app.processEvents()


def test_mascot_reactions_and_temporary_moods(tmp_path: Path) -> None:
    from interface.components.mascot import MascotWidget
    from interface.components.status_indicator import StatusIndicator
    from localization.i18n import TranslationManager

    app = _get_qapp()
    mascot = MascotWidget(height=40)
    mascot.flash("wave", 50)
    assert mascot._animation == "wave"
    mascot.set_state("thinking")  # arrives during the reaction…
    assert mascot._animation == "wave"
    mascot._end_flash()  # …and takes over when it ends
    assert mascot._animation == "thinking"

    indicator = StatusIndicator(TranslationManager("pt_BR"))
    indicator.set_mood("memory")
    assert indicator._title_label.text() == "Anotado!"
    indicator.set_mood("writing")  # real activity waits for the temporary mood
    indicator._end_temporary_mood()
    assert indicator._title_label.text() == "Escrevendo"
    app.processEvents()
