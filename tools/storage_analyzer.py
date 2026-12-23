"""Tool: analyze_storage — analyzes disk utilization and identifies large files & directories."""

from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path

import psutil
from pydantic import BaseModel, Field

from core.permissions import PermissionLevel, PermissionManager
from tools.known_places import user_path
from tools.registry import BaseTool, ToolResult

BYTES_PER_MB = 1024**2
BYTES_PER_GB = 1024**3
MAX_FILES_SCANNED = 20_000


class AnalyzeStorageArgs(BaseModel):
    """Validated arguments for storage usage analysis inside authorized directories."""

    directory: str | None = Field(
        default=None,
        description=(
            "Authorized directory to analyze. Defaults to the first authorized directory if omitted."
        ),
    )
    top_n: int = Field(
        default=10,
        ge=1,
        le=30,
        description="Number of largest files and largest subdirectories to report (1-30).",
    )
    max_depth: int = Field(
        default=3,
        ge=1,
        le=6,
        description="Maximum subdirectory depth to inspect (1-6).",
    )


class StorageAnalyzerTool(BaseTool):
    """Analyzes partition capacity and identifies largest folders and files in authorized paths."""

    name = "analyze_storage"
    description = (
        "Analyzes disk usage for a user-authorized directory and identifies the largest "
        "subdirectories and largest files."
    )
    args_schema = AnalyzeStorageArgs
    permission_level = PermissionLevel.FS_READ
    requires_confirmation = False

    def folder_needed(self, args: BaseModel) -> Path | None:
        directory = getattr(args, "directory", None)
        return user_path(directory) if directory else None

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, AnalyzeStorageArgs)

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
            root = target.resolve()
        else:
            valid = [d for d in permissions.authorized_directories if d.exists() and d.is_dir()]
            if not valid:
                msg = "No authorized directories are configured for storage analysis."
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    denied=True,
                    summary=msg,
                    error=msg,
                )
            root = valid[0]

        if not root.exists() or not root.is_dir():
            msg = f"Directory not found: {root}"
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)

        disk = psutil.disk_usage(str(root))
        subdir_sizes: dict[str, int] = defaultdict(int)
        largest_files: list[tuple[int, str]] = []
        total_scanned_bytes = 0
        files_scanned = 0
        truncated = False
        root_depth = len(root.parts)

        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            current = Path(dirpath)
            depth = len(current.parts) - root_depth
            if depth >= args.max_depth:
                dirnames[:] = []

            try:
                rel_parts = current.relative_to(root).parts
            except ValueError:
                continue

            top_bucket = str(root / rel_parts[0]) if rel_parts else str(root)

            for filename in filenames:
                files_scanned += 1
                if files_scanned > MAX_FILES_SCANNED:
                    truncated = True
                    break
                fpath = current / filename
                try:
                    size = fpath.stat().st_size
                except OSError:
                    continue
                total_scanned_bytes += size
                subdir_sizes[top_bucket] += size
                largest_files.append((size, str(fpath)))

            if truncated:
                break

        largest_files.sort(key=lambda pair: pair[0], reverse=True)
        top_files = [
            {
                "path": path,
                "size_mb": round(size / BYTES_PER_MB, 2),
                "size_bytes": size,
            }
            for size, path in largest_files[: args.top_n]
        ]

        sorted_dirs = sorted(subdir_sizes.items(), key=lambda pair: pair[1], reverse=True)
        top_dirs = [
            {
                "path": path,
                "size_mb": round(size / BYTES_PER_MB, 2),
                "size_bytes": size,
            }
            for path, size in sorted_dirs[: args.top_n]
        ]

        summary = (
            f"Analyzed {root} ({files_scanned} files, {round(total_scanned_bytes / BYTES_PER_MB, 1)} MB scanned) · "
            f"Partition {round(disk.used / BYTES_PER_GB, 1)}/{round(disk.total / BYTES_PER_GB, 1)} GB "
            f"({disk.percent}%)."
        )
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=summary,
            data={
                "analyzed_directory": str(root),
                "files_scanned": files_scanned,
                "scanned_size_mb": round(total_scanned_bytes / BYTES_PER_MB, 2),
                "truncated": truncated,
                "partition": {
                    "percent_used": round(float(disk.percent), 1),
                    "used_gb": round(disk.used / BYTES_PER_GB, 2),
                    "free_gb": round(disk.free / BYTES_PER_GB, 2),
                    "total_gb": round(disk.total / BYTES_PER_GB, 2),
                },
                "largest_directories": top_dirs,
                "largest_files": top_files,
            },
        )
