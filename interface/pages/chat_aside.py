"""Questions asked from another page: they get a conversation of their own.

What was open in the chat (its messages, its document, the words not sent yet) is there
again when the talk is over.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from interface.pages.chat_part import ChatPart

if TYPE_CHECKING:
    from interface.pages.chat_page import ChatPage


class ChatAside(ChatPart):
    def __init__(self, page: ChatPage) -> None:
        super().__init__(page)
        self._id = ""  # the conversation of the talks in the workshop
        self._back: tuple[str, str | None] | None = None  # where the chat was: conversation, document
        self._leaving = False

    def ask(self, text: str) -> bool:
        """Send ``text``; False when he is still busy with something else."""
        page, context = self.page, self._orchestrator.context
        if not text.strip() or page.is_generating:
            return False
        self._leaving = False
        here = context.active_conversation.id
        if here != self._id or not here:
            scope = self._orchestrator.assistant.knowledge_scope
            if self._id and context.conversation(self._id) is not None:
                page.open_conversation(self._id)
            else:
                page._create_new_conversation()
                self._id = context.active_conversation.id
                self._orchestrator.assistant.workshop_rooms.add(self._id)
            self._back = (here, scope)
        with page.composer_kept():
            page.ask_directly(text.strip())
        return True

    def stay(self) -> None:
        """He wants to go on with it in the chat."""
        self._back, self._leaving = None, False

    def leave(self) -> None:
        """The talk is over: the chat goes back to what it was (after the answer, if one is coming)."""
        self._leaving = self._back is not None
        self.settle()

    def settle(self) -> None:
        if not self._leaving or self.page.is_generating:
            return
        back, self._back, self._leaving = self._back, None, False
        # Not under his eyes: if he went to the chat to read the answer, it stays there.
        moved = self._orchestrator.context.active_conversation.id != self._id
        if back is None or moved or self.page.isVisible():
            return
        self.page.open_conversation(back[0])
        if back[1]:
            self.page.set_document_scope(back[1])
