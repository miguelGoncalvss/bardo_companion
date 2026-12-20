"""Token-aware context window, estimator calibration and rolling summaries."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from ai.model_manager import ModelManager
from ai.ollama_client import OllamaClient
from ai.schemas import ChatMessage, ChatOptions
from core.assistant import BardoAssistant
from core.context import ContextManager, JsonConversationRepository
from core.token_budget import TokenEstimator, select_window


def _msg(role: str, chars: int) -> ChatMessage:
    return ChatMessage(role=role, content="x" * chars)


def test_select_window_keeps_newest_messages_within_budget() -> None:
    est = TokenEstimator(chars_per_token=4.0)
    messages = [_msg("user", 400), _msg("assistant", 400), _msg("user", 400), _msg("assistant", 400)]
    kept, dropped = select_window(messages, budget_tokens=220, estimator=est)
    # Each message costs 101 + 4 overhead = 105 tokens → two fit in 220.
    assert kept == messages[-2:]
    assert dropped == 2


def test_select_window_always_keeps_latest_and_never_starts_with_tool_result() -> None:
    est = TokenEstimator(chars_per_token=4.0)
    huge_last = _msg("user", 10_000)
    assert select_window([_msg("user", 10), huge_last], budget_tokens=50, estimator=est)[0] == [huge_last]

    call = ChatMessage(role="assistant", content="")
    tool = ChatMessage(role="tool", content="y" * 40, tool_name="get_system_info")
    final = ChatMessage(role="assistant", content="z" * 40)
    kept, _ = select_window([_msg("user", 4000), call, tool, final], budget_tokens=40, estimator=est)
    assert kept[0].role != "tool"


def test_estimator_calibrates_but_ignores_implausible_samples() -> None:
    est = TokenEstimator(chars_per_token=3.6)
    est.calibrate(sent_chars=4000, prompt_tokens=1000)  # 4.0 chars/token, plausible
    assert 3.6 < est.chars_per_token < 4.0
    before = est.chars_per_token
    est.calibrate(sent_chars=4000, prompt_tokens=50)  # 80 chars/token: KV-cache hit, ignore
    assert est.chars_per_token == before


def test_build_model_messages_injects_summary_only_when_messages_were_dropped(tmp_path: Path) -> None:
    context = ContextManager(repository=JsonConversationRepository(path=tmp_path / "c.json"))
    for i in range(6):
        context.append_message(ChatMessage(role="user" if i % 2 == 0 else "assistant", content="m" * 2000))
    context.set_summary(context.active_conversation.id, "- falamos de Python", upto=2)

    full = context.build_model_messages("SYS", token_budget=100_000)
    assert context.last_dropped == 0
    assert "falamos de Python" not in full[0].content

    tight = context.build_model_messages("SYS", token_budget=1500, estimator=TokenEstimator(4.0))
    assert context.last_dropped > 0
    assert "falamos de Python" in tight[0].content
    assert len(tight) - 1 < 6


def test_summarize_if_needed_calls_model_and_stores_summary(tmp_path: Path) -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "- resumo novo"}, "done": True})

    client = OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler)),
    )
    context = ContextManager(repository=JsonConversationRepository(path=tmp_path / "c.json"))
    for i in range(10):
        context.append_message(
            ChatMessage(role="user" if i % 2 == 0 else "assistant", content=f"msg {i} " + "a" * 1500)
        )
    assistant = BardoAssistant(client=client, model_manager=ModelManager(client=client), context_manager=context)

    context.build_model_messages("SYS", token_budget=1200, estimator=TokenEstimator(4.0))
    dropped = context.last_dropped
    assert context.needs_summary()

    assert assistant.summarize_if_needed(ChatOptions(temperature=0.2, think=False)) is True
    conv = context.active_conversation
    assert conv.summary == "- resumo novo"
    assert 0 < conv.summary_upto <= dropped
    assert seen[0]["stream"] is False and seen[0]["think"] is False
    assert "msg 0" in seen[0]["messages"][1]["content"]  # oldest first, never skipped
    # Repeated runs keep folding until fewer than the minimum batch (4) is left.
    for _ in range(20):
        if not assistant.summarize_if_needed(ChatOptions(temperature=0.2, think=False)):
            break
    assert 0 <= dropped - conv.summary_upto < 4
