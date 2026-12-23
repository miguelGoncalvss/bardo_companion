"""Tools: plan_folder_organization / organize_folder — tidy a folder (e.g. Downloads) by type.

The plan is shown first; moving files needs the user's confirmation. Nothing is ever
overwritten, and every move is logged in ``.bardo-organizar.json`` inside the folder so it
can be undone (undo_folder_organization).
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from core.permissions import PermissionLevel, PermissionManager
from tools.known_places import user_path
from tools.registry import BaseTool, ToolResult

CATEGORIES: dict[str, set[str]] = {
    "Imagens": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".heic", ".tif", ".tiff", ".ico"},
    "Documentos": {".pdf", ".doc", ".docx", ".txt", ".md", ".odt", ".rtf", ".epub"},
    "Planilhas": {".xls", ".xlsx", ".csv", ".ods"},
    "Apresentações": {".ppt", ".pptx", ".odp"},
    "Vídeos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv"},
    "Músicas": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"},
    "Compactados": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"},
    "Instaladores": {".exe", ".msi", ".msix", ".appx", ".bat", ".iso"},
    "Código": {".py", ".js", ".ts", ".java", ".c", ".cpp", ".cs", ".html", ".css", ".json", ".xml", ".sql", ".ipynb"},
}
OTHERS = "Outros"
UNDO_LOG = ".bardo-organizar.json"
# Files still being downloaded must not be moved.
SKIP_SUFFIXES = {".crdownload", ".part", ".tmp", ".partial", ".download"}


def category_of(path: Path) -> str:
    suffix = path.suffix.lower()
    for name, suffixes in CATEGORIES.items():
        if suffix in suffixes:
            return name
    return OTHERS


def default_folder() -> Path:
    return user_path("Downloads")


def plan(folder: Path) -> dict[str, list[str]]:
    """{category: [file names]} for the loose files directly inside ``folder``."""
    groups: dict[str, list[str]] = {}
    for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if not path.is_file() or path.name.startswith(".") or path.suffix.lower() in SKIP_SUFFIXES:
            continue
        if path.name.lower() in ("desktop.ini", "thumbs.db"):
            continue
        groups.setdefault(category_of(path), []).append(path.name)
    return groups


def _free_name(target: Path) -> Path:
    candidate, counter = target, 2
    while candidate.exists():
        candidate = target.with_name(f"{target.stem} ({counter}){target.suffix}")
        counter += 1
    return candidate


def organize(folder: Path) -> list[dict[str, str]]:
    """Move the files into category subfolders; returns the moves (also logged for undo)."""
    moves: list[dict[str, str]] = []
    for category, names in plan(folder).items():
        destination = folder / category
        destination.mkdir(exist_ok=True)
        for name in names:
            source = folder / name
            target = _free_name(destination / name)
            shutil.move(str(source), str(target))
            moves.append({"from": str(source), "to": str(target)})
    if moves:
        log = folder / UNDO_LOG
        history = json.loads(log.read_text(encoding="utf-8")) if log.is_file() else []
        history.append({"when": datetime.now().isoformat(timespec="seconds"), "moves": moves})
        log.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    return moves


def undo_last(folder: Path) -> int:
    """Put the files of the latest organization back; returns how many were restored."""
    log = folder / UNDO_LOG
    if not log.is_file():
        return 0
    history = json.loads(log.read_text(encoding="utf-8"))
    if not history:
        return 0
    restored = 0
    for move in reversed(history.pop()["moves"]):
        current, original = Path(move["to"]), Path(move["from"])
        if current.is_file():
            shutil.move(str(current), str(_free_name(original)))
            restored += 1
            try:
                current.parent.rmdir()  # only when the category folder is now empty
            except OSError:
                pass
    if history:
        log.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        log.unlink()
    return restored


class _FolderArgs(BaseModel):
    folder: str | None = Field(default=None, description="Folder to organize. Default: the user's Downloads folder.")


def _resolve(args: _FolderArgs, permissions: PermissionManager) -> tuple[Path | None, str | None]:
    folder = user_path(args.folder) if args.folder else default_folder()
    if not folder.is_dir():
        return None, f"Folder not found: {folder}"
    if not permissions.is_path_authorized(folder):
        return None, (
            f"The folder {folder} is not authorized. Ask the user to add it in Settings › Tools › Authorized folders."
        )
    return folder, None


class PlanFolderTool(BaseTool):
    name = "plan_folder_organization"
    description = (
        "Shows how a messy folder (default: Downloads) would be organized into subfolders by type "
        "(Imagens, Documentos, Vídeos, Instaladores...). Nothing is moved. Always use this first and "
        "show the plan; call organize_folder only after the user agrees."
    )
    args_schema = _FolderArgs
    permission_level = PermissionLevel.FS_READ

    def folder_needed(self, args: BaseModel) -> Path | None:
        assert isinstance(args, _FolderArgs)
        return user_path(args.folder) if args.folder else default_folder()

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, _FolderArgs)
        folder, error = _resolve(args, permissions)
        if folder is None:
            return ToolResult(tool_name=self.name, success=False, summary=error or "", error=error)
        groups = plan(folder)
        total = sum(len(names) for names in groups.values())
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"{total} loose file(s) in {folder} would go into {len(groups)} folder(s). Nothing was moved.",
            data={
                "folder": str(folder),
                "plan": [
                    {"subfolder": name, "count": len(files), "examples": files[:5]} for name, files in groups.items()
                ],
            },
        )


class OrganizeFolderTool(BaseTool):
    name = "organize_folder"
    description = (
        "Moves the loose files of a folder (default: Downloads) into subfolders by type. Only after "
        "the user saw plan_folder_organization and agreed. Never overwrites; can be undone with "
        "undo_folder_organization. The user must confirm."
    )
    args_schema = _FolderArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def folder_needed(self, args: BaseModel) -> Path | None:
        assert isinstance(args, _FolderArgs)
        return user_path(args.folder) if args.folder else default_folder()

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, _FolderArgs)
        folder, error = _resolve(args, permissions)
        if folder is None:
            return ToolResult(tool_name=self.name, success=False, summary=error or "", error=error)
        moves = organize(folder)
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Moved {len(moves)} file(s) into subfolders of {folder}. It can be undone.",
            data={"folder": str(folder), "moved": len(moves)},
        )


class UndoOrganizeTool(BaseTool):
    name = "undo_folder_organization"
    description = "Puts back the files moved by the latest organize_folder in that folder. The user must confirm."
    args_schema = _FolderArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, _FolderArgs)
        folder, error = _resolve(args, permissions)
        if folder is None:
            return ToolResult(tool_name=self.name, success=False, summary=error or "", error=error)
        restored = undo_last(folder)
        if not restored:
            msg = "There is no organization to undo in this folder."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        return ToolResult(
            tool_name=self.name, success=True, summary=f"Put {restored} file(s) back.", data={"restored": restored}
        )
