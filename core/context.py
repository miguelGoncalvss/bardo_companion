"""Conversation state, context windowing, and local conversation persistence."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field

from ai.schemas import ChatMessage
from config.settings import get_default_data_dir
from core.token_budget import TokenEstimator, select_window

logger = logging.getLogger(__name__)


class Conversation(BaseModel):
    """Represents a single chat session with Bardo."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    messages: list[ChatMessage] = Field(default_factory=list)
    # Rolling summary of the oldest messages once they no longer fit the context
    # window; ``summary_upto`` = how many leading messages the summary covers.
    summary: str = ""
    summary_upto: int = 0
    pinned: bool = False
    # Folder BardoCode may work in during this conversation ("" = none). Only the user sets it.
    workspace: str = ""
    # Lazy loading bookkeeping (not persisted): how many messages the store holds and
    # whether ``messages`` has been filled from it yet.
    message_count: int = Field(default=0, exclude=True)
    messages_loaded: bool = Field(default=True, exclude=True)

    def add_message(self, message: ChatMessage) -> None:
        self.messages.append(message)
        self.message_count = len(self.messages)
        self.updated_at = datetime.now(UTC)
        if not self.title and message.role == "user" and message.content.strip():
            snippet = " ".join(message.content.strip().split())
            self.title = snippet[:44] + ("..." if len(snippet) > 44 else "")

    def clear(self) -> None:
        self.messages.clear()
        self.message_count = 0
        self.title = ""
        self.summary = ""
        self.summary_upto = 0
        self.updated_at = datetime.now(UTC)


class ConversationRepository(Protocol):
    """Storage protocol allowing SQLite/SQLAlchemy replacement in v0.2."""

    def load_all(self) -> list[Conversation]: ...
    def save_all(self, conversations: list[Conversation]) -> None: ...


class JsonConversationRepository:
    """Lightweight JSON-backed conversation store used for v0.1."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (get_default_data_dir() / "conversations.json")

    def load_all(self) -> list[Conversation]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return []
            conversations = [Conversation.model_validate(item) for item in raw]
            conversations.sort(key=lambda conv: conv.updated_at, reverse=True)
            return conversations
        except Exception as exc:
            logger.warning("Failed to load conversation history from %s: %s", self.path, exc)
            return []

    def save_all(self, conversations: list[Conversation]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = [conv.model_dump(mode="json") for conv in conversations]
        self.path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


class ContextManager:
    """Manages active and historical conversations plus model context window slicing."""

    def __init__(
        self,
        repository: ConversationRepository | None = None,
        max_context_messages: int = 30,
    ) -> None:
        self._repository = repository
        self._max_context_messages = max(2, max_context_messages)
        self._conversations: list[Conversation] = []
        self._active_id: str | None = None
        self.last_dropped = 0

        if self._repository is not None:
            # Incremental stores load titles only; messages arrive when a chat is opened.
            if self._incremental:
                self._conversations = self._repository.load_index()  # type: ignore[attr-defined]
            else:
                self._conversations = self._repository.load_all()

        if self._conversations:
            self._active_id = self._conversations[0].id
        else:
            self.create_conversation(persist=False)

    _INCREMENTAL_API = (
        "load_index",
        "load_messages",
        "append_message",
        "update_message",
        "update_conversation",
        "delete_conversation",
        "clear_conversation",
        "delete_messages",
        "search_ids",
    )

    @property
    def _incremental(self) -> bool:
        repo = self._repository
        return repo is not None and all(hasattr(repo, name) for name in self._INCREMENTAL_API)

    def _ensure_loaded(self, conv: Conversation) -> Conversation:
        if not conv.messages_loaded and self._incremental:
            conv.messages = self._repository.load_messages(conv.id)  # type: ignore[union-attr]
            conv.message_count = len(conv.messages)
            conv.messages_loaded = True
        return conv

    def _store(self, action: str, *args) -> None:
        """Run one incremental repository call, logging (not raising) on failure."""
        try:
            getattr(self._repository, action)(*args)
        except Exception as exc:
            logger.exception("Failed persisting conversation change (%s): %s", action, exc)

    @property
    def max_context_messages(self) -> int:
        return self._max_context_messages

    def set_max_context_messages(self, count: int) -> None:
        self._max_context_messages = max(2, count)

    @property
    def conversations(self) -> list[Conversation]:
        """Pinned first, then most recently updated."""
        by_date = sorted(self._conversations, key=lambda c: c.updated_at, reverse=True)
        return sorted(by_date, key=lambda c: not c.pinned)

    def _find(self, conversation_id: str) -> Conversation | None:
        return next((c for c in self._conversations if c.id == conversation_id), None)

    def _persist_meta(self, conv: Conversation) -> None:
        if not (conv.messages or conv.message_count):
            return  # empty conversations are not stored
        if self._incremental:
            self._store("update_conversation", conv)
        else:
            self.save()

    def rename_conversation(self, conversation_id: str, title: str) -> None:
        conv = self._find(conversation_id)
        if conv is not None and title.strip():
            conv.title = " ".join(title.split())[:120]
            self._persist_meta(conv)

    def set_pinned(self, conversation_id: str, pinned: bool) -> None:
        conv = self._find(conversation_id)
        if conv is not None:
            conv.pinned = pinned
            self._persist_meta(conv)

    def set_workspace(self, conversation_id: str, folder: str) -> None:
        conv = self._find(conversation_id)
        if conv is not None:
            conv.workspace = folder
            self._persist_meta(conv)

    def search(self, text: str) -> list[Conversation]:
        """Conversations whose title or messages contain ``text`` (same order as ``conversations``)."""
        needle = text.strip().lower()
        if not needle:
            return self.conversations
        ids: set[str] = set()
        if self._incremental:
            try:
                ids = self._repository.search_ids(needle)  # type: ignore[union-attr]
            except Exception as exc:
                logger.warning("Conversation search failed: %s", exc)
        for conv in self._conversations:  # unsaved / in-memory content too
            if needle in conv.title.lower() or any(needle in m.content.lower() for m in conv.messages):
                ids.add(conv.id)
        return [c for c in self.conversations if c.id in ids]

    def conversation(self, conversation_id: str) -> Conversation | None:
        """A conversation with its messages loaded (for export)."""
        conv = self._find(conversation_id)
        return self._ensure_loaded(conv) if conv is not None else None

    @property
    def active_conversation(self) -> Conversation:
        for conv in self._conversations:
            if conv.id == self._active_id:
                return self._ensure_loaded(conv)
        return self.create_conversation(persist=False)

    def create_conversation(self, persist: bool = True) -> Conversation:
        conv = Conversation()
        self._conversations.insert(0, conv)
        self._active_id = conv.id
        if persist:
            self.save()
        return conv

    def select_conversation(self, conversation_id: str) -> Conversation:
        for conv in self._conversations:
            if conv.id == conversation_id:
                self._active_id = conv.id
                return self._ensure_loaded(conv)
        raise KeyError(f"Conversation '{conversation_id}' not found.")

    def delete_conversation(self, conversation_id: str) -> Conversation:
        self._conversations = [c for c in self._conversations if c.id != conversation_id]
        if not self._conversations:
            active = self.create_conversation(persist=False)
        elif self._active_id == conversation_id:
            active = self.conversations[0]
            self._active_id = active.id
        else:
            active = self.active_conversation
        if self._incremental:
            self._store("delete_conversation", conversation_id)
        else:
            self.save()
        return active

    def clear_active_conversation(self) -> None:
        conv = self.active_conversation
        conv.clear()
        if self._incremental:
            self._store("clear_conversation", conv.id)
        else:
            self.save()

    def append_message(self, message: ChatMessage) -> None:
        conv = self.active_conversation
        conv.add_message(message)
        if self._incremental:
            self._store("append_message", conv, message)
        else:
            self.save()

    def truncate_from(self, index: int) -> list[ChatMessage]:
        """Drop message ``index`` and everything after it (regenerate / edit and resend).

        Returns the removed messages. A summary that covered removed messages is reset.
        """
        conv = self.active_conversation
        index = max(0, index)
        removed = conv.messages[index:]
        if not removed:
            return []
        conv.messages = conv.messages[:index]
        conv.message_count = len(conv.messages)
        conv.updated_at = datetime.now(UTC)
        if conv.summary_upto > index:
            conv.summary, conv.summary_upto = "", 0
        if not conv.messages:
            conv.title = ""
        if self._incremental:
            if conv.messages:
                ids = [m.record_id for m in removed if m.record_id is not None]
                self._store("delete_messages", conv, ids)
            else:
                self._store("delete_conversation", conv.id)  # empty conversations are not kept
        else:
            self.save()
        return removed

    def update_message(self, message: ChatMessage) -> None:
        """Persist changes to an already stored message (e.g. stats filled in later)."""
        if self._incremental:
            self._store("update_message", message)
        else:
            self.save()

    def build_model_messages(
        self,
        system_prompt: str,
        token_budget: int | None = None,
        estimator: TokenEstimator | None = None,
        turn_notes: str | None = None,
    ) -> list[ChatMessage]:
        """System prompt plus the newest messages that fit ``token_budget`` tokens.

        Without a budget only the message-count cap applies (legacy behaviour). Older
        messages left out are represented by the conversation's rolling summary, if any.
        ``last_dropped`` records how many leading messages were left out.
        """
        conv = self.active_conversation
        estimator = estimator or TokenEstimator()
        if token_budget is None:
            history = conv.messages[-self._max_context_messages :]
            self.last_dropped = len(conv.messages) - len(history)
        else:
            summary_cost = estimator.estimate(conv.summary) if conv.summary else 0
            notes_cost = estimator.estimate(turn_notes) if turn_notes else 0
            available = token_budget - estimator.estimate(system_prompt) - summary_cost - notes_cost
            history, self.last_dropped = select_window(
                conv.messages, max(256, available), estimator, self._max_context_messages
            )
            request = next((m for m in reversed(conv.messages) if m.role == "user"), None)
            if request is not None and not any(m is request for m in history):
                # A long run of tool calls pushed the question itself out: without it the model
                # forgets what it was asked. Make room and put it back in front.
                room = max(256, available - estimator.estimate_message(request))
                history, _ = select_window(conv.messages, room, estimator, max(1, self._max_context_messages - 1))
                history = [request, *history]
        prompt = system_prompt
        if conv.summary and self.last_dropped > 0:
            prompt += "\n\nCONVERSATION SUMMARY (earlier messages that no longer fit in context):\n" + conv.summary
        messages = [ChatMessage(role="system", content=prompt), *history]
        if turn_notes:
            # Right before the latest question: everything before it stays identical between
            # turns, so Ollama can reuse what it already read.
            last_user = max((i for i, m in enumerate(messages) if m.role == "user"), default=len(messages) - 1)
            messages.insert(last_user, ChatMessage(role="system", content=turn_notes))
        return messages

    def needs_summary(self, min_new_messages: int = 4) -> bool:
        """True when enough dropped messages are not yet covered by the summary."""
        conv = self.active_conversation
        return self.last_dropped - conv.summary_upto >= min_new_messages

    def set_summary(self, conversation_id: str, summary: str, upto: int) -> None:
        for conv in self._conversations:
            if conv.id == conversation_id:
                conv.summary = summary.strip()
                conv.summary_upto = upto
                if self._incremental:
                    self._store("update_conversation", conv)
                else:
                    self.save()
                return

    def save(self) -> None:
        if self._repository is None:
            return
        if self._incremental:
            # Messages are written as they happen. Never full-sync here: conversations
            # that were not opened have no messages in memory and would be deleted.
            for conv in self._conversations:
                if conv.messages_loaded and conv.messages:
                    self._store("update_conversation", conv)
            return
        # Persist only conversations that have messages (keep workspace clean),
        # or always persist current list if empty so deletions are reflected.
        to_persist = [conv for conv in self._conversations if conv.messages]
        try:
            self._repository.save_all(to_persist)
        except Exception as exc:
            logger.exception("Failed saving conversations: %s", exc)
