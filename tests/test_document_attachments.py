"""Attached documents: text extraction, what the model receives, persistence and previews."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QImage

from ai.ollama_client import OllamaClient
from ai.schemas import ChatMessage
from config.settings import SettingsStore
from core.context import ContextManager
from core.orchestrator import BardoOrchestrator
from core.token_budget import TokenEstimator
from interface.attachments import display_name, save_attachment, save_document
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager
from tests.test_ui_smoke import _get_qapp


def _doc(tmp_path: Path) -> Path:
    path = tmp_path / "relatorio vendas.md"
    path.write_text("# Vendas\n\nNovembro cresceu 12%. Meta de dezembro: +8%.", encoding="utf-8")
    return path


def test_document_text_reaches_the_model_and_survives_restart(tmp_path: Path) -> None:
    saved = save_document(_doc(tmp_path), folder=tmp_path / "att")
    assert saved is not None and display_name(saved) == "relatorio vendas.md"
    message = ChatMessage(role="user", content="resume isso", files=[saved])
    content = message.to_ollama_payload()["content"]
    assert content.startswith("resume isso") and "[Attached file: relatorio vendas.md]" in content
    assert "Meta de dezembro" in content
    assert TokenEstimator().estimate_message(message) > TokenEstimator().estimate("resume isso") + 10

    db_file = tmp_path / "d.db"
    context = ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))
    context.append_message(message)
    reopened = ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))
    assert reopened.active_conversation.messages[0].files == [saved]


def test_unreadable_or_unsupported_files_are_refused(tmp_path: Path) -> None:
    empty = tmp_path / "vazio.txt"
    empty.write_text("   ", encoding="utf-8")
    (tmp_path / "x.exe").write_bytes(b"MZ")
    assert save_document(empty, folder=tmp_path / "att") is None
    assert save_document(tmp_path / "x.exe", folder=tmp_path / "att") is None


def test_chat_shows_file_chip_image_and_tool_screenshot(tmp_path: Path) -> None:
    from interface.components.file_chip import FileChip
    from interface.components.image_thumb import ImageThumb
    from interface.main_window import MainWindow

    app = _get_qapp()
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        lines = [
            json.dumps({"message": {"role": "assistant", "content": "Resumo: cresceu 12%."}, "done": False}),
            json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}),
        ]
        return httpx.Response(200, content=("\n".join(lines) + "\n").encode())

    client = OllamaClient(http_client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))
    orch = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "s.json"), client=client, db_path=tmp_path / "b.db"
    )
    orch.update_settings(first_run_done=True)
    orch.model_manager._capabilities[orch.model_manager.active_model] = ["completion", "vision"]
    window = MainWindow(orch)
    page = window._chat_page

    image = QImage(80, 40, QImage.Format.Format_RGB32)
    image.fill(QColor("navy"))
    page.files.attach_image(image)
    page.files.attach_file(str(_doc(tmp_path)))
    assert len(page._composer.image_attachments()) == 1 and len(page._composer.file_attachments()) == 1
    page._on_send_clicked()
    deadline = time.time() + 10
    while page._worker is not None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()

    user_bubble = next(b for b in page._message_widgets if b.role == "user")
    assert user_bubble.findChildren(FileChip) and user_bubble.findChildren(ImageThumb)
    user_payload = next(m for m in sent[0]["messages"] if m["role"] == "user")
    assert "Meta de dezembro" in user_payload["content"] and len(user_payload["images"]) == 1

    # A screenshot from a tool shows up inside the reply that follows it.
    shot = save_attachment(image)
    assert shot is not None
    context = orch.context
    context.append_message(ChatMessage(role="tool", content="{}", tool_name="capture_screen", images=[shot]))
    context.append_message(ChatMessage(role="assistant", content="Na sua tela há um retângulo azul."))
    page._render_active_conversation()
    last = [b for b in page._message_widgets if b.role != "user"][-1]
    assert last.findChildren(ImageThumb)
    window.close()
