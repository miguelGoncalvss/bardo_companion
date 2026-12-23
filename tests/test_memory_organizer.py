"""Memory upkeep: duplicates merged, contradictions surfaced (never auto-resolved), profile."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from memory.long_term import MemoryItem
from memory.organizer import find_conflicts, find_duplicates, group_profile, memory_slots

NOW = datetime.now(UTC)


def _m(text: str, days_ago: int, category: str = "fact", **extra) -> MemoryItem:
    return MemoryItem(
        id=f"m{days_ago}", content=text, category=category, updated_at=NOW - timedelta(days=days_ago), **extra
    )  # type: ignore[arg-type]


def test_slots_trim_values_and_skip_non_exclusive_facts() -> None:
    assert memory_slots(_m("Moro em Campinas com minha esposa", 1)) == {"home": "campinas"}
    assert memory_slots(_m("Minha cor favorita é azul", 1)) == {"favorite:cor": "azul"}
    assert memory_slots(_m("Tenho 24 anos", 1)) == {"age": "24"}
    assert memory_slots(_m("Sou desenvolvedor Python", 1)) == {}  # a person can have several roles


def test_conflicts_newest_first_and_dismissable() -> None:
    items = [_m("Eu moro em São Paulo", 30), _m("Moro em Campinas", 1), _m("Moro em Campinas, perto do centro", 3)]
    conflicts = find_conflicts(items)
    assert len(conflicts) == 1 and conflicts[0].slot == "home"
    assert [m.content for m in conflicts[0].memories] == ["Moro em Campinas", "Eu moro em São Paulo"]
    assert find_conflicts(items, dismissed={conflicts[0].key}) == []


def test_duplicates_by_words_or_meaning_but_never_across_a_conflict() -> None:
    items = [
        _m("Prefiro respostas curtas e diretas", 1, "preference"),
        _m("Prefiro respostas curtas, diretas", 9, "preference"),
        _m("Gosto de café sem açúcar", 2, embedding=[1.0, 0.0], embedding_model="bge-m3"),
        _m("Tomo meu café puro, sem adoçar", 5, embedding=[0.99, 0.05], embedding_model="bge-m3"),
        _m("Moro em Campinas", 3),
        _m("Moro em São Paulo", 4),
    ]
    merges = {m.keep.content: [r.content for r in m.remove] for m in find_duplicates(items, "bge-m3")}
    assert merges == {
        "Prefiro respostas curtas e diretas": ["Prefiro respostas curtas, diretas"],
        "Gosto de café sem açúcar": ["Tomo meu café puro, sem adoçar"],
    }
    assert find_duplicates(items, None) and len(find_duplicates(items, None)) == 1  # no vectors: words only


def test_profile_groups() -> None:
    groups = group_profile(
        [
            _m("Tenho alergia a camarão", 1),
            _m("Trabalho com Python e PySide6", 2),
            _m("Meu nome é Miguel", 3),
            _m("Prefiro respostas curtas", 4, "preference"),
            _m("Comprei um carro", 5),
        ]
    )
    assert [m.content for m in groups["health"]] == ["Tenho alergia a camarão"]
    assert [m.content for m in groups["work"]] == ["Trabalho com Python e PySide6"]
    assert [m.content for m in groups["personal"]] == ["Meu nome é Miguel"]
    assert [m.content for m in groups["preferences"]] == ["Prefiro respostas curtas"]
    assert [m.content for m in groups["other"]] == ["Comprei um carro"]


def test_orchestrator_merges_on_save_and_resolves_conflicts(tmp_path: Path) -> None:
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "o.db")
    orch.embedder = None  # words-only matching here
    orch.save_memory_item("Prefiro respostas curtas e diretas", category="preference", importance=3, tags=["estilo"])
    orch.save_memory_item("Prefiro respostas curtas, diretas", category="preference", importance=5, tags=["chat"])
    memories = orch.long_term.list_memories()
    assert len(memories) == 1
    assert memories[0].importance == 5 and set(memories[0].tags) == {"estilo", "chat"}

    orch.save_memory_item("Moro em São Paulo")
    orch.save_memory_item("Moro em Campinas")
    (conflict,) = orch.memory_conflicts()
    orch.dismiss_conflict(conflict)
    assert orch.memory_conflicts() == []
    orch.update_settings(dismissed_conflicts=[])
    (conflict,) = orch.memory_conflicts()
    keep = conflict.memories[0].id  # the newest: Campinas
    orch.resolve_conflict(conflict, keep)
    contents = [m.content for m in orch.long_term.list_memories()]
    assert "Moro em Campinas" in contents and "Moro em São Paulo" not in contents
    orch.shutdown()


def test_memory_page_asks_about_a_conflict_and_settles_it(tmp_path: Path) -> None:
    import pytest

    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QPushButton

    from interface.components.pane import Note
    from interface.pages.memory_page import MemoryPage
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "p.db")
    orch.embedder = None
    orch.save_memory_item("Moro em São Paulo")
    orch.save_memory_item("Moro em Campinas")
    orch.save_memory_item("Tenho alergia a camarão")
    page = MemoryPage(orch)
    note = page.findChild(Note)
    answers = {b.text(): b for b in note.findChildren(QPushButton)}
    assert list(answers) == ["Moro em Campinas", "Moro em São Paulo", "As duas estão certas"]
    answers["Moro em Campinas"].click()
    contents = [m.content for m in orch.long_term.list_memories()]
    assert "Moro em Campinas" in contents and "Moro em São Paulo" not in contents
    assert not [n for n in page.findChildren(Note) if n.isVisibleTo(page)]
    orch.shutdown()
