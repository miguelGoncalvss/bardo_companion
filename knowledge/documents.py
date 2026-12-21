"""Reading local files into plain text and splitting them into overlapping chunks."""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

TEXT_EXTENSIONS = {
    ".md",
    ".markdown",
    ".txt",
    ".rst",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".c",
    ".cpp",
    ".h",
    ".cs",
    ".go",
    ".rs",
    ".rb",
    ".php",
    ".sql",
    ".sh",
    ".ps1",
    ".html",
    ".css",
    ".xml",
}
PDF_EXTENSIONS = {".pdf"}
WORD_EXTENSIONS = {".docx"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | PDF_EXTENSIONS | WORD_EXTENSIONS

SKIPPED_DIRECTORIES = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build", ".idea", ".vscode"}
# Big books (PDFs with images inside) easily pass 20 MB; only the text is read and stored.
MAX_FILE_BYTES = 100 * 1024 * 1024


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    text: str


def iter_supported_files(root: Path):
    """Yield supported, non-hidden files under ``root`` (no symlink following)."""
    for path in sorted(root.rglob("*")):
        try:
            relative_parts = path.relative_to(root).parts
        except ValueError:
            continue
        if any(part.startswith(".") or part in SKIPPED_DIRECTORIES for part in relative_parts):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        yield path


# Marks the start of each PDF page in indexed text ("[[p.12]]"), so a passage can be
# cited with its page. Stripped before passages are shown (see strip_page_marks).
PAGE_MARK = re.compile(r"\[\[p\.(\d+)\]\]\n?")


def page_mark(number: int) -> str:
    return f"[[p.{number}]]\n"


def strip_page_marks(text: str) -> str:
    return PAGE_MARK.sub("", text)


def read_text(
    path: Path,
    *,
    ocr: bool = False,
    on_page: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
    page_marks: bool = False,
) -> str:
    """Extract plain text from a supported file ('' when it cannot be read).

    ``ocr=True`` reads scanned PDF pages with Tesseract when it is installed (slow:
    seconds per page; ``on_page(done, total)`` reports progress). Without it, pages
    recognized before (e.g. while indexing) still come from the OCR cache.
    """
    suffix = path.suffix.lower()
    try:
        if suffix in PDF_EXTENSIONS:
            return _read_pdf(path, ocr=ocr, on_page=on_page, cancel=cancel, page_marks=page_marks)
        if suffix in WORD_EXTENSIONS:
            return _read_docx(path)
        raw = path.read_bytes()
        for encoding in ("utf-8", "utf-16", "cp1252", "latin-1"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
    except Exception as exc:
        logger.info("Could not read %s: %s", path, exc)
    return ""


def _read_pdf(
    path: Path,
    ocr: bool = False,
    on_page: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
    page_marks: bool = False,
) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        logger.info("pypdf not installed; skipping %s", path)
        return ""
    from knowledge.ocr import MIN_PAGE_CHARS, get_engine

    reader = PdfReader(str(path))
    texts = [page.extract_text() or "" for page in reader.pages]
    missing = [i for i, text in enumerate(texts) if len(text.strip()) < MIN_PAGE_CHARS]
    if missing:
        engine = get_engine()
        if engine is None:
            if ocr and len(missing) == len(texts):
                logger.info("%s looks scanned (no text); install Tesseract to read it", path.name)
        else:
            try:
                found = (
                    engine.recognize(path, missing, on_page=on_page, cancel=cancel)
                    if ocr
                    else engine.cached_pages(path, missing)
                )
            except Exception as exc:
                logger.warning("OCR of %s failed: %s", path.name, exc)
                found = {}
            for number, text in found.items():
                if len(text.strip()) > len(texts[number].strip()):
                    texts[number] = text
    if page_marks:
        return "\n\n".join(page_mark(number) + text for number, text in enumerate(texts, start=1))
    return "\n\n".join(texts)


def _read_docx(path: Path) -> str:
    try:
        import docx
    except ImportError:
        logger.info("python-docx not installed; skipping %s", path)
        return ""
    document = docx.Document(str(path))
    return "\n\n".join(paragraph.text for paragraph in document.paragraphs)


def chunk_text(text: str, target_chars: int = 1000, overlap_chars: int = 150) -> list[Chunk]:
    """Split ``text`` on paragraph boundaries into ~target-sized, overlapping chunks."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n")).strip()
    if not cleaned:
        return []
    paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    # Very long paragraphs (or text without blank lines) are cut into sentences/windows.
    pieces: list[str] = []
    for paragraph in paragraphs:
        if len(paragraph) <= target_chars:
            pieces.append(paragraph)
            continue
        start = 0
        while start < len(paragraph):
            pieces.append(paragraph[start : start + target_chars])
            start += target_chars - overlap_chars

    chunks: list[Chunk] = []
    current = ""
    for piece in pieces:
        if current and len(current) + len(piece) + 2 > target_chars:
            chunks.append(Chunk(len(chunks), current))
            tail = current[-overlap_chars:]
            current = f"{tail}\n\n{piece}" if overlap_chars else piece
        else:
            current = f"{current}\n\n{piece}" if current else piece
    if current:
        chunks.append(Chunk(len(chunks), current))
    return chunks
