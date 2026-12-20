"""Meaning-based long-term memory recall (hybrid with keywords) and its fallback."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from knowledge.embedder import cosine, cosine_many, normalize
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
    ltm.retrieve_relevant("linguagem favorita", embedder=embedder)
    ltm.retrieve_relevant("algum pet?", embedder=embedder)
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
