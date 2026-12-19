"""Unit tests for the independent psutil system monitoring module."""

from __future__ import annotations

from monitoring.system_monitor import SystemMonitor, SystemSnapshot


def test_system_monitor_returns_valid_snapshot() -> None:
    monitor = SystemMonitor()
    snapshot = monitor.get_snapshot()

    assert isinstance(snapshot, SystemSnapshot)
    assert 0.0 <= snapshot.cpu_percent <= 100.0
    assert snapshot.cpu_cores >= 1
    assert 0.0 <= snapshot.ram_percent <= 100.0
    assert snapshot.ram_total_gb > 0.0
    assert snapshot.disk_total_gb > 0.0
    assert bool(snapshot.os_name)


def test_cpu_usage_sampler_tracks_average_and_peak() -> None:
    from monitoring.system_monitor import CpuUsageSampler

    sampler = CpuUsageSampler()
    sum(i * i for i in range(300_000))  # burn a little CPU so the delta is non-zero
    first = sampler.sample()
    sum(i * i for i in range(300_000))
    second = sampler.sample()
    readings = [r for r in (first, second) if r is not None]
    assert all(0.0 <= r <= 100.0 for r in readings)
    if readings:
        assert sampler.peak == max(readings)
        assert sampler.average is not None
    sampler.reset()
    assert sampler.average is None and sampler.peak is None
