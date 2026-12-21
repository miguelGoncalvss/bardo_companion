"""BardoCode's tools: read, create and change files in the conversation's project folder.

They only exist while the user has chosen a folder for the conversation, and every path goes
through :class:`core.workspace.Workspace`, which keeps them inside it and makes them undoable.
"""

from __future__ import annotations

import ast
import builtins
import json
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

from core.permissions import PermissionLevel, PermissionManager
from core.workspace import Workspace, WorkspaceError
from tools.registry import BaseTool, ToolResult

READ_LINES = 400


def undefined_names(tree: ast.Module) -> list[str]:
    """Names a Python module uses but never defines or imports anywhere (a missing import).

    Deliberately simple: a name bound in any scope counts as defined, so it never complains
    about correct code.
    """
    used: list[str] = []
    known = {*dir(builtins), "__file__", "__path__", "__class__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                used.append(node.id)
            else:
                known.add(node.id)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    return []  # anything may come from there
                known.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.TypeVar):
            known.add(node.name)
        elif isinstance(node, ast.arg):
            known.add(node.arg)
        elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
            known.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            known.add(node.rest)
        elif isinstance(node, ast.Global | ast.Nonlocal):
            known.update(node.names)
    return list(dict.fromkeys(name for name in used if name not in known))


def syntax_problem(path: str, content: str) -> str | None:
    """What is broken in a Python, JSON or TOML file (it is only parsed, never run)."""
    suffix = Path(path).suffix.lower()
    try:
        if suffix == ".py":
            missing = undefined_names(ast.parse(content))
            if missing:
                return f"used but never defined or imported: {', '.join(missing[:8])}"
        elif suffix == ".json":
            json.loads(content)
        elif suffix == ".toml":
            tomllib.loads(content)
    except SyntaxError as exc:
        return f"line {exc.lineno}: {exc.msg}"
    except (ValueError, RecursionError) as exc:
        return str(exc)[:200]
    return None


def _outcome(done: str, path: str, workspace: Workspace) -> tuple[str, dict]:
    """Result of a change: what was done, and whether the file is now broken."""
    data: dict = {"path": path, "files_changed_so_far": workspace.changed}
    problem = syntax_problem(path, workspace.read(path))
    if problem:
        data["code_error"] = problem
        done += f" BUT the file has an error ({problem}). Fix it now."
    return done, data


class _ProjectTool(BaseTool):
    """Shared plumbing: find the workspace, turn its refusals into answers the model can use."""

    permission_level = PermissionLevel.PROJECT_WRITE
    requires_confirmation = False  # choosing the folder is the permission; see Workspace.undo_last

    def __init__(self, workspace: Callable[[], Workspace | None]) -> None:
        self._workspace = workspace

    def run(self, args: BaseModel, workspace: Workspace) -> tuple[str, dict]:
        raise NotImplementedError

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        workspace = self._workspace()
        if workspace is None:
            msg = "No project folder was chosen for this conversation. Ask the user to pick one (Pasta button)."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        try:
            summary, data = self.run(args, workspace)
        except WorkspaceError as exc:
            return ToolResult(tool_name=self.name, success=False, summary=str(exc), error=str(exc))
        except OSError as exc:
            msg = f"Windows refused: {exc.strerror or exc}"
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        return ToolResult(tool_name=self.name, success=True, summary=summary, data=data)


class ListArgs(BaseModel):
    path: str = Field(default=".", description="Folder inside the project, '.' for all of it.")


class ListProjectFilesTool(_ProjectTool):
    name = "list_project_files"
    description = "Lists the files and folders of the project."
    args_schema = ListArgs
    permission_level = PermissionLevel.FS_READ

    def run(self, args: BaseModel, workspace: Workspace) -> tuple[str, dict]:
        assert isinstance(args, ListArgs)
        entries, extra = workspace.tree(args.path)
        summary = f"{len(entries)} item(s)." if entries else "The folder is empty."
        return summary + (f" {extra} more not shown." if extra else ""), {"entries": entries}


class ReadArgs(BaseModel):
    path: str = Field(..., description="File path relative to the project, e.g. src/app.py")
    start_line: int = Field(default=1, ge=1, description="First line to read.")


class ReadProjectFileTool(_ProjectTool):
    name = "read_project_file"
    description = "Reads a text file of the project. Always read a file before editing it."
    args_schema = ReadArgs
    permission_level = PermissionLevel.FS_READ

    def run(self, args: BaseModel, workspace: Workspace) -> tuple[str, dict]:
        assert isinstance(args, ReadArgs)
        lines = workspace.read(args.path).splitlines()
        part = lines[args.start_line - 1 : args.start_line - 1 + READ_LINES]
        end = args.start_line - 1 + len(part)
        summary = f"Lines {args.start_line}-{end} of {len(lines)}."
        if end < len(lines):
            summary += f" Continue with start_line={end + 1}."
        return summary, {"path": args.path, "content": "\n".join(part)}


class SearchArgs(BaseModel):
    text: str = Field(..., min_length=1, description="Text to look for (not a regex).")
    file_pattern: str = Field(default="*", description="Only files with this name pattern, e.g. *.py")


class SearchProjectTool(_ProjectTool):
    name = "search_project"
    description = "Finds the lines of the project's files that contain a text."
    args_schema = SearchArgs
    permission_level = PermissionLevel.FS_READ

    def run(self, args: BaseModel, workspace: Workspace) -> tuple[str, dict]:
        assert isinstance(args, SearchArgs)
        hits = workspace.search(args.text, args.file_pattern)
        return f"{len(hits)} line(s) found.", {"matches": hits}


class WriteArgs(BaseModel):
    path: str = Field(..., description="File path relative to the project, e.g. src/app.py")
    content: str = Field(..., description="The complete content of the file.")


class WriteProjectFileTool(_ProjectTool):
    name = "write_project_file"
    description = (
        "Creates a file (and its folders), or replaces the whole content of an existing one. "
        "For small changes to an existing file use edit_project_file."
    )
    args_schema = WriteArgs

    def run(self, args: BaseModel, workspace: Workspace) -> tuple[str, dict]:
        assert isinstance(args, WriteArgs)
        created = workspace.write(args.path, args.content)
        lines = len(args.content.splitlines())
        return _outcome(f"{'Created' if created else 'Replaced'} {args.path} ({lines} lines).", args.path, workspace)


class EditArgs(BaseModel):
    path: str = Field(..., description="File path relative to the project.")
    old_text: str = Field(..., description="The exact text to replace, copied from the file.")
    new_text: str = Field(..., description="The text to put in its place.")
    replace_all: bool = Field(default=False, description="Replace every occurrence.")


class EditProjectFileTool(_ProjectTool):
    name = "edit_project_file"
    description = "Changes part of an existing file: replaces old_text (copied exactly from the file) by new_text."
    args_schema = EditArgs

    def run(self, args: BaseModel, workspace: Workspace) -> tuple[str, dict]:
        assert isinstance(args, EditArgs)
        count = workspace.edit(args.path, args.old_text, args.new_text, every=args.replace_all)
        return _outcome(f"Changed {args.path} ({count} place(s)).", args.path, workspace)


class FolderArgs(BaseModel):
    path: str = Field(..., description="Folder path relative to the project, e.g. src/utils")


class CreateProjectFolderTool(_ProjectTool):
    name = "create_project_folder"
    description = "Creates an empty folder. Not needed before write_project_file, which creates folders itself."
    args_schema = FolderArgs

    def run(self, args: BaseModel, workspace: Workspace) -> tuple[str, dict]:
        assert isinstance(args, FolderArgs)
        created = workspace.make_folder(args.path)
        return (f"Created folder {args.path}." if created else f"{args.path} already exists."), {"path": args.path}


PROJECT_TOOLS: tuple[type[_ProjectTool], ...] = (
    ListProjectFilesTool,
    ReadProjectFileTool,
    SearchProjectTool,
    WriteProjectFileTool,
    EditProjectFileTool,
    CreateProjectFolderTool,
)


class VSCode:
    """Opens the project in VS Code (started directly, never through a shell)."""

    _LOCATIONS: ClassVar[tuple[tuple[str, str], ...]] = (
        ("LOCALAPPDATA", r"Programs\Microsoft VS Code\Code.exe"),
        ("PROGRAMFILES", r"Microsoft VS Code\Code.exe"),
        ("PROGRAMFILES(X86)", r"Microsoft VS Code\Code.exe"),
    )

    @classmethod
    def executable(cls) -> Path | None:
        import os

        for variable, relative in cls._LOCATIONS:
            base = os.environ.get(variable)
            if base and (path := Path(base) / relative).is_file():
                return path
        return None

    @classmethod
    def open(cls, folder: Path) -> bool:
        import subprocess

        exe = cls.executable()
        if exe is None:
            return False
        subprocess.Popen([str(exe), str(folder)], close_fds=True)
        return True
