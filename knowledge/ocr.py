"""OCR for scanned PDF pages with Tesseract (used only when it is installed).

Pages are rendered with pdfium, read by ``tesseract.exe`` in a few parallel processes
and cached one file per page, so an interrupted book resumes where it stopped and a
re-index (e.g. a new embedding model) does not OCR it again.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from io import BytesIO
from pathlib import Path

logger = logging.getLogger(__name__)

# A page with fewer readable characters than this is treated as a picture (scanned).
MIN_PAGE_CHARS = 40
OCR_DPI = 300
# Huge pages (posters, maps) are scaled down so a render stays a few MB.
MAX_RENDER_PIXELS = 4200
PAGE_TIMEOUT_S = 180
# Languages used when installed (Tesseract reads both at once, a bit slower).
PREFERRED_LANGUAGES = ("por", "eng")

PageCallback = Callable[[int, int], None]

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
# pdfium must not render from two threads at once.
_PDFIUM_LOCK = threading.Lock()


def _candidates() -> list[Path]:
    paths = []
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        base = os.environ.get(variable)
        if base:
            paths.append(Path(base) / "Tesseract-OCR" / "tesseract.exe")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        paths.append(Path(local) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
    return paths


def find_tesseract() -> Path | None:
    """tesseract.exe on PATH or in its usual install folders."""
    found = shutil.which("tesseract")
    if found:
        return Path(found)
    return next((path for path in _candidates() if path.is_file()), None)


def installed_languages(exe: Path) -> list[str]:
    """Language packs Tesseract has (without "osd", which is not a language)."""
    try:
        result = subprocess.run(
            [str(exe), "--list-langs"], capture_output=True, text=True, timeout=30, creationflags=_NO_WINDOW
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.info("Tesseract at %s did not answer: %s", exe, exc)
        return []
    lines = [line.strip() for line in (result.stdout + "\n" + result.stderr).splitlines()]
    return [line for line in lines if line and " " not in line and ":" not in line and line != "osd"]


def pick_languages(available: list[str]) -> str:
    chosen = [lang for lang in PREFERRED_LANGUAGES if lang in available]
    if not chosen and available:
        chosen = [available[0]]
    return "+".join(chosen)


class PdfOcr:
    def __init__(
        self,
        exe: Path,
        languages: str,
        cache_dir: Path | None = None,
        dpi: int = OCR_DPI,
        workers: int | None = None,
    ) -> None:
        self.exe = exe
        self.languages = languages
        self.cache_dir = cache_dir
        self.dpi = dpi
        # One Tesseract thread per process and a few processes: faster than one
        # multi-threaded process, and leaves cores free for chatting meanwhile.
        self.workers = workers or max(1, min(3, (os.cpu_count() or 2) // 2))

    # ----- cache -----------------------------------------------------------------

    def _cache_folder(self, path: Path) -> Path | None:
        if self.cache_dir is None:
            return None
        stat = path.stat()
        raw = f"{path.resolve()}|{stat.st_size}|{stat.st_mtime}|{self.languages}|{self.dpi}"
        return self.cache_dir / hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]

    def cached_pages(self, path: Path, pages: list[int] | None = None) -> dict[int, str]:
        """Pages of ``path`` already recognized (0-based page → text)."""
        folder = self._cache_folder(path)
        if folder is None or not folder.is_dir():
            return {}
        wanted = set(pages) if pages is not None else None
        found: dict[int, str] = {}
        for file in folder.glob("page_*.txt"):
            try:
                number = int(file.stem.split("_", 1)[1])
            except ValueError:
                continue
            if wanted is None or number in wanted:
                found[number] = file.read_text(encoding="utf-8")
        return found

    def _store(self, folder: Path | None, number: int, text: str) -> None:
        if folder is None:
            return
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"page_{number:05d}.txt").write_text(text, encoding="utf-8")

    # ----- recognition -------------------------------------------------------------

    def recognize(
        self,
        path: Path,
        pages: list[int],
        on_page: PageCallback | None = None,
        cancel: threading.Event | None = None,
    ) -> dict[int, str]:
        """Text of ``pages`` (0-based), from the cache or by OCR; stops early on ``cancel``."""
        import pypdfium2 as pdfium

        results = self.cached_pages(path, pages)
        todo = [number for number in pages if number not in results]
        total = len(pages)
        if on_page:
            on_page(len(results), total)
        if not todo:
            return results
        logger.info("OCR: %d page(s) of %s (%s, %d workers)", len(todo), path.name, self.languages, self.workers)
        folder = self._cache_folder(path)
        pending: dict[Future[str], int] = {}

        def collect(block: bool) -> None:
            done, _ = wait(pending, timeout=None if block else 0, return_when=FIRST_COMPLETED)
            for future in done:
                number = pending.pop(future)
                try:
                    text = future.result()
                except Exception as exc:
                    logger.warning("OCR failed on page %d of %s: %s", number + 1, path.name, exc)
                    continue
                results[number] = text
                self._store(folder, number, text)
                if on_page:
                    on_page(len(results), total)

        with ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="ocr") as pool:
            with _PDFIUM_LOCK:
                document = pdfium.PdfDocument(str(path))
            try:
                for number in todo:
                    if cancel is not None and cancel.is_set():
                        break
                    with _PDFIUM_LOCK:
                        png = self._render(document, number)
                    pending[pool.submit(self._read_image, png)] = number
                    while len(pending) >= self.workers * 2:
                        collect(block=True)
                    collect(block=False)
                while pending:
                    if cancel is not None and cancel.is_set():
                        for future in pending:
                            future.cancel()
                    collect(block=True)
            finally:
                with _PDFIUM_LOCK:
                    document.close()
        return results

    def _render(self, document, number: int) -> bytes:
        page = document[number]
        try:
            width, height = page.get_size()
            scale = min(self.dpi / 72, MAX_RENDER_PIXELS / max(width, height, 1))
            image = page.render(scale=scale, grayscale=True).to_pil()
        finally:
            page.close()
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def _read_image(self, png: bytes) -> str:
        env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
        result = subprocess.run(
            [str(self.exe), "stdin", "stdout", "-l", self.languages],
            input=png,
            capture_output=True,
            timeout=PAGE_TIMEOUT_S,
            env=env,
            creationflags=_NO_WINDOW,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.decode("utf-8", "replace").strip()[:300] or f"exit {result.returncode}")
        return result.stdout.decode("utf-8", "replace").replace("\f", "").strip()


# ----- shared engine -----------------------------------------------------------------

_engine_lock = threading.Lock()
_engine: PdfOcr | None = None


def default_cache_dir() -> Path:
    from config.settings import get_default_data_dir

    return get_default_data_dir() / "ocr_cache"


def get_engine() -> PdfOcr | None:
    """The OCR engine, or None while Tesseract (or pypdfium2) is not installed.

    A found engine is kept; a missing one is looked for again next time, so
    installing Tesseract works without restarting Bardo.
    """
    global _engine
    with _engine_lock:
        if _engine is not None:
            return _engine
        try:
            import pypdfium2  # noqa: F401
        except ImportError:
            return None
        exe = find_tesseract()
        if exe is None:
            return None
        languages = pick_languages(installed_languages(exe))
        if not languages:
            logger.info("Tesseract at %s has no language packs", exe)
            return None
        _engine = PdfOcr(exe, languages, cache_dir=default_cache_dir())
        logger.info("OCR ready: %s (%s)", exe, languages)
        return _engine


def set_engine(engine: PdfOcr | None) -> None:
    """Replace the shared engine (tests, or after changing settings)."""
    global _engine
    with _engine_lock:
        _engine = engine
