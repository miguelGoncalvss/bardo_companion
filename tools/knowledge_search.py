"""Tools: search_knowledge (indexed documents) and search_conversations (past chats)."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from core.permissions import PermissionLevel, PermissionManager
from knowledge.knowledge_base import KnowledgeBase
from tools.registry import BaseTool, ToolResult


class _QueryArgs(BaseModel):
    query: str = Field(..., description="What to look for, in natural language.")
    max_results: int = Field(default=5, ge=1, le=8, description="How many passages to return (1-8).")

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Query cannot be empty.")
        return cleaned


class KnowledgeSearchTool(BaseTool):
    """Retrieves passages from the user's own indexed documents (the local knowledge base)."""

    name = "search_knowledge"
    description = (
        "Searches the user's local knowledge base (documents, notes, PDFs and code the user "
        "chose to index) and returns the most relevant passages with their source file. Use it "
        "for questions about the user's own files, notes, recipes or projects, and for facts you "
        "are not sure about. Answer from the returned passages and cite the source file name; "
        "if nothing relevant is found, say so instead of guessing. To list which documents "
        "exist, use list_knowledge_documents instead."
    )
    args_schema = _QueryArgs
    permission_level = PermissionLevel.FS_READ
    requires_confirmation = False

    def __init__(self, knowledge_base: KnowledgeBase) -> None:
        self._kb = knowledge_base

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, _QueryArgs)
        stats = self._kb.stats()
        if stats.documents == 0:
            msg = "The knowledge base is empty: no folders have been indexed yet."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        hits = self._kb.search(args.query, max_results=args.max_results)
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Found {len(hits)} passage(s) for '{args.query}' in {stats.documents} indexed document(s).",
            data={
                "query": args.query,
                "results": [{"source": h.title, "path": h.path, "passage": h.text, "score": h.score} for h in hits],
            },
        )


class ConversationSearchTool(BaseTool):
    """Finds related messages in earlier conversations."""

    name = "search_conversations"
    description = (
        "Searches earlier conversations with the user for messages related to a topic "
        "(e.g. 'what did we discuss about decorators last week'). Returns matching messages "
        "with the conversation title and date."
    )
    args_schema = _QueryArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, knowledge_base: KnowledgeBase) -> None:
        self._kb = knowledge_base

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, _QueryArgs)
        results = self._kb.search_conversations(args.query, max_results=args.max_results)
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Found {len(results)} related message(s) in past conversations.",
            data={"query": args.query, "results": results},
        )


class _NoArgs(BaseModel):
    pass


class ListKnowledgeTool(BaseTool):
    """Lists the documents in the user's knowledge base (what Bardo can read)."""

    name = "list_knowledge_documents"
    description = (
        "Lists every document indexed in the user's local knowledge base (file name and how "
        "many passages it has). Use it when the user asks what is in the knowledge base, which "
        "documents you have access to, or to list/see all indexed files. Use search_knowledge "
        "to look inside them."
    )
    args_schema = _NoArgs
    permission_level = PermissionLevel.FS_READ
    requires_confirmation = False

    # Enough for any personal library; the result is shrunk further if the context is small.
    MAX_DOCUMENTS = 300

    def __init__(self, knowledge_base: KnowledgeBase) -> None:
        self._kb = knowledge_base

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        stats = self._kb.stats()
        if stats.documents == 0:
            msg = "The knowledge base is empty: no folders have been indexed yet."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        documents = sorted(self._kb.documents(limit=self.MAX_DOCUMENTS), key=lambda d: d[0].lower())
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"{stats.documents} document(s), {stats.chunks} passage(s) in the knowledge base.",
            data={
                "total_documents": stats.documents,
                "documents": [{"name": title, "passages": chunks} for title, _path, chunks in documents],
            },
        )
