"""Profile page: what Bardo knows about you, grouped, plus contradictions to settle."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.orchestrator import BardoOrchestrator
from interface.components.icons import icon_size, make_icon, set_label_icon
from interface.components.layout import PageHeader, card, clear_layout, divider, scroll_page
from interface.styles.theme import PALETTE, px, set_tone
from interface.undo import pending_deletes
from memory.organizer import PROFILE_GROUPS, Conflict

_GROUP_ICONS = {"personal": "home", "work": "tools", "health": "shield", "preferences": "think", "other": "memory"}


def conflict_card(i18n, conflict: Conflict, on_keep, on_both_true) -> QFrame:
    """ "These memories don't match. Which one holds?" with a button per memory."""
    t = i18n.t
    frame = QFrame()
    frame.setObjectName("AlertBanner")
    frame.setProperty("severity", "warning")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(8)
    title_row = QHBoxLayout()
    icon = QLabel()
    set_label_icon(icon, "alert", "warning_text", 18)
    title_row.addWidget(icon)
    title = QLabel(t("profile.conflict_title"))
    title.setObjectName("AlertTitle")
    title.setProperty("severity", "warning")
    title_row.addWidget(title, stretch=1)
    layout.addLayout(title_row)
    for memory in conflict.memories:
        option = QHBoxLayout()
        when = memory.updated_at.astimezone().strftime("%d/%m/%Y")
        text = QLabel(f"“{memory.content}”  ·  {when}")
        text.setObjectName("AlertBody")
        text.setWordWrap(True)
        option.addWidget(text, stretch=1)
        keep = QPushButton(t("profile.keep_this"))
        keep.setObjectName("SecondaryButton")
        keep.setCursor(Qt.CursorShape.PointingHandCursor)
        keep.clicked.connect(lambda _c=False, c=conflict, mid=memory.id: on_keep(c, mid))
        option.addWidget(keep)
        layout.addLayout(option)
    both = QPushButton(t("profile.both_true"))
    both.setObjectName("GhostButton")
    both.setCursor(Qt.CursorShape.PointingHandCursor)
    both.clicked.connect(lambda _c=False, c=conflict: on_both_true(c))
    layout.addWidget(both, alignment=Qt.AlignmentFlag.AlignLeft)
    return frame


class ProfilePage(QWidget):
    memory_changed = Signal()

    def __init__(
        self,
        orchestrator: BardoOrchestrator,
        parent: QWidget | None = None,
        embedded: bool = False,
        show_conflicts: bool = True,
    ) -> None:
        """``embedded``: a tab of the Memória page (its title comes from there);
        ``show_conflicts``: off when the Sugestões tab handles them."""
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        self._embedded = embedded
        self._show_conflicts = show_conflicts
        layout = scroll_page(self, max_width=px(860), top=12 if embedded else 32)
        self._header = PageHeader(self)
        self._header.title.setVisible(not embedded)
        self._organize_btn = QPushButton(self._header)
        self._organize_btn.setObjectName("SecondaryButton")
        self._organize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._organize_btn.setIcon(make_icon("refresh", PALETTE["text_secondary"], 15))
        self._organize_btn.setIconSize(icon_size(15))
        self._organize_btn.clicked.connect(self._on_organize)
        self._header.add_trailing(self._organize_btn)
        layout.addWidget(self._header)

        self._feedback = QLabel(self)
        self._feedback.setObjectName("Feedback")
        self._feedback.setVisible(False)
        layout.addWidget(self._feedback)

        self._conflicts = QVBoxLayout()
        self._conflicts.setSpacing(12)
        layout.addLayout(self._conflicts)
        self._groups = QVBoxLayout()
        self._groups.setSpacing(0)
        layout.addLayout(self._groups)
        layout.addStretch(1)
        self.retranslate()
        pending_deletes().changed.connect(self.refresh)

    # ----- actions -----------------------------------------------------------------

    def _on_organize(self) -> None:
        merged = self._orchestrator.organize_memories()
        self._message(self._i18n.t("profile.organized", count=merged), "success")
        self.memory_changed.emit()
        self.refresh()

    def _keep(self, conflict: Conflict, keep_id: str) -> None:
        self._orchestrator.resolve_conflict(conflict, keep_id)
        self._message(self._i18n.t("profile.conflict_resolved"), "success")
        self.memory_changed.emit()
        self.refresh()

    def _both_true(self, conflict: Conflict) -> None:
        self._orchestrator.dismiss_conflict(conflict)
        self.refresh()

    def _delete(self, memory_id: str) -> None:
        """Gone at once, with "Desfazer" for a few seconds."""

        def commit() -> None:
            self._orchestrator.delete_memory_item(memory_id)
            self.memory_changed.emit()

        pending_deletes().schedule(f"memory:{memory_id}", self._i18n.t("undo.memory_deleted"), commit)

    def _message(self, text: str, tone: str) -> None:
        self._feedback.setText(text)
        set_tone(self._feedback, tone)
        self._feedback.setVisible(True)

    # ----- view ----------------------------------------------------------------------

    def refresh(self) -> None:
        t = self._i18n.t
        clear_layout(self._conflicts)
        if self._show_conflicts:
            for conflict in self._orchestrator.memory_conflicts():
                self._conflicts.addWidget(conflict_card(self._i18n, conflict, self._keep, self._both_true))

        clear_layout(self._groups)
        hidden = pending_deletes().pending_with_prefix("memory:")
        groups = {
            group: [m for m in items if m.id not in hidden]
            for group, items in self._orchestrator.memory_profile().items()
        }
        if not any(groups.values()):
            empty, empty_layout = card(self)
            text = QLabel(t("profile.empty"))
            text.setObjectName("MutedText")
            text.setWordWrap(True)
            empty_layout.addWidget(text)
            self._groups.addWidget(empty)
            return
        for group in PROFILE_GROUPS:
            items = groups.get(group, [])
            if not items:
                continue
            # The group's icon sits once, by its title (not repeated on every row).
            title_host = QWidget()
            title_row = QHBoxLayout(title_host)
            title_row.setContentsMargins(4, 24, 0, 8)
            title_row.setSpacing(8)
            group_icon = QLabel()
            set_label_icon(group_icon, _GROUP_ICONS[group], "accent_text", 16)
            title_row.addWidget(group_icon)
            section = QLabel(f"{t(f'profile.group.{group}')}  ·  {len(items)}")
            section.setObjectName("SectionTitle")
            title_row.addWidget(section, stretch=1)
            self._groups.addWidget(title_host)
            group_card = QFrame()
            group_card.setObjectName("Card")
            rows = QVBoxLayout(group_card)
            rows.setContentsMargins(20, 4, 12, 4)
            rows.setSpacing(0)
            for index, memory in enumerate(items):
                if index:
                    rows.addWidget(divider())
                rows.addWidget(self._memory_row(memory, group))
            self._groups.addWidget(group_card)

    def _memory_row(self, memory, group: str) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(12)
        text = QLabel(memory.content)
        text.setObjectName("BodyText")
        text.setWordWrap(True)
        text.setToolTip(self._i18n.t("profile.saved_on", date=memory.created_at.astimezone().strftime("%d/%m/%Y")))
        layout.addWidget(text, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
        remove = QPushButton()
        remove.setObjectName("IconButton")
        remove.setProperty("danger", True)
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.setIcon(make_icon("trash", PALETTE["text_muted"], 15))
        remove.setIconSize(icon_size(15))
        remove.setFixedSize(px(28), px(28))
        remove.setToolTip(self._i18n.t("profile.forget"))
        remove.clicked.connect(lambda _c=False, mid=memory.id: self._delete(mid))
        layout.addWidget(remove, alignment=Qt.AlignmentFlag.AlignVCenter)
        return row

    def retranslate(self) -> None:
        t = self._i18n.t
        self._header.title.setText(t("profile.title"))
        self._header.subtitle.setText(t("profile.subtitle_tab" if self._embedded else "profile.subtitle"))
        self._organize_btn.setText(f" {t('profile.organize')}")
        self.refresh()
