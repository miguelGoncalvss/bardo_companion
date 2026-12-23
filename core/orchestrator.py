"""Top-level non-UI application orchestrator for Bardo."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from ai.model_manager import ModelManager
from ai.ollama_client import OllamaClient
from ai.ollama_launcher import ensure_running
from ai.prompts import CUSTOM_PREFIX, PersonalityProfile, PromptBuilder
from ai.schemas import ChatMessage, ChatOptions, HealthStatus
from config.settings import (
    AppSettings,
    SettingsStore,
    get_default_data_dir,
    get_user_data_dir,
    resolve_database_path,
)
from core.assistant import BardoAssistant, ContextUsage
from core.context import Conversation, ConversationRepository
from core.events import ActivityLog
from core.notebook_commands import parse_command
from core.permissions import PermissionManager
from core.router import RouteDecision, choose_model
from core.states import BardoState
from core.workshop import parse_quote, parse_step
from core.workshop_facts import Facts, Shop, about_workshop, briefing, wants_action
from core.workshop_guide import advice
from core.workspace import Workspace, folder_problem
from knowledge.embedder import Embedder
from knowledge.knowledge_base import IndexReport, KnowledgeBase
from localization.i18n import TranslationManager
from memory.activity_store import SQLiteActivityStore
from memory.conversation_store import SQLiteConversationRepository
from memory.database import DatabaseManager
from memory.long_term import LongTermMemory, MemoryCategory, MemoryItem, MemorySource
from memory.notebook import Notebook
from memory.organizer import Conflict, find_conflicts, find_duplicates, group_profile
from memory.reminders import ReminderStore
from memory.short_term import ShortTermMemory
from memory.workshop import Workshop
from monitoring.system_monitor import SystemMonitor
from tools.plugins import PluginManager
from tools.registry import ToolRegistry, ToolResult, create_default_tool_registry

logger = logging.getLogger(__name__)

WEB_SEARCH_TOOL = "web_search"

StateListener = Callable[[BardoState], None]
# The strong model is loaded only for hard questions and freed soon after (RAM is scarce).
STRONG_MODEL_KEEP_ALIVE = "5m"


class BardoOrchestrator:
    """Wires together settings, localization, AI engine, SQLite memory, tools, and operational state."""

    def __init__(
        self,
        settings_store: SettingsStore | None = None,
        conversation_repo: ConversationRepository | None = None,
        client: OllamaClient | None = None,
        db_manager: DatabaseManager | None = None,
        db_path: Path | str | None = None,
        system_monitor: SystemMonitor | None = None,
        plugins_dir: Path | None = None,
    ) -> None:
        self.settings_store = settings_store or SettingsStore()
        self.settings: AppSettings = self.settings_store.load()

        self.i18n = TranslationManager(initial_language=self.settings.language)
        self.activity_log = ActivityLog()

        effective_db_path = db_path if db_path is not None else resolve_database_path(self.settings.database_path)
        self.db = db_manager or DatabaseManager(db_path=effective_db_path)

        if conversation_repo is not None:
            repo: ConversationRepository = conversation_repo
        else:
            sqlite_repo = SQLiteConversationRepository(self.db)
            if db_manager is None and db_path is None:
                legacy_json = get_default_data_dir() / "conversations.json"
                sqlite_repo.migrate_from_json(legacy_json)
            repo = sqlite_repo

        self.short_term = ShortTermMemory(
            repository=repo,
            max_context_messages=self.settings.max_context_messages,
        )
        self.context = self.short_term
        self.long_term = LongTermMemory(self.db)

        self.system_monitor = system_monitor or SystemMonitor()
        self.permissions = PermissionManager(
            db=self.db,
            authorized_directories=self.settings.authorized_directories,
            allowed_applications=self.settings.allowed_applications,
            disabled_tools=self._effective_disabled_tools(self.settings),
            tools_enabled=self.settings.enable_tools,
        )
        self.knowledge = KnowledgeBase(self.db)
        self.notebook = Notebook(self.db)
        self.reminders = ReminderStore(self.db, self.notebook)
        self.workshop = Workshop(self.db)
        self.tool_registry: ToolRegistry = create_default_tool_registry(
            permissions=self.permissions,
            system_monitor=self.system_monitor,
            knowledge_base=self.knowledge,
            reminder_store=self.reminders,
            notes_dir=Path(self.settings.notes_directory),
            on_note_saved=self._on_note_saved,
        )
        from tools.image_metadata import CleanImageMetadataTool
        from tools.workshop import PrintJobAddTool, PrintJobMoveTool, PrintJobsTool, PrintQuoteTool

        self.tool_registry.register(PrintQuoteTool(self.workshop, lambda: self.settings.workshop))
        for workshop_tool in (PrintJobsTool, PrintJobAddTool, PrintJobMoveTool):
            self.tool_registry.register(workshop_tool(self.workshop))
        self.tool_registry.register(
            CleanImageMetadataTool(
                output_dir=lambda: Path(self.settings.clean_images_directory).expanduser(),
                attached_images=self.last_attached_images,
            )
        )

        self.tool_registry.on_access_granted = self.persist_permissions

        # Set by the real app's window: tests and scripts never open programs.
        self.opens_ollama = False
        self.client = client or OllamaClient(
            base_url=self.settings.ollama_base_url,
            connect_timeout=self.settings.connect_timeout_seconds,
            request_timeout=self.settings.request_timeout_seconds,
        )
        self.model_manager = ModelManager(
            client=self.client,
            active_model=self.settings.default_model,
        )
        self.prompt_builder = PromptBuilder(
            PersonalityProfile.from_preset(
                self.settings.personality_preset, self.settings.personality_instructions, self.settings.custom_styles
            )
        )
        self.assistant = BardoAssistant(
            client=self.client,
            model_manager=self.model_manager,
            context_manager=self.short_term,
            prompt_builder=self.prompt_builder,
            long_term_memory=self.long_term,
            tool_registry=self.tool_registry,
            enable_long_term_memory=self.settings.enable_long_term_memory,
            max_recalled_memories=self.settings.max_recalled_memories,
        )
        self.assistant.workshop_brief = self._workshop_brief

        from tools.project_files import PROJECT_TOOLS
        from tools.project_tests import RunProjectTestsTool

        self._workspaces: dict[tuple[str, str], Workspace] = {}
        self.assistant.workspace_for = self.workspace_for
        self.assistant.project_web = self.settings.project_web_search
        for project_tool in PROJECT_TOOLS:
            self.tool_registry.register(project_tool(lambda: self.assistant.turn_workspace))
        self.tool_registry.register(
            RunProjectTestsTool(lambda: self.assistant.turn_workspace, lambda: self.assistant.is_cancelled)
        )

        self.model_manager.extra_models = [self.settings.strong_model.strip()]
        knowledge_tool = self.tool_registry.get("search_knowledge")
        if knowledge_tool is not None:
            knowledge_tool.scope_provider = lambda: self.assistant.knowledge_scope  # type: ignore[attr-defined]
        self.plugins = PluginManager(plugins_dir or get_user_data_dir() / "plugins", self.tool_registry)
        self.plugins.load_enabled(self.settings.enabled_plugins)
        self.embedder: Embedder | None = None
        self._configure_embedder()

        self._state: BardoState = BardoState.IDLE
        self._state_listeners: list[StateListener] = []
        self._last_health: HealthStatus | None = None

        self.activity_log.attach_store(SQLiteActivityStore(self.db))
        self.organize_memories()
        self.activity_log.record("home.activity.app_started", BardoState.IDLE)

    @property
    def state(self) -> BardoState:
        return self._state

    @property
    def last_health(self) -> HealthStatus | None:
        return self._last_health

    def set_state(self, new_state: BardoState) -> None:
        if new_state == self._state:
            return
        self._state = new_state
        for listener in list(self._state_listeners):
            try:
                listener(new_state)
            except Exception as exc:
                logger.exception("Error in state listener: %s", exc)

    def subscribe_state(self, listener: StateListener) -> None:
        if listener not in self._state_listeners:
            self._state_listeners.append(listener)

    def unsubscribe_state(self, listener: StateListener) -> None:
        if listener in self._state_listeners:
            self._state_listeners.remove(listener)

    def update_health(self, status: HealthStatus) -> None:
        """Record a freshly fetched Ollama health snapshot."""
        self._last_health = status
        if status.available:
            self.activity_log.record(
                "home.activity.ollama_connected",
                BardoState.SUCCESS,
                count=len(status.models),
            )
        else:
            self.activity_log.record(
                "home.activity.ollama_offline",
                BardoState.ERROR,
                url=status.base_url,
            )

    def save_memory_item(
        self,
        content: str,
        category: MemoryCategory = "explicit",
        importance: int = 4,
        source: MemorySource = "manual_ui",
        tags: list[str] | None = None,
    ) -> MemoryItem:
        """Persist a long-term memory item and log the activity."""
        item = self.long_term.add_memory(
            content=content,
            category=category,
            importance=importance,
            source=source,
            tags=tags,
        )
        preview = item.content[:60] + ("..." if len(item.content) > 60 else "")
        self.activity_log.record("home.activity.memory_saved", BardoState.SUCCESS, text=preview)
        self.organize_memories()
        return item

    # ----- memory upkeep ---------------------------------------------------------

    def organize_memories(self) -> int:
        """Merge memories that say the same thing; returns how many were folded away."""
        model = self.embedder.model if self.embedder is not None else None
        merged = 0
        try:
            for merge in find_duplicates(self.long_term.list_memories(limit=2000), model):
                self.long_term.merge_memories(merge.keep.id, [m.id for m in merge.remove])
                merged += len(merge.remove)
        except Exception as exc:
            logger.warning("Memory organizing failed: %s", exc)
        if merged:
            self.activity_log.record("home.activity.memories_merged", BardoState.SUCCESS, count=merged)
        return merged

    def memory_conflicts(self) -> list[Conflict]:
        return find_conflicts(self.long_term.list_memories(limit=2000), set(self.settings.dismissed_conflicts))

    def resolve_conflict(self, conflict: Conflict, keep_id: str) -> None:
        """Keep one memory of a contradiction and delete the others."""
        for memory in conflict.memories:
            if memory.id != keep_id:
                self.long_term.delete_memory(memory.id)
        self.activity_log.record("home.activity.conflict_resolved", BardoState.SUCCESS)

    def dismiss_conflict(self, conflict: Conflict) -> None:
        """Both memories are true (e.g. two homes): stop asking about this pair."""
        self.update_settings(dismissed_conflicts=sorted({*self.settings.dismissed_conflicts, conflict.key}))

    # ----- memory suggestions left unanswered (Memória › Sugestões) -----------------------

    MAX_MEMORY_SUGGESTIONS = 20

    def memory_suggestions(self) -> list[tuple[str, str]]:
        return [(str(s.get("text", "")), str(s.get("category", "fact"))) for s in self.settings.memory_suggestions]

    def add_memory_suggestion(self, text: str, category: str) -> None:
        """Keep an offer the user did not answer in the chat, to review later."""
        text = " ".join(text.split())
        if not text or any(s.get("text", "").lower() == text.lower() for s in self.settings.memory_suggestions):
            return
        kept = [*self.settings.memory_suggestions, {"text": text, "category": category}]
        self.update_settings(memory_suggestions=kept[-self.MAX_MEMORY_SUGGESTIONS :])

    def drop_memory_suggestion(self, text: str) -> None:
        remaining = [s for s in self.settings.memory_suggestions if s.get("text", "").lower() != text.lower()]
        if len(remaining) != len(self.settings.memory_suggestions):
            self.update_settings(memory_suggestions=remaining)

    def accept_memory_suggestion(self, text: str, category: str) -> None:
        self.save_memory_item(content=text, category=category, importance=4, source="assistant_note")  # type: ignore[arg-type]
        self.drop_memory_suggestion(text)

    def memory_profile(self) -> dict[str, list[MemoryItem]]:
        return group_profile(self.long_term.list_memories(limit=2000))

    def delete_memory_item(self, memory_id: str) -> bool:
        """Delete a single long-term memory item and record the action."""
        deleted = self.long_term.delete_memory(memory_id)
        if deleted:
            self.activity_log.record("home.activity.memory_deleted", BardoState.IDLE)
        return deleted

    def ensure_ollama(
        self, on_starting: Callable[[], None] | None = None, cancelled: Callable[[], bool] = lambda: False
    ) -> None:
        """Open Ollama if it is installed here and closed (blocks until it answers)."""
        if self.opens_ollama and self.settings.auto_start_ollama:
            ensure_running(self.settings.ollama_base_url, on_starting, cancelled)

    def persist_permissions(self) -> None:
        """Synchronize PermissionManager changes back into persistent AppSettings."""
        self.settings = self.settings.model_copy(
            update={
                "enable_tools": self.permissions.tools_enabled,
                "authorized_directories": [str(p) for p in self.permissions.authorized_directories],
                "allowed_applications": dict(self.permissions.allowed_applications),
                "disabled_tools": sorted(self.permissions.disabled_tools - {WEB_SEARCH_TOOL}),
                "web_search_enabled": WEB_SEARCH_TOOL not in self.permissions.disabled_tools,
            }
        )
        self.settings_store.save(self.settings)
        self.activity_log.record("home.activity.permissions_updated", BardoState.SUCCESS)

    def _calibration_key(self, model: str | None = None) -> str:
        return f"{model or self.model_manager.active_model}@{self.settings.context_window}"

    def calibration_for(self, model: str | None = None) -> dict:
        """The saved calibration of ``model`` at the current context size ({} if none)."""
        key = self._calibration_key(model)
        saved = self.settings.calibrations.get(key)
        if saved is not None:
            return saved
        if self.settings.calibrated_for == key:  # saved before per-model calibrations existed
            return {
                "num_gpu": self.settings.gpu_layers,
                "num_thread": self.settings.cpu_threads,
                "summary": self.settings.calibration_summary,
            }
        return {}

    def performance_options(self, model: str | None = None) -> dict[str, int]:
        """GPU layers / CPU threads measured for this model and context (empty = Ollama decides)."""
        saved = self.calibration_for(model)
        return {k: int(v) for k in ("num_gpu", "num_thread") if (v := saved.get(k)) is not None}

    def models_to_calibrate(self) -> list[str]:
        """The everyday model, plus the strong one when hard questions are routed to it."""
        models = [self.model_manager.active_model]
        strong = self.settings.strong_model.strip()
        if self.settings.model_routing and strong and strong not in models:
            models.append(strong)
        for coder in (self.coding_model_ready(), self.heavy_coding_model_ready()):
            if coder and coder not in models:
                models.append(coder)
        return models

    def _keep_alive(self) -> str | None:
        if self.settings.keep_model_ready:
            return "-1m"  # negative = stays loaded while Bardo is open; released on exit (release_model)
        minutes = self.settings.keep_alive_minutes
        return f"{minutes}m" if minutes > 0 else None

    def current_chat_options(self) -> ChatOptions:
        perf = self.performance_options()
        return ChatOptions(
            temperature=self.settings.temperature,
            num_ctx=self.settings.context_window,
            think=self.model_manager.resolve_think(self.settings.think_enabled),
            keep_alive=self._keep_alive(),
            num_gpu=perf.get("num_gpu"),
            num_thread=perf.get("num_thread"),
        )

    def calibrate_performance(self, progress=None, cancel=None):
        """Benchmark GPU layers and CPU threads for the active model; save the fastest."""
        from ai.calibrate import PROMPT, calibrate

        result = None
        for model in self.models_to_calibrate():
            if cancel is not None and cancel.is_set():
                break
            for other in self.models_to_calibrate():
                self.client.unload(other)

            def run(options: dict, _model: str = model) -> dict:
                self.client.unload(_model)  # each setting needs a fresh load
                return self.client.run_raw(_model, PROMPT, options, keep_alive="2m")

            def report(done: int, total: int, label: str, _model: str = model) -> None:
                if progress is not None:
                    progress(done, total, f"{label}@{_model}")

            result = calibrate(run, self.settings.context_window, progress=report, cancel=cancel)
            if result.generate_tps > 0:
                summary = (
                    f"{model}: {result.layers if result.layers is not None else 'auto'} camadas na GPU · "
                    f"{result.threads or 'auto'} threads · {result.generate_tps:.1f} tok/s "
                    f"(antes {result.baseline_tps:.1f})"
                )
                calibrations = {
                    **self.settings.calibrations,
                    self._calibration_key(model): {
                        "num_gpu": result.layers,
                        "num_thread": result.threads,
                        "summary": summary,
                    },
                }
                self.update_settings(calibrations=calibrations, calibration_summary=summary)
            self.client.unload(model)
        self.preload_model()
        return result

    def preload_model(self) -> None:
        """Load the chat model now so the first question does not wait for it."""
        model = self.model_manager.active_model
        options: dict = {"num_ctx": self.settings.context_window, **self.performance_options(model)}
        try:
            self.client.preload(model, options, self._keep_alive())
        except Exception as exc:
            logger.info("Could not preload %s: %s", model, exc)

    def release_model(self) -> None:
        """Free the GPU when Bardo closes (the model was kept loaded while it was open)."""
        if self.settings.keep_model_ready:
            self.client.unload(self.model_manager.active_model)

    def clean_attached_images(
        self, text: str, images: list[str], reply: Callable[[ToolResult], str], files: list[str] | None = None
    ) -> tuple[ToolResult, ChatMessage]:
        """Strip the metadata of images the user just sent, without asking the model.

        Records the user's message, runs clean_image_metadata (audited like any tool call)
        and records ``reply(result)`` as Bardo's answer, with the clean copies as sources.
        """
        from core.assistant import sources_from_tools

        self.context.append_message(
            ChatMessage(role="user", content=text, images=list(images), files=list(files or []))
        )
        result = self.tool_registry.execute_tool(
            "clean_image_metadata", {}, conversation_id=self.context.active_conversation.id
        )
        answer = ChatMessage(role="assistant", content=reply(result), sources=sources_from_tools([result]))
        self.context.append_message(answer)
        return result, answer

    def shop_now(self) -> Shop:
        """The workshop as it is at this moment."""
        return Shop(
            open=self.workshop.jobs(),
            delivered=self.workshop.delivered(1000),
            printer=self.workshop.printer(),
            resins=self.workshop.resins(),
            rules=self.settings.workshop,
            now=datetime.now().astimezone(),
            language=self.settings.language,
        )

    def _workshop_brief(self, text: str, before: str, said: tuple[str, ...]) -> tuple[str, frozenset[str]] | None:
        shop = self.shop_now()
        if not about_workshop(text, shop, bool(before)):
            return None
        tools = frozenset({"print_quote", "print_job_add", "print_job_move"}) if wants_action(text) else frozenset()
        known = advice(text, shop.language)
        return briefing(known or Facts(shop).about(text, before, said), shop.language), tools

    def _clear_request(self, text: str) -> tuple[str, dict] | None:
        """(tool, arguments) for words that leave no doubt."""
        step = parse_step(text, self.workshop.jobs())
        if step is not None:
            return "print_job_move", {"id": step[0], "step": step[1]}
        inputs = parse_quote(text)
        if inputs is not None:
            args = {"ml": inputs.ml, "hours": inputs.minutes / 60, "pieces": inputs.pieces}
            return "print_quote", {**args, "paint_hours": inputs.paint_minutes / 60}
        command = parse_command(text, self.notebook.open())
        if command is None:
            return None
        if command.done_id:
            return "notebook_done", {"id": command.done_id}
        return "notebook_add", {"items": command.items, "kind": command.kind}

    def write_in_notebook(
        self, text: str, reply: Callable[[ToolResult], str]
    ) -> Callable[[], tuple[ToolResult, ChatMessage]] | None:
        """A clear request ("anota…", "me lembra…", "quanto cobrar por 45 ml e 6h?"), done without the model.

        Returns what to run (it records the message, the tool call and the answer), or None
        when the words are not such a request.
        """
        if self.workspace_for(self.context.active_conversation) is not None:
            return None
        found = self._clear_request(text)
        if found is None or not self.permissions.is_tool_enabled(found[0]):
            return None
        tool, args = found

        def run() -> tuple[ToolResult, ChatMessage]:
            self.context.append_message(ChatMessage(role="user", content=text))
            result = self.tool_registry.execute_tool(
                tool, args, conversation_id=self.context.active_conversation.id
            )
            answer = ChatMessage(role="assistant", content=reply(result))
            self.context.append_message(answer)
            return result, answer

        return run

    def last_attached_images(self) -> list[tuple[Path, str]]:
        """(original file, name) of the images attached to the latest user message.

        Attachments are downscaled copies; the full-size file the user picked is read when
        it still exists (see tools.image_metadata.origin_of).
        """
        from tools.image_metadata import DOCUMENT_SUFFIXES, HEIC_SUFFIXES, origin_of

        for message in reversed(self.context.active_conversation.messages):
            if message.role == "user":
                items = [origin_of(path) for path in message.images]
                for path in message.files:  # attached PDF / Office documents (exact copies)
                    copy = Path(path)
                    if copy.suffix.lower() in DOCUMENT_SUFFIXES | HEIC_SUFFIXES:
                        prefix, _, rest = copy.name.partition("-")
                        items.append((copy, rest if len(prefix) == 8 and rest else copy.name))
                return items
        return []

    # ----- BardoCode: the project folder of a conversation ------------------------------

    def workspace_for(self, conversation: Conversation) -> Workspace | None:
        """The folder BardoCode may work in here, or None (not chosen, or it no longer exists)."""
        folder = conversation.workspace
        if not folder or folder_problem(Path(folder)) is not None:
            return None
        key = (conversation.id, folder)
        if key not in self._workspaces:
            # The originals kept for "Desfazer" live beside the database, never in the project.
            beside = self.db.db_path.parent if self.db.db_path is not None else get_user_data_dir()
            journal = beside / "projetos_desfazer" / conversation.id
            self._workspaces[key] = Workspace(Path(folder), journal)
        return self._workspaces[key]

    def choose_workspace(self, folder: str) -> str | None:
        """Give this conversation a project folder ("" takes it away); returns the problem, if any."""
        if folder:
            problem = folder_problem(Path(folder))
            if problem is not None:
                return problem
            folder = str(Path(folder).expanduser().resolve())
        self.context.set_workspace(self.context.active_conversation.id, folder)
        return None

    def _installed(self, model: str) -> str:
        model = model.strip()
        return model if model and self.model_manager.is_model_installed(model) else ""

    def coding_model_ready(self) -> str:
        """The programming model for code requests, if it is installed ("" otherwise)."""
        return self._installed(self.settings.coding_model)

    def heavy_coding_model_ready(self) -> str:
        """The model behind the "Programador" button (falls back to the everyday coder)."""
        return self._installed(self.settings.coding_model_heavy) or self.coding_model_ready()

    def route(
        self, text: str, has_images: bool = False, has_documents: bool = False, force_coding: bool = False
    ) -> RouteDecision:
        """Which model answers this message (routing off → always the default model)."""
        from core.router import is_code_request

        if not has_images:
            if force_coding and (heavy := self.heavy_coding_model_ready()):
                return RouteDecision(heavy, "coding_heavy")
            coder = self.coding_model_ready()
            in_project = self.workspace_for(self.context.active_conversation) is not None
            if coder and (in_project or (self.settings.auto_coding and is_code_request(text))):
                return RouteDecision(coder, "coding")
        manager = self.model_manager
        strong = self.settings.strong_model.strip()
        return choose_model(
            text,
            manager.active_model,
            strong,
            enabled=self.settings.model_routing,
            think=self.settings.think_enabled,
            has_documents=has_documents,
            has_images=has_images,
            strong_installed=bool(strong) and manager.is_model_installed(strong),
            strong_has_vision=manager.supports_vision(strong) if strong else None,
            fast_has_vision=manager.supports_vision(),
        )

    def wants_thinking(self, text: str = "") -> bool:
        """ "Pensar" on, or (automatic) a request hard enough to reason about first.

        Code is the exception: in Bardo's coding test the 4B model answered better (18/20
        against 16/20) and 8 times faster without reasoning, so only "Pensar" turns it on.
        """
        from core.router import is_code_request, needs_thinking

        if self.settings.think_enabled:
            return True
        if self.workspace_for(self.context.active_conversation) is not None:
            return False  # BardoCode acts step by step; reasoning before each step only slows it
        return bool(text) and self.settings.auto_think and needs_thinking(text) and not is_code_request(text)

    def chat_options_for(self, model: str, text: str = "", reason: str = "") -> ChatOptions:
        """Chat options with the reasoning flag resolved for ``model`` (and this message).

        ``reason`` is the route: the "Programador" model always reasons first (measured: the
        9B went from 17/20 to 19/20 with it).
        """
        options = self.current_chat_options()
        perf = self.performance_options(model)  # calibrated for this model only
        # Only the everyday model stays loaded; another one (the strong model for hard
        # questions) leaves memory a few minutes after its answer.
        keep_alive = options.keep_alive if model == self.model_manager.active_model else STRONG_MODEL_KEEP_ALIVE
        return options.model_copy(
            update={
                "keep_alive": keep_alive,
                "think": self.model_manager.resolve_think(
                    self.wants_thinking(text) or reason == "coding_heavy", model
                ),
                "num_gpu": perf.get("num_gpu"),
                "num_thread": perf.get("num_thread"),
            }
        )

    def context_usage(self) -> ContextUsage:
        """Context-window fill of the active conversation (for the chat's meter)."""
        return self.assistant.context_usage(self.current_chat_options())

    def summarize_if_needed(self) -> bool:
        """Update the active conversation's rolling summary when old messages fall out
        of the context window (quick, deterministic, no reasoning)."""
        options = self.current_chat_options().model_copy(
            update={"temperature": 0.2, "think": self.model_manager.resolve_think(False)}
        )
        return self.assistant.summarize_if_needed(options)

    def update_settings(self, **changes) -> None:
        """Persist simple flags without re-applying every setting (validated)."""
        self.settings = AppSettings.model_validate({**self.settings.model_dump(), **changes})
        self.settings_store.save(self.settings)

    def save_custom_style(self, style: dict, replaces: str | None = None) -> None:
        """Add or update a user-made personality style (``replaces`` = its old name)."""
        styles = [s for s in self.settings.custom_styles if s.get("name") not in {style["name"], replaces}]
        updates: dict = {"custom_styles": [*styles, style]}
        if replaces and self.settings.personality_preset == CUSTOM_PREFIX + replaces:
            updates["personality_preset"] = CUSTOM_PREFIX + style["name"]  # renamed while in use
        self.update_settings(**updates)
        self.refresh_personality()

    def delete_custom_style(self, name: str) -> None:
        updates: dict = {"custom_styles": [s for s in self.settings.custom_styles if s.get("name") != name]}
        if self.settings.personality_preset == CUSTOM_PREFIX + name:
            updates["personality_preset"] = "balanced"
        self.update_settings(**updates)
        self.refresh_personality()

    def refresh_personality(self) -> None:
        self.prompt_builder.set_profile(
            PersonalityProfile.from_preset(
                self.settings.personality_preset, self.settings.personality_instructions, self.settings.custom_styles
            )
        )

    def set_think_enabled(self, enabled: bool) -> None:
        """Persist the chat's "Pensar" toggle without re-applying every other setting."""
        if self.settings.think_enabled == enabled:
            return
        self.settings = self.settings.model_copy(update={"think_enabled": enabled})
        self.settings_store.save(self.settings)

    def _configure_embedder(self) -> None:
        """Meaning-based search uses a small local embedding model (off when disabled)."""
        if self.settings.semantic_search and self.settings.embedding_model.strip():
            self.embedder = Embedder(self.client, self.settings.embedding_model.strip())
        else:
            self.embedder = None
        self.assistant.set_embedder(self.embedder)
        self.knowledge.set_embedder(self.embedder)

    @staticmethod
    def _effective_disabled_tools(settings: AppSettings) -> list[str]:
        """Web search is off unless explicitly enabled, whatever disabled_tools says."""
        disabled = set(settings.disabled_tools)
        if not settings.web_search_enabled:
            disabled.add(WEB_SEARCH_TOOL)
        return sorted(disabled)

    # ----- knowledge base ----------------------------------------------------

    def _on_note_saved(self, path: Path) -> None:
        """A note was written: make sure its folder is in the knowledge base and index it now."""
        folder = str(path.parent)
        if folder not in self.settings.knowledge_directories:
            self.set_knowledge_directories([*self.settings.knowledge_directories, folder])
        try:
            self.knowledge.index_file(path)
        except Exception as exc:
            logger.warning("Could not index note %s: %s", path, exc)
        self.activity_log.record("home.activity.note_saved", BardoState.SUCCESS, name=path.name)

    def set_plugin_enabled(self, name: str, enabled: bool) -> None:
        """Load or unload a plugin now and remember the choice (raises if it fails to load)."""
        if enabled:
            self.plugins.load(name)
        else:
            self.plugins.unload(name)
        names = set(self.settings.enabled_plugins)
        names = names | {name} if enabled else names - {name}
        self.update_settings(enabled_plugins=sorted(names))
        self.activity_log.record(
            "home.activity.plugin_enabled" if enabled else "home.activity.plugin_disabled",
            BardoState.SUCCESS,
            name=name,
        )

    def register_desktop_tools(self, capture_screen, read_clipboard, capture_png=None, clipboard_history=None) -> None:
        """Screen and clipboard tools need the UI thread; the UI provides them at start-up."""
        from tools.desktop import CaptureScreenTool, ClipboardHistoryTool, ReadClipboardTool, ReadScreenTextTool

        tools: list = [CaptureScreenTool(capture_screen), ReadClipboardTool(read_clipboard)]
        if capture_png is not None:
            tools.append(ReadScreenTextTool(capture_png))
        if clipboard_history is not None:
            tools.append(ClipboardHistoryTool(clipboard_history))
        for tool in tools:
            if self.tool_registry.get(tool.name) is None:
                self.tool_registry.register(tool)

    def set_knowledge_directories(self, directories: list[str]) -> None:
        cleaned = sorted({str(Path(d).expanduser()) for d in directories if d.strip()})
        self.settings = self.settings.model_copy(update={"knowledge_directories": cleaned})
        self.settings_store.save(self.settings)

    def knowledge_documents_in(self, folder: str) -> int:
        """Indexed documents that removing ``folder`` would drop (not covered by another folder)."""
        others = [d for d in self.settings.knowledge_directories if d != folder]
        return self.knowledge.documents_in(folder, keep=others)

    def remove_knowledge_directory(self, folder: str) -> int:
        """Stop indexing ``folder`` and drop its documents; returns how many were dropped."""
        others = [d for d in self.settings.knowledge_directories if d != folder]
        removed = self.knowledge.remove_folder(folder, keep=others)
        self.set_knowledge_directories(others)
        return removed

    def add_knowledge_directory(self, folder: str) -> str | None:
        """Add ``folder``; returns the listed folder that already contains it (nothing added)."""
        new = Path(folder).expanduser().resolve()
        current = self.settings.knowledge_directories
        for existing in current:
            if new.is_relative_to(Path(existing).expanduser().resolve()):
                return existing
        # A parent folder replaces the listed folders inside it (they are covered).
        kept = [d for d in current if not Path(d).expanduser().resolve().is_relative_to(new)]
        self.set_knowledge_directories([*kept, str(new)])
        return None

    def index_knowledge(self, progress=None, cancel=None, events=None) -> IndexReport:
        """(Re)index the knowledge folders; safe to call from a worker thread."""
        report = self.knowledge.index(
            self.settings.knowledge_directories, progress=progress, cancel=cancel, events=events
        )
        self.activity_log.record(
            "home.activity.knowledge_indexed",
            BardoState.SUCCESS if not report.failed else BardoState.ERROR,
            indexed=report.indexed,
            removed=report.removed,
        )
        return report

    def apply_settings(self, new_settings: AppSettings) -> None:
        """Validate, persist, and propagate updated application settings."""
        self.settings = new_settings
        self.settings_store.save(new_settings)

        self.i18n.set_language(new_settings.language)
        self.client.configure(
            base_url=new_settings.ollama_base_url,
            connect_timeout=new_settings.connect_timeout_seconds,
            request_timeout=new_settings.request_timeout_seconds,
        )
        self.model_manager.set_active_model(new_settings.default_model)
        self.short_term.set_max_context_messages(new_settings.max_context_messages)
        self.assistant.configure_memory(
            enabled=new_settings.enable_long_term_memory,
            max_recalled=new_settings.max_recalled_memories,
        )
        self.permissions.set_tools_enabled(new_settings.enable_tools)
        self.permissions.set_authorized_directories(new_settings.authorized_directories)
        self.permissions.set_allowed_applications(new_settings.allowed_applications)
        self.assistant.project_web = new_settings.project_web_search
        self.permissions.set_disabled_tools(self._effective_disabled_tools(new_settings))
        self.model_manager.extra_models = [new_settings.strong_model.strip()]
        self.prompt_builder.set_profile(
            PersonalityProfile.from_preset(
                new_settings.personality_preset, new_settings.personality_instructions, new_settings.custom_styles
            )
        )
        self._configure_embedder()
        self.activity_log.record("home.activity.settings_saved", BardoState.SUCCESS)

    def shutdown(self) -> None:
        """Cleanly release client connections, persist state, and close SQLite."""
        self.assistant.stop_generation()
        self.short_term.save()
        self.client.close()
        self.db.close()
