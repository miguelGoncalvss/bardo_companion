"""Speech-to-text with faster-whisper (CPU, int8). The model downloads on first use."""

from __future__ import annotations

import logging
import threading
from importlib.util import find_spec
from typing import Any

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
MODEL_SIZES = ("tiny", "base", "small")


def stt_available() -> bool:
    """Installed? (Importing it to find out would slow every start-up by about a second.)"""
    return find_spec("faster_whisper") is not None and find_spec("sounddevice") is not None


class SpeechToText:
    """Lazily loads the Whisper model so the app starts fast and RAM is only used when dictating."""

    def __init__(self, model_size: str = "base") -> None:
        self.model_size = model_size if model_size in MODEL_SIZES else "base"
        self._model: Any = None
        self._lock = threading.Lock()

    def _ensure_model(self) -> Any:
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                logger.info("Loading Whisper '%s' (first use may download it)", self.model_size)
                self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
            return self._model

    def transcribe(self, audio: Any, language: str | None = None) -> str:
        """``audio``: mono float32 numpy array at 16 kHz. ``language``: 'pt', 'en' or None (auto)."""
        if audio is None or len(audio) < SAMPLE_RATE // 4:
            return ""
        model = self._ensure_model()
        segments, _info = model.transcribe(audio, language=language, vad_filter=True, beam_size=5)
        return " ".join(segment.text.strip() for segment in segments).strip()
