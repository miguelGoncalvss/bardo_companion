"""Tool: list_processes — read-only view of the processes using the most CPU or memory."""

from __future__ import annotations

import time
from typing import Literal

import psutil
from pydantic import BaseModel, Field

from core.permissions import PermissionLevel, PermissionManager
from tools.registry import BaseTool, ToolResult

BYTES_PER_MB = 1024 * 1024


class ProcessListArgs(BaseModel):
    sort_by: Literal["cpu", "memory"] = Field(default="cpu", description="Rank by 'cpu' or 'memory'.")
    limit: int = Field(default=10, ge=1, le=25, description="How many processes to return (1-25).")


class ProcessListTool(BaseTool):
    """Answers "why is my PC slow?" without being able to touch any process."""

    name = "list_processes"
    description = (
        "Lists the running processes using the most CPU or memory (name, PID, CPU %, memory MB). "
        "Read-only: it cannot stop or change processes."
    )
    args_schema = ProcessListArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    SAMPLE_SECONDS = 0.5

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, ProcessListArgs)
        processes = list(psutil.process_iter(["pid", "name", "memory_info"]))
        # cpu_percent needs two readings; prime them, wait briefly, then read.
        for proc in processes:
            try:
                proc.cpu_percent(None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        time.sleep(self.SAMPLE_SECONDS)
        cores = psutil.cpu_count(logical=True) or 1
        rows: list[dict[str, object]] = []
        for proc in processes:
            try:
                cpu = proc.cpu_percent(None) / cores
                memory = proc.info["memory_info"].rss / BYTES_PER_MB if proc.info.get("memory_info") else 0.0
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            name = proc.info.get("name") or "?"
            if name.lower() in ("system idle process", "idle"):
                continue
            rows.append(
                {"name": name, "pid": proc.info["pid"], "cpu_percent": round(cpu, 1), "memory_mb": round(memory, 1)}
            )
        key = "cpu_percent" if args.sort_by == "cpu" else "memory_mb"
        rows.sort(key=lambda r: r[key], reverse=True)  # type: ignore[arg-type,return-value]
        top = rows[: args.limit]
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Top {len(top)} of {len(rows)} processes by {args.sort_by}.",
            data={"sort_by": args.sort_by, "processes": top},
        )
