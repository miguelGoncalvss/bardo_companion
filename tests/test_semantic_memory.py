"""Meaning-based long-term memory recall (hybrid with keywords) and its fallback."""

from __future__ import annotations

import array
import threading
from pathlib import Path
from typing import ClassVar

from knowledge.embedder import Embedder, cosine, cosine_many, cosine_rows, normalize, unit_rows
from memory.database import DatabaseManager
from memory.long_term import LongTermMemory


class FakeEmbedder:
    """Maps texts to fixed 3-d 'topic' vectors: pets, code, food."""

    model = "fake-embed"

    TOPICS: ClassVar[dict[str, list[int]]] = {
        "gato": [1, 0, 0],
        "pet": [1, 0, 0],
        "bichinho": [1, 0, 0],
        "python": [0, 1, 0],
        "linguagem": [0, 1, 0],
        "bolo": [0, 0, 1],
    }

    def __init__(self) -> None:
        self.document_calls = 0
        self.warm = True

    def ready(self) -> bool:
        return self.warm

    def _vector(self, text: str) -> list[float]:
        lowered = text.lower()
        vec = [0.05, 0.05, 0.05]
        for word, topic in self.TOPICS.items():
            if word in lowered:
                vec = [a + b for a, b in zip(vec, topic, strict=True)]
        return vec

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def embed_documents(self, texts):
        self.document_calls += 1
        return [self._vector(t) for t in texts]


class BrokenEmbedder(FakeEmbedder):
    def embed_query(self, text: str) -> list[float]:
        raise RuntimeError("embedding model not installed")


def _memory(tmp_path: Path) -> LongTermMemory:
    ltm = LongTermMemory(DatabaseManager(db_path=tmp_path / "m.db"))
    ltm.add_memory("Meu gato se chama Bolinha", category="fact", importance=2)
    ltm.add_memory("Trabalho com Python no dia a dia", category="fact", importance=2)
    ltm.add_memory("Gosto de bolo de cenoura", category="fact", importance=2)
    return ltm


def test_semantic_recall_finds_memory_without_shared_words(tmp_path: Path) -> None:
    ltm = _memory(tmp_path)
    embedder = FakeEmbedder()
    # "bichinho" shares no keyword with "Meu gato se chama Bolinha".
    found = ltm.retrieve_relevant("como se chama meu bichinho?", max_items=1, embedder=embedder)
    assert found and "gato" in found[0].content


def test_vectors_are_stored_and_reused(tmp_path: Path) -> None:
    ltm = _memory(tmp_path)
    embedder = FakeEmbedder()
    ltm.retrieve_relevant("linguagem favorita", max_items=1, embedder=embedder)
    ltm.retrieve_relevant("algum pet?", max_items=1, embedder=embedder)
    assert embedder.document_calls == 1  # second search reused stored vectors
    assert all(m.embedding_model == "fake-embed" for m in ltm.list_memories())


def test_embedding_failure_falls_back_to_keywords(tmp_path: Path) -> None:
    ltm = _memory(tmp_path)
    found = ltm.retrieve_relevant("gosto de bolo?", max_items=1, embedder=BrokenEmbedder())
    assert found and "bolo" in found[0].content


def test_vector_helpers() -> None:
    assert abs(cosine([1, 0], [1, 0]) - 1.0) < 1e-9
    assert abs(cosine([1, 0], [0, 1])) < 1e-9
    assert [round(x, 3) for x in cosine_many([1, 0], [[1, 0], [0, 1], [1, 1]])] == [1.0, 0.0, 0.707]
    assert abs(sum(v * v for v in normalize([3, 4])) - 1.0) < 1e-9


def test_few_memories_never_wait_for_the_embedding_model(tmp_path: Path) -> None:
    found = _memory(tmp_path).retrieve_relevant("oi, tudo bem?", max_items=8, embedder=BrokenEmbedder())
    assert len(found) == 3  # they all fit: nothing to choose


def test_a_cold_embedding_model_is_not_waited_for(tmp_path: Path) -> None:
    ltm = _memory(tmp_path)
    cold = BrokenEmbedder()
    cold.warm = False
    found = ltm.retrieve_relevant("gosto de bolo?", max_items=1, embedder=cold)
    assert found and "bolo" in found[0].content


def test_ready_warms_the_model_once_in_the_background() -> None:
    class Client:
        def __init__(self) -> None:
            self.running: dict[str, tuple[int, int]] = {"qwen3.5:2b": (1, 1)}
            self.loads = 0
            self.go = threading.Event()
            self.loaded = threading.Event()

        def list_running(self):
            return self.running

        def embed(self, texts, model, keep_alive=None):
            self.loads += 1
            self.go.wait(5)
            self.running = {"bge-m3:latest": (1, 0)}
            self.loaded.set()
            return [[1.0]]

    client = Client()
    embedder = Embedder(client, "bge-m3")  # type: ignore[arg-type]
    assert not embedder.ready() and not embedder.ready()
    client.go.set()
    assert client.loaded.wait(5)
    assert embedder.ready() and client.loads == 1


def test_the_document_matrix_gives_the_same_similarities() -> None:
    rows = [[1.0, 0.0, 2.0], [0.0, 3.0, 1.0], [0.0, 0.0, 0.0]]
    matrix = unit_rows([array.array("f", row).tobytes() for row in rows])
    query = [2.0, 1.0, 0.5]
    assert [round(x, 5) for x in cosine_rows(query, matrix)] == [round(x, 5) for x in cosine_many(query, rows)]
