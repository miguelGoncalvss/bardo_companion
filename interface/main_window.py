"""Main application window coordinating navigation, telemetry, and background workers."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QProcess, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QCursor, QGuiApplication, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QMessageBox, QStackedWidget, QVBoxLayout, QWidget

from ai.schemas import HealthStatus
from config.settings import is_frozen
from core.briefing import Briefing, build_briefing
from core.events import ActivityEntry
from core.orchestrator import BardoOrchestrator
from core.states import BardoState
from interface.attachments import save_attachment
from interface.components.layout import band
from interface.components.mascot import mascot_icon, mascot_pixmap
from interface.components.pane import Desk
from interface.components.sidebar import Sidebar
from interface.components.speech_bubble import SpeechBubble
from interface.components.ticket_flight import TicketFlight
from interface.components.toast import Toast
from interface.components.topbar import MenuBuilder, TopBar
from interface.first_run import FirstRunDialog, missing_requirements
from interface.frameless import NativeFrame
from interface.global_hotkey import GlobalHotkey
from interface.gui_bridge import GuiBridge
from interface.keyboard import RegionCycler, install_focus_policy
from interface.motion import fade_in, reduced_motion, set_reduce_motion
from interface.pages.chat_page import ChatPage
from interface.pages.home_page import HomePage
from interface.pages.knowledge_page import KnowledgePage
from interface.pages.memory_page import MemoryPage
from interface.pages.notebook_page import NotebookPage
from interface.pages.print_page import PrintPage
from interface.pages.settings_page import SettingsPage
from interface.quick_window import QuickAskWindow
from interface.styles.theme import build_stylesheet, px
from interface.styles.tokens import MOTION_MS
from interface.tray import TrayController
from interface.undo import pending_deletes
from interface.workers import HealthCheckWorker, ModelResidencyWorker
from monitoring.alerts import AlertNotices, SystemAlerts
from monitoring.gpu_monitor import GpuUsageSampler, gpu_competitors
from monitoring.system_monitor import SystemMonitor

logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    """Primary desktop shell for Bardo."""

    # Activity can be recorded from worker threads (indexing, chat): this signal brings it
    # to the GUI thread before any widget is touched.
    _activity_arrived = Signal(object)
    _notebook_changed = Signal()
    _workshop_changed = Signal()
    _update_found = Signal(object)  # core.updates.Release
    _backup_ended = Signal(str, str)  # file, error

    PAGE_HOME = 0
    PAGE_CHAT = 1
    PAGE_NOTEBOOK = 2
    PAGE_PRINT = 3
    PAGE_MEMORY = 4
    PAGE_KNOWLEDGE = 5
    PAGE_SETTINGS = 6

    def __init__(
        self,
        orchestrator: BardoOrchestrator,
        system_monitor: SystemMonitor | None = None,
        parent: QWidget | None = None,
        manage_model: bool = False,
    ) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._manage_model = manage_model  # preload at start, release at exit (the real app)
        orchestrator.opens_ollama = manage_model
        self._preloaded = False
        self._system_monitor = system_monitor or SystemMonitor()
        self._health_worker: HealthCheckWorker | None = None

        self.setMinimumSize(760, 540)
        set_reduce_motion(orchestrator.settings.reduce_motion)
        self.resize(1240, 780)
        self.setStyleSheet(build_stylesheet())
        self.setWindowIcon(mascot_icon())

        # Tools that need the UI thread (screen, clipboard) — before the Tools page lists them.
        self._gui = GuiBridge(self)
        from tools.desktop import ClipboardHistory

        self.clipboard_history = ClipboardHistory()
        clipboard = QGuiApplication.clipboard()
        clipboard.dataChanged.connect(lambda: self.clipboard_history.add(clipboard.text()))
        self._orchestrator.register_desktop_tools(
            capture_screen=lambda: self._gui.call(self._grab_screen),
            read_clipboard=lambda: self._gui.call(lambda: QGuiApplication.clipboard().text()),
            capture_png=lambda: self._gui.call(self._grab_screen_png),
            clipboard_history=self.clipboard_history,
        )

        root = QWidget(self)
        root.setObjectName("RootWindow")
        self.setCentralWidget(root)

        # Title and menus on top; below, the side menu and the desk where the pages stand.
        column = QVBoxLayout(root)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self._top_bar = TopBar(root)
        self._top_bar.drive(self)
        self._top_bar.search_requested.connect(self.show_command_palette)
        self._native_frame = NativeFrame(self, self._is_caption)
        self._top_bar.title_bar.setVisible(self._native_frame.active)
        column.addWidget(self._top_bar)
        root_layout = QHBoxLayout()
        root_layout.setSpacing(0)
        column.addLayout(root_layout, stretch=1)

        self._sidebar = Sidebar(self._orchestrator.i18n, parent=root)
        self._sidebar.page_selected.connect(self._switch_page)
        root_layout.addWidget(self._sidebar)

        desk = Desk(root)
        desk_layout = QVBoxLayout(desk)
        desk_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.addWidget(desk, stretch=1)
        self._stack = QStackedWidget(desk)
        self._gpu_monitor = GpuUsageSampler()
        self._alerts = SystemAlerts()
        self._alert_notices = AlertNotices(orchestrator.settings.alerts_notified)
        self._home_page = HomePage(self._orchestrator, parent=self._stack, gpu_available=self._gpu_monitor.available)
        self._chat_page = ChatPage(self._orchestrator, parent=self._stack)
        self._notebook_page = NotebookPage(self._orchestrator, parent=self._stack)
        self._print_page = PrintPage(self._orchestrator, parent=self._stack)
        self._memory_page = MemoryPage(self._orchestrator, parent=self._stack)
        self._knowledge_page = KnowledgePage(self._orchestrator, parent=self._stack)
        self._settings_page = SettingsPage(self._orchestrator, parent=self._stack)
        self._tools_page = self._settings_page._tools_page

        for page in (
            self._home_page,
            self._chat_page,
            self._notebook_page,
            self._print_page,
            self._memory_page,
            self._knowledge_page,
            self._settings_page,
        ):
            self._stack.addWidget(page)
        desk_layout.addWidget(self._stack)
        self._build_menus()

        # Connect page signals
        self._home_page.quick_command_submitted.connect(self._on_quick_command)
        self._home_page.retry_connection_requested.connect(self.trigger_health_check)
        self._chat_page.retry_connection_requested.connect(self.trigger_health_check)
        self._chat_page.memory_updated.connect(self._memory_page.refresh)
        self._chat_page.mood_changed.connect(self._sidebar.set_mood)
        self._chat_page.topic_changed.connect(self._sidebar.set_accessory)
        self._chat_page.memory_updated.connect(self._refresh_model_residency)  # emitted after each reply
        self._residency_worker: ModelResidencyWorker | None = None
        self._chat_page.tools_updated.connect(self._tools_page.refresh_view)
        self._settings_page.refresh_connection_requested.connect(self.trigger_health_check)
        self._settings_page.settings_applied.connect(self._on_settings_applied)
        self._settings_page.restart_requested.connect(self.restart_app)
        self._settings_page.theme_changed.connect(self.apply_theme)
        self._knowledge_page.indexing_finished.connect(self._on_indexing_finished)
        self._knowledge_page.ask_document.connect(self._ask_about_document)
        self._notebook_page.ask_requested.connect(self._ask_about_note)
        self._notebook_page.question_asked.connect(self._on_quick_command)
        self._notebook_page.production.shop_told.connect(self._print_page.keep_shop)
        talk = self._notebook_page.production.talk
        self._room_waiting = False  # the answer being written belongs in Bardo's balloon
        talk.asked.connect(self._on_room_ask)
        talk.ended.connect(self._on_room_talk_ended)
        talk.chat_wanted.connect(self._open_chat_from_room)
        # The notebook changes from the conversation too (another thread).
        self._notebook_changed.connect(self._on_notebook_changed)
        self._notebook_listener = self._notebook_changed.emit
        self._orchestrator.notebook.listeners.append(self._notebook_listener)
        self._workshop_changed.connect(self._on_workshop_changed)
        self._workshop_listener = self._workshop_changed.emit
        self._orchestrator.workshop.listeners.append(self._workshop_listener)
        for teller in (self._notebook_page.told, self._print_page.told):
            teller.connect(self._tell)
        self._flight: TicketFlight | None = None
        self._print_page.sent.connect(self._take_to_board)
        self._update_found.connect(self._on_update_found)
        QTimer.singleShot(4000, self._maybe_check_updates)

        # Weekly backup: after the start-up rush, then checked now and then if Bardo stays open.
        self._backup_running = False
        self._backup_ended.connect(self._on_backup_ended)
        self._backup_timer = QTimer(self)
        self._backup_timer.setInterval(6 * 60 * 60 * 1000)
        self._backup_timer.timeout.connect(self._maybe_backup)
        self._backup_timer.start()
        QTimer.singleShot(60_000, self._maybe_backup)

        # Subscribe to orchestrator events
        self._orchestrator.subscribe_state(self._on_state_changed)
        self._orchestrator.i18n.subscribe(self._on_language_changed)
        self._activity_arrived.connect(self._on_activity_recorded)
        self._activity_listener = self._activity_arrived.emit
        self._orchestrator.activity_log.subscribe(self._activity_listener)

        # Tray icon, notifications and the Ctrl+Alt+B quick-ask box.
        self._tray = TrayController(self)
        self._tray.open_requested.connect(self.bring_to_front)
        self._tray.quick_requested.connect(self.toggle_quick_window)
        self._tray.quit_requested.connect(self.close)
        self._quick = QuickAskWindow()
        self._quick.setStyleSheet(build_stylesheet())  # top-level: does not inherit ours
        self._quick.ask.connect(self._on_quick_ask)
        self._quick.open_chat_requested.connect(self._open_chat_from_quick)
        self._quick_waiting = False
        self._chat_page.reply_progress.connect(self._on_reply_progress)
        self._chat_page.reply_completed.connect(self._on_reply_completed)
        self._chat_page.reply_failed.connect(self._on_reply_failed)
        self._chat_page.attention_requested.connect(self._on_attention_requested)
        self._chat_page.mood_changed.connect(self._on_mood_for_quick)
        self._chat_page.topic_changed.connect(self._quick.mascot.set_accessory)
        self._hotkey: GlobalHotkey | None = None
        self._apply_hotkey_setting()

        self._install_shortcuts()

        # Local reminders (set_reminder tool): checked every 15 s; missed ones fire on start.
        self._reminder_timer = QTimer(self)
        self._reminder_timer.setInterval(15_000)
        self._reminder_timer.timeout.connect(self._check_reminders)
        self._reminder_timer.start()
        QTimer.singleShot(3000, self._check_reminders)

        # Real-time local hardware telemetry timer (independent of AI engine)
        self._monitor_timer = QTimer(self)
        self._monitor_timer.setInterval(2000)
        self._monitor_timer.timeout.connect(self._poll_system_metrics)
        self._monitor_timer.start()

        self._retranslate_window()
        self._poll_system_metrics()
        self._home_page.refresh_activity()

        QTimer.singleShot(400, self._sidebar.wave)
        self._bubble = SpeechBubble(self)
        # Notices at the bottom; deletions wait there with "Desfazer".
        self._toast = Toast(self)
        pending_deletes().attach(self._toast, orchestrator.i18n.t("undo.undo"), orchestrator.i18n.t("undo.close"))
        self._home_page.briefing_action.connect(self._on_briefing_action)
        QTimer.singleShot(1200, self._show_daily_briefing)
        # Start in a text field, not on a menu button (which would show the keyboard focus ring).
        QTimer.singleShot(0, self._home_page.focus_quick_input)

        hints = QGuiApplication.styleHints()
        hints.colorSchemeChanged.connect(lambda _scheme: self._on_system_theme_changed())

        # Run initial Ollama health check asynchronously once event loop starts
        QTimer.singleShot(100, self.trigger_health_check)

    # ----- title bar and menus ------------------------------------------------------------

    def _is_caption(self, point: QPoint) -> bool:
        return self._top_bar.is_caption(self._top_bar.mapFrom(self, point))

    def nativeEvent(self, event_type, message):
        frame = getattr(self, "_native_frame", None)
        answer = frame.handle(message) if frame is not None else None
        return answer if answer is not None else super().nativeEvent(event_type, message)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._native_frame.apply()

    def _build_menus(self) -> None:
        """Everything the window can do, by name and with its shortcut."""
        chat, history = self._chat_page, self._chat_page.history
        make = MenuBuilder(self._top_bar.menus, self._orchestrator.i18n.t)
        self._menu_bar = make

        def active() -> str:
            return self._orchestrator.context.active_conversation.id

        file = make.menu("menu.file")
        make.add(file, "chat.new_conversation", self.start_new_chat, "Ctrl+N")
        make.add(file, "palette.quick", self.toggle_quick_window, "Ctrl+Alt+B")
        make.add(file, "menu.new_note", self.write_note, "Ctrl+T")
        file.addSeparator()
        make.add(file, "chat.menu.export_md", lambda: history.export(active(), "md"))
        make.add(file, "chat.menu.export_pdf", lambda: history.export(active(), "pdf"))
        file.addSeparator()
        make.add(file, "data.backup", lambda: self.show_settings_panel("data"))
        file.addSeparator()
        make.add(file, "tray.quit", self.close)

        edit = make.menu("menu.edit")
        make.add(edit, "chat.menu.rename", lambda: history.rename(active()))
        make.add(edit, "chat.regenerate", chat.regenerate_last, "Ctrl+R")
        edit.addSeparator()
        make.add(edit, "chat.clear_conversation", history.clear_current)
        make.add(edit, "chat.delete_conversation", history.delete_active)
        edit.aboutToShow.connect(self._refresh_menus)
        file.aboutToShow.connect(self._refresh_menus)

        view = make.menu("menu.view")
        make.add(view, "menu.history", self.toggle_history, "Ctrl+B").setCheckable(True)
        make.add(view, "menu.small_sidebar", self._toggle_sidebar).setCheckable(True)
        view.addSeparator()
        self._theme_actions = make.choices(
            view, [("light", "theme.light"), ("dark", "theme.dark"), ("auto", "theme.auto")], self.choose_theme
        )
        view.aboutToShow.connect(self._refresh_menus)

        go = make.menu("menu.go")
        for index, (_picture, key) in enumerate(Sidebar.NAV_ITEMS):
            make.add(go, key, partial(self._switch_page, index), f"Ctrl+{index + 1}")

        about = make.menu("menu.help")
        make.add(about, "palette.shortcuts", self.show_shortcuts, "F1")
        make.add(about, "data.logs", self._settings_page.show_logs)
        about.addSeparator()
        make.add(about, "menu.about", self.show_about)

    def _refresh_menus(self) -> None:
        from interface.styles import theme

        actions = self._menu_bar.by_key
        has_messages = bool(self._orchestrator.context.active_conversation.messages)
        idle = has_messages and not self._chat_page.is_generating
        for key in (
            "chat.menu.export_md",
            "chat.menu.export_pdf",
            "chat.menu.rename",
            "chat.regenerate",
            "chat.clear_conversation",
            "chat.delete_conversation",
        ):
            actions[key].setEnabled(idle)
        actions["menu.history"].setChecked(self._chat_page.history_visible)
        actions["menu.small_sidebar"].setChecked(self._sidebar.compact)
        self._theme_actions[theme.THEME_CHOICE].setChecked(True)

    def toggle_history(self) -> None:
        self._switch_page(self.PAGE_CHAT)
        self._chat_page.toggle_history()

    def show_about(self) -> None:
        from config.settings import APP_VERSION

        t = self._orchestrator.i18n.t
        box = QMessageBox(self)
        box.setWindowTitle(t("menu.about"))
        box.setIconPixmap(mascot_pixmap(height=64))
        box.setText(f"<b>Bardo {APP_VERSION}</b>")
        box.setInformativeText(t("menu.about_body"))
        box.exec()

    def restart_app(self) -> None:
        """Start a fresh copy of Bardo, then close this one (used to apply a restore)."""
        args = sys.argv[1:] if is_frozen() else sys.argv
        if QProcess.startDetached(sys.executable, args):
            self.close()

    # ----- daily briefing ----------------------------------------------------------------

    def _build_briefing(self) -> Briefing:
        orch = self._orchestrator
        alerts: list[str] = []
        try:
            snapshot = self._system_monitor.get_snapshot()
            alerts = [
                orch.i18n.t(f"home.alert.{a.key}", value=f"{a.value:.0f}") for a in SystemAlerts().evaluate(snapshot)
            ]
        except Exception as exc:
            logger.debug("No system snapshot for the briefing: %s", exc)
        return build_briefing(
            now=datetime.now().astimezone(),
            t=orch.i18n.t,
            memories=orch.long_term.list_memories(limit=500),
            reminders=orch.reminders.pending(),
            conversations=orch.context.conversations,
            alerts=alerts,
            conflicts=len(orch.memory_conflicts()),
        )

    def _show_daily_briefing(self) -> None:
        try:
            briefing = self._build_briefing()
        except Exception as exc:
            logger.warning("Could not build the daily briefing: %s", exc)
            return
        self._home_page.show_briefing(briefing)
        today = datetime.now().date().isoformat()
        if self._orchestrator.settings.last_briefing_date != today:
            if self._stack.currentIndex() == self.PAGE_HOME and self._home_page.stage.isVisible():
                self._home_page.greet()  # the page already says it all: he just waves
            else:
                self._bubble.say(briefing.sentence, self._sidebar.status_card())
            self._orchestrator.update_settings(last_briefing_date=today)

    def _on_briefing_action(self, action: str) -> None:
        kind, _, value = action.partition(":")
        if kind == "open_chat" and value:
            self._chat_page.open_conversation(value)
            self._switch_page(self.PAGE_CHAT)
        elif kind == "production":
            self.show_production()
        elif kind == "notebook":
            self._switch_page(self.PAGE_NOTEBOOK)
        elif kind == "profile":  # memories to confirm
            self._switch_page(self.PAGE_MEMORY)

    # ----- desktop tools and reminders -------------------------------------------------

    @staticmethod
    def _grab_screen() -> str | None:
        """Screenshot of the screen under the mouse, stored like an attached image."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return None
        return save_attachment(screen.grabWindow(0).toImage())

    @staticmethod
    def _grab_screen_png() -> bytes | None:
        """Full-resolution screenshot as PNG bytes (for OCR; never stored)."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return None
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        screen.grabWindow(0).save(buffer, "PNG")  # type: ignore[call-overload]
        return bytes(buffer.data().data())

    def _check_reminders(self) -> None:
        orch, t = self._orchestrator, self._orchestrator.i18n.t
        try:
            ringing = orch.notebook.ringing()
            printed = orch.workshop.just_finished()
        except Exception as exc:
            logger.warning("Could not read reminders: %s", exc)
            return
        for job in printed:
            text = t("workshop.status_ready", title=job.title)
            self.notify(t("nav.print"), text)
            self._toast.show_message(
                text, t("workshop.see_board"), self.show_production, seconds=20.0, close_label=t("undo.close")
            )
            orch.activity_log.record("home.activity.printed", BardoState.SUCCESS, title=job.title)
            self._sidebar.wave()
        for sticky in ringing:
            orch.notebook.rang(sticky.id)  # it stays in the notebook until ticked
            text = " ".join(sticky.text.split())[:200]
            self.notify(t("notify.reminder_title"), text)
            self._toast.show_message(
                f"{t('notify.reminder_title')}: {text}",
                t("notebook.open"),
                lambda: self._switch_page(self.PAGE_NOTEBOOK),
                seconds=20.0,
                close_label=t("undo.close"),
            )
            orch.activity_log.record("home.activity.reminder", BardoState.SUCCESS, text=text)
            self._sidebar.wave()

    # ----- keyboard shortcuts ---------------------------------------------------------

    SHORTCUT_HELP: tuple[tuple[str, str], ...] = (
        ("Ctrl+N", "new_chat"),
        ("Ctrl+L", "focus_input"),
        ("Ctrl+K", "palette"),
        ("Ctrl+B", "history"),
        ("Ctrl+T", "note"),
        ("Ctrl+R", "regenerate"),
        ("Esc", "stop"),
        ("Ctrl+1 … Ctrl+7", "pages"),
        ("Ctrl+,", "settings"),
        ("Ctrl+Alt+B", "quick"),
        ("F6", "regions"),
        ("↑ ↓", "nav_arrows"),
        ("F2 / Delete", "chat_list"),
        ("PageUp / PageDown", "scroll"),
        ("F1", "help"),
    )

    def _step_region(self, forward: bool) -> None:
        self._regions.step(forward)

    def _focus_regions(self) -> list[QWidget]:
        regions: list[QWidget] = [self._sidebar]
        if self._stack.currentIndex() == self.PAGE_CHAT:
            regions += self._chat_page.focus_regions()
        elif (page := self._stack.currentWidget()) is not None:
            regions.append(page)
        return regions

    def _install_shortcuts(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            self._focus_filter = install_focus_policy(app)
        self._regions = RegionCycler(self._focus_regions)
        chat = self._chat_page

        def on_chat(action: Callable[[], None]) -> Callable[[], None]:
            def run() -> None:
                self._switch_page(self.PAGE_CHAT)
                action()

            return run

        bindings: list[tuple[str, Callable[[], None]]] = [
            ("Ctrl+N", on_chat(chat.new_conversation)),
            ("Ctrl+L", on_chat(chat.focus_composer)),
            ("Ctrl+K", self.show_command_palette),
            ("Ctrl+R", on_chat(chat.regenerate_last)),
            ("Ctrl+,", lambda: self._switch_page(self.PAGE_SETTINGS)),
            ("Ctrl+B", self.toggle_history),
            ("Ctrl+T", self.write_note),
            ("F1", self.show_shortcuts),
            ("F6", partial(self._step_region, True)),
            ("Shift+F6", partial(self._step_region, False)),
        ]
        for index in range(self._stack.count()):
            bindings.append((f"Ctrl+{index + 1}", partial(self._switch_page, index)))
        self._shortcuts = []
        for keys, handler in bindings:
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            shortcut.activated.connect(handler)
            self._shortcuts.append(shortcut)
        # Esc only while a reply is streaming, so it never steals Esc from dialogs/fields.
        self._stop_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._stop_shortcut.activated.connect(self._on_escape)

    def _on_escape(self) -> None:
        if self._chat_page.is_generating:
            self._chat_page.stop_generation()

    def _palette_commands(self):
        from interface.command_palette import Command
        from interface.styles import theme

        t = self._orchestrator.i18n.t
        page, action = t("palette.group.page"), t("palette.group.action")
        to_light = theme.CURRENT_THEME == "dark"
        return [
            Command(t("chat.new_conversation"), action, self.start_new_chat, "plus", ["nova", "new", "chat"]),
            Command(t("nav.home"), page, lambda: self._switch_page(self.PAGE_HOME), "home"),
            Command(t("nav.chat"), page, lambda: self._switch_page(self.PAGE_CHAT), "chat"),
            Command(
                t("nav.notebook"), page, lambda: self._switch_page(self.PAGE_NOTEBOOK), "edit", ["tarefas", "tasks"]
            ),
            Command(
                t("nav.print"),
                page,
                lambda: self._switch_page(self.PAGE_PRINT),
                "bolt",
                ["orçamento", "resina", "quote", "resin", "preço", "halot"],
            ),
            Command(t("workshop.see_board"), page, self.show_production, "edit", ["kanban", "produção", "pedidos"]),
            Command(t("menu.new_note"), action, self.write_note, "plus", ["lembrete", "reminder", "tarefa", "task"]),
            Command(
                t("nav.memory"),
                page,
                lambda: self._switch_page(self.PAGE_MEMORY),
                "memory",
                ["perfil", "profile", "sugestoes", "suggestions"],
            ),
            Command(t("nav.knowledge"), page, lambda: self._switch_page(self.PAGE_KNOWLEDGE), "book"),
            *(
                Command(f"{t('nav.settings')} › {t(name)}", page, partial(self.show_settings_panel, key), "settings")
                for key, _picture, name in self._settings_page.PANELS
            ),
            Command(
                t("sidebar.theme_light" if to_light else "sidebar.theme_dark"),
                action,
                self.toggle_theme,
                "sun" if to_light else "moon",
                ["tema", "theme", "claro", "escuro", "light", "dark"],
            ),
            Command(t("palette.index_now"), action, self._palette_index, "refresh", ["indexar", "index"]),
            Command(t("palette.quick"), action, self.toggle_quick_window, "search", ["rapida", "quick"]),
            Command(t("palette.shortcuts"), action, self.show_shortcuts, "think", ["atalhos", "teclado", "keys"]),
        ]

    def _palette_conversations(self, query: str):
        from interface.command_palette import Command

        t = self._orchestrator.i18n.t
        context = self._orchestrator.context
        found = context.search(query) if query.strip() else context.conversations[:5]
        group = t("palette.group.chat")
        return [
            Command(conv.title or t("chat.untitled"), group, partial(self._palette_open_chat, conv.id), "chat")
            for conv in found[:6]
            if conv.messages or conv.title
        ]

    def _palette_open_chat(self, conversation_id: str) -> None:
        self._switch_page(self.PAGE_CHAT)
        self._chat_page.open_conversation(conversation_id)

    def _palette_index(self) -> None:
        self._switch_page(self.PAGE_KNOWLEDGE)
        if self._knowledge_page._worker is None:
            self._knowledge_page._on_index_clicked()

    def show_command_palette(self) -> None:
        """Ctrl+K: pages, actions and conversations in one field."""
        from interface.command_palette import CommandPalette

        t = self._orchestrator.i18n.t
        self._palette = CommandPalette(
            self,
            self._palette_commands(),
            self._palette_conversations,
            t("palette.placeholder"),
            t("palette.empty"),
        )
        self._palette.popup()

    def show_shortcuts(self) -> None:
        t = self._orchestrator.i18n.t
        rows = "".join(
            f"<tr><td style='padding:3px 18px 3px 0'><b>{keys}</b></td><td>{t(f'shortcuts.{key}')}</td></tr>"
            for keys, key in self.SHORTCUT_HELP
        )
        box = QMessageBox(self)
        box.setWindowTitle(t("shortcuts.title"))
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(f"<table>{rows}</table>")
        box.exec()

    # ----- tray, notifications, quick-ask -------------------------------------

    def notify(self, title: str, body: str) -> None:
        self._tray.notify(title, body)

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def toggle_quick_window(self) -> None:
        if self._quick.isVisible():
            self._quick.hide()
        else:
            self._quick.summon()

    def _apply_hotkey_setting(self) -> None:
        enabled = self._orchestrator.settings.global_hotkey_enabled
        if enabled and self._hotkey is None:
            self._hotkey = GlobalHotkey(self.toggle_quick_window)
        elif not enabled and self._hotkey is not None:
            self._hotkey.unregister()
            self._hotkey = None

    def _on_quick_ask(self, text: str) -> None:
        if self._chat_page.is_generating:  # the answer to the one before still comes here
            self._quick.show_answer(self._orchestrator.i18n.t("quick.busy"))
            return
        self._quick_waiting = True  # before sending: some answers come at once
        if not self._chat_page.send_prompt(text):
            self._quick_waiting = False

    def _on_room_ask(self, text: str) -> None:
        """Asked to Bardo in his workshop: the answer goes to his balloon."""
        if self._chat_page.is_generating:
            self._notebook_page.production.talk.failed(self._orchestrator.i18n.t("quick.busy"))
            return
        self._room_waiting = True
        if not self._chat_page.aside.ask(text):
            self._room_waiting = False

    def _on_room_talk_ended(self) -> None:
        self._room_waiting = False
        self._chat_page.aside.leave()

    def _open_chat_from_room(self) -> None:
        self._chat_page.aside.stay()
        self._switch_page(self.PAGE_CHAT)

    def _open_chat_from_quick(self) -> None:
        self._quick.hide()
        self._switch_page(self.PAGE_CHAT)
        self.bring_to_front()

    def _on_reply_progress(self, text: str) -> None:
        if self._quick_waiting and self._quick.isVisible():
            self._quick.show_answer(text)
        elif self._room_waiting:
            self._notebook_page.production.talk.answering(text)

    def _on_attention_requested(self, title: str, body: str) -> None:
        """Bardo waits for a yes/no in the chat: make sure the question is found."""
        t = self._orchestrator.i18n.t
        if self._quick_waiting:  # asked from the quick box: the answer is given in the chat
            self._switch_page(self.PAGE_CHAT)
            self.bring_to_front()
        elif self._room_waiting:
            self._open_chat_from_room()
        elif not self.isActiveWindow():
            self._switch_page(self.PAGE_CHAT)  # there when they come back
            QApplication.alert(self)
            self.notify(title, body)
        elif self._stack.currentIndex() != self.PAGE_CHAT:
            self._toast.show_message(
                title, t("chat.confirm.see"), lambda: self._switch_page(self.PAGE_CHAT), seconds=20.0
            )

    def _on_reply_completed(self, text: str) -> None:
        from_quick, from_room = self._quick_waiting, self._room_waiting
        self._quick_waiting = self._room_waiting = False
        if from_room:
            self._notebook_page.production.talk.answered(text)
        if from_quick and self._quick.isVisible():
            self._quick.show_answer(text)
            return
        if self._orchestrator.settings.notify_on_reply and not self.isActiveWindow() and text.strip():
            preview = " ".join(text.split())
            body = preview[:140] + ("…" if len(preview) > 140 else "")
            self.notify(self._orchestrator.i18n.t("notify.reply_title"), body)

    def _on_mood_for_quick(self, mood: str | None, _detail: str) -> None:
        name = mood or "idle"
        self._quick.mascot.set_state({"tool": "executing"}.get(name, name))

    def _on_reply_failed(self, message: str) -> None:
        if self._quick_waiting and self._quick.isVisible():
            self._quick.show_answer(f"⚠ {message}")
        elif self._room_waiting:
            self._notebook_page.production.talk.failed(f"⚠ {message}")
        self._quick_waiting = self._room_waiting = False

    def _switch_page(self, index: int) -> None:
        changed = index != self._stack.currentIndex()
        if changed:
            self._notebook_page.production.talk.close()  # the chat is back as it was before it shows
        self._stack.setCurrentIndex(index)
        self._sidebar.set_active_index(index)
        if changed and (page := self._stack.currentWidget()) is not None:
            fade_in(page, MOTION_MS["page"])
        if index == self.PAGE_MEMORY:
            self._memory_page.refresh()
        elif index == self.PAGE_KNOWLEDGE:
            self._knowledge_page.refresh()

    def show_settings_panel(self, panel: str) -> None:
        self._switch_page(self.PAGE_SETTINGS)
        self._settings_page.show_panel(panel)

    def start_new_chat(self) -> None:
        self._switch_page(self.PAGE_CHAT)
        self._chat_page.new_conversation()

    def toggle_theme(self) -> None:
        """Dark ⇄ light in one step."""
        from interface.styles import theme

        self.choose_theme("light" if theme.CURRENT_THEME == "dark" else "dark")

    def choose_theme(self, choice: str) -> None:
        """ "light", "dark" or "auto" (saved like any other setting)."""
        self._orchestrator.update_settings(theme=choice)
        self._settings_page.load_from_orchestrator()
        self.apply_theme(choice)

    def _on_system_theme_changed(self) -> None:
        from interface.styles import theme

        if theme.THEME_CHOICE == "auto" and theme.system_theme() != theme.CURRENT_THEME:
            self.apply_theme("auto")

    def apply_theme(self, theme: str) -> None:
        """Switch between dark and light while Bardo runs (no restart)."""
        from interface.components.icons import refresh_label_icons
        from interface.styles.theme import UI_SCALE, apply_appearance

        apply_appearance(theme, UI_SCALE)
        self.setStyleSheet(build_stylesheet())
        self._quick.setStyleSheet(build_stylesheet())
        for window in (self, self._quick):
            refresh_label_icons(window)
        self._chat_page.refresh_theme()
        for widget in self.findChildren(QWidget):
            widget.update()

    def _on_quick_command(self, prompt: str) -> None:
        self._switch_page(self.PAGE_CHAT)
        self._chat_page.send_prompt(prompt)

    def _on_state_changed(self, state: BardoState) -> None:
        self._sidebar.set_state(state)
        self._home_page.set_state(state)

    def _on_language_changed(self, _language_code: str) -> None:
        self._retranslate_window()

    def _on_notebook_changed(self) -> None:
        self._notebook_page.refresh()
        self._home_page.refresh_today()

    def _on_workshop_changed(self) -> None:
        self._notebook_page.refresh()
        if self._print_page.isVisible():
            self._print_page.refresh()
        self._home_page.refresh_today()

    def _tell(self, text: str) -> None:
        self._toast.show_message(text, close_label=self._orchestrator.i18n.t("undo.close"))

    def _take_to_board(self, job_id: int, slip: QPixmap, on_screen: QRect) -> None:
        """The bill is torn off, the page changes behind it, and it is hung under "to do"."""
        production = self._notebook_page.production
        if self._flight is not None:
            self._flight.finish()

        def landed() -> None:
            self._flight = None
            production.arrived(job_id)
            self._notebook_page.refresh()  # the number on the tab counts it now
            job = self._orchestrator.workshop.job(job_id)
            if job is not None:
                self._tell(self._orchestrator.i18n.t("workshop.on_board", title=job.title))

        def target() -> tuple[QRect, QPixmap] | None:
            found = production.make_room(job_id)
            if found is None:
                return None
            place, card = found
            return QRect(self.mapFromGlobal(place.topLeft()), place.size()), card

        if reduced_motion() or not self.isVisible():
            self.show_production()
            landed()
            return
        production.expect(job_id)
        start = QRect(self.mapFromGlobal(on_screen.topLeft()), on_screen.size())
        self._flight = TicketFlight(self, slip, start, self.show_production, target, landed)

    def show_production(self) -> None:
        self._switch_page(self.PAGE_NOTEBOOK)
        self._notebook_page.show_production()

    def _ask_about_note(self, text: str) -> None:
        self._switch_page(self.PAGE_CHAT)
        self._chat_page.draft(self._orchestrator.i18n.t("notebook.ask_prompt", text=text))

    def write_note(self) -> None:
        self._switch_page(self.PAGE_NOTEBOOK)
        self._notebook_page.focus_input()

    def _on_activity_recorded(self, entry: ActivityEntry) -> None:
        self._home_page.refresh_activity()
        if entry.message_key == "home.activity.memory_saved":
            self._sidebar.set_mood("memory")  # heart + "Anotado!" for a moment

    def _apply_sidebar_mode(self, animate: bool = False) -> None:
        mode = self._orchestrator.settings.sidebar_mode
        little = band(self.width()) == "compact" or self.height() < px(700)  # seven pictures with names need height
        compact = {"collapsed": True, "expanded": False}.get(mode, little)
        self._sidebar.set_compact(compact, animate=animate)
        self._top_bar.set_narrow(band(self.width()) == "compact")

    def _toggle_sidebar(self) -> None:
        """The opposite of what is shown now, remembered."""
        self._orchestrator.update_settings(sidebar_mode="expanded" if self._sidebar.compact else "collapsed")
        self._apply_sidebar_mode(animate=True)

    def _apply_autostart(self) -> None:
        from interface import autostart

        wanted = self._orchestrator.settings.start_with_windows
        if wanted != autostart.is_enabled():
            autostart.set_enabled(wanted)

    def _ask_about_document(self, title: str) -> None:
        self._switch_page(self.PAGE_CHAT)
        self._chat_page.ask_about_document(title)

    def _on_settings_applied(self) -> None:
        set_reduce_motion(self._orchestrator.settings.reduce_motion)
        self._apply_autostart()
        self._chat_page.sync_settings()
        self._memory_page.refresh()
        self._tools_page.refresh_view()
        self._home_page.update_health(self._orchestrator.last_health)
        self._apply_hotkey_setting()
        self.trigger_health_check()

    def _retranslate_window(self) -> None:
        i18n = self._orchestrator.i18n
        self.setWindowTitle(f"{i18n.t('app.name')} — {i18n.t('app.tagline')}")
        self._menu_bar.retranslate()
        self._top_bar.set_search_text(i18n.t("menu.search"))
        self._sidebar.retranslate()
        self._home_page.retranslate()
        self._chat_page.retranslate()
        self._notebook_page.retranslate()
        self._print_page.retranslate()
        self._memory_page.retranslate()
        self._knowledge_page.retranslate()
        self._settings_page.retranslate()
        pending_deletes().set_labels(i18n.t("undo.undo"), i18n.t("undo.close"))
        hotkey_note = "Ctrl+Alt+B" if self._hotkey is not None and self._hotkey.registered else ""
        self._tray.retranslate(
            i18n.t("tray.open"),
            f"{i18n.t('tray.quick')}\t{hotkey_note}".rstrip(),
            i18n.t("tray.quit"),
            i18n.t("app.name").title(),
        )
        self._quick.retranslate(
            i18n.t("palette.quick"),
            i18n.t("home.quick_button"),
            i18n.t("quick.placeholder"),
            i18n.t("quick.hint"),
            i18n.t("quick.open_chat"),
        )

    def _end_flight(self) -> None:
        flight: TicketFlight | None = getattr(self, "_flight", None)
        if flight is not None:  # its places on the screen are no longer true
            flight.finish()

    def resizeEvent(self, event) -> None:
        """In a narrow window the side menu shows pictures only."""
        super().resizeEvent(event)
        self._end_flight()
        self._apply_sidebar_mode()
        if hasattr(self, "_toast"):
            self._toast.reposition()

    def _poll_system_metrics(self) -> None:
        try:
            snapshot = self._system_monitor.get_snapshot()
            self._home_page.update_system_snapshot(snapshot)
            gpu = self._gpu_monitor.snapshot()
            self._home_page.update_gpu(gpu)
            self._gpu_poll_count = getattr(self, "_gpu_poll_count", 0) + 1
            if gpu is not None and self._gpu_poll_count % 5 == 1:
                self._home_page.update_gpu_sharing(self._gpu_sharing_message(gpu))
            active = self._alerts.evaluate(snapshot)
            self._home_page.update_alerts(active)
            for alert in self._alert_notices.due(active, datetime.now()):
                self._on_resource_alert(alert)
                self._orchestrator.update_settings(alerts_notified=self._alert_notices.notified)
        except Exception as exc:
            logger.warning("Failed collecting system snapshot: %s", exc)

    # Other programs holding more VRAM than this (MB) slow Bardo down when the model spills.
    SHARED_VRAM_WARNING_MB = 1024

    def _gpu_sharing_message(self, gpu) -> str | None:
        """Explain why the model may not fit: other AI apps, or lots of VRAM used by others."""
        i18n = self._orchestrator.i18n
        competitors = gpu_competitors()
        if competitors:
            return i18n.t("home.alert.gpu_competitors", apps=", ".join(competitors))
        manager = self._orchestrator.model_manager
        others_mb = max(0.0, gpu.vram_used_mb - manager.ollama_vram_mb)
        fraction = manager.gpu_fraction
        if fraction is not None and fraction < 0.99 and others_mb >= self.SHARED_VRAM_WARNING_MB:
            return i18n.t("home.alert.gpu_shared", others=f"{others_mb / 1024:.1f}", gpu=round(fraction * 100))
        return None

    def _on_resource_alert(self, alert) -> None:
        """A resource just crossed its threshold: log it (and notify, when a tray exists)."""
        self._orchestrator.activity_log.record(f"home.alert.{alert.key}", BardoState.ERROR, value=f"{alert.value:.0f}")
        i18n = self._orchestrator.i18n
        self.notify(i18n.t("notify.resource_title"), i18n.t(f"home.alert.{alert.key}", value=f"{alert.value:.0f}"))

    def trigger_health_check(self) -> None:
        """Probe Ollama connectivity in a background worker thread."""
        if self._health_worker is not None and self._health_worker.isRunning():
            return

        self._home_page.update_health(None)
        self._health_worker = HealthCheckWorker(
            self._orchestrator.model_manager, parent=self, ensure=self._orchestrator.ensure_ollama
        )
        self._health_worker.opening.connect(self._home_page.show_opening)
        self._health_worker.completed.connect(self._on_health_check_completed)
        self._health_worker.finished.connect(self._on_health_worker_done)
        self._health_worker.start()

    def _on_health_check_completed(self, status: HealthStatus) -> None:
        self._orchestrator.update_health(status)
        self._maybe_preload_model(status)
        self._home_page.update_health(status)
        self._settings_page.update_health(status)
        self._chat_page.sync_thinking_support()
        self._maybe_first_run()

    def _maybe_check_updates(self) -> None:
        """Once per start, if the user turned it on: is there a newer Bardo on GitHub?"""
        if not self._manage_model or not self._orchestrator.settings.check_updates:
            return
        import threading

        from config.settings import APP_VERSION
        from core.updates import check_for_update

        def work() -> None:
            release = check_for_update(APP_VERSION)
            if release is not None:
                self._update_found.emit(release)

        threading.Thread(target=work, name="bardo-updates", daemon=True).start()

    def _maybe_backup(self) -> None:
        settings = self._orchestrator.settings
        db_path = self._orchestrator.db.db_path
        # An encrypted database would be copied in the clear: no automatic copies then.
        if not self._manage_model or not settings.auto_backup or settings.encrypt_database:
            return
        if self._backup_running or db_path is None:
            return
        self._backup_running = True
        import threading

        from config.settings import APP_VERSION
        from core.backup import auto_backup

        settings_path, folder = self._orchestrator.settings_store.path, Path(settings.backup_directory)

        def work() -> None:
            made, error = "", ""
            try:
                made = str(auto_backup(db_path, settings_path, folder, APP_VERSION) or "")
            except Exception as exc:
                logger.exception("Automatic backup failed")
                error = str(exc) or type(exc).__name__
            try:
                self._backup_ended.emit(made, error)
            except RuntimeError:
                pass  # Bardo was closed meanwhile

        threading.Thread(target=work, name="bardo-backup", daemon=True).start()

    def _on_backup_ended(self, made: str, error: str) -> None:
        self._backup_running = False
        log, t = self._orchestrator.activity_log, self._orchestrator.i18n.t
        if error:
            log.record("backup.auto_failed", BardoState.ERROR, error=error)
            self.notify(t("data.section"), t("backup.auto_failed", error=error))
        elif made:
            log.record("backup.auto_done", BardoState.SUCCESS, path=made)
            self._settings_page.refresh_backup_status()

    def _on_update_found(self, release) -> None:
        if release.version == self._orchestrator.settings.last_update_seen:
            return  # already told about this one
        self._orchestrator.update_settings(last_update_seen=release.version)
        t = self._orchestrator.i18n.t
        self.notify(t("update.title"), t("update.body", version=release.version))
        self._orchestrator.activity_log.record(
            "update.activity", BardoState.SUCCESS, version=release.version, url=release.url
        )

    def _maybe_preload_model(self, status: HealthStatus) -> None:
        """Once per session: load the model in the background so the first answer is quick."""
        if not self._manage_model or self._preloaded or not self._orchestrator.settings.keep_model_ready:
            return
        active = self._orchestrator.model_manager.active_model
        if not status.available or not any(m.name == active for m in status.models):
            return
        self._preloaded = True
        import threading

        threading.Thread(target=self._orchestrator.preload_model, name="bardo-preload", daemon=True).start()

    def _maybe_first_run(self) -> None:
        """Offer the first-run assistant once, and only when something is missing."""
        if self._orchestrator.settings.first_run_done or getattr(self, "_first_run_open", False):
            return
        if not missing_requirements(self._orchestrator):
            self._orchestrator.update_settings(first_run_done=True)  # already set up
            return
        self._first_run_open = True
        dialog = FirstRunDialog(self._orchestrator, self)
        dialog.finished.connect(lambda _code: self.trigger_health_check())
        dialog.open()

    def _refresh_model_residency(self) -> None:
        if self._residency_worker is not None and self._residency_worker.isRunning():
            return
        worker = ModelResidencyWorker(self._orchestrator.model_manager, parent=self)
        worker.completed.connect(lambda _fraction: self._home_page.update_health(self._orchestrator.last_health))
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(lambda: setattr(self, "_residency_worker", None))
        self._residency_worker = worker
        worker.start()

    def _on_health_worker_done(self) -> None:
        if self._health_worker is not None:
            self._health_worker.deleteLater()
            self._health_worker = None

    def _on_indexing_finished(self, report) -> None:
        """Say so when a long indexing run ends (a notification if Bardo is in the background)."""
        if report.cancelled:
            return
        t = self._orchestrator.i18n.t
        text = t("queue.notify_body", indexed=report.indexed, chunks=report.chunks)
        if report.failed:
            text += " " + t("knowledge.failed", count=report.failed)
        self.show_toast(text)
        if not self.isActiveWindow():
            self.notify(t("queue.notify_title"), text)

    def show_toast(self, text: str) -> None:
        self._toast.show_message(text, close_label=self._orchestrator.i18n.t("undo.close"))

    def closeEvent(self, event: QCloseEvent) -> None:
        pending_deletes().flush()  # deletions waiting for "Desfazer" happen now
        pending_deletes().detach()
        self._orchestrator.activity_log.unsubscribe(self._activity_listener)
        self._monitor_timer.stop()
        self._reminder_timer.stop()
        if self._hotkey is not None:
            self._hotkey.unregister()
        self._quick.close()
        self._tray.hide()
        self._end_flight()
        self._notebook_page.save_all()
        if self._notebook_listener in self._orchestrator.notebook.listeners:
            self._orchestrator.notebook.listeners.remove(self._notebook_listener)
        if self._workshop_listener in self._orchestrator.workshop.listeners:
            self._orchestrator.workshop.listeners.remove(self._workshop_listener)
        # Indexing writes to the database: stop it before the database is closed.
        self._knowledge_page.shutdown_worker(5000)
        if self._manage_model:
            try:
                self._orchestrator.release_model()  # give the GPU back to other programs
            except Exception as exc:
                logger.info("Could not release the model: %s", exc)
        # Close client and cancel active streams first so blocked sockets unblock promptly.
        self._orchestrator.shutdown()
        self._chat_page.shutdown_worker(3000)
        if self._health_worker is not None and self._health_worker.isRunning():
            self._health_worker.requestInterruption()  # it may be waiting for Ollama to open
            wait_ms = int((self._orchestrator.settings.connect_timeout_seconds + 2.0) * 1000)
            self._health_worker.wait(wait_ms)
        super().closeEvent(event)
