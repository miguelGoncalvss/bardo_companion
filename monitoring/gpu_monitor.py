"""GPU utilization sampling via NVIDIA NVML (package ``nvidia-ml-py``).

Ollama runs inference on the GPU when one is available, so GPU load is the meaningful
figure while a reply is generated. NVML is optional: without it (or without an NVIDIA
GPU) the sampler reports ``available = False`` and callers fall back to CPU.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

logger = logging.getLogger(__name__)

try:  # pragma: no cover - depends on the machine
    import pynvml as _nvml
except Exception:
    _nvml = None

_init_lock = threading.Lock()
_initialized = False


def _ensure_nvml() -> bool:
    """Initialise NVML once per process; returns False if it cannot be used."""
    global _initialized
    if _nvml is None:
        return False
    with _init_lock:
        if _initialized:
            return True
        try:
            _nvml.nvmlInit()
            _initialized = True
        except Exception as exc:
            logger.info("GPU monitoring unavailable (NVML init failed): %s", exc)
            return False
    return True


@dataclass(frozen=True)
class GpuSnapshot:
    name: str
    utilization_percent: float
    vram_used_mb: float
    vram_total_mb: float
    temperature_c: float | None

    @property
    def vram_percent(self) -> float:
        return self.vram_used_mb / self.vram_total_mb * 100 if self.vram_total_mb else 0.0


class GpuUsageSampler:
    """Samples NVIDIA GPU load (busiest device) and VRAM use, tracking average and peak."""

    def __init__(self) -> None:
        self._handles: list = []
        self.name: str = ""
        self.vram_total_mb: float | None = None
        if _ensure_nvml():
            try:
                count = _nvml.nvmlDeviceGetCount()
                self._handles = [_nvml.nvmlDeviceGetHandleByIndex(i) for i in range(count)]
                if self._handles:
                    raw_name = _nvml.nvmlDeviceGetName(self._handles[0])
                    self.name = raw_name.decode() if isinstance(raw_name, bytes) else str(raw_name)
                    self.vram_total_mb = sum(
                        _nvml.nvmlDeviceGetMemoryInfo(h).total for h in self._handles
                    ) / 2**20
            except Exception as exc:
                logger.info("Could not enumerate NVIDIA GPUs: %s", exc)
                self._handles = []
        self._samples: list[float] = []
        self._vram_peak_mb: float | None = None

    @property
    def available(self) -> bool:
        return bool(self._handles)

    def snapshot(self) -> GpuSnapshot | None:
        """Current utilization, VRAM and temperature (does not affect average/peak)."""
        if not self._handles:
            return None
        try:
            handle = self._handles[0]
            util = max(float(_nvml.nvmlDeviceGetUtilizationRates(h).gpu) for h in self._handles)
            used = sum(_nvml.nvmlDeviceGetMemoryInfo(h).used for h in self._handles) / 2**20
            try:
                temperature: float | None = float(_nvml.nvmlDeviceGetTemperature(handle, 0))  # 0 = GPU core
            except Exception:
                temperature = None
        except Exception as exc:
            logger.debug("GPU snapshot failed: %s", exc)
            return None
        return GpuSnapshot(self.name, util, used, self.vram_total_mb or 0.0, temperature)

    def reset(self) -> None:
        self._samples = []
        self._vram_peak_mb = None

    def sample(self) -> float | None:
        """Record and return the current GPU utilization % (None if unavailable)."""
        if not self._handles:
            return None
        try:
            util = max(float(_nvml.nvmlDeviceGetUtilizationRates(h).gpu) for h in self._handles)
            vram_mb = sum(_nvml.nvmlDeviceGetMemoryInfo(h).used for h in self._handles) / 2**20
        except Exception as exc:
            logger.debug("GPU sample failed: %s", exc)
            return None
        self._samples.append(util)
        self._vram_peak_mb = vram_mb if self._vram_peak_mb is None else max(self._vram_peak_mb, vram_mb)
        return util

    @property
    def average(self) -> float | None:
        return sum(self._samples) / len(self._samples) if self._samples else None

    @property
    def peak(self) -> float | None:
        return max(self._samples) if self._samples else None

    @property
    def vram_peak_mb(self) -> float | None:
        return self._vram_peak_mb
