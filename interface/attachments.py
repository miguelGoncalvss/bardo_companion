"""Attached images: copied into the user data folder, downscaled for the model."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from config.settings import get_user_data_dir

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
MAX_SIDE = 1024  # larger images cost many more tokens without helping a 4B model


def attachments_dir() -> Path:
    folder = get_user_data_dir() / "attachments"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def is_image_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def save_attachment(source: QImage | str | Path, folder: Path | None = None) -> str | None:
    """Store a downscaled copy (JPEG, or PNG when transparent); returns its path or None."""
    image = source if isinstance(source, QImage) else QImage(str(source))
    if image.isNull():
        return None
    if max(image.width(), image.height()) > MAX_SIDE:
        image = image.scaled(
            MAX_SIDE, MAX_SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
    target_dir = folder or attachments_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    if image.hasAlphaChannel():
        target = target_dir / f"{uuid.uuid4().hex[:16]}.png"
        ok = image.save(str(target), "PNG")  # type: ignore[call-overload]  # stub says bytes; runtime wants str
    else:
        target = target_dir / f"{uuid.uuid4().hex[:16]}.jpg"
        rgb = image.convertToFormat(QImage.Format.Format_RGB888)
        ok = rgb.save(str(target), "JPG", 90)  # type: ignore[call-overload]  # stub says bytes; runtime wants str
    if ok and not isinstance(source, QImage):
        # The full-size file is needed later, e.g. to strip its metadata.
        from tools.image_metadata import remember_origin

        remember_origin(target, source)
    return str(target) if ok else None


def is_document_file(path: str | Path) -> bool:
    from knowledge.documents import SUPPORTED_EXTENSIONS

    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS and not is_image_file(path)


def save_document(source: str | Path, folder: Path | None = None) -> str | None:
    """Copy a document into the attachments folder and extract its text beside it.

    Returns the copy's path, or None when no text can be read (e.g. a scanned PDF).
    The copy is named ``<id>-<original name>`` so the chip can show the original name.
    """
    from knowledge.documents import read_text

    origin = Path(source)
    if not origin.is_file() or not is_document_file(origin):
        return None
    text = read_text(origin).strip()
    if not text:
        return None
    target_dir = (folder or attachments_dir()) / "docs"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{uuid.uuid4().hex[:8]}-{origin.name}"
    shutil.copy2(origin, target)
    Path(f"{target}.txt").write_text(text, encoding="utf-8")
    return str(target)


def display_name(path: str | Path) -> str:
    """Original file name of an attached document (drops the ``<id>-`` prefix)."""
    name = Path(path).name
    return name.split("-", 1)[1] if "-" in name and len(name.split("-", 1)[0]) == 8 else name


def copy_attachment(source: str | Path, folder: Path | None = None) -> str | None:
    """Exact copy of a file in the attachments folder (``<id>-<name>``), e.g. a scanned PDF
    whose text cannot be read but whose metadata can still be removed."""
    origin = Path(source)
    if not origin.is_file():
        return None
    target_dir = (folder or attachments_dir()) / "docs"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{uuid.uuid4().hex[:8]}-{origin.name}"
    shutil.copy2(origin, target)
    return str(target)
