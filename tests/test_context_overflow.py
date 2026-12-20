"""Big tool results must not push the prompt past the model's context window.

Regression: asking "o que tem na base de conhecimento?" with Pensar on made the model call
search_files, which returned 100 paths (~19k characters). That result alone was larger than
an 8k window, so Ollama answered 400 "the prompt is longer than the context length".
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from pydantic import BaseModel

from ai.model_manager import ModelManager
from ai.ollama_client import OllamaClient
from ai.schemas import ChatMessage, ChatOptions
from core.assistant import BardoAssistant
from core.context import ContextManager, JsonConversationRepository
from core.permissions import PermissionLevel, PermissionManager
from core.token_budget import TokenEstimator, select_window
from tools.registry import BaseTool, ToolRegistry, ToolResult

OVERFLOW = "the prompt is longer than the context length currently available to the model"


def _big_result(count: int = 100) -> ToolResult:
    files = [{"path": f"C:/Users/Miguel/Documents/livros/pasta {i}/arquivo número {i} çãõ.pdf"} for i in range(count)]
    return ToolResult(tool_name="search_files", success=True, summary=f"Found {count} files", data={"files": files})


def test_tool_result_is_shrunk_to_valid_json_and_says_what_was_left_out() -> None:
    result = _big_result()
    text = result.to_llm_json(max_chars=2000)
    assert len(text) <= 2000
    payload = json.loads(text)
    kept = len(payload["data"]["files"])
    assert 1 <= kept < 100
    assert payload["data"]["omitted"] == {"files": 100 - kept}
    assert payload["data"]["files"][0] == result.data["files"][0]  # best results stay
    assert len(result.data["files"]) == 100  # the original is not modified
    assert result.to_llm_json() == result.to_llm_json(max_chars=10**9)


def test_long_passages_are_clipped_when_dropping_items_is_not_enough() -> None:
    result = ToolResult(
        tool_name="search_knowledge", success=True, summary="1", data={"results": [{"passage": "a" * 9000}]}
    )
    payload = json.loads(result.to_llm_json(max_chars=1500))
    assert len(payload["data"]["results"][0]["passage"]) < 1000


def test_history_shortens_a_tool_result_that_does_not_fit() -> None:
    est = TokenEstimator(chars_per_token=3.0)
    user = ChatMessage(role="user", content="liste tudo")
    call = ChatMessage(role="assistant", content="")
    tool = ChatMessage(role="tool", tool_name="search_files", content=_big_result().to_llm_json())
    kept, dropped = select_window([user, call, tool], budget_tokens=1500, estimator=est)
    assert dropped == 0 and [m.role for m in kept] == ["user", "assistant", "tool"]
    assert sum(est.estimate_message(m) for m in kept) <= 1500
    assert json.loads(kept[2].content)["data"]["omitted"]["files"] > 0
    assert tool.content == _big_result().to_llm_json()  # the stored message is untouched


class _FakeSearchFiles(BaseTool):
    name = "search_files"
    description = "Finds files by name."
    permission_level = PermissionLevel.SAFE_READ

    class Args(BaseModel):
        query: str = ""

    args_schema = Args

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        return _big_result()


def _assistant(tmp_path: Path, handler) -> tuple[BardoAssistant, ContextManager]:
    client = OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler)),
    )
    registry = ToolRegistry(PermissionManager(db=None))
    registry.register(_FakeSearchFiles())
    context = ContextManager(repository=JsonConversationRepository(path=tmp_path / "c.json"))
    assistant = BardoAssistant(
        client=client,
        model_manager=ModelManager(client=client, active_model="qwen3.5:4b"),
        context_manager=context,
        tool_registry=registry,
    )
    return assistant, context


def _reply(text: str) -> httpx.Response:
    lines = [
        {"message": {"role": "assistant", "content": text}, "done": False},
        {"message": {"role": "assistant", "content": ""}, "done": True, "eval_count": 3},
    ]
    return httpx.Response(200, content=("\n".join(json.dumps(x) for x in lines) + "\n").encode())


def _tool_call() -> httpx.Response:
    line = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "search_files", "arguments": {}}}],
        },
        "done": True,
    }
    return httpx.Response(200, content=(json.dumps(line) + "\n").encode())


def _prompt_tokens(body: dict) -> int:
    """A pessimistic tokenizer (2.5 chars/token): worse than Bardo's estimate on purpose."""
    chars = sum(len(m.get("content", "")) for m in body["messages"]) + len(json.dumps(body.get("tools") or []))
    return int(chars / 2.5)


def test_big_search_result_fits_an_8k_window(tmp_path: Path) -> None:
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sizes.append(_prompt_tokens(body))
        if sizes[-1] > body["options"]["num_ctx"]:
            return httpx.Response(400, json={"error": OVERFLOW})
        return _tool_call() if len(sizes) == 1 else _reply("Achei estes arquivos.")

    assistant, _ = _assistant(tmp_path, handler)
    result = assistant.generate_reply("liste tudo da base", options=ChatOptions(num_ctx=8192, think=True))
    assert "Achei" in result.content
    assert all(size <= 8192 for size in sizes)


def test_a_rejected_prompt_is_resent_with_less_history(tmp_path: Path) -> None:
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sizes.append(_prompt_tokens(body))
        if len(sizes) == 1:  # Ollama counts more tokens than expected once
            return httpx.Response(400, json={"error": OVERFLOW})
        return _reply("Pronto.")

    assistant, context = _assistant(tmp_path, handler)
    for i in range(30):
        context.append_message(ChatMessage(role="user" if i % 2 == 0 else "assistant", content=f"m{i} " + "x" * 900))
    result = assistant.generate_reply("e agora?", options=ChatOptions(num_ctx=8192))
    assert result.content == "Pronto."
    assert len(sizes) == 2 and sizes[1] < sizes[0]


def test_retries_stop_when_even_the_smallest_prompt_is_refused(tmp_path: Path) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": OVERFLOW})

    assistant, _ = _assistant(tmp_path, handler)
    try:
        assistant.generate_reply("oi", options=ChatOptions(num_ctx=8192))
    except Exception as exc:  # the UI shows the error banner
        assert "context length" in str(exc)
    else:
        raise AssertionError("expected the overflow error to surface")
    assert calls == 3  # first try + 2 smaller retries


def test_list_knowledge_documents_tool(tmp_path: Path) -> None:
    from knowledge.knowledge_base import KnowledgeBase
    from memory.database import DatabaseManager
    from tools.knowledge_search import ListKnowledgeTool

    db = DatabaseManager(db_path=tmp_path / "k.db")
    kb = KnowledgeBase(db)
    tool = ListKnowledgeTool(kb)
    empty = tool.execute(tool.args_schema(), PermissionManager(db=None))
    assert not empty.success
    for name in ("zeta.md", "Alfa.txt"):
        (tmp_path / name).write_text("conteúdo de teste " * 20, encoding="utf-8")
        kb.index_file(tmp_path / name)
    listed = tool.execute(tool.args_schema(), PermissionManager(db=None))
    assert listed.success
    assert [d["name"] for d in listed.data["documents"]] == ["Alfa.txt", "zeta.md"]
    db.close()
