"""Indexing must survive settings saves and folder edits (regression: Mein Kampf run, 2026-12-19).

Saving settings closed the Ollama HTTP client under a running embedding batch
(WinError 10038), and re-indexing after swapping the folder list deleted the
documents of the folder that was taken out.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from ai.ollama_client import OllamaClient, OllamaConnectionError
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from core.states import BardoState
from knowledge import embedder as embedder_module
from knowledge.embedder import Embedder
from knowledge.knowledge_base import KnowledgeBase
from memory.database import DatabaseManager

TEXT = "Atenas e Esparta lutaram na Guerra do Peloponeso. " * 30


def _orch(tmp_path: Path) -> BardoOrchestrator:
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    orch.knowledge.set_embedder(None)  # keyword-only: tests never call the real Ollama
    return orch


def _folder(base: Path, name: str, *files: str) -> Path:
    folder = base / name
    folder.mkdir(parents=True)
    for file in files:
        (folder / file).write_text(TEXT, encoding="utf-8")
    return folder


# ----- the connection ----------------------------------------------------------------


def test_configure_keeps_the_client_unless_something_changed() -> None:
    client = OllamaClient()
    first = client._client
    client.configure(base_url="http://localhost:11434/", connect_timeout=5.0, request_timeout=120.0)
    assert client._client is first  # same values: nothing recreated
    client.configure(request_timeout=300.0)
    assert client._client is not first
    assert not first.is_closed  # a request still running on it is not cut off
    client.close()
    assert first.is_closed and client._client.is_closed


def test_applying_unchanged_settings_does_not_touch_the_connection(tmp_path: Path) -> None:
    orch = _orch(tmp_path)
    http = orch.client._client
    orch.apply_settings(orch.settings.model_copy())
    assert orch.client._client is http and not http.is_closed
    orch.shutdown()


def test_embedding_batch_is_retried_after_a_dropped_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embedder_module.time, "sleep", lambda _s: None)

    class FlakyClient:
        def __init__(self, failures: int) -> None:
            self.failures = failures
            self.calls = 0

        def embed(self, texts, model, keep_alive=None):
            self.calls += 1
            if self.calls <= self.failures:
                raise OllamaConnectionError("Could not reach Ollama: [WinError 10038]")
            return [[1.0, 0.0] for _ in texts]

    flaky = FlakyClient(failures=1)
    assert len(Embedder(flaky, "bge-m3").embed_documents(["a", "b"])) == 2  # type: ignore[arg-type]
    assert flaky.calls == 2
    dead = FlakyClient(failures=99)
    with pytest.raises(OllamaConnectionError):
        Embedder(dead, "bge-m3").embed_documents(["a"])  # type: ignore[arg-type]
    assert dead.calls == 3


# ----- the folder list -------------------------------------------------------------------


def test_swapping_folders_keeps_what_was_indexed(tmp_path: Path) -> None:
    books = _folder(tmp_path, "books", "peloponeso.md", "abuiaba.md")
    mein = _folder(tmp_path, "mein", "scan.md")
    kb = KnowledgeBase(DatabaseManager(db_path=tmp_path / "kb.db"), embedder=None)
    assert kb.index([str(books)]).indexed == 2

    report = kb.index([str(mein)])  # what happened: only the new folder listed
    assert report.indexed == 1 and report.removed == 0
    assert kb.stats().documents == 3

    # Removing the folder explicitly is what drops its documents.
    assert kb.documents_in(str(books), keep=[str(mein)]) == 2
    assert kb.remove_folder(str(books), keep=[str(mein)]) == 2
    assert kb.stats().documents == 1


def test_deleted_files_inside_a_listed_folder_still_leave_the_index(tmp_path: Path) -> None:
    books = _folder(tmp_path, "books", "one.md", "two.md")
    kb = KnowledgeBase(DatabaseManager(db_path=tmp_path / "kb.db"), embedder=None)
    kb.index([str(books)])
    (books / "two.md").unlink()
    assert kb.index([str(books)]).removed == 1 and kb.stats().documents == 1


def test_nested_folders_index_each_file_once(tmp_path: Path) -> None:
    books = _folder(tmp_path, "books", "one.md")
    _folder(books, "mein", "scan.md")
    kb = KnowledgeBase(DatabaseManager(db_path=tmp_path / "kb.db"), embedder=None)
    report = kb.index([str(books), str(books / "mein")])
    assert report.scanned == 2 and report.indexed == 2


def test_adding_and_removing_folders(tmp_path: Path) -> None:
    orch = _orch(tmp_path)
    books = _folder(tmp_path, "books", "one.md")
    sub = _folder(books, "mein", "scan.md")
    assert orch.add_knowledge_directory(str(sub)) is None
    # The parent replaces the subfolder it contains.
    assert orch.add_knowledge_directory(str(books)) is None
    assert orch.settings.knowledge_directories == [str(books.resolve())]
    # A subfolder of a listed folder is already covered.
    assert orch.add_knowledge_directory(str(sub)) == str(books.resolve())
    orch.index_knowledge()
    assert orch.knowledge_documents_in(str(books.resolve())) == 2
    assert orch.remove_knowledge_directory(str(books.resolve())) == 2
    assert orch.settings.knowledge_directories == [] and orch.knowledge.stats().documents == 0


def test_knowledge_page_asks_before_dropping_documents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QMessageBox

    from interface.pages.knowledge_page import KnowledgePage
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    orch = _orch(tmp_path)
    books = str(_folder(tmp_path, "books", "one.md").resolve())
    orch.add_knowledge_directory(books)
    orch.index_knowledge()
    page = KnowledgePage(orch)

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    page._remove_folder(books)
    assert orch.settings.knowledge_directories == [books] and orch.knowledge.stats().documents == 1

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    page._remove_folder(books)
    assert orch.settings.knowledge_directories == [] and orch.knowledge.stats().documents == 0


# ----- the thread warning -----------------------------------------------------------------


def test_activity_from_a_worker_thread_updates_the_ui_on_the_gui_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    app = _get_qapp()
    orch = _orch(tmp_path)
    window = MainWindow(orch)
    ran_on: list[threading.Thread] = []
    monkeypatch.setattr(window._home_page, "refresh_activity", lambda: ran_on.append(threading.current_thread()))

    worker = threading.Thread(
        target=lambda: orch.activity_log.record("home.activity.knowledge_indexed", BardoState.SUCCESS)
    )
    worker.start()
    worker.join()
    assert ran_on == []  # nothing touched the widgets from the worker
    for _ in range(20):
        app.processEvents()
    assert ran_on == [threading.main_thread()]
    window.close()
