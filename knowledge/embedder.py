"""Text embeddings through Ollama plus small, dependency-light vector helpers."""

from __future__ import annotations

import array
import importlib
import logging
import math
import threading
import time
from collections.abc import Sequence
from typing import Any

from ai.ollama_client import OllamaClient, OllamaConnectionError

logger = logging.getLogger(__name__)

_np: Any
try:  # numpy makes large similarity scans fast; everything still works without it.
    _np = importlib.import_module("numpy")
except Exception:  # pragma: no cover - numpy is a declared dependency
    _np = None

DEFAULT_EMBEDDING_MODEL = "bge-m3"

# Per-model similarity cut-offs: (floor, match). Below ``floor`` a passage is noise; at or
# above ``match`` it counts as "about" the query on its own. Measured on Portuguese
# paraphrase queries (no shared words): bge-m3 right answers >= 0.51, 90% of wrong ones
# <= 0.46, unrelated questions <= 0.44. nomic-embed-text's ranges overlap heavily.
_THRESHOLDS: dict[str, tuple[float, float]] = {
    "bge-m3": (0.45, 0.52),
    "nomic-embed-text": (0.50, 0.58),
}
_DEFAULT_THRESHOLDS = (0.50, 0.58)

# Some embedding models are trained with task prefixes and work noticeably better with them.
_TASK_PREFIXES: dict[str, tuple[str, str]] = {
    "nomic-embed-text": ("search_query: ", "search_document: "),
}


def _prefixes(model: str) -> tuple[str, str]:
    base = model.split(":", 1)[0].lower()
    return _TASK_PREFIXES.get(base, ("", ""))


def normalize(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    return [v / norm for v in vector] if norm > 0 else list(vector)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity of two vectors (assumed same length)."""
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def cosine_many(query: Sequence[float], matrix: Sequence[Sequence[float]]) -> list[float]:
    """Cosine of ``query`` against every row of ``matrix`` (vectorised when numpy is present)."""
    if not matrix:
        return []
    if _np is not None:
        q = _np.asarray(query, dtype=_np.float32)
        m = _np.asarray(matrix, dtype=_np.float32)
        denom = _np.linalg.norm(m, axis=1) * (_np.linalg.norm(q) or 1.0)
        denom[denom == 0] = 1.0
        return [float(x) for x in (m @ q) / denom]
    return [cosine(query, row) for row in matrix]


def unit_rows(blobs: Sequence[bytes]) -> Any:
    """Stored float32 vectors as one matrix of unit rows, ready for ``cosine_rows``.

    As Python lists ten books take ~345 MB and half a second per search; as one float32
    matrix, ~33 MB and a few milliseconds.
    """
    if _np is None:
        rows = [array.array("f", blob) for blob in blobs]
        return [array.array("f", normalize(row)) for row in rows]
    if len({len(blob) for blob in blobs}) != 1:
        raise ValueError("the stored vectors have different sizes")
    matrix = _np.empty((len(blobs), len(blobs[0]) // 4), dtype=_np.float32)
    for number, blob in enumerate(blobs):
        row = _np.frombuffer(blob, dtype=_np.float32)
        matrix[number] = row / (_np.linalg.norm(row) or 1.0)
    return matrix


def cosine_rows(query: Sequence[float], matrix: Any) -> list[float]:
    """Cosine of ``query`` against every row of a ``unit_rows`` matrix."""
    if _np is None:
        unit = normalize(query)
        return [sum(x * y for x, y in zip(unit, row, strict=True)) for row in matrix]
    q = _np.asarray(query, dtype=_np.float32)
    return (matrix @ (q / (_np.linalg.norm(q) or 1.0))).tolist()


class Embedder:
    """Embeds queries and documents with a local Ollama embedding model (on the CPU)."""

    BATCH_SIZE = 32

    def __init__(self, client: OllamaClient, model: str = DEFAULT_EMBEDDING_MODEL, keep_alive: str | None = "10m"):
        self._client = client
        self.model = model
        self._keep_alive = keep_alive
        self._warming = threading.Lock()

    def ready(self) -> bool:
        """Whether the model is already in memory. When it is not, it starts loading in the
        background (it can take over half a minute) and the caller does without it for now."""
        try:
            running = {name.removesuffix(":latest") for name in self._client.list_running()}
        except Exception:
            return False
        if self.model.removesuffix(":latest") in running:
            return True
        if self._warming.acquire(blocking=False):

            def warm() -> None:
                try:
                    self.embed_query("oi")
                except Exception as exc:
                    logger.info("Could not load the embedding model ahead of time: %s", exc)
                finally:
                    self._warming.release()

            threading.Thread(target=warm, name="bardo-embedder", daemon=True).start()
        return False

    @property
    def floor(self) -> float:
        return _THRESHOLDS.get(self.model.split(":", 1)[0].lower(), _DEFAULT_THRESHOLDS)[0]

    @property
    def match(self) -> float:
        return _THRESHOLDS.get(self.model.split(":", 1)[0].lower(), _DEFAULT_THRESHOLDS)[1]

    def embed_query(self, text: str) -> list[float]:
        query_prefix, _ = _prefixes(self.model)
        return self._client.embed([query_prefix + text], self.model, keep_alive=self._keep_alive)[0]

    def embed_documents(self, texts: Sequence[str], on_batch=None) -> list[list[float]]:
        """``on_batch(done, total)`` after each batch (progress for long documents)."""
        _, doc_prefix = _prefixes(self.model)
        vectors: list[list[float]] = []
        total = -(-len(texts) // self.BATCH_SIZE)
        for number, start in enumerate(range(0, len(texts), self.BATCH_SIZE), start=1):
            batch = [doc_prefix + t for t in texts[start : start + self.BATCH_SIZE]]
            vectors.extend(self._embed_batch(batch))
            if on_batch is not None:
                on_batch(number, total)
        return vectors

    # A dropped connection (Ollama restarted, network hiccup) should not throw away a
    # book's worth of work: each batch is retried after these pauses (seconds).
    RETRY_DELAYS = (2.0, 5.0)

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        for delay in (*self.RETRY_DELAYS, None):
            try:
                return self._client.embed(batch, self.model, keep_alive=self._keep_alive)
            except OllamaConnectionError as exc:
                if delay is None:
                    raise
                logger.warning("Embedding batch failed (%s); retrying in %.0f s", exc, delay)
                time.sleep(delay)
        raise AssertionError("unreachable")
