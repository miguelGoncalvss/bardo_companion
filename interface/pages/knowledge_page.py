"""Knowledge page: choose folders, index them in the background, and try a search."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.orchestrator import BardoOrchestrator
from interface.components.empty_state import empty_state
from interface.components.icons import icon_size, make_icon
from interface.components.index_queue import IndexQueue
from interface.components.layout import PageHeader, ResponsiveGrid, card, divider, scroll_page, section_title
from interface.components.metric_card import MetricCard
from interface.styles.theme import PALETTE, set_tone
from interface.workers import KnowledgeIndexWorker
from knowledge.knowledge_base import IndexReport


def _clear(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.hide()
            widget.deleteLater()


class KnowledgePage(QWidget):
    """Local knowledge base: the files Bardo can consult (and cite) when answering."""

    indexing_finished = Signal(object)  # IndexReport (the window notifies the user)
    ask_document = Signal(str)  # title: open a chat about this document only

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        self._worker: KnowledgeIndexWorker | None = None
        self._last_report: IndexReport | None = None

        layout = scroll_page(self, max_width=900)
        self._header = PageHeader(self)
        layout.addWidget(self._header)

        stats = ResponsiveGrid(min_column_width=200, parent=self)
        self._docs_card = MetricCard(show_progress=False, parent=self)
        self._chunks_card = MetricCard(show_progress=False, parent=self)
        self._last_card = MetricCard(show_progress=False, parent=self)
        for metric in (self._docs_card, self._chunks_card, self._last_card):
            stats.add_widget(metric)
        layout.addWidget(stats)

        # Folders
        self._folders_title = section_title(self, layout)
        folders_card, folders_layout = card(self)
        self._folders_list = QVBoxLayout()
        self._folders_list.setSpacing(0)
        folders_layout.addLayout(self._folders_list)
        buttons = QHBoxLayout()
        self._add_btn = QPushButton(folders_card)
        self._add_btn.setObjectName("SecondaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setIcon(make_icon("plus", PALETTE["text_primary"], 15))
        self._add_btn.setIconSize(icon_size(15))
        self._add_btn.clicked.connect(self._on_add_folder)
        buttons.addWidget(self._add_btn)
        buttons.addStretch(1)
        self._index_btn = QPushButton(folders_card)
        self._index_btn.setObjectName("PrimaryButton")
        self._index_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._index_btn.clicked.connect(self._on_index_clicked)
        buttons.addWidget(self._index_btn)
        folders_layout.addLayout(buttons)

        self._progress = QProgressBar(folders_card)
        self._progress.setTextVisible(False)
        self._progress.setVisible(False)
        folders_layout.addWidget(self._progress)
        self._status = QLabel(folders_card)
        self._status.setObjectName("Feedback")
        self._status.setWordWrap(True)
        self._status.setVisible(False)
        folders_layout.addWidget(self._status)
        self._hint = QLabel(folders_card)
        self._hint.setObjectName("SectionHint")
        self._hint.setWordWrap(True)
        folders_layout.addWidget(self._hint)
        layout.addWidget(folders_card)

        # Every file of the run, with its state and the time left.
        self._queue = IndexQueue(self._i18n, self)
        layout.addWidget(self._queue)

        # Try a search
        self._search_title = section_title(self, layout)
        search_card, search_layout = card(self)
        self._search_input = QLineEdit(search_card)
        self._search_input.addAction(
            make_icon("search", PALETTE["text_muted"], 16), QLineEdit.ActionPosition.LeadingPosition
        )
        self._search_input.returnPressed.connect(self._on_search)
        search_layout.addWidget(self._search_input)
        self._results = QVBoxLayout()
        self._results.setSpacing(0)
        search_layout.addLayout(self._results)
        layout.addWidget(search_card)

        # Indexed documents
        self._docs_title = section_title(self, layout)
        docs_card = QFrame(self)
        docs_card.setObjectName("Card")
        self._docs_layout = QVBoxLayout(docs_card)
        self._docs_layout.setContentsMargins(20, 4, 20, 4)
        self._docs_layout.setSpacing(0)
        layout.addWidget(docs_card)
        layout.addStretch(1)

        self.retranslate()

    # ----- folders -----------------------------------------------------------

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, self._i18n.t("knowledge.choose_folder"))
        if not folder:
            return
        covering = self._orchestrator.add_knowledge_directory(folder)
        if covering is not None:
            self._show_status(self._i18n.t("knowledge.already_included", folder=Path(covering).name), "info")
        self.refresh()

    def _remove_folder(self, folder: str) -> None:
        t = self._i18n.t
        if self._worker is not None:
            self._show_status(t("knowledge.busy"), "warning")
            return
        count = self._orchestrator.knowledge_documents_in(folder)
        if count:
            reply = QMessageBox.question(
                self,
                t("knowledge.remove_title"),
                t("knowledge.remove_body", folder=Path(folder).name, count=count),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        removed = self._orchestrator.remove_knowledge_directory(folder)
        self._show_status(t("knowledge.folder_removed", count=removed), "success")
        self.refresh()

    # ----- indexing --------------------------------------------------------------

    def _on_index_clicked(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            return
        if not self._orchestrator.settings.knowledge_directories:
            self._show_status(self._i18n.t("knowledge.no_folders"), "warning")
            return
        self._worker = KnowledgeIndexWorker(self._orchestrator.index_knowledge, parent=self)
        self._worker.progress.connect(self._on_progress)
        self._worker.file_event.connect(self._queue.handle)
        self._worker.completed.connect(self._on_index_done)
        self._queue.start()
        self._worker.failed.connect(lambda message: self._show_status(message, "danger"))
        self._worker.finished.connect(self._on_worker_finished)
        self._progress.setRange(0, 0)
        self._progress.setVisible(True)
        self._index_btn.setText(self._i18n.t("knowledge.cancel"))
        self._show_status(self._i18n.t("knowledge.scanning"), "info")
        self._worker.start()

    def _on_progress(self, done: int, total: int, name: str) -> None:
        self._progress.setRange(0, max(1, total))
        self._progress.setValue(done)
        self._show_status(self._i18n.t("knowledge.indexing", done=done, total=total, name=name), "info")

    def _on_index_done(self, report: IndexReport) -> None:
        self._last_report = report
        self._queue.finish(cancelled=report.cancelled)
        self.indexing_finished.emit(report)
        key = "knowledge.cancelled" if report.cancelled else "knowledge.done"
        message = self._i18n.t(
            key, indexed=report.indexed, unchanged=report.unchanged, removed=report.removed, chunks=report.chunks
        )
        if report.failed:
            message += " " + self._i18n.t("knowledge.failed", count=report.failed)
        self._show_status(message, "warning" if report.failed or report.cancelled else "success")

    def _on_worker_finished(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        self._progress.setVisible(False)
        self._index_btn.setText(self._i18n.t("knowledge.index_now"))
        self.refresh()

    def shutdown_worker(self, timeout_ms: int = 3000) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(timeout_ms)

    def _show_status(self, text: str, tone: str) -> None:
        self._status.setText(text)
        set_tone(self._status, tone)
        self._status.setVisible(True)

    # ----- search ------------------------------------------------------------------

    def _on_search(self) -> None:
        query = self._search_input.text().strip()
        _clear(self._results)
        if not query:
            return
        hits = self._orchestrator.knowledge.search(query, max_results=5)
        if not hits:
            empty = QLabel(self._i18n.t("knowledge.no_results"))
            empty.setObjectName("MutedText")
            empty.setContentsMargins(0, 12, 0, 4)
            self._results.addWidget(empty)
            return
        for index, hit in enumerate(hits):
            if index:
                self._results.addWidget(divider())
            row = QWidget()
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(0, 12, 0, 12)
            row_layout.setSpacing(4)
            title = QLabel(f"{hit.title}  ·  {hit.score:.2f}")
            title.setObjectName("ToolName")
            snippet = QLabel(" ".join(hit.text.split())[:280] + ("…" if len(hit.text) > 280 else ""))
            snippet.setObjectName("BodyText")
            snippet.setWordWrap(True)
            snippet.setToolTip(hit.path)
            row_layout.addWidget(title)
            row_layout.addWidget(snippet)
            self._results.addWidget(row)

    # ----- refresh -------------------------------------------------------------------

    def refresh(self) -> None:
        t = self._i18n.t
        stats = self._orchestrator.knowledge.stats()
        self._docs_card.set_value(str(stats.documents))
        self._chunks_card.set_value(str(stats.chunks))
        last = (
            stats.last_indexed.astimezone().strftime("%d/%m %H:%M") if isinstance(stats.last_indexed, datetime) else "—"
        )
        self._last_card.set_value(last)
        embedder = self._orchestrator.embedder
        self._chunks_card.set_detail(
            t("knowledge.stat.model", model=embedder.model) if embedder else t("knowledge.keywords_only")
        )

        _clear(self._folders_list)
        folders = self._orchestrator.settings.knowledge_directories
        if not folders:
            empty = QLabel(t("knowledge.no_folders"))
            empty.setObjectName("MutedText")
            empty.setContentsMargins(0, 4, 0, 8)
            self._folders_list.addWidget(empty)
        for folder in folders:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 4, 0, 4)
            label = QLabel(folder)
            label.setObjectName("ActivityText")
            row_layout.addWidget(label, stretch=1)
            remove = QPushButton()
            remove.setObjectName("IconButton")
            remove.setProperty("danger", True)
            remove.setCursor(Qt.CursorShape.PointingHandCursor)
            remove.setIcon(make_icon("trash", PALETTE["text_muted"], 16))
            remove.setIconSize(icon_size(16))
            remove.setFixedSize(30, 30)
            remove.setToolTip(t("knowledge.remove_folder"))
            remove.clicked.connect(lambda _c=False, f=folder: self._remove_folder(f))
            row_layout.addWidget(remove)
            self._folders_list.addWidget(row)

        _clear(self._docs_layout)
        documents = self._orchestrator.knowledge.documents(limit=50)
        if not documents:
            action = None if folders else (t("knowledge.add_folder"), self._on_add_folder)
            self._docs_layout.addWidget(
                empty_state(t("knowledge.empty_title"), t("knowledge.empty_body"), "reading", action)
            )
        for index, (title, path, chunks) in enumerate(documents):
            if index:
                self._docs_layout.addWidget(divider())
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 8, 0, 8)
            name = QLabel(title)
            name.setObjectName("ActivityText")
            name.setToolTip(path)
            row_layout.addWidget(name, stretch=1)
            count = QLabel(t("knowledge.chunks", count=chunks))
            count.setObjectName("ActivityTime")
            row_layout.addWidget(count)
            ask = QPushButton()
            ask.setObjectName("IconButton")
            ask.setCursor(Qt.CursorShape.PointingHandCursor)
            ask.setIcon(make_icon("chat", PALETTE["text_secondary"], 16))
            ask.setIconSize(icon_size(16))
            ask.setFixedSize(30, 30)
            ask.setToolTip(t("knowledge.ask_document"))
            ask.setAccessibleName(t("knowledge.ask_document"))
            ask.clicked.connect(lambda _c=False, name=title: self.ask_document.emit(name))
            row_layout.addWidget(ask)
            self._docs_layout.addWidget(row)

    def retranslate(self) -> None:
        t = self._i18n.t
        self._header.title.setText(t("knowledge.title"))
        self._header.subtitle.setText(t("knowledge.subtitle"))
        self._docs_card.set_title(t("knowledge.stat.documents"))
        self._chunks_card.set_title(t("knowledge.stat.chunks"))
        self._last_card.set_title(t("knowledge.stat.last"))
        self._folders_title.setText(t("knowledge.section.folders"))
        self._search_title.setText(t("knowledge.section.search"))
        self._docs_title.setText(t("knowledge.section.documents"))
        self._add_btn.setText(f" {t('knowledge.add_folder')}")
        self._index_btn.setText(t("knowledge.cancel") if self._worker else t("knowledge.index_now"))
        self._hint.setText(t("knowledge.hint"))
        self._search_input.setPlaceholderText(t("knowledge.search_placeholder"))
        self.refresh()
