"""Comprehensive tests for Bardo v0.2 SQLite memory engine (short-term & long-term)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from ai.model_manager import ModelManager
from ai.ollama_client import OllamaClient
from ai.schemas import ChatMessage, ToolCall, ToolFunctionCall
from config.settings import AppSettings, resolve_database_path
from core.assistant import BardoAssistant
from core.context import Conversation, JsonConversationRepository
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager
from memory.long_term import LongTermMemory
from memory.short_term import ShortTermMemory


def _make_mock_ollama(reply: str = "Entendido!") -> tuple[OllamaClient, list[dict]]:
    requests_seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/chat":
            requests_seen.append(json.loads(request.content.decode("utf-8")))
            lines = [
                json.dumps({"model": "qwen3:4b", "message": {"role": "assistant", "content": reply}, "done": False}),
                json.dumps({"model": "qwen3:4b", "message": {"role": "assistant", "content": ""}, "done": True}),
            ]
            return httpx.Response(200, content=("\n".join(lines) + "\n").encode("utf-8"))
        return httpx.Response(404)

    http_client = httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler))
    return OllamaClient(base_url="http://localhost:11434", http_client=http_client), requests_seen


def test_sqlite_conversation_persistence_and_recovery(tmp_path: Path) -> None:
    db_file = tmp_path / "bardo.db"
    db = DatabaseManager(db_path=db_file)
    repo = SQLiteConversationRepository(db)
    short_term = ShortTermMemory(repository=repo, max_context_messages=10)

    short_term.append_message(ChatMessage(role="user", content="Olá Bardo"))
    short_term.append_message(
        ChatMessage(
            role="assistant",
            content="Olá! Como posso ajudar?",
            tool_calls=[ToolCall(function=ToolFunctionCall(name="get_system_info", arguments={}))],
        )
    )
    first_id = short_term.active_conversation.id

    second = short_term.create_conversation()
    short_term.append_message(ChatMessage(role="user", content="Segunda conversa"))
    second_id = second.id
    db.close()

    # Reopen from disk to verify full persistence
    db2 = DatabaseManager(db_path=db_file)
    repo2 = SQLiteConversationRepository(db2)
    short_term2 = ShortTermMemory(repository=repo2, max_context_messages=10)

    assert short_term2.saved_conversation_count == 2
    by_id = {c.id: c for c in short_term2.conversations}
    assert first_id in by_id
    assert second_id in by_id
    # Messages load lazily when a conversation is opened.
    assert by_id[first_id].messages_loaded is False
    assert len(short_term2.select_conversation(first_id).messages) == 2
    assert by_id[first_id].messages[1].tool_calls[0].function.name == "get_system_info"

    # Delete one conversation and verify removal persists
    short_term2.delete_conversation(first_id)
    assert short_term2.saved_conversation_count == 1
    db2.close()


def test_sqlite_migrates_legacy_json_conversations_once(tmp_path: Path) -> None:
    json_path = tmp_path / "conversations.json"
    legacy_repo = JsonConversationRepository(path=json_path)
    conv = Conversation()
    conv.add_message(ChatMessage(role="user", content="Mensagem antiga v0.1"))
    conv.add_message(ChatMessage(role="assistant", content="Resposta antiga v0.1"))
    legacy_repo.save_all([conv])

    db = DatabaseManager(db_path=tmp_path / "bardo.db")
    sqlite_repo = SQLiteConversationRepository(db)

    migrated_first = sqlite_repo.migrate_from_json(json_path)
    migrated_second = sqlite_repo.migrate_from_json(json_path)

    assert migrated_first == 1
    assert migrated_second == 0
    loaded = sqlite_repo.load_all()
    assert len(loaded) == 1
    assert loaded[0].messages[0].content == "Mensagem antiga v0.1"
    db.close()


def test_long_term_memory_crud_deduplication_and_filtering(tmp_path: Path) -> None:
    db = DatabaseManager(db_path=tmp_path / "bardo.db")
    ltm = LongTermMemory(db)

    m1 = ltm.add_memory("Prefiro respostas técnicas diretas", category="preference", importance=5, tags=["estilo"])
    # Duplicate with accent/case variation should update existing rather than duplicate
    m1_dup = ltm.add_memory(
        "  prefiro respostas tecnicas diretas ", category="preference", importance=4, tags=["python"]
    )
    assert m1_dup.id == m1.id
    assert m1_dup.importance == 5
    assert set(m1_dup.tags) == {"estilo", "python"}

    m2 = ltm.add_memory("Meu projeto principal se chama MigOS", category="fact", importance=4, tags=["migos"])
    assert ltm.count_memories() == 2

    prefs = ltm.list_memories(category="preference")
    assert [m.id for m in prefs] == [m1.id]

    searched = ltm.list_memories(search_query="migos")
    assert [m.id for m in searched] == [m2.id]

    assert ltm.delete_memory(m1.id) is True
    assert ltm.delete_memory("nonexistent") is False
    assert ltm.count_memories() == 1
    db.close()


def test_explicit_memory_detection_ignores_normal_chat() -> None:
    # Portuguese explicit requests
    res_pt_pref = LongTermMemory.detect_explicit_memory_request(
        "Bardo, lembre que eu prefiro código Python com type hints"
    )
    assert res_pt_pref is not None
    assert "Python" in res_pt_pref[0]
    assert res_pt_pref[1] == "preference"

    res_pt_fact = LongTermMemory.detect_explicit_memory_request(
        "Guarde na memória que meu sistema operacional futuro se chama MigOS"
    )
    assert res_pt_fact is not None
    assert "MigOS" in res_pt_fact[0]
    assert res_pt_fact[1] == "explicit"

    res_pt_anote = LongTermMemory.detect_explicit_memory_request(
        "Anote em sua memoria, estamos no ano de 2026, mais precisamente no dia 19/12/2026"
    )
    assert res_pt_anote is not None
    assert res_pt_anote[0].startswith("estamos no ano de 2026")

    # English explicit requests
    res_en = LongTermMemory.detect_explicit_memory_request("Please remember that my main GPU is an RTX 4070")
    assert res_en is not None
    assert "RTX 4070" in res_en[0]

    # Ordinary chat messages must NOT trigger permanent memory
    assert LongTermMemory.detect_explicit_memory_request("Oi Bardo, tudo bem?") is None
    assert LongTermMemory.detect_explicit_memory_request("Como funciona um banco SQLite?") is None
    assert LongTermMemory.detect_explicit_memory_request("Can you explain Python decorators?") is None


def test_assistant_captures_explicit_memory_and_recalls_in_new_conversation(tmp_path: Path) -> None:
    db = DatabaseManager(db_path=tmp_path / "bardo.db")
    short_term = ShortTermMemory(repository=SQLiteConversationRepository(db))
    ltm = LongTermMemory(db)
    client, requests_seen = _make_mock_ollama("Anotado!")
    manager = ModelManager(client=client, active_model="qwen3:4b")
    assistant = BardoAssistant(
        client=client,
        model_manager=manager,
        context_manager=short_term,
        long_term_memory=ltm,
    )

    # Turn 1: ordinary message should NOT save long-term memory
    r1 = assistant.generate_reply("Qual é a capital do Brasil?")
    assert r1.saved_memories == []
    assert ltm.count_memories() == 0

    # Turn 2: explicit remember request SHOULD save long-term memory
    r2 = assistant.generate_reply("Lembre que eu prefiro café sem açúcar e programo em Python")
    assert len(r2.saved_memories) == 1
    assert ltm.count_memories() == 1
    assert r2.saved_memories[0].category == "preference"

    # Turn 3: brand-new conversation recalls the saved memory into system prompt
    short_term.create_conversation()
    r3 = assistant.generate_reply("Me sugira uma bebida enquanto eu escrevo código Python")
    assert len(r3.recalled_memories) == 1
    sent = requests_seen[-1]["messages"]
    # Recalled memories travel right before the question; the first system prompt stays
    # identical between turns (so Ollama can reuse what it already read).
    assert "café sem açúcar" not in sent[0]["content"]
    assert sent[-2]["role"] == "system" and "café sem açúcar" in sent[-2]["content"]
    assert sent[-1]["role"] == "user"

    # Verify access_count was incremented on recall
    reloaded_mem = ltm.get_memory(r2.saved_memories[0].id)
    assert reloaded_mem is not None
    assert reloaded_mem.access_count >= 1
    assert reloaded_mem.last_accessed_at is not None
    db.close()


def test_resolve_database_path_accepts_directory_or_file() -> None:
    assert resolve_database_path(r"D:\BARDODNB") == Path(r"D:\BARDODNB\bardo.db")
    assert resolve_database_path(r"D:\BARDODNB\bardo.db") == Path(r"D:\BARDODNB\bardo.db")
    assert AppSettings().database_path == r"D:\BARDODNB\bardo.db"


def test_suggest_memory_offers_personal_facts_once(tmp_path: Path) -> None:
    ltm = LongTermMemory(DatabaseManager(db_path=tmp_path / "s.db"))
    assert ltm.suggest_memory("Prefiro respostas em tópicos. Pode me ajudar com SQL?") == (
        "Prefiro respostas em tópicos",
        "preference",
    )
    assert ltm.suggest_memory("Tenho alergia a camarão.") == ("Tenho alergia a camarão", "fact")
    assert ltm.suggest_memory("Você gosta de Python?") is None  # a question, not a fact
    assert ltm.suggest_memory("Lembre que eu odeio café") is None  # explicit: saved elsewhere
    ltm.add_memory("Tenho alergia a camarão", category="fact")
    assert ltm.suggest_memory("tenho alergia a camarão") is None  # already stored
