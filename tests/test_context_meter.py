"""Context meter: token formatting, estimate vs measured usage, and the header widget."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
import pytest

from ai.ollama_client import OllamaClient
from ai.schemas import ChatMessage
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator


def test_short_tokens() -> None:
    pytest.importorskip("PySide6")
    from interface.components.context_meter import short_tokens

    assert short_tokens(950, True) == "950"
    assert short_tokens(3100, True) == "3,1 mil"
    assert short_tokens(8192, True) == "8,2 mil"
    assert short_tokens(16384, False) == "16k"
    assert short_tokens(2000, False) == "2k"


def _orchestrator(tmp_path: Path, prompt_eval: int) -> BardoOrchestrator:
    def handler(request: httpx.Request) -> httpx.Response:
        lines = [
            json.dumps({"message": {"role": "assistant", "content": "ok"}, "done": False}),
            json.dumps(
                {
                    "message": {"role": "assistant", "content": ""},
                    "done": True,
                    "prompt_eval_count": prompt_eval,
                    "eval_count": 40,
                    "eval_duration": 10**9,
                }
            ),
        ]
        return httpx.Response(200, content=("\n".join(lines) + "\n").encode())

    client = OllamaClient(http_client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))
    return BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "s.json"), client=client, db_path=tmp_path / "c.db"
    )


def test_usage_is_estimated_then_measured_after_a_reply(tmp_path: Path) -> None:
    orch = _orchestrator(tmp_path, prompt_eval=2400)
    orch.context.append_message(ChatMessage(role="user", content="oi " * 300))
    before = orch.context_usage()
    assert not before.measured and before.used > 300 and before.window == orch.settings.context_window

    orch.context.truncate_from(0)
    orch.assistant.generate_reply("explica isso", options=orch.current_chat_options())
    after = orch.context_usage()
    assert after.measured and after.used == 2400 + 40
    orch.context.append_message(ChatMessage(role="user", content="mais uma"))
    assert not orch.context_usage().measured  # the conversation changed since that count
    orch.shutdown()


def test_kv_cache_sized_counts_fall_back_to_the_estimate(tmp_path: Path) -> None:
    orch = _orchestrator(tmp_path, prompt_eval=12)  # only the new tokens: a cache hit
    orch.assistant.generate_reply("pergunta", options=orch.current_chat_options())
    usage = orch.context_usage()
    assert usage.used > 12 + 40
    orch.shutdown()


def test_meter_shows_in_the_chat_header(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    app = _get_qapp()
    orch = _orchestrator(tmp_path, prompt_eval=3100)
    orch.update_settings(first_run_done=True)
    window = MainWindow(orch)
    page = window._chat_page
    assert page._context_meter.isHidden()  # empty chat
    page.send_prompt("olá")
    deadline = time.time() + 10
    while page._worker is not None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert not page._context_meter.isHidden()
    assert page._context_meter._label.text() == "3,1 mil / 16 mil"
    assert "Medido pelo Ollama" in page._context_meter.toolTip()
    window.close()
