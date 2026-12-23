"""Base of the pieces the chat page is made of."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject

if TYPE_CHECKING:
    from interface.pages.chat_page import ChatPage


class ChatPart(QObject):
    """One concern of the chat page (voice, files, history...), in its own file.

    A QObject on purpose: signals from worker threads reach its methods in the GUI thread.
    """

    def __init__(self, page: ChatPage) -> None:
        super().__init__(page)
        self.page = page
        self._orchestrator = page._orchestrator
        self._i18n = page._i18n
