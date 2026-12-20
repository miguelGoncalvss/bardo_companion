"""Local knowledge base: reading, chunking, incremental indexing, search and new tools."""

from __future__ import annotations

import os
from pathlib import Path
from typing import ClassVar

from ai.schemas import ChatMessage
from config.settings import AppSettings, SettingsStore
from core.context import ContextManager
from core.orchestrator import BardoOrchestrator
from core.permissions import PermissionManager
from knowledge import documents
from knowledge.documents import chunk_text, iter_supported_files, read_text
from knowledge.knowledge_base import KnowledgeBase
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager
from tools.knowledge_search import KnowledgeSearchTool
from tools.process_list import ProcessListArgs, ProcessListTool
from tools.web_search import parse_results


class TopicEmbedder:
    """Deterministic 3-d vectors: cooking, code, travel."""

    model = "topic-embed"
    TOPICS: ClassVar[dict[str, list[int]]] = {
        "brigadeiro": [1, 0, 0],
        "receita": [1, 0, 0],
        "doce": [1, 0, 0],
        "chocolate": [1, 0, 0],
        "python": [0, 1, 0],
        "função": [0, 1, 0],
        "decorator": [0, 1, 0],
        "viagem": [0, 0, 1],
        "praia": [0, 0, 1],
    }

    def __init__(self) -> None:
        self.document_texts = 0

    def _vec(self, text: str) -> list[float]:
        vec = [0.02, 0.02, 0.02]
        for word, topic in self.TOPICS.items():
            if word in text.lower():
                vec = [a + b for a, b in zip(vec, topic, strict=True)]
        return vec

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)

    def embed_documents(self, texts):
        self.document_texts += len(texts)
        return [self._vec(t) for t in texts]


def _write(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_chunking_respects_size_and_overlap() -> None:
    text = "\n\n".join(f"Parágrafo {i} " + "palavra " * 40 for i in range(10))
    chunks = chunk_text(text, target_chars=600, overlap_chars=80)
    assert len(chunks) > 3
    assert all(len(c.text) <= 600 + 80 + 2 for c in chunks)
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))
    assert chunks[1].text[:80] in chunks[0].text  # overlap carries context forward


def test_incremental_indexing_and_semantic_search(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    _write(docs, "receitas.md", "# Brigadeiro\n\nLeite condensado, chocolate em pó e manteiga. Mexa até desgrudar.")
    _write(docs, "python.txt", "Um decorator é uma função que recebe outra função.")
    (docs / ".escondido").mkdir()
    _write(docs / ".escondido", "segredo.md", "não indexar")
    embedder = TopicEmbedder()
    kb = KnowledgeBase(DatabaseManager(db_path=tmp_path / "kb.db"), embedder)

    first = kb.index([str(docs)])
    assert (first.indexed, first.unchanged, first.removed) == (2, 0, 0)
    assert kb.stats().documents == 2

    hits = kb.search("como faço um doce de festa?", max_results=1)
    assert hits and hits[0].title == "receitas.md"
    assert "chocolate" in hits[0].text

    # Unchanged files are skipped; an edited file is re-indexed; a deleted one is removed.
    second = kb.index([str(docs)])
    assert (second.indexed, second.unchanged) == (0, 2)
    _write(docs, "python.txt", "Decorators em Python: @functools.wraps preserva o nome da função.")
    os.utime(docs / "python.txt", (1, 2_000_000_000))
    (docs / "receitas.md").unlink()
    third = kb.index([str(docs)])
    assert (third.indexed, third.unchanged, third.removed) == (1, 0, 1)
    assert [d[0] for d in kb.documents()] == ["python.txt"]


def test_keyword_search_without_embedder(tmp_path: Path) -> None:
    docs = tmp_path / "d"
    docs.mkdir()
    _write(docs, "viagem.md", "Roteiro de viagem para a praia de Ubatuba.")
    kb = KnowledgeBase(DatabaseManager(db_path=tmp_path / "kb.db"), embedder=None)
    kb.index([str(docs)])
    assert kb.search("praia ubatuba")[0].title == "viagem.md"
    assert kb.search("assunto que não existe") == []


def test_reads_word_and_pdf(tmp_path: Path) -> None:
    import docx

    word = docx.Document()
    word.add_paragraph("Texto dentro do Word")
    word.save(str(tmp_path / "a.docx"))
    assert "Texto dentro do Word" in read_text(tmp_path / "a.docx")

    stream = b"BT /F1 18 Tf 72 720 Td (Texto no PDF) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    (tmp_path / "b.pdf").write_bytes(out)
    assert "Texto no PDF" in read_text(tmp_path / "b.pdf")


def test_search_knowledge_tool_reports_empty_base_and_cites_sources(tmp_path: Path) -> None:
    kb = KnowledgeBase(DatabaseManager(db_path=tmp_path / "kb.db"), TopicEmbedder())
    permissions = PermissionManager(db=None)
    tool = KnowledgeSearchTool(kb)
    empty = tool.execute(tool.args_schema(query="brigadeiro"), permissions)
    assert not empty.success and "empty" in empty.summary

    docs = tmp_path / "d"
    docs.mkdir()
    _write(docs, "receitas.md", "Brigadeiro: leite condensado e chocolate.")
    kb.index([str(docs)])
    result = tool.execute(tool.args_schema(query="receita de brigadeiro"), permissions)
    assert result.success
    assert result.data["results"][0]["source"] == "receitas.md"


def test_conversation_search_finds_past_messages(tmp_path: Path) -> None:
    db = DatabaseManager(db_path=tmp_path / "c.db")
    context = ContextManager(repository=SQLiteConversationRepository(db))
    context.append_message(ChatMessage(role="user", content="Como funciona um decorator em Python?"))
    context.append_message(ChatMessage(role="assistant", content="É uma função que embrulha outra."))
    context.create_conversation(persist=False)
    context.append_message(ChatMessage(role="user", content="Dicas de viagem para a praia"))
    kb = KnowledgeBase(db, TopicEmbedder())
    results = kb.search_conversations("aquela conversa sobre decorators", max_results=2)
    assert results
    assert all("decorator" in str(r["conversation"]).lower() for r in results)  # both from that chat
    assert all("praia" not in str(r["text"]) for r in results)


def test_web_search_is_off_by_default_even_with_empty_disabled_list(tmp_path: Path) -> None:
    store = SettingsStore(path=tmp_path / "s.json")
    store.save(AppSettings(disabled_tools=[]))  # like an existing user's settings file
    orch = BardoOrchestrator(settings_store=store, db_path=tmp_path / "b.db")
    assert not orch.permissions.is_tool_enabled("web_search")
    assert orch.permissions.is_tool_enabled("search_knowledge")

    orch.permissions.set_tool_enabled("web_search", True)
    orch.persist_permissions()
    assert orch.settings.web_search_enabled is True
    assert "web_search" not in orch.settings.disabled_tools
    orch.shutdown()


def test_web_result_parser_unwraps_links() -> None:
    page = """
    <div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&amp;rut=x">
    Exemplo &amp; Cia</a><a class="result__snippet" href="#">Um <b>snippet</b> curto.</a></div>
    <div class="result"><a class="result__a" href="https://example.org/b">Outro</a></div>
    """
    results = parse_results(page, limit=5)
    assert results[0] == {"title": "Exemplo & Cia", "url": "https://example.com/a", "snippet": "Um snippet curto."}
    assert results[1]["url"] == "https://example.org/b"


def test_list_processes_is_read_only_and_sorted() -> None:
    tool = ProcessListTool()
    tool.SAMPLE_SECONDS = 0.05
    result = tool.execute(ProcessListArgs(sort_by="memory", limit=5), PermissionManager(db=None))
    rows = result.data["processes"]
    assert result.success and 0 < len(rows) <= 5
    assert rows == sorted(rows, key=lambda r: r["memory_mb"], reverse=True)


def test_big_books_fit_and_files_over_the_limit_are_skipped(tmp_path: Path, monkeypatch) -> None:
    # A 30 MB book (scanned pages make PDFs big) is within the limit.
    assert documents.MAX_FILE_BYTES >= 100 * 1024 * 1024
    (tmp_path / "small.md").write_text("ok", encoding="utf-8")
    (tmp_path / "big.md").write_text("x" * 2048, encoding="utf-8")
    monkeypatch.setattr(documents, "MAX_FILE_BYTES", 1024)
    assert [p.name for p in iter_supported_files(tmp_path)] == ["small.md"]
