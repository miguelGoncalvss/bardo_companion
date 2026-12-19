"""Tool: open_application — launches allowlisted applications with mandatory user confirmation."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from core.permissions import PermissionLevel, PermissionManager, is_forbidden_executable
from tools.registry import BaseTool, ToolResult

ProcessLauncher = Callable[[list[str]], int | None]


def _default_launcher(cmd: list[str]) -> int | None:
    proc = subprocess.Popen(  # noqa: S603 - validated allowlisted binary, shell=False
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
            "Name/alias of an explicitly allowlisted application to launch "
            "(for example: 'notepad', 'calculator', 'explorer')."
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
        "Opens a desktop application from the user's explicitly configured allowlist. "
        "Requires explicit user confirmation before launching."
    )
    args_schema = OpenApplicationArgs
    permission_level = PermissionLevel.SENSITIVE_ACTION
    requires_confirmation = True

    def __init__(self, launcher: ProcessLauncher | None = None) -> None:
        self._launcher = launcher or _default_launcher

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, OpenApplicationArgs)

        executable = permissions.resolve_allowed_application(args.app_name)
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
            },
        )

    @staticmethod
    def _resolve_executable(executable: str) -> str | None:
        candidate = Path(executable)
        if candidate.is_file():
            return str(candidate)
        found = shutil.which(executable)
        return found
