"""Voice: text cleanup for speech, STT guards, TTS voice selection and the dictation flow."""

from __future__ import annotations

from pathlib import Path

import httpx
import numpy as np
import pytest

from voice.stt import SAMPLE_RATE, SpeechToText
from voice.text_cleanup import speakable_text
from voice.tts import TextToSpeech


def test_speakable_text_drops_code_links_markup_and_emoji() -> None:
    reply = "**Pronto!** Use isto:\n```python\nprint(1)\n```\n- item `x`\nVeja [a doc](https://docs.python.org) 🍫"
    assert speakable_text(reply, "(código)") == "Pronto! Use isto: (código) item x Veja a doc"


def test_very_short_audio_is_ignored_without_loading_the_model() -> None:
    stt = SpeechToText("base")
    assert stt.transcribe(np.zeros(SAMPLE_RATE // 10, dtype=np.float32)) == ""
    assert stt._model is None  # the heavy model was never loaded


def test_unknown_model_size_falls_back_to_base() -> None:
    assert SpeechToText("gigantic").model_size == "base"


def test_tts_picks_voice_by_language(tmp_path: Path) -> None:
    tts = TextToSpeech(tmp_path, "pt_BR")
    assert tts.voice_name == "pt_BR-faber-medium" and not tts.is_installed()
    tts.language = "en_US"
    assert tts.voice_name == "en_US-lessac-medium"
    (tmp_path / "en_US-lessac-medium.onnx").write_bytes(b"x")
    (tmp_path / "en_US-lessac-medium.onnx.json").write_text("{}")
    assert tts.is_installed()


def test_dictation_fills_the_composer_and_can_auto_send(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    from ai.ollama_client import OllamaClient

    client = OllamaClient(http_client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))
    orchestrator = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "s.json"), client=client, db_path=tmp_path / "v.db"
    )
    page = MainWindow(orchestrator)._chat_page
    page._input_edit.setPlainText("Oi,")
    page.voice.on_transcribed("tudo bem?")
    assert page._composer.text() == "Oi, tudo bem?"

    sent: list[bool] = []
    page._on_send_clicked = lambda: sent.append(True)  # type: ignore[method-assign]
    orchestrator.settings = orchestrator.settings.model_copy(update={"auto_send_dictation": True})
    page.voice.on_transcribed("e aí")
    assert sent == [True]
