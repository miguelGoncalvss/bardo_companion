"""Tools running during a reply, and the permission questions they ask in the chat."""

from __future__ import annotations

import json
import threading
from typing import TYPE_CHECKING

from core.permissions import ToolConfirmationRequest
from core.states import BardoState
from core.workshop import money
from interface.components.confirm_card import ConfirmCard
from interface.components.sticky import when_text
from interface.pages.chat_part import ChatPart
from interface.styles.theme import set_tone
from tools.project_files import PROJECT_TOOLS
from tools.registry import ToolResult

if TYPE_CHECKING:
    from interface.pages.chat_page import ChatPage

PROJECT_TOOL_NAMES = frozenset({*(tool.name for tool in PROJECT_TOOLS), "run_project_tests"})


class ChatTools(ChatPart):
    """Tools running during a reply, and the permission questions they ask in the chat."""

    SEARCH_TOOLS = ("search_knowledge", "list_knowledge_documents", "search_conversations", "web_search")

    def __init__(self, page: ChatPage) -> None:
        super().__init__(page)
        self.card: ConfirmCard | None = None  # permission Bardo is waiting for
        self.subject = ""

    def tool_label(self, tool_name: str) -> str:
        key = f"tools.name.{tool_name}"
        label = self._i18n.t(key)
        return tool_name if label == key else label

    def notebook_reply(self, result: ToolResult) -> str:
        """What was written, exactly as it was kept."""
        t = self._i18n.t
        if not result.success:
            return t("notebook.reply.failed", error=result.error or "")
        if result.tool_name == "print_quote":
            return self._quote_reply(result)
        if result.tool_name == "print_job_move":
            stage = result.data["step"]
            text = t(f"workshop.reply.{stage}", title=result.data["title"])
            return f"{text} {t('workshop.reply.counted')}" if result.data["wear_counted"] else text
        notebook = self._orchestrator.notebook
        if result.tool_name == "notebook_done":
            sticky = notebook.get(int(result.data["id"]))
            text = sticky.text if sticky is not None else ""
            if sticky is not None and not sticky.done:  # it repeats: say when it comes back
                return t("notebook.reply.done_repeats", text=text, when=when_text(self._i18n, sticky))
            return t("notebook.reply.done", text=text)
        lines = []
        for item in result.data["added"]:
            sticky = notebook.get(int(item["id"]))
            if sticky is not None:
                when = when_text(self._i18n, sticky)
                lines.append(f"- **{sticky.text}**" + (f" · {when}" if when else ""))
        timed = any(item.get("when") for item in result.data["added"])
        return t("notebook.reply.reminder" if timed else "notebook.reply.added") + "\n\n" + "\n".join(lines)

    def _quote_reply(self, result: ToolResult) -> str:
        t, data, language = self._i18n.t, result.data, self._i18n.language
        rows = [f"| {t('workshop.reply.what')} | {t('workshop.reply.value')} |", "|---|---:|"]
        rows += [f"| {t(f'workshop.line.{name}')} | {money(v, language)} |" for name, v in data["costs_brl"].items()]
        rows.append(f"| **{t('workshop.reply.cost')}** | **{money(data['cost_brl'], language)}** |")
        price = money(data["charge_brl"], language)
        text = t("workshop.reply.price", value=price, profit=money(data["profit_brl"], language))
        if data["charge_per_piece_brl"] < data["charge_brl"]:
            text += " " + t("workshop.each", value=money(data["charge_per_piece_brl"], language)) + "."
        if not data["prices_reviewed_by_user"]:
            text += "\n\n" + t("workshop.reply.example")
        return text + "\n\n" + "\n".join(rows)

    def on_tool_started(self, tool_name: str, args: object) -> None:
        self.page._set_mood("searching" if tool_name in self.SEARCH_TOOLS else "tool", tool_name)
        self.page._stage.tool_started(tool_name)
        self._orchestrator.set_state(BardoState.EXECUTING)
        path = args.get("path") if isinstance(args, dict) and tool_name in PROJECT_TOOL_NAMES else None
        label = self.tool_label(tool_name) + (f" · {str(path)[:80]}" if path else "")
        self.page._stream_status.setText(self._i18n.t("chat.tool_executing", tool=label))
        self.page._stream_status.setVisible(True)

    def on_tool_finished(self, result: ToolResult) -> None:
        if result.success and self.page._active_assistant_bubble is not None:
            # Screenshots and clean copies of photos show in the reply as thumbnails.
            image = result.data.get("image_path")
            shown = ([str(image)] if image else []) + [str(p) for p in result.data.get("clean_images", [])]
            if shown:
                self.page._active_assistant_bubble.add_images(shown)
        if result.tool_name == "run_project_tests" and not result.denied:
            self.page._stage.tests_finished(bool(result.data.get("passed")))
        status_key = "denied" if result.denied else ("success" if result.success else "error")
        self._orchestrator.activity_log.record(
            "home.activity.tool_executed",
            BardoState.SUCCESS if result.success else BardoState.ERROR,
            tool=result.tool_name,
            status=self._i18n.t(f"tools.audit.status.{status_key}"),
        )
        self.page._memory_notice.setText(
            self._i18n.t(
                "chat.tool_used" if result.success else ("chat.tool_denied" if result.denied else "chat.tool_failed"),
                tool=self.tool_label(result.tool_name),
            )
        )
        set_tone(self.page._memory_notice, "success" if result.success else "warning")
        if result.success and result.omitted:
            self.page._memory_notice.setText(
                self._i18n.t("chat.tool_trimmed", tool=self.tool_label(result.tool_name), omitted=result.omitted)
            )
            set_tone(self.page._memory_notice, "info")
        self.page._reveal_notice()
        self._orchestrator.set_state(BardoState.THINKING)
        self.page._set_mood("thinking")
        self.page._stream_status.setVisible(False)
        self.page.tools_updated.emit()

    def on_confirmation_requested(
        self,
        req: ToolConfirmationRequest,
        wait_event: threading.Event,
        decision_box: list[bool],
    ) -> None:
        """Ask inside the conversation, under the reply being written."""
        t = self._i18n.t
        label = self.tool_label(req.tool_name)
        kind = req.preview.get("kind", "")
        if kind:  # access to a folder, a program or the web: {folder} | {name, program} | {query}
            title = t(f"chat.access.{kind}_title", name=req.preview.get("name", ""))
            what = req.preview.get("folder") or req.preview.get("program") or req.preview.get("query", "")
            details, note = "", t(f"chat.access.{kind}_note")
        elif req.preview:
            what = req.preview.get("command", "")
            details, note = req.preview.get("folder", ""), t("project.run_note")
            title = t("project.run_title")
        else:
            item = f"tools.item.{req.tool_name}.name"
            name = t(item)
            title = t("chat.confirm.title", tool=label if name == item else name)
            what, details, note = self.readable_arguments(req.arguments), "", ""
        card = ConfirmCard(
            title, what, details, note, allow=t("chat.confirm.allow"), deny=t("chat.confirm.deny"), parent=self.page
        )
        self.card = card

        def answer(allowed: bool) -> None:
            decision_box[0] = allowed
            self.settle_confirmation("allowed" if allowed else "denied")
            wait_event.set()

        card.answered.connect(answer)
        self.subject = " ".join((what if req.preview else title).split())[:120]
        self.page._messages_layout.insertWidget(max(0, self.page._messages_layout.count() - 1), card)
        card.appear()
        self.page._schedule_place_stage()
        self.page._stream_status.setText(t("chat.confirm.waiting"))
        self.page._scroll_timer.start()  # always bring the question into view, even with auto-scroll off
        self.page.attention_requested.emit(title, self.subject)

    @staticmethod
    def readable_arguments(arguments: dict) -> str:
        """The request in plain lines; long texts are cut, saying how long they are."""
        lines = []
        for key, value in arguments.items():
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            if value in (None, "", [], {}):
                continue
            if len(text) > 600:
                text = f"{text[:600]}… ({len(text)})"
            lines.append(f"{key}: {text}")
        return "\n".join(lines)

    def settle_confirmation(self, outcome: str) -> None:
        card, self.card = self.card, None
        self.page._schedule_place_stage()
        if card is not None:
            card.settle(self._i18n.t(f"chat.confirm.{outcome}", what=self.subject))
            self.page._stream_status.setText(self._i18n.t("chat.confirm.going_on"))
