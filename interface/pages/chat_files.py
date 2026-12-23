"""Files and images of the chat: attaching them, "@file" mentions and cleaning metadata."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from core.states import BardoState
from interface.attachments import (
    IMAGE_EXTENSIONS,
    copy_attachment,
    is_document_file,
    is_image_file,
    save_attachment,
    save_document,
)
from interface.pages.chat_part import ChatPart
from knowledge.documents import SUPPORTED_EXTENSIONS
from tools.image_metadata import CATEGORIES, HEIC_SUFFIXES
from tools.registry import ToolResult


class ChatFiles(ChatPart):
    """Files and images of the chat: attaching them, "@file" mentions and cleaning metadata."""

    def vision_allowed(self) -> bool:
        return self._orchestrator.model_manager.supports_vision() is not False

    def attach_image(self, source) -> None:
        if not self.vision_allowed():
            # The model can't see it, but Bardo can still strip its metadata.
            self.page._show_notice(
                self._i18n.t("chat.attach_no_vision_clean", model=self._orchestrator.model_manager.active_model),
                "warning",
            )
        path = save_attachment(source)
        if path:
            self.page._composer.add_attachment(path)

    def attach_file(self, file: str) -> None:
        """Route a dropped/picked file: images to vision, documents to text extraction."""
        if is_image_file(file):
            self.attach_image(file)
        elif is_document_file(file):
            path = save_document(file)
            if path:
                self.page._composer.add_attachment(path)
            else:
                self.page._show_notice(self._i18n.t("chat.attach_no_text", name=Path(file).name), "warning")
        elif Path(file).suffix.lower() in HEIC_SUFFIXES:
            # iPhone photo: the model cannot see it, but its metadata can be stripped.
            path = copy_attachment(file)
            if path:
                self.page._composer.add_attachment(path)
        else:
            self.page._show_notice(self._i18n.t("chat.attach_unsupported", name=Path(file).name), "warning")

    def on_attach_clicked(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted({*IMAGE_EXTENSIONS, *SUPPORTED_EXTENSIONS, *HEIC_SUFFIXES}))
        files, _ = QFileDialog.getOpenFileNames(
            self.page, self._i18n.t("chat.attach_title"), "", f"{self._i18n.t('chat.attach_filter')} ({patterns})"
        )
        for file in files:
            self.attach_file(file)

    def refresh_attach_button(self) -> None:
        vision = self._orchestrator.model_manager.supports_vision()
        button = self.page._composer.attach_button
        button.setEnabled(True)  # documents work with any model
        model = self._orchestrator.model_manager.active_model
        button.setToolTip(
            self._i18n.t("chat.attach_tooltip")
            if vision is not False
            else self._i18n.t("chat.attach_tooltip_docs_only", model=model)
        )

    def clean_images_turn(self, text: str, images: list[str], files: list[str] | None = None) -> None:
        """Strip the metadata of the attached images and hand the clean copies back."""
        self.page.history.commit_pending_clear()
        self.page._refresh_topic(pending_text=text)
        self.page._idle_reset_timer.stop()
        self.page._hide_suggestion()
        self.page._error_banner.setVisible(False)
        self.page._memory_notice.setVisible(False)
        self.page._composer.clear_silently()
        self.page._composer.clear_attachments()
        if not self.page._message_widgets:
            self.page._clear_message_widgets()
        self.page._maybe_day_separator(None)
        self.page._insert_bubble(self.page._make_bubble("user", text, images=images, files=files or []))

        result, answer = self._orchestrator.clean_attached_images(text, images, self.clean_reply, files=files)
        self.page._stage.flash_scene("polish" if result.success else "error")
        bubble = self.page._make_bubble("assistant", answer.content, message=answer)
        self.page._insert_bubble(bubble)
        bubble.set_sources(answer.sources, self._i18n.t("chat.sources"))
        self._orchestrator.activity_log.record(
            "home.activity.tool_executed",
            BardoState.SUCCESS if result.success else BardoState.ERROR,
            tool=self.page.tools.tool_label(result.tool_name),
            status=self._i18n.t(f"tools.audit.status.{'success' if result.success else 'error'}"),
        )
        self.page._set_mood(None)
        self._orchestrator.set_state(BardoState.SUCCESS if result.success else BardoState.IDLE)
        self.page._idle_reset_timer.start()
        self.page.history.refresh()
        self.page._refresh_context_meter()
        self.page._scroll_to_bottom()
        self.page.tools_updated.emit()

    def mention_roots(self) -> list[Path]:
        settings = self._orchestrator.settings
        folders = [settings.project_directory, *settings.knowledge_directories]
        roots = [Path(f).expanduser() for f in folders if f.strip()]
        roots += self._orchestrator.permissions.authorized_directories
        unique: list[Path] = []
        for root in roots:
            if root.is_dir() and root not in unique:
                unique.append(root)
        return unique

    def attach_mentions(self, text: str) -> tuple[list[str], list[str]]:
        """Files named as "@arquivo.py" in the message, read from the folders you allowed."""
        from interface.mentions import find_mentions, readable, resolve

        names = find_mentions(text)
        if not names:
            return [], []
        roots = self.mention_roots()
        attached: list[str] = []
        missing: list[str] = []
        for name in names:
            path = resolve(name, roots)
            copy = save_document(path) if path is not None and readable(path) else None
            if copy:
                attached.append(copy)
            else:
                missing.append(name)
        return attached, missing

    def clean_dropped_files(self, paths: list[str]) -> None:
        """Files dropped on the mascot: clean their metadata right away."""
        if self.page._is_generating():
            return
        images: list[str] = []
        documents: list[str] = []
        for path in paths:
            if is_image_file(path):
                copy = save_attachment(path)
                if copy:
                    images.append(copy)
            else:
                copy = save_document(path) or copy_attachment(path)
                if copy:
                    documents.append(copy)
        if images or documents:
            self.clean_images_turn(self._i18n.t("chat.drop_clean_prompt"), images, documents)

    def clean_reply(self, result: ToolResult) -> str:
        """Bardo's answer after cleaning images (Markdown)."""
        t = self._i18n.t
        if result.denied:
            return t("clean.reply.disabled")
        data = result.data
        lines: list[str] = []
        cleaned = data.get("items", [])
        if cleaned:
            removed = [t(f"clean.cat.{cat}") for cat in CATEGORIES if cat in data.get("removed", [])]
            lines.append(
                t("clean.reply.done_one" if len(cleaned) == 1 else "clean.reply.done_many", count=len(cleaned))
            )
            lines.append(t("clean.reply.removed", items=", ".join(removed)) if removed else t("clean.reply.nothing"))
            lines.append(t("clean.reply.where", folder=data.get("folder", "")))
        for problem in data.get("problems", []):
            lines.append(t("clean.reply.problem", name=problem.get("name", ""), error=problem.get("error", "")))
        if not cleaned:
            lines.append(t("clean.reply.failed"))
        return "\n\n".join(lines)
