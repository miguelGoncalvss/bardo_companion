"""Push-to-talk microphone recording at 16 kHz mono (what Whisper expects)."""

from __future__ import annotations

import logging
import threading
from typing import Any

from voice.stt import SAMPLE_RATE

logger = logging.getLogger(__name__)

MAX_SECONDS = 90


class MicRecorder:
    def __init__(self) -> None:
        self._stream: Any = None
        self._chunks: list[Any] = []
        self._lock = threading.Lock()

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        import sounddevice as sd

        if self._stream is not None:
            return
        self._chunks = []

        def _callback(indata, _frames, _time, status) -> None:
            if status:
                logger.debug("Mic status: %s", status)
            with self._lock:
                if len(self._chunks) * len(indata) < MAX_SECONDS * SAMPLE_RATE:
                    self._chunks.append(indata[:, 0].copy())

        self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=_callback)
        self._stream.start()

    def stop(self) -> Any:
        """Stop and return the recording as a float32 numpy array (empty if nothing)."""
        import numpy as np

        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()
        with self._lock:
            chunks, self._chunks = self._chunks, []
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
