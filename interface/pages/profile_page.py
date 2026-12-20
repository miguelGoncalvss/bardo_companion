"""Profile page: what Bardo knows about you, grouped, plus contradictions to settle."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.orchestrator import BardoOrchestrator
from interface.components.icons import icon_pixmap, icon_size, make_icon
from interface.components.layout import PageHeader, card, divider, scroll_page, section_title
from interface.styles.theme import PALETTE, px, set_tone
from memory.organizer import PROFILE_GROUPS, Conflict

_GROUP_ICONS = {"personal": "home", "work": "tools", "health": "shield", "preferences": "think", "other": "memory"}


def _clear(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.hide()
            widget.deleteLater()


class ProfilePage(QWidget):
    memory_changed = Signal()

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        layout = scroll_page(self, max_width=px(860))
        self._header = PageHeader(self)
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
        self._conflicts.setSpacing(10)
        layout.addLayout(self._conflicts)
        self._groups = QVBoxLayout()
        self._groups.setSpacing(0)
        layout.addLayout(self._groups)
        layout.addStretch(1)
        self.retranslate()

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
        self._orchestrator.delete_memory_item(memory_id)
        self.memory_changed.emit()
        self.refresh()

    def _message(self, text: str, tone: str) -> None:
        self._feedback.setText(text)
        set_tone(self._feedback, tone)
        self._feedback.setVisible(True)

    # ----- view ----------------------------------------------------------------------

    def refresh(self) -> None:
        t = self._i18n.t
        _clear(self._conflicts)
        for conflict in self._orchestrator.memory_conflicts():
            self._conflicts.addWidget(self._conflict_card(conflict))

        _clear(self._groups)
        groups = self._orchestrator.memory_profile()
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
            title_host = QWidget()
            title_layout = QVBoxLayout(title_host)
            title_layout.setContentsMargins(0, 0, 0, 0)
            section = section_title(title_host, title_layout)
            section.setText(f"{t(f'profile.group.{group}')}  ·  {len(items)}")
            self._groups.addWidget(title_host)
            group_card = QFrame()
            group_card.setObjectName("Card")
            rows = QVBoxLayout(group_card)
            rows.setContentsMargins(18, 4, 10, 4)
            rows.setSpacing(0)
            for index, memory in enumerate(items):
                if index:
                    rows.addWidget(divider())
                rows.addWidget(self._memory_row(memory, group))
            self._groups.addWidget(group_card)

    def _memory_row(self, memory, group: str) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 9, 0, 9)
        layout.setSpacing(12)
        icon = QLabel()
        icon.setPixmap(icon_pixmap(_GROUP_ICONS[group], PALETTE["accent_text"], 16))
        layout.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
        text = QLabel(memory.content)
        text.setObjectName("BodyText")
        text.setWordWrap(True)
        text.setToolTip(self._i18n.t("profile.saved_on", date=memory.created_at.astimezone().strftime("%d/%m/%Y")))
        layout.addWidget(text, stretch=1)
        remove = QPushButton()
        remove.setObjectName("IconButton")
        remove.setProperty("danger", True)
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.setIcon(make_icon("trash", PALETTE["text_muted"], 15))
        remove.setIconSize(icon_size(15))
        remove.setFixedSize(px(28), px(28))
        remove.setToolTip(self._i18n.t("profile.forget"))
        remove.clicked.connect(lambda _c=False, mid=memory.id: self._delete(mid))
        layout.addWidget(remove, alignment=Qt.AlignmentFlag.AlignTop)
        return row

    def _conflict_card(self, conflict: Conflict) -> QFrame:
        t = self._i18n.t
        frame = QFrame()
        frame.setObjectName("AlertBanner")
        frame.setProperty("severity", "warning")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        title_row = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(icon_pixmap("alert", PALETTE["warning_text"], 18))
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
            keep.clicked.connect(lambda _c=False, c=conflict, mid=memory.id: self._keep(c, mid))
            option.addWidget(keep)
            layout.addLayout(option)
        both = QPushButton(t("profile.both_true"))
        both.setObjectName("GhostButton")
        both.setCursor(Qt.CursorShape.PointingHandCursor)
        both.clicked.connect(lambda _c=False, c=conflict: self._both_true(c))
        layout.addWidget(both, alignment=Qt.AlignmentFlag.AlignLeft)
        return frame

    def retranslate(self) -> None:
        t = self._i18n.t
        self._header.title.setText(t("profile.title"))
        self._header.subtitle.setText(t("profile.subtitle"))
        self._organize_btn.setText(f" {t('profile.organize')}")
        self.refresh()
