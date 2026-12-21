"""Memória: one page for everything Bardo remembers, in three tabs.

Perfil (what Bardo knows, grouped) · Todas (every memory, search and add) ·
Sugestões (contradictions to settle and "lembrar disso?" offers left unanswered).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from core.orchestrator import BardoOrchestrator
from interface.components.icons import set_label_icon
from interface.components.layout import PageHeader, card, clear_layout, divider, page_top, scroll_page
from interface.components.tabs import SegmentedTabs
from interface.motion import fade_in
from interface.pages.memory_page import MemoryPage
from interface.pages.profile_page import ProfilePage, conflict_card
from interface.styles.theme import px, set_tone
from memory.organizer import Conflict


class SuggestionsPage(QWidget):
    """Things waiting for a yes/no from the user."""

    memory_changed = Signal()

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        layout = scroll_page(self, max_width=px(860), top=12)
        self._feedback = QLabel(self)
        self._feedback.setObjectName("Feedback")
        self._feedback.setVisible(False)
        layout.addWidget(self._feedback)
        self._items = QVBoxLayout()
        self._items.setSpacing(12)
        layout.addLayout(self._items)
        layout.addStretch(1)

    def pending_count(self) -> int:
        return len(self._orchestrator.memory_conflicts()) + len(self._orchestrator.memory_suggestions())

    # ----- actions -----------------------------------------------------------------

    def _keep(self, conflict: Conflict, keep_id: str) -> None:
        self._orchestrator.resolve_conflict(conflict, keep_id)
        self._done(self._i18n.t("profile.conflict_resolved"))

    def _both_true(self, conflict: Conflict) -> None:
        self._orchestrator.dismiss_conflict(conflict)
        self._done("")

    def _accept(self, text: str, category: str) -> None:
        self._orchestrator.accept_memory_suggestion(text, category)
        self._done(self._i18n.t("suggestions.saved", text=text[:60]))

    def _decline(self, text: str) -> None:
        self._orchestrator.drop_memory_suggestion(text)
        self._done("")

    def _done(self, message: str) -> None:
        self._feedback.setVisible(bool(message))
        if message:
            self._feedback.setText(message)
            set_tone(self._feedback, "success")
        self.memory_changed.emit()
        self.refresh()

    # ----- view ----------------------------------------------------------------------

    def refresh(self) -> None:
        t = self._i18n.t
        clear_layout(self._items)
        conflicts = self._orchestrator.memory_conflicts()
        suggestions = self._orchestrator.memory_suggestions()
        for conflict in conflicts:
            self._items.addWidget(conflict_card(self._i18n, conflict, self._keep, self._both_true))
        if suggestions:
            box, rows = card(self)
            heading = QHBoxLayout()
            icon = QLabel()
            set_label_icon(icon, "memory", "accent_text", 16)
            heading.addWidget(icon)
            title = QLabel(t("suggestions.offers_title"))
            title.setObjectName("CardHeading")
            heading.addWidget(title, stretch=1)
            rows.addLayout(heading)
            for index, (text, category) in enumerate(suggestions):
                if index:
                    rows.addWidget(divider())
                row = QHBoxLayout()
                row.setSpacing(8)
                label = QLabel(text)
                label.setObjectName("BodyText")
                label.setWordWrap(True)
                row.addWidget(label, stretch=1)
                yes = QPushButton(t("suggestions.remember"))
                yes.setObjectName("SecondaryButton")
                yes.setCursor(Qt.CursorShape.PointingHandCursor)
                yes.clicked.connect(lambda _c=False, x=text, c=category: self._accept(x, c))
                row.addWidget(yes)
                no = QPushButton(t("suggestions.not_now"))
                no.setObjectName("GhostButton")
                no.setCursor(Qt.CursorShape.PointingHandCursor)
                no.clicked.connect(lambda _c=False, x=text: self._decline(x))
                row.addWidget(no)
                rows.addLayout(row)
            self._items.addWidget(box)
        if not conflicts and not suggestions:
            box, rows = card(self)
            title = QLabel(t("suggestions.empty_title"))
            title.setObjectName("EmptyTitle")
            body = QLabel(t("suggestions.empty_body"))
            body.setObjectName("EmptyBody")
            body.setWordWrap(True)
            rows.addWidget(title)
            rows.addWidget(body)
            self._items.addWidget(box)

    def retranslate(self) -> None:
        self.refresh()


class MemoryHubPage(QWidget):
    """Title, the three tabs, and the tab's page under them."""

    memory_changed = Signal()
    TAB_PROFILE, TAB_ALL, TAB_SUGGESTIONS = 0, 1, 2

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        top, top_layout = page_top(max_width=px(860))
        self._header = PageHeader(top)
        top_layout.addWidget(self._header)
        self._tabs = SegmentedTabs(top)
        tabs_row = QHBoxLayout()
        tabs_row.addWidget(self._tabs)
        tabs_row.addStretch(1)
        top_layout.addLayout(tabs_row)
        outer.addWidget(top)

        self.profile = ProfilePage(orchestrator, embedded=True, show_conflicts=False)
        self.all = MemoryPage(orchestrator, embedded=True)
        self.suggestions = SuggestionsPage(orchestrator)
        self._stack = QStackedWidget(self)
        for page in (self.profile, self.all, self.suggestions):
            self._stack.addWidget(page)
        outer.addWidget(self._stack, stretch=1)

        self._tabs.changed.connect(self.show_tab)
        for page in (self.profile, self.suggestions):
            page.memory_changed.connect(self._on_changed)
        self.retranslate()

    def show_tab(self, index: int) -> None:
        changed = index != self._stack.currentIndex()
        self._tabs.set_current(index, emit=False)
        self._stack.setCurrentIndex(index)
        self.refresh()
        if changed and (page := self._stack.currentWidget()) is not None:
            fade_in(page)

    def current_tab(self) -> int:
        return self._stack.currentIndex()

    def _on_changed(self) -> None:
        self.memory_changed.emit()
        self.refresh()

    def refresh(self) -> None:
        """Reload the visible tab and the pending count on Sugestões."""
        page = self._stack.currentWidget()
        if page is self.profile:
            self.profile.refresh()
        elif page is self.all:
            self.all.refresh_memories()
        else:
            self.suggestions.refresh()
        self._update_tab_labels()

    def _update_tab_labels(self) -> None:
        t = self._i18n.t
        pending = self.suggestions.pending_count()
        suggestions = t("memory.tab.suggestions") + (f"  ·  {pending}" if pending else "")
        self._tabs.set_labels([t("memory.tab.profile"), t("memory.tab.all"), suggestions])

    def retranslate(self) -> None:
        t = self._i18n.t
        self._header.title.setText(t("memory.title"))
        self._header.subtitle.setText(t("memory.subtitle"))
        self.profile.retranslate()
        self.all.retranslate()
        self.suggestions.retranslate()
        self._update_tab_labels()
