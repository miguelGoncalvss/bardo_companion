"""Tool: search_files — searches for files strictly inside user-authorized directories."""

from __future__ import annotations

import fnmatch
import os
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from core.permissions import PermissionLevel, PermissionManager
from tools.known_places import user_path
from tools.registry import BaseTool, ToolResult

MAX_SCANNED_ENTRIES = 15_000


class FileSearchArgs(BaseModel):
    """Validated arguments for searching files by name."""

    query: str = Field(
        ...,
        description="Filename substring or glob pattern to search for (e.g. 'report' or '*.pdf').",
    )
    directory: str | None = Field(
        default=None,
        description="Optional specific directory to search inside. Must be within user-authorized directories.",
    )
    max_results: int = Field(
        default=25,
        ge=1,
        le=100,
        description="Maximum number of matching files to return (1-100).",
    )
    case_sensitive: bool = Field(
        default=False,
        description="Whether filename matching is case-sensitive.",
    )

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Search query cannot be empty.")
        return cleaned


class FileSearchTool(BaseTool):
    """Searches filenames within user-authorized directories only (zero unrestricted FS access)."""

    name = "search_files"
    description = (
        "Searches for files by name (substring or glob pattern like '*.py') exclusively "
        "within directories authorized by the user."
    )
    args_schema = FileSearchArgs
    permission_level = PermissionLevel.FS_READ
    requires_confirmation = False

    def folder_needed(self, args: BaseModel) -> Path | None:
        directory = getattr(args, "directory", None)
        return user_path(directory) if directory else None

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, FileSearchArgs)

        if args.directory:
            target = user_path(args.directory)
            if not permissions.is_path_authorized(target):
                msg = (
                    f"Access denied: '{args.directory}' is outside the user's authorized directories."
                )
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    denied=True,
                    summary=msg,
                    error=msg,
                )
            resolved_target = target.resolve()
            if not resolved_target.exists() or not resolved_target.is_dir():
                msg = f"Directory not found: {resolved_target}"
                return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
            roots = [resolved_target]
        else:
            roots = [d for d in permissions.authorized_directories if d.exists() and d.is_dir()]
            if not roots:
                msg = "No authorized directories are configured for file search."
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    denied=True,
                    summary=msg,
                    error=msg,
                )

        use_glob = any(ch in args.query for ch in ("*", "?", "["))
        needle = args.query if args.case_sensitive else args.query.lower()

        matches: list[dict[str, object]] = []
        scanned = 0
        truncated = False

        for root in roots:
            for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
                # Skip noisy virtual/build directories for speed
                dirnames[:] = [
                    d
                    for d in dirnames
                    if d not in {".git", "__pycache__", "node_modules", ".venv", "venv"}
                ]
                for filename in filenames:
                    scanned += 1
                    if scanned > MAX_SCANNED_ENTRIES:
                        truncated = True
                        break
                    candidate_name = filename if args.case_sensitive else filename.lower()
                    matched = (
                        fnmatch.fnmatchcase(candidate_name, needle)
                        if use_glob
                        else needle in candidate_name
                    )
                    if matched:
                        full_path = Path(dirpath) / filename
                        if not permissions.is_path_authorized(full_path):
                            continue
                        try:
                            st = full_path.stat()
                            size_bytes = st.st_size
                            modified = datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat()
                        except OSError:
                            size_bytes = 0
                            modified = ""
                        matches.append(
                            {
                                "name": filename,
                                "path": str(full_path),
                                "size_bytes": size_bytes,
                                "modified_utc": modified,
                            }
                        )
                        if len(matches) >= args.max_results:
                            truncated = True
                            break
                if truncated:
                    break
            if truncated:
                break

        summary = (
            f"Found {len(matches)} file(s) matching '{args.query}' "
            f"(scanned {scanned} entries across {len(roots)} authorized folder(s))."
        )
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=summary,
            data={
                "query": args.query,
                "searched_directories": [str(r) for r in roots],
                "match_count": len(matches),
                "truncated": truncated,
                "matches": matches,
            },
        )
