"""Tests for the optional NVML-backed GPU sampler (uses a fake NVML module)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from monitoring import gpu_monitor


class _FakeNvml:
    def __init__(self, utils: list[int], used_mb: list[int], total_mb: int = 4096) -> None:
        self._utils = iter(utils)
        self._used = iter(used_mb)
        self._total = total_mb * 2**20

    def nvmlInit(self) -> None: ...
    def nvmlDeviceGetCount(self) -> int:
        return 1

    def nvmlDeviceGetHandleByIndex(self, i: int) -> int:
        return i

    def nvmlDeviceGetName(self, _h: int) -> bytes:
        return b"Fake RTX"

    def nvmlDeviceGetUtilizationRates(self, _h: int) -> SimpleNamespace:
        return SimpleNamespace(gpu=next(self._utils))

    def nvmlDeviceGetMemoryInfo(self, _h: int) -> SimpleNamespace:
        used = next(self._used, 0) * 2**20
        return SimpleNamespace(used=used, total=self._total)


def _install(monkeypatch: pytest.MonkeyPatch, fake) -> None:
    monkeypatch.setattr(gpu_monitor, "_nvml", fake)
    monkeypatch.setattr(gpu_monitor, "_initialized", False)


def test_gpu_sampler_tracks_average_peak_and_vram(monkeypatch: pytest.MonkeyPatch) -> None:
    # First memory read happens at construction (total), then one per sample.
    _install(monkeypatch, _FakeNvml(utils=[40, 90, 80], used_mb=[0, 1000, 3000, 2000]))
    sampler = gpu_monitor.GpuUsageSampler()

    assert sampler.available
    assert sampler.name == "Fake RTX"
    assert sampler.vram_total_mb == pytest.approx(4096)
    assert [sampler.sample() for _ in range(3)] == [40, 90, 80]
    assert sampler.average == pytest.approx(70)
    assert sampler.peak == 90
    assert sampler.vram_peak_mb == pytest.approx(3000)

    sampler.reset()
    assert sampler.average is None and sampler.peak is None and sampler.vram_peak_mb is None


def test_gpu_sampler_without_nvml_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, None)
    sampler = gpu_monitor.GpuUsageSampler()
    assert not sampler.available
    assert sampler.sample() is None
    assert sampler.average is None
