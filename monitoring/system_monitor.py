"""System awareness module using psutil (completely independent of the AI engine)."""

from __future__ import annotations

import logging
import os
import platform
from dataclasses import dataclass

import psutil

logger = logging.getLogger(__name__)

BYTES_PER_GB = 1024**3


@dataclass(frozen=True)
class SystemSnapshot:
    """Point-in-time snapshot of local machine hardware telemetry."""

    cpu_percent: float
    cpu_cores: int
    ram_percent: float
    ram_used_gb: float
    ram_total_gb: float
    ram_available_gb: float
    disk_percent: float
    disk_used_gb: float
    disk_total_gb: float
    disk_free_gb: float
    os_name: str
    processor: str


class SystemMonitor:
    """Reads live CPU, memory, disk, and OS telemetry via psutil."""

    def __init__(self, disk_path: str | None = None) -> None:
        if disk_path:
            self._disk_path = disk_path
        elif os.name == "nt":
            self._disk_path = os.environ.get("SYSTEMDRIVE", "C:") + "\\"
        else:
            self._disk_path = "/"

        # Prime psutil's non-blocking CPU percent counter so subsequent reads are meaningful.
        try:
            psutil.cpu_percent(interval=None)
        except Exception as exc:
            logger.debug("Could not prime cpu_percent: %s", exc)

        self._os_name = f"{platform.system()} {platform.release()}".strip()
        self._processor = platform.processor() or platform.machine() or "Unknown"
        self._cpu_cores = psutil.cpu_count(logical=True) or 1

    def get_snapshot(self) -> SystemSnapshot:
        """Collect current system metrics without blocking."""
        cpu_percent = float(psutil.cpu_percent(interval=None))
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage(self._disk_path)

        return SystemSnapshot(
            cpu_percent=cpu_percent,
            cpu_cores=self._cpu_cores,
            ram_percent=float(mem.percent),
            ram_used_gb=mem.used / BYTES_PER_GB,
            ram_total_gb=mem.total / BYTES_PER_GB,
            ram_available_gb=mem.available / BYTES_PER_GB,
            disk_percent=float(disk.percent),
            disk_used_gb=disk.used / BYTES_PER_GB,
            disk_total_gb=disk.total / BYTES_PER_GB,
            disk_free_gb=disk.free / BYTES_PER_GB,
            os_name=self._os_name,
            processor=self._processor,
        )


class CpuUsageSampler:
    """Independent system-wide CPU sampler (average and peak over a time window).

    Uses ``psutil.cpu_times()`` deltas instead of ``psutil.cpu_percent()`` so it does
    not disturb other callers of psutil's shared percent counter (e.g. the dashboard).
    """

    def __init__(self) -> None:
        self._last = self._read()
        self._samples: list[float] = []

    @staticmethod
    def _read() -> tuple[float, float] | None:
        try:
            times = psutil.cpu_times()
        except Exception as exc:  # pragma: no cover - platform specific
            logger.debug("Could not read cpu_times: %s", exc)
            return None
        idle = times.idle + getattr(times, "iowait", 0.0)
        return sum(times), idle

    def reset(self) -> None:
        self._last = self._read()
        self._samples = []

    def sample(self) -> float | None:
        """Record and return CPU % since the previous sample (None if not measurable)."""
        current = self._read()
        previous, self._last = self._last, current
        if current is None or previous is None:
            return None
        total_delta = current[0] - previous[0]
        if total_delta <= 0:
            return None
        busy = max(0.0, min(100.0, (1.0 - (current[1] - previous[1]) / total_delta) * 100.0))
        self._samples.append(busy)
        return busy

    @property
    def average(self) -> float | None:
        return sum(self._samples) / len(self._samples) if self._samples else None

    @property
    def peak(self) -> float | None:
        return max(self._samples) if self._samples else None
