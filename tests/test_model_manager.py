"""Unit tests for ModelManager."""

from __future__ import annotations

import httpx
import pytest

from ai.model_manager import ModelManager
from ai.ollama_client import OllamaClient


def _mock_client_with_models(names: list[str], online: bool = True) -> OllamaClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if not online:
            raise httpx.ConnectError("offline", request=request)
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.6.0"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n} for n in names]})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    return OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=transport),
    )


def test_default_model_is_qwen3_5_4b() -> None:
    client = _mock_client_with_models(["qwen3.5:4b"])
    manager = ModelManager(client=client)
    assert manager.active_model == "qwen3.5:4b"


def test_check_status_and_model_matching() -> None:
    client = _mock_client_with_models(["qwen3:4b", "llama3.2:latest"])
    manager = ModelManager(client=client)

    status = manager.check_status()
    assert status.available is True
    assert manager.is_model_installed("qwen3:4b") is True
    assert manager.is_model_installed("llama3.2") is True
    assert manager.is_model_installed("mistral:7b") is False


def test_offline_clears_cached_models() -> None:
    client = _mock_client_with_models([], online=False)
    manager = ModelManager(client=client)
    status = manager.check_status()
    assert status.available is False
    assert manager.installed_models == []
    assert manager.is_model_installed("qwen3:4b") is False


def test_set_active_model_rejects_empty_name() -> None:
    client = _mock_client_with_models(["qwen3:4b"])
    manager = ModelManager(client=client)
    with pytest.raises(ValueError):
        manager.set_active_model("   ")


def _show_client(thinking: dict | None, capabilities: list[str]) -> OllamaClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            body = {"capabilities": capabilities}
            if thinking is not None:
                body["thinking"] = thinking
            return httpx.Response(200, json=body)
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.0"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "m:1"}]})
        return httpx.Response(404)

    return OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler)),
    )


@pytest.mark.parametrize(
    ("thinking", "capabilities", "requested", "expected"),
    [
        # qwen3.5:4b style: reasoning can be toggled both ways
        ({"values": [False, True], "default": True}, ["completion", "thinking"], False, False),
        ({"values": [False, True], "default": True}, ["completion", "thinking"], True, True),
        # qwen3:4b (thinking-2507) style: always reasons, cannot be switched off
        ({"values": [True], "default": True}, ["completion", "thinking"], False, None),
        ({"values": [True], "default": True}, ["completion", "thinking"], True, True),
        # Non-reasoning model: never send the flag
        (None, ["completion"], True, None),
        # Older Ollama: capability listed without levels -> assume toggleable
        (None, ["completion", "thinking"], False, False),
    ],
)
def test_resolve_think_respects_model_levels(thinking, capabilities, requested, expected) -> None:
    manager = ModelManager(client=_show_client(thinking, capabilities), active_model="m:1")
    assert manager.resolve_think(requested) is None  # unknown until a health check reads it
    manager.check_status()
    assert manager.resolve_think(requested) is expected
