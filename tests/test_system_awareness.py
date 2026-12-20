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
        cpu_percent=10,
        cpu_cores=8,
        ram_percent=ram,
        ram_used_gb=1,
        ram_total_gb=2,
        ram_available_gb=1,
        disk_percent=disk,
        disk_used_gb=1,
        disk_total_gb=2,
        disk_free_gb=1,
        os_name="Test",
        processor="cpu",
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


def test_gpu_competitor_names() -> None:
    from monitoring.gpu_monitor import _friendly_name

    anything = r"C:\Users\u\AppData\Roaming\anythingllm-desktop\storage\engines\llamacpp\cuda\llama-server.exe"
    assert _friendly_name("llama-server.exe", anything) == "AnythingLLM"
    assert _friendly_name("LM Studio.exe", r"C:\Program Files\LM Studio\LM Studio.exe") == "LM Studio"
    ollama = r"C:\Users\u\AppData\Local\Programs\Ollama\lib\ollama\llama-server.exe"
    assert _friendly_name("llama-server.exe", ollama) is None  # Bardo's own engine
    assert _friendly_name("chrome.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe") is None


def test_gpu_sharing_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface import main_window as mw
    from monitoring.gpu_monitor import GpuSnapshot
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    window = mw.MainWindow(orch)
    gpu = GpuSnapshot("RTX", 40, vram_used_mb=3500, vram_total_mb=4096, temperature_c=50)

    monkeypatch.setattr(mw, "gpu_competitors", lambda: ["AnythingLLM"])
    assert "AnythingLLM" in (window._gpu_sharing_message(gpu) or "")

    monkeypatch.setattr(mw, "gpu_competitors", lambda: [])
    orch.model_manager._gpu_fraction = 0.52
    orch.model_manager._vram_bytes = 1700 * 2**20  # Ollama holds 1.7 GB → others ~1.8 GB
    assert "52%" in (window._gpu_sharing_message(gpu) or "")
    orch.model_manager._gpu_fraction = 1.0  # model fits: nothing to warn about
    assert window._gpu_sharing_message(gpu) is None
    window.close()
