"""Security policy, path/allowlist validation, confirmation flow, and SQLite audit logging."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from memory.database import DatabaseManager, ToolAuditRecord, utc_now

logger = logging.getLogger(__name__)

# Hard denylist of shell/script interpreters that must NEVER be allowed via open_application.
FORBIDDEN_EXECUTABLES: frozenset[str] = frozenset(
    {
        "cmd",
        "cmd.exe",
        "powershell",
        "powershell.exe",
        "pwsh",
        "pwsh.exe",
        "bash",
        "bash.exe",
        "sh",
        "zsh",
        "fish",
        "wscript",
        "wscript.exe",
        "cscript",
        "cscript.exe",
        "mshta",
        "mshta.exe",
        "regedit",
        "regedit.exe",
        "reg",
        "reg.exe",
        "diskpart",
        "diskpart.exe",
        "format",
        "format.com",
    }
)


class PermissionLevel(str, Enum):
    """Explicit security classification for every registered tool."""

    SAFE_READ = "safe_read"
    FS_READ = "fs_read"
    SENSITIVE_ACTION = "sensitive_action"
    # Sends data off the machine (e.g. a web search query). Off by default.
    NETWORK = "network"
    # Changes files, but only inside the folder the user chose for the conversation.
    PROJECT_WRITE = "project_write"


@dataclass(frozen=True)
class ToolConfirmationRequest:
    """Structured payload presented to the user before running a sensitive tool."""

    tool_name: str
    description: str
    permission_level: PermissionLevel
    arguments: dict[str, Any]
    # Exactly what will happen, when the tool can say it better than its arguments do.
    preview: dict[str, str] = field(default_factory=dict)


ConfirmationCallback = Callable[[ToolConfirmationRequest], bool]


class ToolAuditEntry(BaseModel):
    """Domain representation of a persisted tool execution audit entry."""

    id: int = 0
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    decision: str
    status: str
    summary: str = ""
    conversation_id: str | None = None
    duration_ms: int = 0
    timestamp: datetime = Field(default_factory=utc_now)


def is_forbidden_executable(target: str) -> bool:
    """Return True if the executable basename is a blocked shell or high-risk interpreter."""
    cleaned = target.strip().strip('"').strip("'")
    if not cleaned:
        return True
    # Reject shell metacharacters or argument injection attempts
    if any(ch in cleaned for ch in (";", "&", "|", "`", "$", "\n", "\r")):
        return True
    name = Path(cleaned).name.lower()
    return name in FORBIDDEN_EXECUTABLES


class PermissionManager:
    """Enforces Bardo's local security boundaries and persists tool audit logs."""

    def __init__(
        self,
        db: DatabaseManager | None = None,
        authorized_directories: list[str] | None = None,
        allowed_applications: dict[str, str] | None = None,
        disabled_tools: list[str] | None = None,
        tools_enabled: bool = True,
    ) -> None:
        self._db = db
        self._tools_enabled = tools_enabled
        # Tools allowed only while the current answer runs (web search for BardoCode).
        self.turn_grants: frozenset[str] = frozenset()
        self._authorized_directories: list[Path] = []
        self._allowed_applications: dict[str, str] = {}
        self._disabled_tools: set[str] = set()
        self._memory_audit: list[ToolAuditEntry] = []

        self.set_authorized_directories(authorized_directories or [])
        self.set_allowed_applications(allowed_applications or {})
        self.set_disabled_tools(disabled_tools or [])

    @property
    def tools_enabled(self) -> bool:
        return self._tools_enabled

    def set_tools_enabled(self, enabled: bool) -> None:
        self._tools_enabled = bool(enabled)

    @property
    def authorized_directories(self) -> list[Path]:
        return list(self._authorized_directories)

    @property
    def allowed_applications(self) -> dict[str, str]:
        return dict(self._allowed_applications)

    @property
    def disabled_tools(self) -> set[str]:
        return set(self._disabled_tools)

    def set_authorized_directories(self, directories: list[str]) -> None:
        resolved: list[Path] = []
        seen: set[str] = set()
        for raw in directories:
            cleaned = raw.strip()
            if not cleaned:
                continue
            path = Path(cleaned).expanduser().resolve()
            key = str(path).lower()
            if key not in seen:
                resolved.append(path)
                seen.add(key)
        self._authorized_directories = resolved

    def add_authorized_directory(self, directory: str) -> Path:
        path = Path(directory.strip()).expanduser().resolve()
        if not path.exists() or not path.is_dir():
            raise ValueError(f"Directory does not exist: {path}")
        if str(path).lower() not in {str(p).lower() for p in self._authorized_directories}:
            self._authorized_directories.append(path)
        return path

    def remove_authorized_directory(self, directory: str) -> bool:
        target = str(Path(directory).expanduser().resolve()).lower()
        before = len(self._authorized_directories)
        self._authorized_directories = [p for p in self._authorized_directories if str(p).lower() != target]
        return len(self._authorized_directories) < before

    def set_allowed_applications(self, apps: dict[str, str]) -> None:
        sanitized: dict[str, str] = {}
        for alias, executable in apps.items():
            key = alias.strip().lower()
            exe = executable.strip()
            if not key or not exe:
                continue
            if is_forbidden_executable(exe):
                logger.warning("Skipping forbidden executable in allowlist: %s -> %s", alias, exe)
                continue
            sanitized[key] = exe
        self._allowed_applications = sanitized

    def add_allowed_application(self, alias: str, executable: str) -> tuple[str, str]:
        key = alias.strip().lower()
        exe = executable.strip()
        if not key:
            raise ValueError("Application alias cannot be empty.")
        if not exe:
            raise ValueError("Executable path or name cannot be empty.")
        if is_forbidden_executable(exe):
            raise ValueError(f"Executable '{exe}' is blocked by Bardo's security policy.")
        self._allowed_applications[key] = exe
        return key, exe

    def remove_allowed_application(self, alias: str) -> bool:
        return self._allowed_applications.pop(alias.strip().lower(), None) is not None

    def set_disabled_tools(self, tool_names: list[str]) -> None:
        self._disabled_tools = {name.strip() for name in tool_names if name.strip()}

    def is_tool_enabled(self, tool_name: str) -> bool:
        return self._tools_enabled and (tool_name not in self._disabled_tools or tool_name in self.turn_grants)

    def set_tool_enabled(self, tool_name: str, enabled: bool) -> None:
        if enabled:
            self._disabled_tools.discard(tool_name)
        else:
            self._disabled_tools.add(tool_name)

    def is_path_authorized(self, target_path: str | Path) -> bool:
        """Return True strictly when target_path resolves inside an authorized directory."""
        if not self._authorized_directories:
            return False
        try:
            resolved = Path(target_path).expanduser().resolve()
        except OSError:
            return False

        for auth_dir in self._authorized_directories:
            try:
                resolved.relative_to(auth_dir)
                return True
            except ValueError:
                continue
        return False

    def resolve_allowed_application(self, app_name: str) -> str | None:
        """Resolve an allowlisted application alias to its safe executable string."""
        key = app_name.strip().lower()
        exe = self._allowed_applications.get(key)
        if exe is None or is_forbidden_executable(exe):
            return None
        return exe

    def log_audit(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        decision: str,
        status: str,
        summary: str,
        conversation_id: str | None = None,
        duration_ms: int = 0,
    ) -> ToolAuditEntry:
        """Record a tool execution, denial, or security block in SQLite (or in-memory fallback)."""
        now = utc_now()
        # Whole files travel through the project tools; the log only needs to say what ran.
        arguments = {
            key: f"{value[:500]}… ({len(value)} characters)" if isinstance(value, str) and len(value) > 500 else value
            for key, value in arguments.items()
        }
        if self._db is not None:
            with self._db.session() as session:
                rec = ToolAuditRecord(
                    tool_name=tool_name,
                    arguments_json=json.dumps(arguments, ensure_ascii=False),
                    decision=decision,
                    status=status,
                    summary=summary,
                    conversation_id=conversation_id,
                    duration_ms=max(0, int(duration_ms)),
                    timestamp=now,
                )
                session.add(rec)
                session.flush()
                return self._to_entry(rec)

        entry = ToolAuditEntry(
            id=len(self._memory_audit) + 1,
            tool_name=tool_name,
            arguments=dict(arguments),
            decision=decision,
            status=status,
            summary=summary,
            conversation_id=conversation_id,
            duration_ms=max(0, int(duration_ms)),
            timestamp=now,
        )
        self._memory_audit.insert(0, entry)
        return entry

    def list_audit_logs(self, limit: int = 50) -> list[ToolAuditEntry]:
        """Return most recent tool execution audit entries."""
        if self._db is not None:
            with self._db.session() as session:
                stmt = (
                    select(ToolAuditRecord)
                    .order_by(ToolAuditRecord.timestamp.desc(), ToolAuditRecord.id.desc())
                    .limit(max(1, limit))
                )
                records = session.scalars(stmt).all()
                return [self._to_entry(r) for r in records]
        return list(self._memory_audit[: max(1, limit)])

    @staticmethod
    def _to_entry(rec: ToolAuditRecord) -> ToolAuditEntry:
        try:
            args = json.loads(rec.arguments_json)
            if not isinstance(args, dict):
                args = {}
        except Exception:
            args = {}
        ts = rec.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        return ToolAuditEntry(
            id=rec.id,
            tool_name=rec.tool_name,
            arguments=args,
            decision=rec.decision,
            status=rec.status,
            summary=rec.summary,
            conversation_id=rec.conversation_id,
            duration_ms=rec.duration_ms,
            timestamp=ts.astimezone(UTC),
        )
