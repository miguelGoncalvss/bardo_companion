"""The card under BardoCode's reply: what changed, line by line."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai.schemas import ChatMessage
from core.changes import MAX_COMPARED_LINES, MAX_SHOWN_LINES, compare
from core.workspace import Workspace


def test_compare_counts_lines_and_ignores_line_endings() -> None:
    change = compare("a.py", b"a = 1\r\nb = 2\r\nc = 3\r\n", b"a = 1\nb = 20\nc = 3\nd = 4\n")
    assert change is not None and not change.created
    assert (change.added, change.removed) == (2, 1)
    assert ("-", "b = 2") in change.lines and ("+", "b = 20") in change.lines and ("+", "d = 4") in change.lines
    assert compare("a.py", b"x\n", b"x\n") is None


def test_compare_new_empty_and_huge_files() -> None:
    new = compare("n.txt", None, b"um\ndois\n")
    assert new is not None and new.created and new.lines == [("+", "um"), ("+", "dois")]
    empty = compare("v.txt", None, b"")
    assert empty is not None and empty.created and not empty.lines
    long = compare("l.txt", None, b"x\n" * (MAX_SHOWN_LINES + 50))
    assert long is not None and long.added == MAX_SHOWN_LINES + 50
    assert len(long.lines) == MAX_SHOWN_LINES and long.hidden == 50
    huge = compare("h.txt", b"x\n", b"y\n" * MAX_COMPARED_LINES)
    assert huge is not None and not huge.compared


def test_history_shows_each_round_even_if_the_file_changed_later(tmp_path: Path) -> None:
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.txt").write_text("um\n", encoding="utf-8")
    project = Workspace(root, tmp_path / "journal")
    project.begin_round()
    project.write("a.txt", "dois\n")
    project.write("a.txt", "tres\n")  # twice in a round: only where it started and ended
    project.begin_round()
    assert project.round_id == ""
    project.write("b.txt", "novo\n")
    (root / "a.txt").write_text("editado por mim\n", encoding="utf-8")
    first, second = Workspace(root, tmp_path / "journal").history()  # as after reopening Bardo
    assert first.files[0].lines == [("-", "um"), ("+", "tres")]
    assert [f.path for f in second.files] == ["b.txt"] and second.files[0].created
    report = project.undo_last()
    assert report is not None and report.round_id == second.id
    assert [r.id for r in project.history()] == [first.id]


def test_rounds_from_before_the_feature_are_left_out(tmp_path: Path) -> None:
    root = tmp_path / "p"
    root.mkdir()
    project = Workspace(root, tmp_path / "journal")
    project.begin_round()
    project.write("a.txt", "x")
    manifest = next((tmp_path / "journal").iterdir()) / "manifest.json"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace('"result"', '"outro"'), encoding="utf-8")
    old = Workspace(root, tmp_path / "journal")
    assert old.history() == [] and old.can_undo


def test_the_card_sits_under_its_reply_and_opens_the_lines(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.components.changes_card import ChangesCard, _DiffView
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    app = _get_qapp()
    root = tmp_path / "loja"
    root.mkdir()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    page = MainWindow(orch)._chat_page
    assert page.project.set_folder(str(root))
    workspace = orch.workspace_for(orch.context.active_conversation)
    assert workspace is not None
    for number, name in enumerate(("um.py", "dois.py")):
        orch.context.append_message(ChatMessage(role="user", content=f"pedido {number}"))
        workspace.begin_round()
        workspace.write(name, "a = 1\n")
        orch.context.append_message(ChatMessage(role="assistant", content="pronto"))
    orch.context.append_message(ChatMessage(role="user", content="obrigado"))

    page._render_active_conversation()
    layout = page._messages_layout
    order = [type(w).__name__ for w in (layout.itemAt(i).widget() for i in range(layout.count())) if w is not None]
    bubble = "ChatMessageWidget"
    assert order == [bubble, bubble, "ChangesCard", bubble, bubble, "ChangesCard", bubble]

    card = list(page.project.changes_cards.values())[-1]
    assert isinstance(card, ChangesCard) and not card.findChildren(_DiffView)
    card.file_buttons[0].click()
    assert "+ a = 1" in card.findChildren(_DiffView)[0].toPlainText()
    page.project.show_latest_changes()  # already there: not twice
    assert len(page.project.changes_cards) == 2
    page.project.undo_round()
    assert not (root / "dois.py").exists() and len(page.project.changes_cards) == 1
    assert card.title.text() == orch.i18n.t("changes.undone")
    app.processEvents()
