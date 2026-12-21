"""Mocked unit tests for OllamaClient (no live Ollama server required)."""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from ai.ollama_client import (
    GenerationCancelledError,
    OllamaClient,
    OllamaConnectionError,
    OllamaModelError,
    OllamaTimeoutError,
)
from ai.schemas import ChatMessage, ChatOptions


def _make_mock_client(handler) -> OllamaClient:
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(base_url="http://localhost:11434", transport=transport)
    return OllamaClient(base_url="http://localhost:11434", http_client=http_client)


def test_check_health_online_returns_version_and_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.6.2"})
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "qwen3:4b",
                            "size": 2500000000,
                            "digest": "abc123",
                            "details": {
                                "family": "qwen3",
                                "parameter_size": "4B",
                                "quantization_level": "Q4_K_M",
                            },
                        }
                    ]
                },
            )
        return httpx.Response(404)

    client = _make_mock_client(handler)
    status = client.check_health()

    assert status.available is True
    assert status.version == "0.6.2"
    assert len(status.models) == 1
    assert status.models[0].name == "qwen3:4b"
    assert status.models[0].parameter_size == "4B"


def test_check_health_handles_unavailable_ollama_gracefully() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    client = _make_mock_client(handler)
    status = client.check_health()

    assert status.available is False
    assert status.models == []
    assert status.error is not None
    assert "localhost:11434" in status.error


def test_list_models_raises_connection_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    client = _make_mock_client(handler)
    with pytest.raises(OllamaConnectionError):
        client.list_models()


def test_list_models_raises_timeout_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    client = _make_mock_client(handler)
    with pytest.raises(OllamaTimeoutError):
        client.list_models()


def test_chat_stream_yields_incremental_chunks_and_thinking() -> None:
    captured_payload: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        nonlocal captured_payload
        captured_payload = json.loads(request.content.decode("utf-8"))
        lines = [
            json.dumps(
                {
                    "model": "qwen3:4b",
                    "message": {"role": "assistant", "content": "", "thinking": "Planning..."},
                    "done": False,
                }
            ),
            json.dumps({"model": "qwen3:4b", "message": {"role": "assistant", "content": "Olá, "}, "done": False}),
            json.dumps(
                {"model": "qwen3:4b", "message": {"role": "assistant", "content": "eu sou o Bardo!"}, "done": False}
            ),
            json.dumps(
                {
                    "model": "qwen3:4b",
                    "message": {"role": "assistant", "content": ""},
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 12,
                }
            ),
        ]
        body = ("\n".join(lines) + "\n").encode("utf-8")
        return httpx.Response(200, content=body)

    client = _make_mock_client(handler)
    chunks = list(
        client.chat_stream(
            messages=[ChatMessage(role="user", content="Quem é você?")],
            model="qwen3:4b",
            options=ChatOptions(temperature=0.6),
        )
    )

    assert captured_payload["stream"] is True
    assert captured_payload["model"] == "qwen3:4b"
    assert captured_payload["options"]["temperature"] == 0.6
    assert "".join(c.content for c in chunks) == "Olá, eu sou o Bardo!"
    assert "".join(c.thinking for c in chunks) == "Planning..."
    assert chunks[-1].done is True
    assert chunks[-1].eval_count == 12


def test_chat_stream_parses_structured_tool_calls() -> None:
    captured_payload: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_payload
        captured_payload = json.loads(request.content.decode("utf-8"))
        line = json.dumps(
            {
                "model": "qwen3:4b",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "get_system_info",
                                "arguments": {"detail": "summary"},
                            }
                        }
                    ],
                },
                "done": True,
            }
        )
        return httpx.Response(200, content=(line + "\n").encode("utf-8"))

    tools_schema = [
        {
            "type": "function",
            "function": {
                "name": "get_system_info",
                "description": "Returns CPU/RAM/Disk info",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]

    client = _make_mock_client(handler)
    chunks = list(
        client.chat_stream(
            messages=[ChatMessage(role="user", content="How is my CPU?")],
            model="qwen3:4b",
            tools=tools_schema,
        )
    )

    assert captured_payload["tools"] == tools_schema
    assert len(chunks) == 1
    assert len(chunks[0].tool_calls) == 1
    assert chunks[0].tool_calls[0].function.name == "get_system_info"
    assert chunks[0].tool_calls[0].function.arguments == {"detail": "summary"}


def test_chat_stream_missing_model_raises_model_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'qwen3:4b' not found"})

    client = _make_mock_client(handler)
    with pytest.raises(OllamaModelError, match="qwen3:4b"):
        list(
            client.chat_stream(
                messages=[ChatMessage(role="user", content="Hi")],
                model="qwen3:4b",
            )
        )


def test_chat_stream_respects_cancel_event() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        lines = [
            json.dumps({"message": {"role": "assistant", "content": "Part 1 "}, "done": False}),
            json.dumps({"message": {"role": "assistant", "content": "Part 2 "}, "done": False}),
            json.dumps({"message": {"role": "assistant", "content": "Part 3"}, "done": True}),
        ]
        return httpx.Response(200, content=("\n".join(lines) + "\n").encode("utf-8"))

    client = _make_mock_client(handler)
    cancel_event = threading.Event()
    received: list[str] = []

    with pytest.raises(GenerationCancelledError):
        for chunk in client.chat_stream(
            messages=[ChatMessage(role="user", content="Tell me a long story")],
            model="qwen3:4b",
            cancel_event=cancel_event,
        ):
            received.append(chunk.content)
            cancel_event.set()

    assert received == ["Part 1 "]


def test_non_ui_packages_have_no_pyside6_imports() -> None:
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    non_ui_dirs = ("ai", "core", "memory", "tools", "monitoring", "config", "localization")
    for pkg in non_ui_dirs:
        for py_file in (root / pkg).rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith("PySide6"), f"PySide6 import in {py_file}"
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    assert not module.startswith("PySide6"), f"PySide6 import in {py_file}"


@pytest.mark.parametrize("think", [False, True, None])
def test_chat_stream_sends_think_flag_at_top_level(think) -> None:
    import json as _json

    from ai.schemas import ChatMessage, ChatOptions

    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(_json.loads(request.content))
        line = _json.dumps({"message": {"role": "assistant", "content": "16"}, "done": True})
        return httpx.Response(200, content=(line + "\n").encode())

    client = OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler)),
    )
    list(
        client.chat_stream(
            messages=[ChatMessage(role="user", content="8+8?")],
            model="qwen3.5:4b",
            options=ChatOptions(temperature=0.5, think=think),
        )
    )
    body = seen[0]
    assert "think" not in body["options"]
    if think is None:
        assert "think" not in body
    else:
        assert body["think"] is think


def test_stop_works_while_ollama_is_silent() -> None:
    """While a model writes a whole file Ollama sends nothing, not even headers."""
    import socket
    import threading
    import time

    import pytest

    server = socket.create_server(("127.0.0.1", 0))
    closed = threading.Event()

    def mute() -> None:
        connection, _ = server.accept()
        with connection:
            connection.settimeout(10)
            try:
                while connection.recv(65536):
                    pass
            except TimeoutError:
                return
            except OSError:
                pass
            closed.set()  # the other side hung up: Ollama would stop generating

    threading.Thread(target=mute, daemon=True).start()
    client = OllamaClient(base_url=f"http://127.0.0.1:{server.getsockname()[1]}")
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    started = time.monotonic()
    with pytest.raises(GenerationCancelledError):
        list(client.chat_stream([ChatMessage(role="user", content="oi")], "m", cancel_event=stop, patience=60))
    assert time.monotonic() - started < 3
    assert closed.wait(5)
    client.close()
    server.close()
