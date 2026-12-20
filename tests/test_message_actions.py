"""Copy code, regenerate and edit-and-resend in the chat."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication

from ai.ollama_client import OllamaClient
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from interface.components.markdown_renderer import MarkdownRenderer
from interface.main_window import MainWindow
from tests.test_ui_smoke import _get_qapp


def test_renderer_records_code_and_adds_copy_link() -> None:
    renderer = MarkdownRenderer(copy_label="Copiar")
    html = renderer.render("Veja:\n```python\nprint('oi')\n```\n```\nx = 1\n```")
    assert renderer.code_blocks == ["print('oi')", "x = 1"]
    assert 'href="bardo-copy:0"' in html and 'href="bardo-copy:1"' in html
    assert "bardo-copy" not in MarkdownRenderer().render("```\nx\n```")  # no label, no link


def _window(tmp_path: Path, replies: list[str]) -> MainWindow:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/chat":
            text = replies.pop(0) if replies else "ok"
            lines = [
                json.dumps({"message": {"role": "assistant", "content": text}, "done": False}),
                json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}),
            ]
            return httpx.Response(200, content=("\n".join(lines) + "\n").encode())
        raise httpx.ConnectError("offline", request=request)

    client = OllamaClient(http_client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))
    orch = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "s.json"), client=client, db_path=tmp_path / "a.db"
    )
    orch.update_settings(first_run_done=True)
    return MainWindow(orch)


def _wait(page) -> None:
    app = _get_qapp()
    deadline = time.time() + 10
    while page._worker is not None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()


def test_copy_regenerate_and_edit(tmp_path: Path) -> None:
    _get_qapp()
    window = _window(tmp_path, ["primeira resposta\n```\nprint(1)\n```", "segunda resposta", "resposta nova"])
    page = window._chat_page
    context = window._orchestrator.context

    page.send_prompt("pergunta A")
    _wait(page)
    reply = page._message_widgets[-1]
    reply._on_link(QUrl("bardo-copy:0"))
    assert QGuiApplication.clipboard().text() == "print(1)"
    assert reply.regenerate_button is not None and not reply.regenerate_button.isHidden()

    page._regenerate()
    _wait(page)
    contents = [m.content for m in context.active_conversation.messages]
    assert contents == ["pergunta A", "segunda resposta"]

    user_bubble = next(b for b in page._message_widgets if b.role == "user")
    page._edit_message(user_bubble)
    assert context.active_conversation.messages == []
    assert page._composer.text() == "pergunta A"
    page._input_edit.setPlainText("pergunta A corrigida")
    page._on_send_clicked()
    _wait(page)
    assert [m.content for m in context.active_conversation.messages] == ["pergunta A corrigida", "resposta nova"]
    window.close()


def test_keyboard_shortcuts(tmp_path: Path) -> None:
    from PySide6.QtGui import QKeySequence

    _get_qapp()
    window = _window(tmp_path, [])
    keys = {s.key().toString() for s in window._shortcuts}
    assert {"Ctrl+N", "Ctrl+L", "Ctrl+K", "Ctrl+R", "Ctrl+,", "F1", "Ctrl+1", "Ctrl+5"} <= keys
    assert "Ctrl+6" not in keys  # five pages
    by_key = {s.key().toString(): s for s in window._shortcuts}

    by_key["Ctrl+3"].activated.emit()
    assert window._stack.currentIndex() == 2
    by_key["Ctrl+K"].activated.emit()
    assert window._stack.currentIndex() == window.PAGE_CHAT
    assert window._chat_page._history_panel.isVisibleTo(window._chat_page)
    assert window._stop_shortcut.key() == QKeySequence("Esc")
    window.close()
