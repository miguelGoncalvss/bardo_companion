"""Unit tests for BardoAssistant, ContextManager, PromptBuilder, and BardoOrchestrator."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from ai.model_manager import ModelManager
from ai.ollama_client import OllamaClient
from ai.prompts import PromptBuilder
from ai.schemas import ChatMessage, StreamChunk
from config.settings import AppSettings, SettingsStore
from core.assistant import BardoAssistant
from core.context import ContextManager, JsonConversationRepository
from core.orchestrator import BardoOrchestrator
from core.states import BardoState


def _make_streaming_client(chunks: list[str]) -> tuple[OllamaClient, list[dict]]:
    requests_seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/chat":
            requests_seen.append(json.loads(request.content.decode("utf-8")))
            lines = [
                json.dumps({"model": "qwen3:4b", "message": {"role": "assistant", "content": text}, "done": False})
                for text in chunks
            ]
            lines.append(
                json.dumps({"model": "qwen3:4b", "message": {"role": "assistant", "content": ""}, "done": True})
            )
            return httpx.Response(200, content=("\n".join(lines) + "\n").encode("utf-8"))
        return httpx.Response(404)

    http_client = httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler))
    return OllamaClient(base_url="http://localhost:11434", http_client=http_client), requests_seen


def test_assistant_streams_reply_and_persists_history(tmp_path: Path) -> None:
    client, requests_seen = _make_streaming_client(["Oi! ", "Tudo certo ", "por aqui."])
    repo = JsonConversationRepository(path=tmp_path / "conversations.json")
    context = ContextManager(repository=repo)
    manager = ModelManager(client=client, active_model="qwen3:4b")
    assistant = BardoAssistant(client=client, model_manager=manager, context_manager=context)

    streamed: list[str] = []
    result = assistant.generate_reply(
        "Olá Bardo!",
        on_chunk=lambda chunk: streamed.append(chunk.content) if chunk.content else None,
    )

    assert result.cancelled is False
    assert result.content == "Oi! Tudo certo por aqui."
    assert streamed == ["Oi! ", "Tudo certo ", "por aqui."]

    # Verify system prompt was injected and user message sent
    sent_messages = requests_seen[0]["messages"]
    assert sent_messages[0]["role"] == "system"
    assert "Bardo" in sent_messages[0]["content"]
    assert sent_messages[1] == {"role": "user", "content": "Olá Bardo!"}

    # Verify conversation persisted to disk and can be reloaded
    reloaded = ContextManager(repository=repo)
    assert len(reloaded.active_conversation.messages) == 2
    assert reloaded.active_conversation.messages[0].content == "Olá Bardo!"
    assert reloaded.active_conversation.messages[1].content == "Oi! Tudo certo por aqui."


def test_assistant_stop_generation_mid_stream(tmp_path: Path) -> None:
    client, _ = _make_streaming_client(["Chunk 1 ", "Chunk 2 ", "Chunk 3"])
    context = ContextManager(repository=JsonConversationRepository(path=tmp_path / "c.json"))
    manager = ModelManager(client=client, active_model="qwen3:4b")
    assistant = BardoAssistant(client=client, model_manager=manager, context_manager=context)

    def on_chunk(chunk: StreamChunk) -> None:
        if chunk.content == "Chunk 1 ":
            assistant.stop_generation()

    result = assistant.generate_reply("Escreva um texto longo", on_chunk=on_chunk)

    assert result.cancelled is True
    assert result.content == "Chunk 1 "
    assert assistant.is_generating is False
    assert context.active_conversation.messages[-1].role == "assistant"
    assert context.active_conversation.messages[-1].content == "Chunk 1 "


def test_context_manager_windowing_and_multi_conversation(tmp_path: Path) -> None:
    repo = JsonConversationRepository(path=tmp_path / "history.json")
    ctx = ContextManager(repository=repo, max_context_messages=4)

    for i in range(6):
        ctx.append_message(ChatMessage(role="user", content=f"msg-{i}"))

    model_msgs = ctx.build_model_messages("SYSTEM")
    assert len(model_msgs) == 5  # 1 system + 4 most recent messages
    assert model_msgs[0].role == "system"
    assert [m.content for m in model_msgs[1:]] == ["msg-2", "msg-3", "msg-4", "msg-5"]

    first_id = ctx.active_conversation.id
    second = ctx.create_conversation()
    assert ctx.active_conversation.id == second.id

    ctx.select_conversation(first_id)
    assert ctx.active_conversation.id == first_id

    ctx.delete_conversation(first_id)
    assert ctx.active_conversation.id == second.id


def test_orchestrator_applies_settings_and_emits_state(tmp_path: Path) -> None:
    client, _ = _make_streaming_client(["ok"])
    settings_store = SettingsStore(path=tmp_path / "settings.json")
    conv_repo = JsonConversationRepository(path=tmp_path / "convs.json")
    orchestrator = BardoOrchestrator(
        settings_store=settings_store,
        conversation_repo=conv_repo,
        client=client,
        db_path=tmp_path / "bardo_test.db",
    )

    observed_states: list[BardoState] = []
    orchestrator.subscribe_state(observed_states.append)
    orchestrator.set_state(BardoState.THINKING)
    orchestrator.set_state(BardoState.SUCCESS)
    assert observed_states == [BardoState.THINKING, BardoState.SUCCESS]

    updated = AppSettings(
        language="en_US",
        ollama_base_url="http://127.0.0.1:11434",
        default_model="qwen3:8b",
        temperature=0.5,
        max_context_messages=20,
    )
    orchestrator.apply_settings(updated)

    assert orchestrator.i18n.language == "en_US"
    assert orchestrator.model_manager.active_model == "qwen3:8b"
    assert orchestrator.client.base_url == "http://127.0.0.1:11434"
    assert settings_store.load().language == "en_US"


def test_prompt_builder_includes_identity_and_safety_rules() -> None:
    prompt = PromptBuilder().build_system_prompt()
    assert "Bardo" in prompt
    assert "Never fabricate execution results" in prompt
    assert "same language" in prompt


def test_assistant_reports_generation_stats_from_ollama_counters(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        lines = [
            json.dumps({"model": "qwen3:4b", "message": {"role": "assistant", "content": t}, "done": False})
            for t in ["Olá", " mundo"]
        ]
        lines.append(
            json.dumps(
                {
                    "model": "qwen3:4b",
                    "message": {"role": "assistant", "content": ""},
                    "done": True,
                    "eval_count": 120,
                    "eval_duration": 3_000_000_000,
                    "prompt_eval_count": 45,
                }
            )
        )
        return httpx.Response(200, content=("\n".join(lines) + "\n").encode("utf-8"))

    http_client = httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler))
    client = OllamaClient(base_url="http://localhost:11434", http_client=http_client)
    context = ContextManager(repository=JsonConversationRepository(path=tmp_path / "c.json"))
    assistant = BardoAssistant(
        client=client,
        model_manager=ModelManager(client=client, active_model="qwen3:4b"),
        context_manager=context,
    )

    result = assistant.generate_reply("Oi")

    stats = result.stats
    assert stats is not None
    assert stats.output_tokens == 120
    assert stats.prompt_tokens == 45
    assert stats.tokens_per_second == pytest.approx(40.0)
    assert stats.first_token_seconds is not None and stats.first_token_seconds >= 0
    assert stats.total_seconds >= stats.first_token_seconds
    # Stats travel with the stored reply but never reach Ollama's payload.
    stored = context.active_conversation.messages[-1]
    assert stored.stats is stats
    assert "stats" not in stored.to_ollama_payload()


def test_assistant_stats_fall_back_to_chunk_count(tmp_path: Path) -> None:
    client, _ = _make_streaming_client(["a", "b", "c"])
    context = ContextManager(repository=JsonConversationRepository(path=tmp_path / "c.json"))
    assistant = BardoAssistant(
        client=client,
        model_manager=ModelManager(client=client, active_model="qwen3:4b"),
        context_manager=context,
    )
    result = assistant.generate_reply("Oi")
    assert result.stats is not None
    assert result.stats.output_tokens == 3
    assert result.stats.prompt_tokens is None


def test_personality_presets_and_custom_instructions_shape_the_prompt() -> None:
    from ai.prompts import PERSONALITY_PRESETS, PersonalityProfile

    technical = PromptBuilder(PersonalityProfile.from_preset("technical", "Me chame de Miguel.")).build_system_prompt()
    assert "Precise, concise and technical." in technical
    assert "slightly sarcastic" not in technical.lower()
    assert "Me chame de Miguel." in technical
    assert "search_knowledge" in technical  # shared behaviour survives every preset
    unknown = PromptBuilder(PersonalityProfile.from_preset("does-not-exist")).build_system_prompt()
    assert PERSONALITY_PRESETS["balanced"][0] in unknown
