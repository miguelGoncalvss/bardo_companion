"""Text-to-speech with Piper voices stored in the user data folder (downloaded on demand)."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# One natural-sounding voice per interface language.
VOICES = {"pt_BR": "pt_BR-faber-medium", "en_US": "en_US-lessac-medium"}


def tts_available() -> bool:
    try:
        import piper_tts  # noqa: F401
        import sounddevice  # noqa: F401
    except Exception:
        return False
    return True


class TextToSpeech:
    def __init__(self, voices_dir: Path, language: str = "pt_BR") -> None:
        self.voices_dir = voices_dir
        self.language = language
        self._voice: Any = None
        self._loaded_name = ""
        self._stop = threading.Event()

    @property
    def voice_name(self) -> str:
        return VOICES.get(self.language, VOICES["pt_BR"])

    def voice_path(self) -> Path:
        return self.voices_dir / f"{self.voice_name}.onnx"

    def is_installed(self) -> bool:
        path = self.voice_path()
        return path.exists() and path.with_suffix(".onnx.json").exists()

    def download(self) -> None:
        """Fetch the voice model (~60 MB) from the Piper voices repository."""
        from piper_tts.download_voices import download_voice

        self.voices_dir.mkdir(parents=True, exist_ok=True)
        download_voice(self.voice_name, self.voices_dir)

    def _ensure_voice(self) -> Any:
        if self._voice is None or self._loaded_name != self.voice_name:
            from piper_tts import PiperVoice

            self._voice = PiperVoice.load(str(self.voice_path()))
            self._loaded_name = self.voice_name
        return self._voice

    def synthesize(self, text: str):
        """Yield (int16 numpy audio, sample_rate) per sentence, without playing anything."""
        import numpy as np

        if not text.strip():
            return
        voice = self._ensure_voice()
        for chunk in voice.synthesize(text):
            yield np.asarray(chunk.audio_int16_array, dtype=np.int16), chunk.sample_rate

    def speak(self, text: str) -> None:
        """Synthesize and play ``text`` sentence by sentence; returns early after ``stop()``."""
        import sounddevice as sd

        self._stop.clear()
        for audio, sample_rate in self.synthesize(text):
            if self._stop.is_set():
                break
            sd.play(audio, sample_rate)
            # Wait in small steps so stop() takes effect quickly.
            duration = len(audio) / sample_rate
            waited = 0.0
            while waited < duration and not self._stop.is_set():
                sd.sleep(50)
                waited += 0.05
            if self._stop.is_set():
                sd.stop()
                break
        sd.wait()

    def stop(self) -> None:
        self._stop.set()
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass
