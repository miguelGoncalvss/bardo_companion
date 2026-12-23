"""Modular tool registry with argument validation, permission checks, and audit logging."""

from __future__ import annotations

import copy
import json
import logging
import time
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field, ValidationError

from core.permissions import (
    ConfirmationCallback,
    PermissionLevel,
    PermissionManager,
    ToolConfirmationRequest,
)
from monitoring.system_monitor import SystemMonitor

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from knowledge.knowledge_base import KnowledgeBase
    from memory.reminders import ReminderStore

logger = logging.getLogger(__name__)


class ToolResult(BaseModel):
    """Structured outcome returned by every tool execution."""

    tool_name: str
    success: bool
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    denied: bool = False
    duration_ms: int = 0
    # The user said no to this call (as opposed to a rule that blocked it).
    refused_by_user: bool = False
    # Items left out when the result was shrunk to fit the context window (UI notice only).
    omitted: int = 0

    def to_llm_json(self, max_chars: int | None = None) -> str:
        """Serialize structured result cleanly for Ollama role='tool' messages.

        With ``max_chars`` a large result is shrunk to fit while staying valid JSON: the
        longest lists in ``data`` lose their last items (the model is told how many were
        left out), then long texts are shortened. A result that still does not fit is cut.
        """
        payload: dict[str, Any] = {
            "tool_name": self.tool_name,
            "success": self.success,
            "denied": self.denied,
            "summary": self.summary,
            "data": copy.deepcopy(self.data) if max_chars else self.data,
        }
        if self.error:
            payload["error"] = self.error
        text = json.dumps(payload, ensure_ascii=False)
        if max_chars is None or len(text) <= max_chars:
            return text
        return _shrink(payload, max_chars)


TRUNCATION_NOTE = "[resultado cortado para caber no contexto]"


def _shrink(payload: dict[str, Any], max_chars: int) -> str:
    data: dict[str, Any] = payload["data"]
    totals = {key: len(value) for key, value in data.items() if isinstance(value, list)}

    def dumps() -> str:
        return json.dumps(payload, ensure_ascii=False)

    text = dumps()
    # 1. Drop the tail of the biggest lists (results are ordered best first).
    while len(text) > max_chars:
        lists = [key for key, value in data.items() if isinstance(value, list) and len(value) > 1]
        if not lists:
            break
        key = max(lists, key=lambda k: len(json.dumps(data[k], ensure_ascii=False)))
        items = data[key]
        data[key] = items[: max(1, (len(items) * 2) // 3)]
        data["omitted"] = {k: totals[k] - len(data[k]) for k in totals if totals[k] > len(data[k])}
        text = dumps()
    # 2. Shorten long texts inside what is left.
    limit = 600
    while len(text) > max_chars and limit >= 100:
        _clip_strings(data, limit)
        limit //= 2
        text = dumps()
    if len(text) > max_chars:
        text = text[: max(0, max_chars - len(TRUNCATION_NOTE) - 1)] + " " + TRUNCATION_NOTE
    return text


def _clip_strings(value: Any, limit: int) -> Any:
    """Shorten every string longer than ``limit`` characters, in place."""
    if isinstance(value, dict):
        for key, item in value.items():
            value[key] = _clip_strings(item, limit)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            value[index] = _clip_strings(item, limit)
    elif isinstance(value, str) and len(value) > limit:
        return value[:limit] + "…"
    return value


class BaseTool(ABC):
    """Contract implemented by every modular Bardo tool."""

    name: str
    description: str
    args_schema: type[BaseModel]
    permission_level: PermissionLevel
    requires_confirmation: bool = False
    # Offered only while this other tool is enabled (read_web_page needs web_search).
    depends_on: str | None = None

    def refusal(self, args: BaseModel) -> str | None:
        """Why this call cannot work, checked before bothering the user with a confirmation."""
        return None

    def folder_needed(self, args: BaseModel) -> Path | None:
        """The folder this call has to look into, when it names one: if the user has not
        opened it up yet, he is asked in the conversation instead of getting a refusal."""
        return None

    def preview(self, args: BaseModel) -> dict[str, str]:
        """What to show the user in the confirmation, beyond the raw arguments."""
        return {}

    def to_ollama_schema(self) -> dict[str, Any]:
        """Export model-agnostic Ollama function calling schema."""
        raw_schema = self.args_schema.model_json_schema()
        parameters: dict[str, Any] = {
            "type": "object",
            "properties": raw_schema.get("properties", {}),
        }
        if "required" in raw_schema:
            parameters["required"] = raw_schema["required"]
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": parameters,
            },
        }

    @abstractmethod
    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        """Execute the validated tool logic and return a structured ToolResult."""


class ToolRegistry:
    """Stores registered tools and mediates safe, validated, audited execution."""

    def __init__(self, permissions: PermissionManager) -> None:
        self._permissions = permissions
        self._tools: dict[str, BaseTool] = {}
        # Told when the user opens up a folder or a program from the conversation.
        self.on_access_granted: Callable[[], None] | None = None

    @property
    def permissions(self) -> PermissionManager:
        return self._permissions

    def register(self, tool: BaseTool) -> None:
        if not tool.name or not tool.name.strip():
            raise ValueError("Tool name cannot be empty.")
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def get(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[BaseTool]:
        return list(self._tools.values())

    def get_ollama_tools(self) -> list[dict[str, Any]]:
        """Return Ollama tool schemas only for enabled tools."""
        if not self._permissions.tools_enabled:
            return []
        return [
            tool.to_ollama_schema()
            for tool in self._tools.values()
            if self._permissions.is_tool_enabled(tool.name)
            and (tool.depends_on is None or self._permissions.is_tool_enabled(tool.depends_on))
        ]

    def execute_tool(
        self,
        tool_name: str,
        raw_arguments: dict[str, Any] | None = None,
        confirmation_callback: ConfirmationCallback | None = None,
        conversation_id: str | None = None,
        ask_first: dict[str, str] | None = None,
    ) -> ToolResult:
        """``ask_first``: show this to the user before running, even if the tool normally
        runs without asking.

        Validate arguments, enforce permissions & confirmation, run handler, and log audit."""
        started = time.perf_counter()
        raw_args = raw_arguments if isinstance(raw_arguments, dict) else {}

        tool = self._tools.get(tool_name)
        if tool is None:
            msg = f"Unknown tool '{tool_name}'."
            self._permissions.log_audit(
                tool_name=tool_name,
                arguments=raw_args,
                decision="blocked",
                status="error",
                summary=msg,
                conversation_id=conversation_id,
            )
            return ToolResult(tool_name=tool_name, success=False, summary=msg, error=msg)

        if not self._permissions.is_tool_enabled(tool.name):
            msg = f"Tool '{tool.name}' is currently disabled by user permissions."
            self._permissions.log_audit(
                tool_name=tool.name,
                arguments=raw_args,
                decision="blocked",
                status="denied",
                summary=msg,
                conversation_id=conversation_id,
            )
            return ToolResult(
                tool_name=tool.name,
                success=False,
                denied=True,
                summary=msg,
                error=msg,
            )

        # Strict Pydantic argument validation
        try:
            validated_args = tool.args_schema.model_validate(raw_args)
        except ValidationError as exc:
            msg = f"Invalid arguments for '{tool.name}': {exc.errors()[0].get('msg', str(exc))}"
            self._permissions.log_audit(
                tool_name=tool.name,
                arguments=raw_args,
                decision="blocked",
                status="error",
                summary=msg,
                conversation_id=conversation_id,
            )
            return ToolResult(tool_name=tool.name, success=False, summary=msg, error=msg)

        clean_args_dict = validated_args.model_dump(mode="json")

        refused = self._ask_for_folder(tool, validated_args, clean_args_dict, confirmation_callback, conversation_id)
        if refused is not None:
            return refused

        # Require explicit user confirmation for sensitive tools
        decision = "auto_approved"
        if ask_first or tool.requires_confirmation or tool.permission_level == PermissionLevel.SENSITIVE_ACTION:
            if confirmation_callback is None:
                msg = f"Tool '{tool.name}' requires explicit user confirmation, which is unavailable."
                self._permissions.log_audit(
                    tool_name=tool.name,
                    arguments=clean_args_dict,
                    decision="denied",
                    status="denied",
                    summary=msg,
                    conversation_id=conversation_id,
                )
                return ToolResult(
                    tool_name=tool.name,
                    success=False,
                    denied=True,
                    summary=msg,
                    error=msg,
                )

            refusal = tool.refusal(validated_args)
            if refusal is not None:
                return ToolResult(tool_name=tool.name, success=False, summary=refusal, error=refusal)
            req = ToolConfirmationRequest(
                tool_name=tool.name,
                description=tool.description,
                permission_level=tool.permission_level,
                arguments=clean_args_dict,
                preview=ask_first or tool.preview(validated_args),
            )
            approved = False
            try:
                approved = bool(confirmation_callback(req))
            except Exception as exc:
                logger.exception("Confirmation callback failed for '%s': %s", tool.name, exc)
                approved = False

            if not approved:
                msg = f"Execution of '{tool.name}' was denied by the user."
                self._permissions.log_audit(
                    tool_name=tool.name,
                    arguments=clean_args_dict,
                    decision="denied",
                    status="denied",
                    summary=msg,
                    conversation_id=conversation_id,
                )
                return ToolResult(
                    tool_name=tool.name,
                    success=False,
                    denied=True,
                    refused_by_user=True,
                    summary=msg,
                    error=msg,
                )
            decision = "approved"

        # Execute the tool handler safely
        try:
            result = tool.execute(validated_args, self._permissions)
        except Exception as exc:
            logger.exception("Unhandled error executing tool '%s': %s", tool.name, exc)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            msg = f"Tool '{tool.name}' failed: {exc}"
            self._permissions.log_audit(
                tool_name=tool.name,
                arguments=clean_args_dict,
                decision=decision,
                status="error",
                summary=msg,
                conversation_id=conversation_id,
                duration_ms=elapsed_ms,
            )
            return ToolResult(
                tool_name=tool.name,
                success=False,
                summary=msg,
                error=str(exc),
                duration_ms=elapsed_ms,
            )

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        result.duration_ms = elapsed_ms
        if result.data.pop("access_granted", False) and self.on_access_granted is not None:
            self.on_access_granted()

        audit_decision = "blocked" if result.denied else decision
        audit_status = "denied" if result.denied else ("success" if result.success else "error")
        self._permissions.log_audit(
            tool_name=tool.name,
            arguments=clean_args_dict,
            decision=audit_decision,
            status=audit_status,
            summary=result.summary,
            conversation_id=conversation_id,
            duration_ms=elapsed_ms,
        )
        return result


    def _ask_for_folder(
        self,
        tool: BaseTool,
        args: BaseModel,
        shown: dict[str, Any],
        confirm: ConfirmationCallback | None,
        conversation_id: str | None,
    ) -> ToolResult | None:
        """Offer to open up a folder the call needs. A result only when the user said no."""
        from tools.known_places import may_offer

        folder = tool.folder_needed(args)
        if folder is None or confirm is None or self._permissions.is_path_authorized(folder):
            return None
        if not folder.is_dir() or not may_offer(folder):
            return None  # the tool itself explains what is wrong
        request = ToolConfirmationRequest(
            tool_name=tool.name,
            description=tool.description,
            permission_level=tool.permission_level,
            arguments=shown,
            preview={"kind": "folder", "folder": str(folder.resolve())},
        )
        try:
            allowed = bool(confirm(request))
        except Exception as exc:
            logger.exception("Asking for the folder failed for '%s': %s", tool.name, exc)
            allowed = False
        if allowed:
            self._permissions.add_authorized_directory(str(folder))
            if self.on_access_granted is not None:
                self.on_access_granted()
            return None
        msg = f"The user did not allow access to {folder}. Do not try again; ask what to do instead."
        self._permissions.log_audit(
            tool_name=tool.name,
            arguments=shown,
            decision="denied",
            status="denied",
            summary=msg,
            conversation_id=conversation_id,
        )
        return ToolResult(
            tool_name=tool.name, success=False, denied=True, refused_by_user=True, summary=msg, error=msg
        )


def create_default_tool_registry(
    permissions: PermissionManager,
    system_monitor: SystemMonitor | None = None,
    knowledge_base: KnowledgeBase | None = None,
    reminder_store: ReminderStore | None = None,
    notes_dir: Path | None = None,
    on_note_saved: Callable[[Path], None] | None = None,
) -> ToolRegistry:
    """Build and populate the default Bardo tool registry."""
    from tools.app_launcher import OpenApplicationTool
    from tools.file_search import FileSearchTool
    from tools.storage_analyzer import StorageAnalyzerTool
    from tools.system_info import SystemInfoTool

    registry = ToolRegistry(permissions=permissions)
    registry.register(SystemInfoTool(monitor=system_monitor or SystemMonitor()))
    registry.register(FileSearchTool())
    registry.register(OpenApplicationTool(permissions=permissions))
    registry.register(StorageAnalyzerTool())
    if knowledge_base is not None:
        from tools.knowledge_search import ConversationSearchTool, KnowledgeSearchTool, ListKnowledgeTool

        registry.register(KnowledgeSearchTool(knowledge_base))
        registry.register(ListKnowledgeTool(knowledge_base))
        registry.register(ConversationSearchTool(knowledge_base))
    from tools.process_list import ProcessListTool
    from tools.web_search import ReadWebPageTool, WebSearchTool

    registry.register(ProcessListTool())
    web_search = WebSearchTool()
    registry.register(web_search)
    registry.register(ReadWebPageTool(web_search))
    from tools.file_reader import ReadFileTool
    from tools.organizer import OrganizeFolderTool, PlanFolderTool, UndoOrganizeTool

    registry.register(ReadFileTool())
    registry.register(PlanFolderTool())
    registry.register(OrganizeFolderTool())
    registry.register(UndoOrganizeTool())
    if reminder_store is not None:
        from tools.reminders import CancelReminderTool, ListRemindersTool, SetReminderTool

        registry.register(SetReminderTool(reminder_store))
        registry.register(ListRemindersTool(reminder_store))
        registry.register(CancelReminderTool(reminder_store))
        from tools.notebook import NotebookAddTool, NotebookDoneTool, NotebookListTool

        for notebook_tool in (NotebookAddTool, NotebookListTool, NotebookDoneTool):
            registry.register(notebook_tool(reminder_store.notebook))
    if notes_dir is not None:
        from tools.notes import SaveNoteTool

        registry.register(SaveNoteTool(notes_dir, on_note_saved))
    return registry
