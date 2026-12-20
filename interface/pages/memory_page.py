"""Interactive Memory Management interface for Bardo v0.2 (SQLite short- & long-term memory)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.orchestrator import BardoOrchestrator
from interface.components.icons import icon_size, make_icon
from interface.components.layout import (
    PageHeader,
    ResponsiveGrid,
    card,
    divider,
    scroll_page,
    section_title,
)
from interface.components.metric_card import MetricCard
from interface.components.stars import StarRating
from interface.styles.theme import PALETTE, px, set_tone
from interface.undo import pending_deletes
from memory.long_term import MemoryCategory, MemoryItem


class MemoryPage(QWidget):
    """Allows users to inspect, add, filter, and delete persistent SQLite memories."""

    CATEGORIES: tuple[MemoryCategory, ...] = ("explicit", "preference", "fact", "context")

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None, embedded: bool = False) -> None:
        """``embedded``: the "Todas" tab of the Memória page (which shows the title)."""
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n

        layout = scroll_page(self, max_width=px(860) if embedded else 1040, top=12 if embedded else 32)

        # Header
        self._header = PageHeader(self)
        self._title = self._header.title
        self._subtitle = self._header.subtitle
        self._header.setVisible(not embedded)
        layout.addWidget(self._header)

        # Summary cards
        stats_row = ResponsiveGrid(min_column_width=200, parent=self)
        self._lt_card = MetricCard(show_progress=False, parent=self)
        self._st_card = MetricCard(show_progress=True, parent=self)
        self._conv_card = MetricCard(show_progress=False, parent=self)
        stats_row.add_widget(self._lt_card)
        stats_row.add_widget(self._st_card)
        stats_row.add_widget(self._conv_card)
        layout.addWidget(stats_row)

        # Add memory section
        self._add_section_label = section_title(self, layout)
        add_card, add_layout = card(self)
        add_layout.setSpacing(12)

        self._memory_input = QLineEdit(add_card)
        self._memory_input.returnPressed.connect(self._on_add_memory)
        add_layout.addWidget(self._memory_input)

        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)

        self._cat_label = QLabel(add_card)
        self._cat_label.setObjectName("FieldLabel")
        controls_row.addWidget(self._cat_label)
        self._add_cat_combo = QComboBox(add_card)
        self._add_cat_combo.setMinimumWidth(140)
        controls_row.addWidget(self._add_cat_combo)
        controls_row.addSpacing(12)

        self._imp_label = QLabel(add_card)
        self._imp_label.setObjectName("FieldLabel")
        controls_row.addWidget(self._imp_label)
        self._imp_spin = StarRating(4, parent=add_card)
        controls_row.addWidget(self._imp_spin)
        controls_row.addSpacing(12)

        controls_row.addStretch(1)

        # Tags get a full-width row of their own so they never get squeezed.
        self._tags_input = QLineEdit(add_card)
        add_layout.addWidget(self._tags_input)

        self._add_btn = QPushButton(add_card)
        self._add_btn.setObjectName("PrimaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._on_add_memory)
        controls_row.addWidget(self._add_btn)

        add_layout.addLayout(controls_row)

        self._feedback_label = QLabel("", add_card)
        self._feedback_label.setObjectName("Feedback")
        set_tone(self._feedback_label, "success")
        self._feedback_label.setVisible(False)
        add_layout.addWidget(self._feedback_label)
        layout.addWidget(add_card)

        # Stored memories header & filters
        self._stored_section_label = section_title(self, layout)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        self._search_input = QLineEdit(self)
        self._search_input.addAction(
            make_icon("search", PALETTE["text_muted"], 16),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self._search_input.textChanged.connect(self.refresh_memories)
        filter_row.addWidget(self._search_input, stretch=1)

        self._filter_cat_combo = QComboBox(self)
        self._filter_cat_combo.setMinimumWidth(180)
        self._filter_cat_combo.currentIndexChanged.connect(self.refresh_memories)
        filter_row.addWidget(self._filter_cat_combo)

        self._refresh_btn = QPushButton(self)
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setIcon(make_icon("refresh", PALETTE["text_secondary"], 16))
        self._refresh_btn.setIconSize(icon_size(16))
        self._refresh_btn.clicked.connect(self.refresh_memories)
        filter_row.addWidget(self._refresh_btn)
        layout.addLayout(filter_row)
        layout.addSpacing(4)

        # Memory list (one card, rows separated by dividers)
        self._list_container = QFrame(self)
        self._list_container.setObjectName("Card")
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(20, 4, 12, 4)
        self._list_layout.setSpacing(0)
        layout.addWidget(self._list_container)

        layout.addStretch(1)

        self._populate_category_combos()
        self.retranslate()
        self.refresh_memories()
        pending_deletes().changed.connect(self.refresh_memories)

    def _populate_category_combos(self) -> None:
        prev_add = self._add_cat_combo.currentData() or "explicit"
        prev_filter = self._filter_cat_combo.currentData()

        self._add_cat_combo.blockSignals(True)
        self._filter_cat_combo.blockSignals(True)
        try:
            self._add_cat_combo.clear()
            for cat in self.CATEGORIES:
                self._add_cat_combo.addItem(self._i18n.t(f"memory.category.{cat}"), userData=cat)
            idx_add = self._add_cat_combo.findData(prev_add)
            if idx_add >= 0:
                self._add_cat_combo.setCurrentIndex(idx_add)

            self._filter_cat_combo.clear()
            self._filter_cat_combo.addItem(self._i18n.t("memory.category.all"), userData=None)
            for cat in self.CATEGORIES:
                self._filter_cat_combo.addItem(self._i18n.t(f"memory.category.{cat}"), userData=cat)
            idx_filter = self._filter_cat_combo.findData(prev_filter)
            if idx_filter >= 0:
                self._filter_cat_combo.setCurrentIndex(idx_filter)
        finally:
            self._add_cat_combo.blockSignals(False)
            self._filter_cat_combo.blockSignals(False)

    def _on_add_memory(self) -> None:
        content = self._memory_input.text().strip()
        if not content:
            return
        category: MemoryCategory = self._add_cat_combo.currentData() or "explicit"
        importance = int(self._imp_spin.value())
        raw_tags = self._tags_input.text().strip()
        tags = [t.strip() for t in raw_tags.split(",") if t.strip()] if raw_tags else []

        self._orchestrator.save_memory_item(
            content=content,
            category=category,
            importance=importance,
            source="manual_ui",
            tags=tags,
        )
        self._memory_input.clear()
        self._tags_input.clear()
        self._feedback_label.setText(self._i18n.t("memory.saved_feedback"))
        self._feedback_label.setVisible(True)
        self.refresh_memories()

    def _on_delete_memory(self, memory_id: str) -> None:
        """Gone at once, with "Desfazer" for a few seconds (no "Tem certeza?")."""
        self._feedback_label.setVisible(False)
        pending_deletes().schedule(
            f"memory:{memory_id}",
            self._i18n.t("undo.memory_deleted"),
            lambda: self._delete_now(memory_id),
        )

    def _delete_now(self, memory_id: str) -> None:
        self._orchestrator.delete_memory_item(memory_id)

    def refresh_memories(self) -> None:
        """Reload statistics and filtered memory cards from SQLite."""
        total_memories = self._orchestrator.long_term.count_memories()
        active_msgs = self._orchestrator.short_term.active_message_count
        max_msgs = self._orchestrator.short_term.max_context_messages
        saved_convs = self._orchestrator.short_term.saved_conversation_count
        db_name = str(self._orchestrator.db.db_path) if self._orchestrator.db.db_path else ":memory:"

        self._lt_card.set_value(str(total_memories))
        self._lt_card.set_detail(self._i18n.t("memory.stat.long_term_detail"))

        pct = min(100.0, (active_msgs / max(1, max_msgs)) * 100.0)
        self._st_card.set_value(f"{active_msgs} / {max_msgs}", pct)
        self._st_card.set_detail(self._i18n.t("memory.stat.short_term_detail", max_msgs=max_msgs))

        self._conv_card.set_value(str(saved_convs))
        db_label = self._orchestrator.db.db_path.name if self._orchestrator.db.db_path else db_name
        self._conv_card.set_detail(self._i18n.t("memory.stat.conversations_detail", db=db_label))
        self._conv_card.setToolTip(db_name)

        selected_cat: MemoryCategory | None = self._filter_cat_combo.currentData()
        query = self._search_input.text().strip()
        hidden = pending_deletes().pending_with_prefix("memory:")
        items = [
            item
            for item in self._orchestrator.long_term.list_memories(category=selected_cat, search_query=query or None)
            if item.id not in hidden
        ]
        total_memories -= len(hidden)
        self._render_memory_cards(items, total_memories=total_memories)

    def _render_memory_cards(self, items: list[MemoryItem], total_memories: int) -> None:
        while self._list_layout.count():
            child = self._list_layout.takeAt(0)
            widget = child.widget() if child is not None else None
            if widget is not None:
                widget.hide()
                widget.deleteLater()

        if not items:
            empty = QWidget(self._list_container)
            e_layout = QVBoxLayout(empty)
            e_layout.setContentsMargins(0, 24, 0, 24)
            e_layout.setSpacing(8)
            if total_memories == 0:
                title = QLabel(self._i18n.t("memory.empty_title"), empty)
                title.setObjectName("EmptyTitle")
                body = QLabel(self._i18n.t("memory.empty_body"), empty)
                body.setObjectName("EmptyBody")
                body.setWordWrap(True)
                e_layout.addWidget(title)
                e_layout.addWidget(body)
            else:
                body = QLabel(self._i18n.t("memory.empty_filtered"), empty)
                body.setObjectName("EmptyBody")
                e_layout.addWidget(body)
            self._list_layout.addWidget(empty)
            return

        for index, item in enumerate(items):
            if index:
                self._list_layout.addWidget(divider(self._list_container))
            self._list_layout.addWidget(self._build_memory_card(item))

    def _build_memory_card(self, item: MemoryItem) -> QWidget:
        row_widget = QWidget(self._list_container)
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 16, 0, 16)
        row.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(8)

        content_lbl = QLabel(item.content, row_widget)
        content_lbl.setWordWrap(True)
        content_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        content_lbl.setObjectName("ActivityText")
        content_lbl.setObjectName("MemoryText")
        left.addWidget(content_lbl)

        meta = QHBoxLayout()
        meta.setSpacing(12)

        cat_pill = QLabel(self._i18n.t(f"memory.category.{item.category}"), row_widget)
        cat_pill.setObjectName("Pill")
        cat_pill.setProperty("category", item.category)
        meta.addWidget(cat_pill)

        stars = "★" * item.importance + "☆" * (5 - item.importance)
        imp_lbl = QLabel(stars, row_widget)
        imp_lbl.setObjectName("Importance")
        imp_lbl.setToolTip(f"{self._i18n.t('memory.importance.label')}: {item.importance}/5")
        meta.addWidget(imp_lbl)

        for tag in item.tags[:5]:
            tag_lbl = QLabel(f"#{tag}", row_widget)
            tag_lbl.setObjectName("Tag")
            meta.addWidget(tag_lbl)

        source_label = self._i18n.t(f"memory.source.{item.source}")
        local_dt = item.updated_at.astimezone().strftime("%d/%m/%Y %H:%M")
        meta_lbl = QLabel(
            self._i18n.t(
                "memory.meta_line",
                source=source_label,
                date=local_dt,
                count=item.access_count,
            ),
            row_widget,
        )
        meta_lbl.setObjectName("CardDetail")
        meta.addWidget(meta_lbl)
        meta.addStretch(1)
        left.addLayout(meta)

        row.addLayout(left, stretch=1)

        delete_btn = QPushButton(row_widget)
        delete_btn.setObjectName("IconButton")
        delete_btn.setProperty("danger", True)
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.setIcon(make_icon("trash", PALETTE["text_muted"], 17))
        delete_btn.setIconSize(icon_size(17))
        delete_btn.setFixedSize(32, 32)
        delete_btn.setToolTip(self._i18n.t("memory.delete"))
        delete_btn.clicked.connect(lambda _checked=False, mid=item.id: self._on_delete_memory(mid))
        row.addWidget(delete_btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        return row_widget

    def retranslate(self) -> None:
        self._title.setText(self._i18n.t("memory.title"))
        self._subtitle.setText(self._i18n.t("memory.subtitle"))

        self._lt_card.set_title(self._i18n.t("memory.stat.long_term"))
        self._st_card.set_title(self._i18n.t("memory.stat.short_term"))
        self._conv_card.set_title(self._i18n.t("memory.stat.conversations"))

        self._add_section_label.setText(self._i18n.t("memory.section.add"))
        self._stored_section_label.setText(self._i18n.t("memory.section.stored"))

        self._memory_input.setPlaceholderText(self._i18n.t("memory.input_placeholder"))
        self._tags_input.setPlaceholderText(self._i18n.t("memory.tags_placeholder"))
        self._cat_label.setText(self._i18n.t("memory.category.label"))
        self._imp_label.setText(self._i18n.t("memory.importance.label"))
        self._imp_spin.set_tooltips(self._i18n.t("memory.importance.star"))
        self._add_btn.setText(self._i18n.t("memory.add_button"))

        self._search_input.setPlaceholderText(self._i18n.t("memory.search_placeholder"))
        self._refresh_btn.setText(f" {self._i18n.t('memory.refresh')}")

        self._populate_category_combos()
        self.refresh_memories()
