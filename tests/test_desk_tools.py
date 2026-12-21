"""Folder organizer, screen text (OCR) and clipboard history tools."""

from __future__ import annotations

from pathlib import Path

from core.permissions import PermissionManager
from tools.desktop import ClipboardHistory, ClipboardHistoryTool, ReadScreenTextTool
from tools.organizer import UNDO_LOG, OrganizeFolderTool, PlanFolderTool, UndoOrganizeTool


def _downloads(tmp_path: Path) -> Path:
    folder = tmp_path / "Downloads"
    folder.mkdir()
    for name in ("foto.JPG", "nota fiscal.pdf", "setup.exe", "musica.mp3", "estranho.xyz", "baixando.crdownload"):
        (folder / name).write_text(name, encoding="utf-8")
    (folder / "Imagens").mkdir()
    (folder / "Imagens" / "foto.JPG").write_text("já existia", encoding="utf-8")
    return folder


def test_plan_moves_nothing_then_organize_and_undo(tmp_path: Path) -> None:
    folder = _downloads(tmp_path)
    permissions = PermissionManager(db=None, authorized_directories=[str(tmp_path)])
    args = PlanFolderTool.args_schema(folder=str(folder))

    planned = PlanFolderTool().execute(args, permissions)
    subfolders = {item["subfolder"]: item["count"] for item in planned.data["plan"]}
    assert subfolders == {"Imagens": 1, "Documentos": 1, "Instaladores": 1, "Músicas": 1, "Outros": 1}
    assert (folder / "foto.JPG").is_file()  # nothing moved yet

    done = OrganizeFolderTool().execute(args, permissions)
    assert done.data["moved"] == 5
    assert (folder / "Imagens" / "foto (2).JPG").read_text(encoding="utf-8") == "foto.JPG"  # never overwrites
    assert (folder / "Imagens" / "foto.JPG").read_text(encoding="utf-8") == "já existia"
    assert (folder / "baixando.crdownload").is_file()  # downloads in progress stay
    assert (folder / UNDO_LOG).is_file()

    undone = UndoOrganizeTool().execute(args, permissions)
    assert undone.data["restored"] == 5
    assert (folder / "foto.JPG").read_text(encoding="utf-8") == "foto.JPG"
    assert not (folder / "Instaladores").exists() and not (folder / UNDO_LOG).exists()


def test_organizer_refuses_folders_outside_the_authorized_ones(tmp_path: Path) -> None:
    folder = _downloads(tmp_path)
    result = PlanFolderTool().execute(PlanFolderTool.args_schema(folder=str(folder)), PermissionManager(db=None))
    assert not result.success and "not authorized" in result.summary


def test_screen_text_uses_ocr_and_reports_missing_tesseract() -> None:
    tool = ReadScreenTextTool(lambda: b"png", ocr=lambda png: "Olá  mundo\nlinha 2")
    result = tool.execute(tool.args_schema(), PermissionManager(db=None))
    assert result.success and result.data["text"].startswith("Olá")
    blind = ReadScreenTextTool(lambda: None, ocr=lambda png: "")
    assert not blind.execute(blind.args_schema(), PermissionManager(db=None)).success


def test_clipboard_history_keeps_recent_unique_items_in_memory() -> None:
    history = ClipboardHistory(size=3)
    for text in ("a", "b", "a", "c", "d", "  "):
        history.add(text)
    assert history.items() == ["d", "c", "a"]
    tool = ClipboardHistoryTool(history)
    result = tool.execute(tool.args_schema(count=2), PermissionManager(db=None))
    assert [item["text"] for item in result.data["items"]] == ["d", "c"]
    assert tool.requires_confirmation
