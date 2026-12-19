"""Automated tests for Bardo v0.3 modular tool engine, permissions, and security boundaries."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from ai.model_manager import ModelManager
from ai.ollama_client import OllamaClient
from core.assistant import BardoAssistant
from core.context import ContextManager, JsonConversationRepository
from core.permissions import PermissionManager, ToolConfirmationRequest, is_forbidden_executable
from memory.database import DatabaseManager
from tools.app_launcher import OpenApplicationTool
from tools.file_search import FileSearchTool
from tools.registry import ToolRegistry, create_default_tool_registry
from tools.storage_analyzer import StorageAnalyzerTool
from tools.system_info import SystemInfoTool


def test_forbidden_executables_are_always_blocked() -> None:
    for bad in ("cmd.exe", "powershell.exe", "pwsh", "bash", "/bin/sh", "notepad.exe; rm -rf /"):
        assert is_forbidden_executable(bad) is True

    perms = PermissionManager()
    with pytest.raises(ValueError):
        perms.add_allowed_application("shell", "powershell.exe")
    assert "shell" not in perms.allowed_applications


def test_system_info_tool_returns_structured_metrics_and_logs_audit(tmp_path: Path) -> None:
    db = DatabaseManager(db_path=tmp_path / "tools.db")
    perms = PermissionManager(db=db)
    registry = ToolRegistry(permissions=perms)
    registry.register(SystemInfoTool())

    result = registry.execute_tool("get_system_info", {})
    assert result.success is True
    assert "cpu_percent" in result.data
    assert "ram_total_gb" in result.data
    assert "disk_total_gb" in result.data
    assert "operating_system" in result.data
    assert "processor" in result.data

    logs = perms.list_audit_logs()
    assert len(logs) == 1
    assert logs[0].tool_name == "get_system_info"
    assert logs[0].status == "success"
    db.close()


def test_file_search_enforces_authorized_directories_and_blocks_traversal(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed"
    secret_dir = tmp_path / "secret"
    allowed_dir.mkdir()
    secret_dir.mkdir()
    (allowed_dir / "notes_2026.txt").write_text("hello", encoding="utf-8")
    (secret_dir / "secret_2026.txt").write_text("top secret", encoding="utf-8")

    db = DatabaseManager(db_path=tmp_path / "tools.db")
    perms = PermissionManager(db=db, authorized_directories=[str(allowed_dir)])
    registry = ToolRegistry(permissions=perms)
    registry.register(FileSearchTool())

    # Authorized search succeeds and never leaks secret_dir
    ok_res = registry.execute_tool("search_files", {"query": "2026"})
    assert ok_res.success is True
    assert ok_res.data["match_count"] == 1
    assert ok_res.data["matches"][0]["name"] == "notes_2026.txt"

    # Explicit unauthorized path or traversal is denied
    denied_res = registry.execute_tool(
        "search_files",
        {"query": "secret", "directory": str(allowed_dir / ".." / "secret")},
    )
    assert denied_res.success is False
    assert denied_res.denied is True
    db.close()


def test_open_application_requires_confirmation_and_allowlist(tmp_path: Path) -> None:
    fake_exe = tmp_path / "safe_app.exe"
    fake_exe.write_text("stub", encoding="utf-8")
    launched: list[list[str]] = []

    def fake_launcher(cmd: list[str]) -> int:
        launched.append(cmd)
        return 4242

    db = DatabaseManager(db_path=tmp_path / "tools.db")
    perms = PermissionManager(db=db, allowed_applications={"safeapp": str(fake_exe)})
    registry = ToolRegistry(permissions=perms)
    registry.register(OpenApplicationTool(launcher=fake_launcher))

    # Without confirmation callback -> denied
    no_cb = registry.execute_tool("open_application", {"app_name": "safeapp"})
    assert no_cb.success is False
    assert no_cb.denied is True
    assert launched == []

    # User declines -> denied
    declined = registry.execute_tool(
        "open_application",
        {"app_name": "safeapp"},
        confirmation_callback=lambda _req: False,
    )
    assert declined.success is False
    assert declined.denied is True
    assert launched == []

    # User approves non-allowlisted app -> blocked
    not_allowed = registry.execute_tool(
        "open_application",
        {"app_name": "unknown_app"},
        confirmation_callback=lambda _req: True,
    )
    assert not_allowed.success is False
    assert not_allowed.denied is True
    assert launched == []

    # User approves allowlisted app -> executes cleanly
    seen_requests: list[ToolConfirmationRequest] = []

    def approve(req: ToolConfirmationRequest) -> bool:
        seen_requests.append(req)
        return True

    approved = registry.execute_tool(
        "open_application",
        {"app_name": "safeapp"},
        confirmation_callback=approve,
    )
    assert approved.success is True
    assert approved.data["pid"] == 4242
    assert len(seen_requests) == 1
    assert launched == [[str(fake_exe)]]
    db.close()


def test_storage_analyzer_reports_largest_files_and_blocks_unauthorized(tmp_path: Path) -> None:
    allowed = tmp_path / "workspace"
    sub = allowed / "big_folder"
    sub.mkdir(parents=True)
    (sub / "large.bin").write_bytes(b"x" * 2048)
    (allowed / "small.txt").write_bytes(b"y" * 64)

    other = tmp_path / "outside"
    other.mkdir()

    db = DatabaseManager(db_path=tmp_path / "tools.db")
    perms = PermissionManager(db=db, authorized_directories=[str(allowed)])
    registry = ToolRegistry(permissions=perms)
    registry.register(StorageAnalyzerTool())

    res = registry.execute_tool("analyze_storage", {"directory": str(allowed), "top_n": 5})
    assert res.success is True
    assert res.data["files_scanned"] == 2
    assert res.data["largest_files"][0]["path"].endswith("large.bin")

    blocked = registry.execute_tool("analyze_storage", {"directory": str(other)})
    assert blocked.success is False
    assert blocked.denied is True
    db.close()


def test_assistant_executes_structured_tool_call_and_synthesizes_reply(tmp_path: Path) -> None:
    call_count = 0
    captured_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        payload = json.loads(request.content.decode("utf-8"))
        captured_payloads.append(payload)

        if call_count == 1:
            # First LLM turn requests get_system_info via structured tool_calls
            line = json.dumps(
                {
                    "model": "qwen3:4b",
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"function": {"name": "get_system_info", "arguments": {}}}
                        ],
                    },
                    "done": True,
                }
            )
            return httpx.Response(200, content=(line + "\n").encode("utf-8"))

        # Second LLM turn receives role="tool" output and responds naturally
        lines = [
            json.dumps(
                {
                    "model": "qwen3:4b",
                    "message": {"role": "assistant", "content": "Seu sistema foi verificado com sucesso!"},
                    "done": False,
                }
            ),
            json.dumps(
                {
                    "model": "qwen3:4b",
                    "message": {"role": "assistant", "content": ""},
                    "done": True,
                    "eval_count": 10,
                }
            ),
        ]
        return httpx.Response(200, content=("\n".join(lines) + "\n").encode("utf-8"))

    http_client = httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler))
    client = OllamaClient(base_url="http://localhost:11434", http_client=http_client)

    db = DatabaseManager(db_path=tmp_path / "tools.db")
    perms = PermissionManager(db=db, authorized_directories=[str(tmp_path)])
    registry = create_default_tool_registry(permissions=perms)
    context = ContextManager(repository=JsonConversationRepository(path=tmp_path / "c.json"))
    assistant = BardoAssistant(
        client=client,
        model_manager=ModelManager(client=client, active_model="qwen3:4b"),
        context_manager=context,
        tool_registry=registry,
    )

    started_tools: list[str] = []
    result = assistant.generate_reply(
        "Como está o uso da minha CPU e RAM agora?",
        on_tool_start=lambda name, _args: started_tools.append(name),
    )

    assert call_count == 2
    assert started_tools == ["get_system_info"]
    assert len(result.tool_results) == 1
    assert result.tool_results[0].success is True
    assert "verificado com sucesso" in result.content

    # Second Ollama request must include the role="tool" structured result
    second_messages = captured_payloads[1]["messages"]
    tool_msgs = [m for m in second_messages if m["role"] == "tool"]
    assert len(tool_msgs) == 1
    assert "cpu_percent" in tool_msgs[0]["content"]
    db.close()
