"""Sources behind a reply: extracted from tool results, persisted, deduplicated."""

from __future__ import annotations

from pathlib import Path

from ai.schemas import ChatMessage, Source
from core.assistant import sources_from_tools
from core.context import ContextManager
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager
from tools.registry import ToolResult


def test_sources_from_tools_dedupes_and_skips_failures() -> None:
    results = [
        ToolResult(
            tool_name="search_knowledge",
            success=True,
            summary="",
            data={
                "results": [
                    {"source": "receitas.md", "path": "C:/docs/receitas.md"},
                    {"source": "receitas.md", "path": "C:/docs/receitas.md"},
                ]
            },
        ),
        ToolResult(
            tool_name="web_search",
            success=True,
            summary="",
            data={
                "results": [
                    {"title": "Python.org", "url": "https://www.python.org/"},
                ]
            },
        ),
        ToolResult(
            tool_name="search_knowledge",
            success=False,
            summary="",
            data={
                "results": [
                    {"source": "x.md", "path": "C:/docs/x.md"},
                ]
            },
        ),
        ToolResult(tool_name="get_system_info", success=True, summary="", data={"cpu": 10}),
    ]
    assert sources_from_tools(results) == [
        Source(title="receitas.md", target="C:/docs/receitas.md"),
        Source(title="Python.org", target="https://www.python.org/"),
    ]


def test_sources_survive_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "s.db"
    context = ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))
    context.append_message(ChatMessage(role="user", content="brigadeiro?"))
    context.append_message(
        ChatMessage(role="assistant", content="...", sources=[Source(title="receitas.md", target="C:/r.md")])
    )
    reopened = ContextManager(repository=SQLiteConversationRepository(DatabaseManager(db_path=db_file)))
    assert reopened.active_conversation.messages[-1].sources == [Source(title="receitas.md", target="C:/r.md")]
