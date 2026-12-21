"""Conversation search, rename, pin and export."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai.schemas import ChatMessage, Source
from core.context import ContextManager
from core.export import conversation_to_markdown, safe_filename
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager


def _context(db_file: Path) -> ContextManager:
    return ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))


def _two_chats(db_file: Path) -> tuple[str, str]:
    context = _context(db_file)
    context.append_message(ChatMessage(role="user", content="Como uso decorators?"))
    context.append_message(ChatMessage(role="assistant", content="Com @functools.wraps…"))
    first = context.active_conversation.id
    context.create_conversation(persist=False)
    context.append_message(ChatMessage(role="user", content="Receita de bolo"))
    return first, context.active_conversation.id


def test_search_finds_titles_and_message_content_of_unopened_chats(tmp_path: Path) -> None:
    first, second = _two_chats(tmp_path / "h.db")
    context = _context(tmp_path / "h.db")  # nothing loaded yet
    assert [c.id for c in context.search("functools")] == [first]  # only in a reply
    assert [c.id for c in context.search("BOLO")] == [second]
    assert len(context.search("")) == 2


def test_rename_and_pin_persist_and_pinned_come_first(tmp_path: Path) -> None:
    first, second = _two_chats(tmp_path / "h.db")
    context = _context(tmp_path / "h.db")
    assert context.conversations[0].id == second  # newest first
    context.set_pinned(first, True)
    context.rename_conversation(first, "  Decorators   em Python ")
    reopened = _context(tmp_path / "h.db")
    top = reopened.conversations[0]
    assert (top.id, top.title, top.pinned) == (first, "Decorators em Python", True)


def test_markdown_export() -> None:
    from core.context import Conversation

    conv = Conversation(title="Bolo")
    conv.add_message(ChatMessage(role="user", content="receita?"))
    conv.add_message(
        ChatMessage(role="assistant", content="Use **cenoura**.", sources=[Source(title="r.md", target="C:/r.md")])
    )
    conv.add_message(ChatMessage(role="tool", content="{}"))
    md = conversation_to_markdown(conv, "Você", "Bardo", "Sem título")
    assert md.startswith("# Bolo\n")
    assert "**Você** ·" in md and "**Bardo** ·" in md and "Use **cenoura**." in md
    assert "[r.md](C:/r.md)" in md and "{}" not in md
    assert safe_filename("Bolo: de cenoura?!") == "Bolo_de_cenoura"


def test_pdf_export(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from interface.export_pdf import markdown_to_pdf
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    out = tmp_path / "c.pdf"
    markdown_to_pdf("# Título\n\nTexto com **negrito**.\n\n```\ncodigo()\n```", str(out))
    assert out.read_bytes()[:5] == b"%PDF-"
    from pypdf import PdfReader

    assert "Título" in PdfReader(str(out)).pages[0].extract_text()


def test_export_shows_what_bardo_did_and_what_was_allowed(tmp_path: Path) -> None:
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp
    from tests.test_workspace import _orchestrator

    _get_qapp()
    root = tmp_path / "p"
    root.mkdir()
    steps: list = [
        ("write_project_file", {"path": "calc.py", "content": "def soma(a, b):\n    return a + b\n"}),
        ("write_project_file", {"path": "test_calc.py", "content": "def test_a():\n    assert True\n"}),
        ("run_project_tests", {}),
        ("read_project_file", {"path": "nada.py"}),
        ("save_note", {"title": "x", "content": "y"}),
        "Pronto.",
    ]
    orch = _orchestrator(tmp_path, steps, [])
    orch.choose_workspace(str(root))
    orch.assistant.generate_reply(
        "crie calc.py", confirmation_callback=lambda request: request.tool_name == "run_project_tests"
    )
    window = MainWindow(orch)
    text = window._chat_page._conversation_markdown(orch.context.active_conversation)
    done = text[text.index("**O que o Bardo fez**") : text.index("Pronto.")]
    assert "- ✓ Escreveu `calc.py`\n- ✓ Escreveu `test_calc.py`\n" in done
    assert "- ✓ Rodou os testes `python -m pytest -q` · 1 passed" in done and "você permitiu" in done
    assert "- ✕ Leu `nada.py` · não deu certo" in done
    assert '- ✕ Usou "Salvar anotações" `x` · não permitido' in done
    assert "return a + b" not in text  # the steps, not the whole files
    window.close()
