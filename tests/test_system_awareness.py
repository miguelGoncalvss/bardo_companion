"""v0.4: persistent activity history, resource alerts and GPU snapshots."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.events import ActivityLog
from core.states import BardoState
from memory.activity_store import SQLiteActivityStore
from memory.database import DatabaseManager
from monitoring import gpu_monitor
from monitoring.alerts import SystemAlerts
from monitoring.system_monitor import SystemSnapshot
from tests.test_gpu_monitor import _FakeNvml, _install


def _snapshot(disk: float, ram: float) -> SystemSnapshot:
    return SystemSnapshot(
        cpu_percent=10, cpu_cores=8, ram_percent=ram, ram_used_gb=1, ram_total_gb=2, ram_available_gb=1,
        disk_percent=disk, disk_used_gb=1, disk_total_gb=2, disk_free_gb=1, os_name="Test", processor="cpu",
    )


def test_activity_history_survives_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "a.db"
    first = ActivityLog()
    first.attach_store(SQLiteActivityStore(DatabaseManager(db_path=db_file)))
    first.record("home.activity.chat_completed", BardoState.SUCCESS)
    first.record("home.activity.memory_saved", BardoState.SUCCESS, text="gato")

    second = ActivityLog()
    second.attach_store(SQLiteActivityStore(DatabaseManager(db_path=db_file)))
    keys = [e.message_key for e in second.entries]
    assert keys[:2] == ["home.activity.memory_saved", "home.activity.chat_completed"]
    assert second.entries[0].params == {"text": "gato"}
    assert second.entries[0].state == BardoState.SUCCESS


def test_activity_store_prunes_old_rows(tmp_path: Path) -> None:
    store = SQLiteActivityStore(DatabaseManager(db_path=tmp_path / "a.db"), max_rows=5)
    log = ActivityLog()
    log.attach_store(store)
    for i in range(12):
        log.record("home.activity.chat_completed", BardoState.SUCCESS, n=i)
    assert len(store.load_recent(100)) == 5


def test_ram_alert_needs_persistence_and_clears_with_hysteresis() -> None:
    alerts = SystemAlerts(ram_threshold=90, sustain=3, hysteresis=3)
    assert alerts.evaluate(_snapshot(50, 95)) == []  # one spike is not enough
    alerts.evaluate(_snapshot(50, 95))
    active = alerts.evaluate(_snapshot(50, 96))
    assert [a.key for a in active] == ["ram"]
    assert [a.key for a in alerts.newly_raised] == ["ram"]
    assert [a.key for a in alerts.evaluate(_snapshot(50, 88))] == ["ram"]  # within hysteresis
    assert alerts.newly_raised == []
    assert alerts.evaluate(_snapshot(50, 80)) == []


def test_disk_alert_is_immediate() -> None:
    alerts = SystemAlerts(disk_threshold=90)
    assert [a.key for a in alerts.evaluate(_snapshot(93, 40))] == ["disk"]


def test_gpu_snapshot_reports_vram_and_temperature(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeNvml(utils=[55], used_mb=[0, 2048])
    fake.nvmlDeviceGetTemperature = lambda _h, _sensor: 61  # type: ignore[attr-defined]
    _install(monkeypatch, fake)
    snap = gpu_monitor.GpuUsageSampler().snapshot()
    assert snap is not None
    assert snap.utilization_percent == 55
    assert snap.vram_used_mb == pytest.approx(2048)
    assert snap.vram_percent == pytest.approx(50)
    assert snap.temperature_c == 61
