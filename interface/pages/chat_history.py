"""The list of conversations: search, rename, pin, export, clear and delete."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog, QInputDialog

from core.context import Conversation
from core.export import Step, conversation_to_markdown, safe_filename
from interface.components.history_panel import ConversationEntry
from interface.dates import day_label
from interface.export_pdf import markdown_to_pdf
from interface.pages.chat_part import ChatPart
from interface.undo import pending_deletes

if TYPE_CHECKING:
    from interface.pages.chat_page import ChatPage


class ChatHistory(ChatPart):
    """The list of conversations: search, rename, pin, export, clear and delete."""

    def __init__(self, page: ChatPage) -> None:
        super().__init__(page)
        self.query = ""  # what is typed in the search box

    def clear_current(self) -> None:
        """The messages vanish at once; "Desfazer" brings them back for a few seconds."""
        conv = self._orchestrator.context.active_conversation
        if not conv.messages:
            return

        def commit() -> None:
            if self._orchestrator.context.active_conversation.id == conv.id:
                self._orchestrator.context.clear_active_conversation()
            self.refresh()

        self.page._error_banner.setVisible(False)
        pending_deletes().schedule(f"clear:{conv.id}", self._i18n.t("undo.chat_cleared"), commit)

    def commit_pending_clear(self) -> None:
        """Sending, switching or leaving a chat makes a pending "Limpar" final first."""
        conv_id = self._orchestrator.context.active_conversation.id
        pending_deletes().commit_now(f"clear:{conv_id}")

    def delete_active(self) -> None:
        active = self._orchestrator.context.active_conversation
        if active.messages:
            self.delete(active.id)
            return
        self._orchestrator.context.delete_conversation(active.id)
        self.page._error_banner.setVisible(False)
        self.refresh()
        self.page._render_active_conversation()

    def refresh(self) -> None:
        context = self._orchestrator.context
        untitled = self._i18n.t("chat.untitled")
        conversations = context.search(self.query) if self.query else context.conversations
        hidden = pending_deletes().pending_with_prefix("conversation:")
        items = [
            ConversationEntry(conv.id, conv.title or untitled, self._group_of(conv), conv.pinned, bool(conv.workspace))
            for conv in conversations
            if conv.id not in hidden
        ]
        self.page._history_panel.set_conversations(items, context.active_conversation.id)
        self.page._refresh_header_title()  # the first message names the conversation

    def _group_of(self, conv: Conversation) -> str:
        if conv.pinned:
            return self._i18n.t("history.pinned")
        day = conv.updated_at.astimezone().date()
        age = (datetime.now().astimezone().date() - day).days
        if age < 2:
            return day_label(self._i18n, day)
        return self._i18n.t("history.week" if age < 7 else "history.older")

    def search(self, text: str) -> None:
        self.query = text.strip()
        self.refresh()

    def rename(self, conversation_id: str) -> None:
        conv = self._orchestrator.context.conversation(conversation_id)
        if conv is None:
            return
        title, ok = QInputDialog.getText(
            self.page, self._i18n.t("chat.rename_title"), self._i18n.t("chat.rename_label"), text=conv.title
        )
        if ok and title.strip():
            self._orchestrator.context.rename_conversation(conversation_id, title)
            self.refresh()

    def pin(self, conversation_id: str, pinned: bool) -> None:
        self._orchestrator.context.set_pinned(conversation_id, pinned)
        self.refresh()

    def markdown(self, conv: Conversation) -> str:
        t = self._i18n.t
        return conversation_to_markdown(
            conv,
            t("chat.role.user"),
            t("chat.role.assistant"),
            t("chat.untitled"),
            steps_label=t("export.steps"),
            describe=self.describe_step,
        )

    def describe_step(self, step: Step) -> str:
        """ "✓ Escreveu `app.py`", "✕ Rodou os testes `pytest` · 1 failed · você permitiu"."""
        t = self._i18n.t
        key = f"export.step.{step.tool}"
        action = t(key)
        if action == key:
            name = t(f"tools.item.{step.tool}.name")
            action = t("export.step.other", tool=step.tool if name.startswith("tools.item.") else name)
        parts = [f"{'✓' if step.success else '✕'} {action}"]
        if step.subject:
            parts[0] += f" `{step.subject.replace('`', chr(39))}`"
        if step.outcome:
            parts.append(step.outcome)
        tool = self._orchestrator.tool_registry.get(step.tool)
        if step.denied:
            parts.append(t("export.denied"))
        elif tool is not None and tool.requires_confirmation and (step.success or step.outcome):
            parts.append(t("export.allowed"))
        elif not step.success and not step.outcome:
            parts.append(t("export.failed"))
        return " · ".join(parts)

    def export(self, conversation_id: str, fmt: str) -> None:
        conv = self._orchestrator.context.conversation(conversation_id)
        if conv is None or not conv.messages:
            return
        t = self._i18n.t
        name = safe_filename(conv.title or t("chat.untitled"))
        file_filter = "Markdown (*.md)" if fmt == "md" else "PDF (*.pdf)"
        path, _ = QFileDialog.getSaveFileName(
            self.page, t("chat.export_title"), str(Path.home() / "Documents" / f"{name}.{fmt}"), file_filter
        )
        if not path:
            return
        markdown = self.markdown(conv)
        try:
            if fmt == "md":
                Path(path).write_text(markdown, encoding="utf-8")
            else:
                markdown_to_pdf(markdown, path)
        except OSError as exc:
            self.page._show_notice(t("chat.export_failed", error=str(exc)), "danger")
            return
        self.page._show_notice(t("chat.exported", path=path), "success")

    def delete(self, conversation_id: str) -> None:
        """Out of the list at once, deleted a few seconds later unless "Desfazer"."""
        if self.page._is_generating() and conversation_id == self._orchestrator.context.active_conversation.id:
            return
        if conversation_id == self._orchestrator.context.active_conversation.id:
            self.page._create_new_conversation()  # never keep showing what is being deleted

        def commit() -> None:
            self._orchestrator.context.delete_conversation(conversation_id)
            self.refresh()

        self.page._error_banner.setVisible(False)
        pending_deletes().schedule(f"conversation:{conversation_id}", self._i18n.t("undo.chat_deleted"), commit)
