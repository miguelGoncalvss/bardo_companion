"""Knowledge base: passages know their PDF page, and a search can stay inside one document."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from core.permissions import PermissionManager
from knowledge.knowledge_base import KnowledgeBase
from memory.database import DatabaseManager
from tools.knowledge_search import KnowledgeSearchTool


def _pdf(path: Path, pages: list[str]) -> None:
    QApplication.instance() or QApplication([])
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    painter = QPainter(writer)
    for index, text in enumerate(pages):
        if index:
            writer.newPage()
        painter.drawText(QRectF(0, 0, 9000, 13000), 0, text)
    painter.end()


def test_passages_carry_their_page_and_search_can_target_one_document(tmp_path: Path) -> None:
    db = DatabaseManager(db_path=tmp_path / "k.db")
    kb = KnowledgeBase(db)
    book = tmp_path / "Livro de Enoque.pdf"
    _pdf(book, ["Introducao geral do livro.", "Os vigilantes desceram ao monte.", "Capitulo sobre astronomia."])
    other = tmp_path / "receitas.md"
    other.write_text("Os vigilantes da cozinha fazem brigadeiro.", encoding="utf-8")
    kb.index_file(book)
    kb.index_file(other)

    hits = kb.search("vigilantes", max_results=5)
    by_title = {hit.title: hit for hit in hits}
    assert by_title["Livro de Enoque.pdf"].page is not None
    assert all("[[p." not in hit.text for hit in hits)  # page marks never reach the model

    only_book = kb.search("vigilantes", max_results=5, document="enoque")
    assert {hit.title for hit in only_book} == {"Livro de Enoque.pdf"}

    tool = KnowledgeSearchTool(kb)
    tool.scope_provider = lambda: "receitas"
    result = tool.execute(tool.args_schema(query="vigilantes"), PermissionManager(db=None))
    assert {item["source"] for item in result.data["results"]} == {"receitas.md"}
    db.close()


def test_page_of_a_passage_that_starts_mid_page(tmp_path: Path) -> None:
    db = DatabaseManager(db_path=tmp_path / "k.db")
    kb = KnowledgeBase(db)
    book = tmp_path / "longo.pdf"
    filler = "\n\n".join(f"Paragrafo numero {i} com bastante texto para encher a pagina." for i in range(40))
    _pdf(book, ["Comeco.", filler + "\n\nPALAVRAUNICA no fim da pagina dois."])
    kb.index_file(book)
    hit = kb.search("PALAVRAUNICA", max_results=1)[0]
    assert hit.page == 2
    db.close()


def test_exact_rare_word_is_found_and_confidence_is_reported(tmp_path: Path) -> None:
    from knowledge.knowledge_base import SearchHit

    db = DatabaseManager(db_path=tmp_path / "k.db")
    kb = KnowledgeBase(db)
    for i in range(30):
        (tmp_path / f"nota{i}.md").write_text(f"Texto comum sobre culinária e receitas número {i}.", encoding="utf-8")
        kb.index_file(tmp_path / f"nota{i}.md")
    (tmp_path / "raro.md").write_text("O código do cofre é ZEBRAFLAMINGO, guardado no escritório.", encoding="utf-8")
    kb.index_file(tmp_path / "raro.md")
    hits = kb.search("qual é o código ZEBRAFLAMINGO do cofre?", max_results=3)
    assert hits[0].title == "raro.md"  # the rare exact word wins over common ones
    assert kb.confident(hits)  # keywords only (no embedder): a shared word is a real match
    assert not kb.confident([])
    weak = SearchHit(path="x", title="x", text="x", score=0.2)
    kb.set_embedder(type("E", (), {"match": 0.52, "floor": 0.45})())  # pretend embedder thresholds
    assert not kb.confident([weak])
    db.close()
