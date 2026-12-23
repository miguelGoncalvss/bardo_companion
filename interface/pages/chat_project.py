"""BardoCode: the project folder of the open conversation."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog

from core.changes import RoundChanges
from interface.components.changes_card import ChangesCard
from interface.pages.chat_part import ChatPart
from tools.project_files import VSCode

if TYPE_CHECKING:
    from interface.pages.chat_page import ChatPage


class ChatProject(ChatPart):
    """BardoCode: the project folder of the open conversation."""

    def __init__(self, page: ChatPage) -> None:
        super().__init__(page)
        self.changes_cards: dict[str, ChangesCard] = {}  # by BardoCode round

    def pick_folder(self) -> None:
        """The user (never the model) says where BardoCode may work."""
        if self.page._is_generating():
            return
        current = self._orchestrator.context.active_conversation.workspace
        start = current or self._orchestrator.settings.project_directory or str(Path.home() / "Documents")
        folder = QFileDialog.getExistingDirectory(self.page, self._i18n.t("project.pick_title"), start)
        if folder:
            self.set_folder(folder)

    def set_folder(self, folder: str) -> bool:
        """Use ``folder`` in this conversation ("" leaves it)."""
        if self.page._is_generating():
            return False
        problem = self._orchestrator.choose_workspace(folder)
        if problem is not None:
            self.page._show_notice(self._i18n.t(f"project.problem.{problem}"), "warning")
            return False
        self.refresh_bar()
        self.page.focus_composer()
        return True

    def refresh_bar(self) -> None:
        conversation = self._orchestrator.context.active_conversation
        workspace = self._orchestrator.workspace_for(conversation)
        busy = self.page._is_generating()
        self.page._composer.folder_button.setEnabled(not busy)
        if workspace is not None:
            self.page._project_bar.show_project(workspace.root, workspace.last_round_size(), workspace.can_undo, busy)
        elif conversation.workspace:
            self.page._project_bar.show_missing(Path(conversation.workspace))
        else:
            self.page._project_bar.hide()

    def open_in_vscode(self) -> None:
        workspace = self._orchestrator.workspace_for(self._orchestrator.context.active_conversation)
        if workspace is not None and not VSCode.open(workspace.root):
            self.page._show_notice(self._i18n.t("project.no_vscode"), "warning")

    def undo_round(self) -> None:
        workspace = self._orchestrator.workspace_for(self._orchestrator.context.active_conversation)
        if workspace is None or self.page._is_generating():
            return
        try:
            report = workspace.undo_last()
        except (OSError, ValueError) as exc:
            self.page._show_notice(self._i18n.t("project.undo_failed", error=str(exc)), "warning")
            return
        if report is not None:
            text = self._i18n.t("project.undone", restored=len(report.restored), removed=len(report.removed))
            if report.kept:
                text += " " + self._i18n.t("project.undo_kept", names=", ".join(report.kept[:5]))
            self.page._show_notice(text, "warning" if report.kept else "success")
            card = self.changes_cards.pop(report.round_id, None)
            if card is not None:
                card.mark_undone()
        self.refresh_bar()

    def show_changes(self, changes: RoundChanges) -> None:
        if changes.id not in self.changes_cards:
            card = ChangesCard(changes, self._i18n, self.page._messages_container)
            self.changes_cards[changes.id] = card
            self.page._messages_layout.insertWidget(max(0, self.page._messages_layout.count() - 1), card)

    def show_latest_changes(self) -> None:
        """Under the reply that just ended (or was stopped): the files it changed."""
        workspace = self._orchestrator.workspace_for(self._orchestrator.context.active_conversation)
        changes = workspace.changes_of(workspace.round_id) if workspace is not None and workspace.round_id else None
        if changes is not None:
            self.show_changes(changes)
