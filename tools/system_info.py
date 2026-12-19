"""Tool: get_system_info — on-demand local hardware and OS telemetry."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from core.permissions import PermissionLevel, PermissionManager
from monitoring.system_monitor import SystemMonitor
from tools.registry import BaseTool, ToolResult


class SystemInfoArgs(BaseModel):
    """No required arguments for reading current system telemetry."""


class SystemInfoTool(BaseTool):
    """Returns live CPU, RAM, disk, OS, processor, and local time information."""

    name = "get_system_info"
    description = (
        "Returns current local computer system information including CPU usage, RAM usage, "
        "disk usage, operating system, processor details, and current local date/time."
    )
    args_schema = SystemInfoArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, monitor: SystemMonitor | None = None) -> None:
        self._monitor = monitor or SystemMonitor()

    def execute(self, _args: BaseModel, _permissions: PermissionManager) -> ToolResult:
        snap = self._monitor.get_snapshot()
        now = datetime.now().astimezone()
        data = {
            "cpu_percent": round(snap.cpu_percent, 1),
            "cpu_cores": snap.cpu_cores,
            "ram_percent": round(snap.ram_percent, 1),
            "ram_used_gb": round(snap.ram_used_gb, 2),
            "ram_total_gb": round(snap.ram_total_gb, 2),
            "ram_available_gb": round(snap.ram_available_gb, 2),
            "disk_percent": round(snap.disk_percent, 1),
            "disk_used_gb": round(snap.disk_used_gb, 2),
            "disk_total_gb": round(snap.disk_total_gb, 2),
            "disk_free_gb": round(snap.disk_free_gb, 2),
            "operating_system": snap.os_name,
            "processor": snap.processor,
            "local_datetime": now.strftime("%Y-%m-%d %H:%M:%S %Z"),
        }
        summary = (
            f"CPU {data['cpu_percent']}% ({data['cpu_cores']} cores) · "
            f"RAM {data['ram_used_gb']}/{data['ram_total_gb']} GB ({data['ram_percent']}%) · "
            f"Disk {data['disk_used_gb']}/{data['disk_total_gb']} GB ({data['disk_percent']}%) · "
            f"{data['operating_system']}"
        )
        return ToolResult(tool_name=self.name, success=True, summary=summary, data=data)
