"""First-run checks and model downloads through /api/pull."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from ai.ollama_client import OllamaClient, OllamaResponseError
from ai.schemas import HealthStatus, ModelInfo
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator


def _client(handler) -> OllamaClient:
    return OllamaClient(http_client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))


def test_pull_model_reports_progress() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content) == {"model": "nomic-embed-text", "stream": True}
        lines = [
            {"status": "pulling manifest"},
            {"status": "downloading", "completed": 50, "total": 200},
            {"status": "downloading", "completed": 200, "total": 200},
            {"status": "success"},
        ]
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())

    seen: list[tuple[str, int, int]] = []
    _client(handler).pull_model("nomic-embed-text", lambda *a: seen.append(a))
    assert seen[1] == ("downloading", 50, 200)
    assert seen[-1][0] == "success"


def test_pull_model_surfaces_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=json.dumps({"error": "model not found"}).encode())

    with pytest.raises(OllamaResponseError):
        _client(handler).pull_model("nao-existe")


def test_missing_requirements(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from interface.first_run import missing_requirements

    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    orch.update_health(HealthStatus(available=False, base_url="http://x"))
    assert missing_requirements(orch) == ["ollama"]

    models = [ModelInfo(name="qwen3.5:4b")]
    orch.model_manager._installed_models = models  # what a health check would have cached
    orch.update_health(HealthStatus(available=True, base_url="http://x", models=models))
    assert missing_requirements(orch) == ["nomic-embed-text"]

    models.append(ModelInfo(name="nomic-embed-text:latest"))
    assert missing_requirements(orch) == []
    orch.update_settings(first_run_done=True)
    assert SettingsStore(path=tmp_path / "s.json").load().first_run_done is True
    orch.shutdown()
