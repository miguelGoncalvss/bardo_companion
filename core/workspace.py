"""The one folder BardoCode may work in during a conversation.

The user picks the folder; the model never can. Inside it Bardo creates and changes files
without asking each time, so two things are guaranteed here instead:

* nothing outside the folder is ever read or written (``..``, absolute paths, links and
  junctions that lead out are refused);
* every change can be undone: the original of each file is copied aside first, outside the
  project, and :meth:`Workspace.undo_last` puts a whole round of changes back.

There is no delete and no way to run programs.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from core.changes import FileChange, RoundChanges, compare

SKIPPED_FOLDERS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build", "target",
    ".idea", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".next", "bin", "obj",
}  # fmt: skip
# Files here can make git or VS Code run commands: Bardo may read them, never write them.
PROTECTED_FOLDERS = {".git", ".vscode", ".idea", ".husky"}
RESERVED_NAMES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
MAX_WRITE_CHARS = 400_000
MAX_READ_BYTES = 2_000_000
KEEP_ROUNDS = 20


class WorkspaceError(ValueError):
    """The request cannot be done in this folder; the message is written for the model."""


def folder_problem(folder: Path) -> str | None:
    """Why ``folder`` is too broad or sensitive to hand over ("missing" | "broad"), or None."""
    try:
        root = folder.expanduser().resolve()
    except OSError:
        return "missing"
    if not root.is_dir():
        return "missing"
    home = Path.home().resolve()
    system = [os.environ.get(name) for name in ("SYSTEMROOT", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA")]
    private = [Path(p).resolve() for p in system if p]
    # The temp folder lives inside AppData but is harmless (and handy for trying things out).
    if not root.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        private.append(home / "AppData")
    if root == Path(root.anchor) or home.is_relative_to(root):
        return "broad"  # a whole drive, the user's folder, or something above it
    if any(root.is_relative_to(p) or p.is_relative_to(root) for p in private):
        return "broad"
    whole = {home / name for name in ("Documents", "Desktop", "Downloads", "Pictures", "Videos", "Music", "OneDrive")}
    if root in whole or root.name.lower() in PROTECTED_FOLDERS:
        return "broad"
    return None


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class UndoReport:
    restored: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    # Changed by someone else after Bardo: left alone.
    kept: list[str] = field(default_factory=list)
    round_id: str = ""


class Workspace:
    def __init__(self, root: Path, journal: Path) -> None:
        self.root = root.expanduser().resolve()
        self._journal = journal
        self._round: Path | None = None
        self._manifest: dict = {}
        # Goes up with every change and every new request.
        self.revision = 0

    # ----- paths ------------------------------------------------------------------------

    def resolve(self, relative: str, *, writing: bool = False) -> Path:
        """The real path of ``relative``, only if it stays inside the folder."""
        text = relative.strip().strip("\"'").replace("\\", "/")
        if not text or text in (".", "./", "/"):
            if writing:
                raise WorkspaceError("Give a file path inside the project folder.")
            return self.root
        candidate = Path(text)
        path = candidate if candidate.is_absolute() or candidate.drive else self.root / text.lstrip("/")
        try:
            real = path.resolve()  # follows links and junctions, collapses ".."
        except OSError as exc:
            raise WorkspaceError(f"Invalid path '{relative}'.") from exc
        if not real.is_relative_to(self.root):
            raise WorkspaceError(f"'{relative}' is outside the project folder. Use paths relative to it.")
        parts = real.relative_to(self.root).parts
        for part in parts:
            if ":" in part or part.split(".")[0].strip().lower() in RESERVED_NAMES:
                raise WorkspaceError(f"'{relative}' is not a valid file name on Windows.")
        if writing and any(part.lower() in PROTECTED_FOLDERS for part in parts):
            raise WorkspaceError(f"'{relative}' is protected; Bardo does not change that folder.")
        return real

    def name_of(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() or "."

    # ----- reading -----------------------------------------------------------------------

    def tree(self, relative: str = ".", limit: int = 200) -> tuple[list[str], int]:
        """Folders ("src/") and files below ``relative``, plus how many did not fit."""
        start = self.resolve(relative)
        if not start.is_dir():
            raise WorkspaceError(f"There is no folder '{relative}'.")
        found: list[str] = []
        extra = 0
        for folder, dirnames, filenames in os.walk(start):
            dirnames[:] = sorted(d for d in dirnames if d.lower() not in SKIPPED_FOLDERS)
            here = Path(folder)
            names = [f"{self.name_of(here / d)}/" for d in dirnames]
            names += [self.name_of(here / f) for f in sorted(filenames)]
            for name in names:
                if len(found) < limit:
                    found.append(name)
                else:
                    extra += 1
            if extra > 5000:
                break
        return found, extra

    def read(self, relative: str) -> str:
        path = self.resolve(relative)
        if path.is_dir():
            raise WorkspaceError(f"'{relative}' is a folder; use list_project_files.")
        if not path.is_file():
            raise WorkspaceError(f"There is no file '{relative}'. Use list_project_files to see what exists.")
        if path.stat().st_size > MAX_READ_BYTES:
            raise WorkspaceError(f"'{relative}' is too big to read.")
        data = path.read_bytes()
        if b"\x00" in data[:4096]:
            raise WorkspaceError(f"'{relative}' is not a text file.")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("cp1252", errors="replace")

    def search(self, text: str, pattern: str = "*", limit: int = 60) -> list[dict[str, object]]:
        """Lines containing ``text`` (any case) in the project's text files."""
        needle = text.lower()
        hits: list[dict[str, object]] = []
        for name in self.tree(limit=5000)[0]:
            if name.endswith("/") or not fnmatch.fnmatch(Path(name).name, pattern):
                continue
            try:
                lines = self.read(name).splitlines()
            except (WorkspaceError, OSError):
                continue
            for number, line in enumerate(lines, start=1):
                if needle in line.lower():
                    hits.append({"file": name, "line": number, "text": line.strip()[:200]})
                    if len(hits) >= limit:
                        return hits
        return hits

    # ----- changing ------------------------------------------------------------------------

    def begin_round(self) -> None:
        """Start a new undo step (one per user message)."""
        self._round = None
        self._manifest = {}
        self.revision += 1

    @property
    def changed(self) -> list[str]:
        """Files created or changed in this round, in order."""
        return [entry["path"] for entry in self._manifest.get("files", [])]

    def write(self, relative: str, content: str) -> bool:
        """Create or replace a text file; True when it is new."""
        path = self.resolve(relative, writing=True)
        if path.is_dir():
            raise WorkspaceError(f"'{relative}' is a folder.")
        if len(content) > MAX_WRITE_CHARS:
            raise WorkspaceError("The content is too long for one file; split it.")
        before = path.read_bytes() if path.is_file() else None
        if before is not None and b"\x00" in before[:4096]:
            raise WorkspaceError(f"'{relative}' is not a text file; Bardo will not replace it.")
        text = content.replace("\r\n", "\n")
        if before is not None and b"\r\n" in before:
            text = text.replace("\n", "\r\n")  # keep the file's own line endings
        self._save(path, before, text.encode("utf-8"))
        return before is None

    def edit(self, relative: str, old: str, new: str, *, every: bool = False) -> int:
        """Replace ``old`` by ``new``; it must match exactly once unless ``every``."""
        path = self.resolve(relative, writing=True)
        current = self.read(relative).replace("\r\n", "\n")
        old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
        if not old:
            raise WorkspaceError("old_text is empty. To write the whole file use write_project_file.")
        if old == new:
            raise WorkspaceError("old_text and new_text are the same; nothing to change.")
        count = current.count(old)
        if count == 0:
            raise WorkspaceError(
                f"old_text was not found in '{relative}'. Read the file again and copy the text exactly, "
                "including spaces, or rewrite the file with write_project_file."
            )
        if count > 1 and not every:
            raise WorkspaceError(
                f"old_text appears {count} times in '{relative}'. Include more surrounding lines, or set replace_all."
            )
        before = path.read_bytes()
        text = current.replace(old, new)
        if b"\r\n" in before:
            text = text.replace("\n", "\r\n")
        self._save(path, before, text.encode("utf-8"))
        return count

    def make_folder(self, relative: str) -> bool:
        path = self.resolve(relative, writing=True)
        if path.is_file():
            raise WorkspaceError(f"There is already a file called '{relative}'.")
        if path.is_dir():
            return False
        self._make_folders(path)
        return True

    def _make_folders(self, path: Path) -> None:
        missing: list[Path] = []
        current = path
        while not current.exists():
            missing.append(current)
            current = current.parent
        if not missing:
            return
        self._open_round()
        path.mkdir(parents=True, exist_ok=True)
        self._manifest["folders"] += [self.name_of(p) for p in reversed(missing)]
        self._store_manifest()

    def _save(self, path: Path, before: bytes | None, after: bytes) -> None:
        self._make_folders(path.parent)
        name = self.name_of(path)
        round_folder = self._open_round()
        entry = next((e for e in self._manifest["files"] if e["path"] == name), None)
        if entry is None:
            entry = {"path": name, "backup": None, "after": ""}
            if before is not None:
                entry["backup"] = f"{len(self._manifest['files'])}.bak"
                (round_folder / entry["backup"]).write_bytes(before)
            self._manifest["files"].append(entry)
        entry["after"] = _digest(after)
        entry["result"] = f"{self._manifest['files'].index(entry)}.new"
        (round_folder / entry["result"]).write_bytes(after)  # to show later what Bardo changed
        self.revision += 1
        self._store_manifest()  # the way back is on disk before the file changes
        # A temporary file swapped in: never a half-written file, and a hard link to a file
        # outside the folder is replaced instead of written through.
        temporary = path.with_name(f".{path.name}.bardo-tmp")
        try:
            temporary.write_bytes(after)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    # ----- what changed --------------------------------------------------------------------

    @property
    def round_id(self) -> str:
        """The current round, once it has changed something."""
        return self._round.name if self._round is not None else ""

    def history(self) -> list[RoundChanges]:
        """The rounds that can still be undone, oldest first, with what each one changed."""
        rounds = [self._changes_of(folder, manifest) for folder, manifest in self._undoable()]
        return [r for r in rounds if r is not None]

    def changes_of(self, round_id: str) -> RoundChanges | None:
        return next((self._changes_of(f, m) for f, m in self._undoable() if f.name == round_id), None)

    def _changes_of(self, folder: Path, manifest: dict) -> RoundChanges | None:
        files: list[FileChange] = []
        try:
            when = datetime.fromtimestamp(int(folder.name) / 1e9, UTC)
            for entry in manifest["files"]:
                if "result" not in entry:
                    return None  # made before Bardo kept the result: better no list than half of one
                before = (folder / entry["backup"]).read_bytes() if entry["backup"] else None
                change = compare(entry["path"], before, (folder / entry["result"]).read_bytes())
                if change is not None:
                    files.append(change)
        except (OSError, ValueError, KeyError):
            return None
        return RoundChanges(folder.name, when, files) if files else None

    # ----- undo -------------------------------------------------------------------------------

    def _open_round(self) -> Path:
        if self._round is None:
            self._round = self._journal / f"{time.time_ns():020d}"
            self._round.mkdir(parents=True)
            self._manifest = {"root": str(self.root), "files": [], "folders": []}
            for old in sorted(p for p in self._journal.iterdir() if p.is_dir())[:-KEEP_ROUNDS]:
                shutil.rmtree(old, ignore_errors=True)
        return self._round

    def _store_manifest(self) -> None:
        assert self._round is not None
        (self._round / "manifest.json").write_text(json.dumps(self._manifest, ensure_ascii=False), encoding="utf-8")

    def _undoable(self) -> list[tuple[Path, dict]]:
        rounds: list[tuple[Path, dict]] = []
        if not self._journal.is_dir():
            return rounds
        for folder in sorted(self._journal.iterdir()):
            try:
                manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if manifest.get("root") == str(self.root) and not manifest.get("undone"):
                rounds.append((folder, manifest))
        return rounds

    @property
    def can_undo(self) -> bool:
        return bool(self._undoable())

    def last_round_size(self) -> int:
        rounds = self._undoable()
        return len(rounds[-1][1]["files"]) if rounds else 0

    def undo_last(self) -> UndoReport | None:
        """Put back the latest round of changes; files edited since then are left alone."""
        rounds = self._undoable()
        if not rounds:
            return None
        folder, manifest = rounds[-1]
        report = UndoReport(round_id=folder.name)
        for entry in reversed(manifest["files"]):
            path = self.resolve(entry["path"], writing=True)
            current = _digest(path.read_bytes()) if path.is_file() else None
            if current != entry["after"]:
                report.kept.append(entry["path"])
            elif entry["backup"] is None:
                path.unlink()
                report.removed.append(entry["path"])
            else:
                shutil.copyfile(folder / entry["backup"], path)
                report.restored.append(entry["path"])
        for name in reversed(manifest["folders"]):
            try:
                self.resolve(name, writing=True).rmdir()  # only when empty
            except OSError:
                pass
        manifest["undone"] = True
        (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        self.begin_round()
        return report
