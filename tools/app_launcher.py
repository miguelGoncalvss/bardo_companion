"""Tool: open_application — launches allowlisted applications with mandatory user confirmation."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from core.permissions import PermissionLevel, PermissionManager, is_forbidden_executable
from tools.known_places import find_program, shortcut_target
from tools.registry import BaseTool, ToolResult

ProcessLauncher = Callable[[list[str]], int | None]


def _default_launcher(cmd: list[str]) -> int | None:
    proc = subprocess.Popen(
        cmd,
        shell=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc.pid


class OpenApplicationArgs(BaseModel):
    """Validated arguments for launching an allowlisted desktop application."""

    app_name: str = Field(
        ...,
        description=(
            "Name of the program to open (for example: 'notepad', 'calculator', 'obsidian')."
        ),
    )

    @field_validator("app_name")
    @classmethod
    def validate_app_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Application name cannot be empty.")
        return cleaned


class OpenApplicationTool(BaseTool):
    """Opens applications strictly from the user's explicit allowlist (shell=False, confirmation required)."""

    name = "open_application"
    description = (
        "Opens a program installed on this computer, by name (the user confirms it first). "
        "Use the name the user said, never a path."
    )
    args_schema = OpenApplicationArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def __init__(
        self, launcher: ProcessLauncher | None = None, permissions: PermissionManager | None = None
    ) -> None:
        self._launcher = launcher or _default_launcher
        self._permissions = permissions

    def _installed(self, app_name: str) -> str | None:
        """A program not on the user's list yet, found in the Start menu."""
        found = find_program(app_name)
        return None if found is None or is_forbidden_executable(str(found)) else str(found)

    def refusal(self, args: BaseModel) -> str | None:
        assert isinstance(args, OpenApplicationArgs)
        if self._permissions is None:
            return None  # ``execute`` checks the list it is given
        allowed = self._permissions.allowed_applications
        if args.app_name.strip().lower() in allowed or self._installed(args.app_name) is not None:
            return None
        return (
            f"No program called '{args.app_name}' was found in the Start menu or on the user's list. "
            f"On the list: {', '.join(sorted(allowed)) or 'none'}. Tell the user; do not guess a path."
        )

    def preview(self, args: BaseModel) -> dict[str, str]:
        assert isinstance(args, OpenApplicationArgs)
        key = args.app_name.strip().lower()
        known = self._permissions.allowed_applications.get(key) if self._permissions is not None else None
        program = known or self._installed(args.app_name)
        # Not on the list yet: the user sees exactly which file would open.
        return {} if program is None or known else {"kind": "program", "name": args.app_name, "program": program}

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, OpenApplicationArgs)

        executable = permissions.resolve_allowed_application(args.app_name)
        granted = False
        if executable is None:
            # Reached only after the user confirmed the program shown by ``preview``.
            executable = self._installed(args.app_name)
            if executable is not None:
                permissions.add_allowed_application(args.app_name, executable)
                granted = True
        if executable is None:
            available = sorted(permissions.allowed_applications.keys())
            msg = (
                f"Application '{args.app_name}' is not in the configured allowlist. "
                f"Allowed applications: {', '.join(available) if available else 'none'}."
            )
            return ToolResult(
                tool_name=self.name,
                success=False,
                denied=True,
                summary=msg,
                error=msg,
                data={"allowed_applications": available},
            )

        if is_forbidden_executable(executable):
            msg = f"Executable '{executable}' is blocked by security policy."
            return ToolResult(
                tool_name=self.name,
                success=False,
                denied=True,
                summary=msg,
                error=msg,
            )

        resolved_exec = self._resolve_executable(executable)
        if resolved_exec is None:
            msg = f"Configured executable for '{args.app_name}' was not found: {executable}"
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)

        try:
            pid = self._launcher([resolved_exec])
        except OSError as exc:
            msg = f"Failed to launch '{args.app_name}': {exc}"
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=str(exc))

        summary = f"Launched allowlisted application '{args.app_name}' ({Path(resolved_exec).name})."
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=summary,
            data={
                "app_name": args.app_name.lower(),
                "executable": resolved_exec,
                "pid": pid,
                **({"access_granted": True} if granted else {}),
            },
        )

    @staticmethod
    def _resolve_executable(executable: str) -> str | None:
        candidate = Path(executable.strip().strip("\"'"))
        if candidate.suffix.lower() == ".lnk":  # a shortcut: open what it points to
            target = shortcut_target(candidate)
            if target is None or is_forbidden_executable(target):
                return None
            candidate = Path(target)
        if candidate.is_file():
            return str(candidate)
        found = shutil.which(executable)
        return found
