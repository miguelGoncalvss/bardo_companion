"""Memory: a card file with everything Bardo remembers, and his questions about it on top."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from html import escape

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.orchestrator import BardoOrchestrator
from interface.components.empty_state import empty_state
from interface.components.flow_layout import FlowLayout
from interface.components.icons import make_icon
from interface.components.layout import ResponsiveGrid, clear_layout, on_desk, scroll_page
from interface.components.mascot import MascotWidget
from interface.components.pane import Note, Pane
from interface.components.stars import StarRating
from interface.components.tabs import SegmentedTabs
from interface.styles.theme import PALETTE, px, set_tone
from interface.undo import pending_deletes
from memory.long_term import MemoryItem
from memory.organizer import PROFILE_GROUPS, Conflict


class _RuledText(QLabel):
    """The text of a card, on ruled lines."""

    LINE = 24

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("MemoryText")
        # Fixed line height, so every line of a long memory sits on its rule.
        self.setTextFormat(Qt.TextFormat.RichText)
        height = px(self.LINE)
        self.setText(f'<p style="line-height:{height}px; -qt-line-height-type:fixed; margin:0">{escape(text)}</p>')
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setMinimumHeight(px(self.LINE) * 2 + 1)
        self.setContentsMargins(12, 0, 12, 0)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        y = px(self.LINE)
        while y < self.height():
            painter.fillRect(0, y, self.width(), 1, QColor(PALETTE["border"]))
            y += px(self.LINE)
        painter.end()
        super().paintEvent(event)


class MemoryCard(QFrame):
    """An index card: the subject on top, the memory, and what can be done with it."""

    edit_requested = Signal()
    delete_requested = Signal()

    def __init__(self, item: MemoryItem, group: str, t: Callable[..., str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("IndexCard")
        self.item = item
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        head = QFrame(self)
        head.setObjectName("IndexCardHead")
        row = QHBoxLayout(head)
        row.setContentsMargins(12, 4, 12, 4)
        subject = QLabel(t(f"profile.group.{group}"), head)
        subject.setObjectName("ColumnHead")
        row.addWidget(subject, stretch=1)
        if item.importance >= 5:
            mark = QLabel("★", head)
            mark.setObjectName("Importance")
            mark.setToolTip(f"{t('memory.importance.label')}: {item.importance}/5")
            row.addWidget(mark)
        column.addWidget(head)
        self.text = _RuledText(item.content, self)
        saved = item.updated_at.astimezone().strftime("%d/%m/%Y")
        details = t("memory.meta_line", source=t(f"memory.source.{item.source}"), date=saved, count=item.access_count)
        if item.tags:
            details += "\n" + " ".join(f"#{tag}" for tag in item.tags)
        self.setToolTip(details)
        column.addWidget(self.text, stretch=1)
        actions = QHBoxLayout()
        actions.setContentsMargins(8, 4, 8, 4)
        actions.setSpacing(4)
        self.edit_button, self.delete_button = QPushButton(t("memory.edit"), self), QPushButton(t("memory.erase"), self)
        self.edit_button.clicked.connect(self.edit_requested.emit)
        self.delete_button.clicked.connect(self.delete_requested.emit)
        for button in (self.edit_button, self.delete_button):
            button.setObjectName("TextAction")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            actions.addWidget(button)
        actions.addStretch(1)
        column.addLayout(actions)


class MemoryDialog(QDialog):
    """Write a memory, or change one."""

    def __init__(self, t: Callable[..., str], item: MemoryItem | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("memory.edit_title" if item else "memory.new_title"))
        self.setMinimumWidth(px(460))
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 20, 24, 16)
        column.setSpacing(12)
        self.text = QPlainTextEdit(self)
        self.text.setPlaceholderText(t("memory.input_placeholder"))
        self.text.setTabChangesFocus(True)
        self.text.setFixedHeight(px(84))
        column.addWidget(self.text)
        row = QHBoxLayout()
        label = QLabel(t("memory.importance.label"), self)
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        self.stars = StarRating(item.importance if item else 4, parent=self)
        self.stars.set_tooltips(t("memory.importance.star"))
        row.addWidget(self.stars)
        row.addStretch(1)
        column.addLayout(row)
        self.tags = QLineEdit(self)
        self.tags.setPlaceholderText(t("memory.tags_placeholder"))
        column.addWidget(self.tags)
        if item is not None:
            self.text.setPlainText(item.content)
            self.tags.setText(", ".join(item.tags))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save, self)
        self.save = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save.setText(t("memory.save"))
        self.save.setDefault(True)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("style.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)
        self.text.textChanged.connect(self._check)
        self._check()

    def _check(self) -> None:
        self.save.setEnabled(bool(self.text.toPlainText().strip()))

    def tag_list(self) -> list[str]:
        return [tag.strip() for tag in self.tags.text().split(",") if tag.strip()]


class MemoryPage(QWidget):
    """Search, tabs by subject, one card per memory; questions wait in a note at the top."""

    memory_changed = Signal()

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        self._pane = Pane(parent=self, tone="surface_raised")
        on_desk(self).addWidget(self._pane)
        inside = QWidget(self._pane)
        self._pane.body.addWidget(inside)
        layout = scroll_page(inside, max_width=px(1160), top=16)

        head = QHBoxLayout()
        head.setSpacing(12)
        self._subtitle = QLabel(self)
        self._subtitle.setObjectName("PageSubtitle")
        self._subtitle.setWordWrap(True)
        head.addWidget(self._subtitle, stretch=1)
        self._search_input = QLineEdit(self)
        self._search_input.setClearButtonEnabled(True)
        self._search_input.setMaximumWidth(px(220))
        self._search_input.addAction(
            make_icon("search", PALETTE["text_muted"], 16), QLineEdit.ActionPosition.LeadingPosition
        )
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(200)
        self._typing.timeout.connect(self.refresh)
        self._search_input.textChanged.connect(lambda _text: self._typing.start())
        head.addWidget(self._search_input)
        self._add_btn = QPushButton(self)
        self._add_btn.setObjectName("PrimaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._on_new)
        head.addWidget(self._add_btn)
        layout.addLayout(head)

        self._feedback = QLabel(self)
        self._feedback.setObjectName("Feedback")
        self._feedback.setVisible(False)
        layout.addWidget(self._feedback)

        # Things waiting for an answer: memories that do not match, offers left open.
        self._questions = QVBoxLayout()
        self._questions.setSpacing(8)
        layout.addLayout(self._questions)

        self._tabs = SegmentedTabs(self)
        self._tabs.changed.connect(lambda _index: self.refresh())
        self._groups: list[str] = [""]
        layout.addWidget(self._tabs)
        layout.addSpacing(-layout.spacing() - 1)  # the open tab touches the drawer
        self._drawer = QFrame(self)
        self._drawer.setObjectName("Card")
        drawer = QVBoxLayout(self._drawer)
        drawer.setContentsMargins(16, 16, 16, 16)
        self._grid = ResponsiveGrid(min_column_width=px(250), spacing=16, parent=self._drawer)
        drawer.addWidget(self._grid)
        self._empty = QVBoxLayout()
        drawer.addLayout(self._empty)
        layout.addWidget(self._drawer)

        foot = QHBoxLayout()
        self._organize_btn = QPushButton(self)
        self._organize_btn.setObjectName("SecondaryButton")
        self._organize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._organize_btn.clicked.connect(self._on_organize)
        foot.addWidget(self._organize_btn)
        foot.addStretch(1)
        layout.addLayout(foot)
        layout.addStretch(1)

        self.retranslate()
        pending_deletes().changed.connect(self.refresh)

    # ----- cards -----------------------------------------------------------------------------

    def _on_new(self) -> None:
        dialog = MemoryDialog(self._i18n.t, parent=self)
        if dialog.exec():
            self.add(dialog.text.toPlainText(), dialog.stars.value(), dialog.tag_list())

    def add(self, text: str, importance: int = 4, tags: list[str] | None = None) -> None:
        self._orchestrator.save_memory_item(text, "explicit", importance, "manual_ui", tags or [])
        self._done(self._i18n.t("memory.saved_feedback"))

    def _on_edit(self, item: MemoryItem) -> None:
        dialog = MemoryDialog(self._i18n.t, item, self)
        if dialog.exec():
            self.change(item.id, dialog.text.toPlainText(), dialog.stars.value(), dialog.tag_list())

    def change(self, memory_id: str, text: str, importance: int, tags: list[str]) -> None:
        self._orchestrator.long_term.update_memory(memory_id, text, importance, tags)
        self._done(self._i18n.t("memory.changed_feedback"))

    def _on_delete_memory(self, memory_id: str) -> None:
        """Gone at once, with "Desfazer" for a few seconds (no "Tem certeza?")."""
        self._feedback.setVisible(False)

        def commit() -> None:
            self._orchestrator.delete_memory_item(memory_id)
            self.memory_changed.emit()

        pending_deletes().schedule(f"memory:{memory_id}", self._i18n.t("undo.memory_deleted"), commit)

    def _on_organize(self) -> None:
        self._done(self._i18n.t("profile.organized", count=self._orchestrator.organize_memories()))

    def _done(self, message: str) -> None:
        self._feedback.setVisible(bool(message))
        if message:
            self._feedback.setText(message)
            set_tone(self._feedback, "success")
        self.memory_changed.emit()
        self.refresh()

    # ----- questions -----------------------------------------------------------------------------

    def _question(self, title: str, detail: str, answers: list[tuple[str, Callable[[], None]]]) -> Note:
        note = Note(self)
        row = QHBoxLayout(note)
        row.setContentsMargins(16, 12, 16, 16)
        row.setSpacing(16)
        bardo = MascotWidget(height=64, parent=note)
        bardo.set_state("thinking")
        row.addWidget(bardo, alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addStretch(1)
        heading = QLabel(title, note)
        heading.setObjectName("ConfirmTitle")
        heading.setWordWrap(True)
        texts.addWidget(heading)
        if detail:
            body = QLabel(detail, note)
            body.setObjectName("AlertBody")
            body.setWordWrap(True)
            texts.addWidget(body)
        host = QWidget(note)
        buttons = FlowLayout(host)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        for text, run in answers:
            button = QPushButton(text, host)
            button.setObjectName("SecondaryButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, r=run: r())
            buttons.addWidget(button)
        texts.addWidget(host)
        texts.addStretch(1)
        row.addLayout(texts, stretch=1)
        return note

    def _refresh_questions(self) -> None:
        t, orch = self._i18n.t, self._orchestrator
        clear_layout(self._questions)
        for conflict in orch.memory_conflicts():
            answers: list[tuple[str, Callable[[], None]]] = [
                (memory.content, partial(self._keep, conflict, memory.id)) for memory in conflict.memories
            ]
            answers.append((t("profile.both_true"), partial(self._both_true, conflict)))
            self._questions.addWidget(self._question(t("profile.conflict_title"), t("memory.conflict_detail"), answers))
        for text, category in orch.memory_suggestions():
            self._questions.addWidget(
                self._question(
                    t("memory.offer_title", text=text),
                    "",
                    [
                        (t("suggestions.remember"), partial(self._accept, text, category)),
                        (t("suggestions.not_now"), partial(self._decline, text)),
                    ],
                )
            )

    def pending_count(self) -> int:
        return len(self._orchestrator.memory_conflicts()) + len(self._orchestrator.memory_suggestions())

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

    # ----- view ------------------------------------------------------------------------------------

    def refresh(self) -> None:
        t = self._i18n.t
        self._refresh_questions()
        hidden = pending_deletes().pending_with_prefix("memory:")
        profile = self._orchestrator.memory_profile()
        by_group = {g: [m for m in profile.get(g, []) if m.id not in hidden] for g in PROFILE_GROUPS}
        total = sum(map(len, by_group.values()))

        chosen = self._groups[min(self._tabs.current(), len(self._groups) - 1)]
        self._groups = ["", *(g for g in PROFILE_GROUPS if by_group[g])]
        names = [t("memory.tab.all"), *(t(f"profile.group.{g}") for g in self._groups[1:])]
        counts = [total, *(len(by_group[g]) for g in self._groups[1:])]
        self._tabs.set_labels([f"{name} {count}" for name, count in zip(names, counts, strict=True)])
        if chosen not in self._groups:
            chosen = ""
        self._tabs.set_current(self._groups.index(chosen), emit=False)

        words = self._orchestrator.long_term.plain(self._search_input.text()).split()
        shown = [
            (group, item)
            for group in ([chosen] if chosen else PROFILE_GROUPS)
            for item in by_group[group]
            if all(word in self._orchestrator.long_term.plain(" ".join([item.content, *item.tags])) for word in words)
        ]
        self._grid.clear()
        clear_layout(self._empty)
        for group, item in shown:
            card = MemoryCard(item, group, t)
            card.edit_requested.connect(lambda i=item: self._on_edit(i))
            card.delete_requested.connect(lambda i=item.id: self._on_delete_memory(i))
            self._grid.add_widget(card)
        self._grid.setVisible(bool(shown))
        if not shown:
            nothing = (
                empty_state(t("memory.empty_filtered"), animation="searching")
                if total
                else empty_state(t("memory.empty_title"), t("memory.empty_body"), "memory")
            )
            self._empty.addWidget(nothing)

    def retranslate(self) -> None:
        t = self._i18n.t
        self._pane.set_title(t("memory.title"))
        self._subtitle.setText(t("memory.subtitle"))
        self._search_input.setPlaceholderText(t("memory.search_placeholder"))
        self._add_btn.setText(t("memory.new_title"))
        self._organize_btn.setText(t("profile.organize"))
        self._organize_btn.setToolTip(t("memory.organize_hint"))
        self.refresh()
