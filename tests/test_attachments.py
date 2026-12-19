"""Image attachments: storage, downscaling, payload encoding and token cost."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QImage

from ai.schemas import ChatMessage
from core.token_budget import IMAGE_TOKENS, TokenEstimator
from interface.attachments import is_image_file, save_attachment


def _image(width: int, height: int, alpha: bool = False) -> QImage:
    fmt = QImage.Format.Format_ARGB32 if alpha else QImage.Format.Format_RGB32
    image = QImage(width, height, fmt)
    image.fill(QColor(10, 20, 200, 120 if alpha else 255))
    return image


def test_large_images_are_downscaled_to_jpeg(tmp_path: Path) -> None:
    path = save_attachment(_image(3000, 1500), folder=tmp_path)
    assert path is not None and path.endswith(".jpg")
    saved = QImage(path)
    assert max(saved.width(), saved.height()) == 1024
    assert saved.width() == 1024 and saved.height() == 512


def test_transparent_images_stay_png(tmp_path: Path) -> None:
    path = save_attachment(_image(200, 100, alpha=True), folder=tmp_path)
    assert path is not None and path.endswith(".png")


def test_invalid_source_returns_none(tmp_path: Path) -> None:
    assert save_attachment(str(tmp_path / "missing.png"), folder=tmp_path) is None
    assert is_image_file("foto.JPG") and not is_image_file("notas.txt")


def test_payload_carries_base64_and_skips_missing_files(tmp_path: Path) -> None:
    path = save_attachment(_image(64, 64), folder=tmp_path)
    assert path is not None
    message = ChatMessage(role="user", content="o que é isso?", images=[path, str(tmp_path / "gone.jpg")])
    payload = message.to_ollama_payload()
    assert len(payload["images"]) == 1
    assert base64.b64decode(payload["images"][0])[:2] == b"\xff\xd8"  # JPEG magic
    assert TokenEstimator().estimate_message(message) >= 2 * IMAGE_TOKENS
