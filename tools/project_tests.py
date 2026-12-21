"""run_project_tests: BardoCode runs the project's tests, with the user's OK every time.

The model cannot write commands: it may only ask for "the tests", and the command is one of
two fixed ones (pytest, or the project's own ``npm test``). A running program can do anything
the user can, inside or outside the folder, so each run is confirmed with the exact command.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psutil
from pydantic import BaseModel, Field

from core.permissions import PermissionLevel
from core.workspace import Workspace, WorkspaceError
from tools.project_files import _ProjectTool

TIMEOUT_SECONDS = 120
OUTPUT_CHARS = 6000
# Read last, right before the final answer: a small model forgets it in the instructions.
FINAL_ANSWER = (
    "If the task is done, answer now in at most 4 short lines: files, tests passed, and the "
    "command that starts the program itself (not the tests). "
    "Do not write any example of output or generated value: you have not seen one."
)
MAX_OUTPUT_BYTES = 20_000_000  # a test printing forever
_SECRET = re.compile(r"key|token|secret|passw|credential", re.IGNORECASE)


@dataclass(frozen=True)
class TestCommand:
    argv: list[str]
    shown: str
    # What an "npm test" really runs (it comes from the project's package.json).
    script: str = ""


def _python(root: Path) -> str | None:
    """The project's own virtual environment, or the Python installed on this computer."""
    for name in (".venv", "venv"):
        candidate = root / name / "Scripts" / "python.exe"
        if candidate.is_file():
            return str(candidate)
    if not getattr(sys, "frozen", False):
        console = Path(sys.executable).with_name("python.exe")  # Bardo itself may run on pythonw
        return str(console if console.is_file() else sys.executable)
    return shutil.which("python")


def find_command(workspace: Workspace, target: str = "") -> TestCommand:
    root = workspace.root
    names = [n for n in workspace.tree(limit=5000)[0] if not n.endswith("/")]
    tests = [n for n in names if re.fullmatch(r"(test_.*|.*_test)\.py", Path(n).name)]
    if target.strip() or tests:
        python = _python(root)
        if python is None:
            raise WorkspaceError("Python is not installed on this computer; tell the user.")
        argv = [python, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider"]
        shown = "python -m pytest -q"
        if target.strip():
            path = workspace.resolve(target)
            if not path.exists():
                raise WorkspaceError(f"There is no '{target}' in the project.")
            if not any((root / n).is_relative_to(path) for n in tests):
                raise WorkspaceError(f"There are no tests in '{target}' yet. Create a test_*.py file there first.")
            argv.append(str(path))
            shown += f" {workspace.name_of(path)}"
        return TestCommand(argv, shown)
    if (root / "package.json").is_file():
        try:
            script = json.loads(workspace.read("package.json")).get("scripts", {}).get("test", "")
        except (ValueError, AttributeError) as exc:
            raise WorkspaceError("package.json is not valid; fix it first.") from exc
        npm = shutil.which("npm.cmd") or shutil.which("npm")
        if script and npm:
            return TestCommand([npm, "test"], "npm test", str(script))
        raise WorkspaceError('No "test" script in package.json (or npm is not installed).')
    raise WorkspaceError("There are no tests yet. Create test_*.py files (pytest) or a package.json test script first.")


def _environment() -> dict[str, str]:
    """The user's environment without anything that looks like a password or API key."""
    clean = {k: v for k, v in os.environ.items() if not _SECRET.search(k)}
    return {**clean, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "CI": "1"}


def _kill_tree(process: subprocess.Popen) -> None:
    try:
        parent = psutil.Process(process.pid)
        family = [*parent.children(recursive=True), parent]
    except psutil.NoSuchProcess:
        return
    for member in family:
        try:
            member.kill()
        except psutil.NoSuchProcess:
            pass
    process.wait(timeout=10)


def run_command(
    command: TestCommand, root: Path, cancelled: Callable[[], bool], timeout: float = TIMEOUT_SECONDS
) -> tuple[int | None, str]:
    """(exit code, end of the output); the code is None when it was stopped."""
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(
            command.argv,
            cwd=root,
            env=_environment(),
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        deadline = time.monotonic() + timeout
        stopped = False
        while process.poll() is None:
            too_long = time.monotonic() > deadline or os.fstat(output.fileno()).st_size > MAX_OUTPUT_BYTES
            if too_long or cancelled():
                _kill_tree(process)
                stopped = True
                break
            time.sleep(0.1)
        size = os.fstat(output.fileno()).st_size
        output.seek(max(0, size - OUTPUT_CHARS * 4))
        text = output.read().decode("utf-8", errors="replace")
    return (None if stopped else process.returncode), text[-OUTPUT_CHARS:]


class TestsArgs(BaseModel):
    path: str = Field(default="", description="Optional test file or folder; empty runs all the tests.")


class RunProjectTestsTool(_ProjectTool):
    name = "run_project_tests"
    description = (
        "Runs the project's tests (pytest, or npm test) and returns the result. The user confirms each run. "
        "Use it after writing or fixing code; if tests fail, fix the code and run them again."
    )
    args_schema = TestsArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def __init__(
        self, workspace: Callable[[], Workspace | None], cancelled: Callable[[], bool] = lambda: False
    ) -> None:
        super().__init__(workspace)
        self._cancelled = cancelled
        self._passed: tuple[Workspace, int, str] | None = None

    def refusal(self, args: BaseModel) -> str | None:
        """Nothing to confirm when there is nothing to run."""
        assert isinstance(args, TestsArgs)
        workspace = self._workspace()
        if workspace is None:
            return "No project folder was chosen for this conversation."
        try:
            find_command(workspace, args.path)
        except WorkspaceError as exc:
            return str(exc)
        if self._passed == (workspace, workspace.revision, args.path):
            return "These tests already PASSED and nothing changed since. Do not run them again; finish your answer."
        return None

    def preview(self, args: BaseModel) -> dict[str, str]:
        assert isinstance(args, TestsArgs)
        workspace = self._workspace()
        assert workspace is not None  # refusal() ran first
        command = find_command(workspace, args.path)
        shown = f"{command.shown}  →  {command.script}" if command.script else command.shown
        return {"command": shown, "folder": str(workspace.root)}

    def run(self, args: BaseModel, workspace: Workspace) -> tuple[str, dict]:
        assert isinstance(args, TestsArgs)
        command = find_command(workspace, args.path)
        code, output = run_command(command, workspace.root, self._cancelled)
        data = {"command": command.shown, "passed": code == 0, "output": output}
        if code is None:
            return f"STOPPED: the tests did not finish in {TIMEOUT_SECONDS} s (endless loop or input()?).", data
        if "No module named pytest" in output:
            return "pytest is not installed. Do not try again: tell the user to run 'pip install pytest'.", data
        if code == 0:
            self._passed = (workspace, workspace.revision, args.path)
            return f"All tests PASSED. {FINAL_ANSWER}", data
        if command.argv[1:3] == ["-m", "pytest"] and code == 5:
            return "No tests were found in that path.", data
        return "Tests FAILED. Read the output, fix the code and run them again.", data
