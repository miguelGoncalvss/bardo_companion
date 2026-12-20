"""OCR of scanned PDF pages: language choice, cache, cancel, indexing and real Tesseract."""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from knowledge import ocr
from knowledge.documents import read_text
from knowledge.knowledge_base import KnowledgeBase
from memory.database import DatabaseManager


@pytest.fixture(autouse=True)
def _no_shared_engine() -> Iterator[None]:
    ocr.set_engine(None)
    yield
    ocr.set_engine(None)


def _blank_pdf(path: Path, pages: int) -> Path:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=300, height=400)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


class CountingOcr(ocr.PdfOcr):
    """Real rendering and cache, fake recognition (no Tesseract needed)."""

    def __init__(self, cache_dir: Path) -> None:
        super().__init__(Path("tesseract.exe"), "eng", cache_dir=cache_dir, workers=2)
        self.calls = 0

    def _read_image(self, png: bytes) -> str:
        assert png.startswith(b"\x89PNG")
        self.calls += 1
        return f"scanned words {self.calls}"


def test_languages_from_tesseract(monkeypatch: pytest.MonkeyPatch) -> None:
    output = 'List of available languages in "C:\\Tesseract-OCR/tessdata/" (3):\neng\nosd\npor\n'
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=output, stderr=""))
    assert ocr.installed_languages(Path("tesseract.exe")) == ["eng", "por"]
    assert ocr.pick_languages(["eng", "por"]) == "por+eng"
    assert ocr.pick_languages(["eng"]) == "eng"
    assert ocr.pick_languages(["deu"]) == "deu"
    assert ocr.pick_languages([]) == ""


def test_scanned_pages_are_read_cached_and_reused(tmp_path: Path) -> None:
    pytest.importorskip("pypdfium2")
    pdf = _blank_pdf(tmp_path / "scan.pdf", 3)
    engine = CountingOcr(tmp_path / "cache")
    ocr.set_engine(engine)
    progress: list[tuple[int, int]] = []

    text = read_text(pdf, ocr=True, on_page=lambda i, n: progress.append((i, n)))
    assert engine.calls == 3 and "scanned words" in text
    assert progress[0] == (0, 3) and progress[-1] == (3, 3)
    # Without OCR (chat attachments, read_file) the cached pages are still used.
    assert read_text(pdf) == text and engine.calls == 3
    # Re-indexing does not OCR again.
    assert read_text(pdf, ocr=True) == text and engine.calls == 3


def test_no_tesseract_means_no_text_and_no_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr, "find_tesseract", lambda: None)
    assert read_text(_blank_pdf(tmp_path / "scan.pdf", 2), ocr=True).strip() == ""


def test_cancel_stops_indexing_and_keeps_pages_done(tmp_path: Path) -> None:
    pytest.importorskip("pypdfium2")
    books = tmp_path / "books"
    books.mkdir()
    pdf = _blank_pdf(books / "scan.pdf", 6)
    cancel = threading.Event()

    class CancellingOcr(CountingOcr):
        def _read_image(self, png: bytes) -> str:
            if self.calls == 1:
                cancel.set()  # the user clicks "Cancelar" while page 2 is read
            return super()._read_image(png)

    engine = CancellingOcr(tmp_path / "cache")
    ocr.set_engine(engine)
    kb = KnowledgeBase(DatabaseManager(db_path=tmp_path / "kb.db"), embedder=None)
    report = kb.index([str(books)], cancel=cancel)
    assert report.cancelled and report.indexed == 0 and kb.stats().documents == 0
    done = engine.cached_pages(pdf)
    assert 1 <= len(done) < 6
    # Next time it resumes: only the missing pages are read.
    calls_before = engine.calls
    report = kb.index([str(books)])
    assert report.indexed == 1 and engine.calls - calls_before == 6 - len(done)


def test_real_tesseract_reads_an_image_pdf(tmp_path: Path) -> None:
    pytest.importorskip("pypdfium2")
    exe = ocr.find_tesseract()
    if exe is None or "eng" not in ocr.installed_languages(exe):
        pytest.skip("Tesseract with English is not installed")
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("L", (1700, 500), 255)
    try:
        font = ImageFont.truetype("arial.ttf", 64)
    except OSError:
        font = ImageFont.load_default(size=64)
    ImageDraw.Draw(image).text((80, 180), "Bardo reads scanned books", fill=0, font=font)
    pdf = tmp_path / "scan.pdf"
    image.save(pdf, "PDF", resolution=200)
    ocr.set_engine(ocr.PdfOcr(exe, "eng", cache_dir=tmp_path / "cache"))
    text = read_text(pdf, ocr=True).lower()
    assert "scanned" in text and "books" in text
