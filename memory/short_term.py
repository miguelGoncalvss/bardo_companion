"""Short-term memory manager handling active conversation state and context windowing."""

from __future__ import annotations

from core.context import ContextManager, Conversation, ConversationRepository


class ShortTermMemory(ContextManager):
    """Manages active conversation context, recent messages, and persistent recovery."""

    def __init__(
        self,
        repository: ConversationRepository | None = None,
        max_context_messages: int = 30,
    ) -> None:
        super().__init__(
            repository=repository,
            max_context_messages=max_context_messages,
        )

    @property
    def active_message_count(self) -> int:
        return len(self.active_conversation.messages)

    @property
    def saved_conversation_count(self) -> int:
        return sum(1 for conv in self._conversations if conv.messages or conv.message_count)

    def get_recent_messages(self, limit: int | None = None) -> list:
        window = limit if limit is not None else self._max_context_messages
        return list(self.active_conversation.messages[-max(1, window) :])


__all__ = ["Conversation", "ShortTermMemory"]
