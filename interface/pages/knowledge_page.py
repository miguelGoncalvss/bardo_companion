"""Knowledge: the folders Bardo reads, as a list of files, with a search inside them."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import ClassVar

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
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
from interface.components.layout import clear_layout, divider, on_desk, scroll_area
from interface.components.list_row import ListRow, list_head
from interface.components.mascot import MascotWidget
from interface.components.pane import Pane
from interface.components.pixel import PixelIcon
from interface.styles.theme import PALETTE, px, set_tone
from interface.workers import KnowledgeIndexWorker
from knowledge.knowledge_base import IndexReport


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

        self._chosen: str | None = None  # path of the document in "Informações"
        self._open: dict[str, bool] = {}  # folders the user opened or closed
        self.setAcceptDrops(True)

        desk = on_desk(self)
        self._pane = Pane(parent=self)
        desk.addWidget(self._pane, stretch=1)
        search = QWidget(self._pane)
        search_row = QVBoxLayout(search)
        search_row.setContentsMargins(16, 12, 16, 12)
        search_row.setSpacing(8)
        self._search_input = QLineEdit(search)
        self._search_input.setClearButtonEnabled(True)
        self._search_input.addAction(
            make_icon("search", PALETTE["text_muted"], 16), QLineEdit.ActionPosition.LeadingPosition
        )
        self._search_input.returnPressed.connect(self._on_search)
        self._search_input.textChanged.connect(lambda text: None if text.strip() else self._on_search())
        search_row.addWidget(self._search_input)
        self._pane.body.addWidget(search)
        head, self._heads = list_head(["", "", ""], self.WIDTHS, self._pane)
        head.setProperty("first", True)
        self._head = head
        self._pane.body.addWidget(divider(self._pane))
        self._pane.body.addWidget(head)

        scroll = scroll_area(self._pane)
        content = QWidget()
        scroll.setWidget(content)
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 12)
        column.setSpacing(0)
        self._results = QVBoxLayout()  # passages found, in place of the list
        self._results.setContentsMargins(16, 0, 16, 0)
        self._results.setSpacing(0)
        column.addLayout(self._results)
        self._tree = QWidget(content)
        self._docs_layout = QVBoxLayout(self._tree)
        self._docs_layout.setContentsMargins(0, 0, 0, 0)
        self._docs_layout.setSpacing(0)
        column.addWidget(self._tree)
        # Every file of the run, with its state and the time left.
        self._queue = IndexQueue(self._i18n, content)
        queue_row = QVBoxLayout()
        queue_row.setContentsMargins(16, 12, 16, 0)
        queue_row.addWidget(self._queue)
        column.addLayout(queue_row)
        column.addStretch(1)
        self._pane.body.addWidget(scroll, stretch=1)

        self._drop = QFrame(self._pane)
        self._drop.setObjectName("DropArea")
        drop_row = QHBoxLayout(self._drop)
        drop_row.setContentsMargins(16, 8, 16, 8)
        drop_row.setSpacing(16)
        self._bardo = MascotWidget(height=64, parent=self._drop)
        self._bardo.set_state("reading")
        drop_row.addWidget(self._bardo)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        self._drop_title = QLabel(self._drop)
        self._drop_title.setObjectName("SettingTitle")
        self._drop_title.setWordWrap(True)
        self._hint = QLabel(self._drop)
        self._hint.setObjectName("SectionHint")
        self._hint.setWordWrap(True)
        texts.addWidget(self._drop_title)
        texts.addWidget(self._hint)
        drop_row.addLayout(texts, stretch=1)
        self._add_btn = QPushButton(self._drop)
        self._add_btn.setObjectName("SecondaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._on_add_folder)
        drop_row.addWidget(self._add_btn)
        drop_host = QVBoxLayout()
        drop_host.setContentsMargins(16, 8, 16, 16)
        drop_host.addWidget(self._drop)
        self._pane.body.addLayout(drop_host)

        # What is being read, or how the last reading went.
        foot = QFrame(self._pane)
        foot.setObjectName("PaneFooter")
        foot_row = QHBoxLayout(foot)
        foot_row.setContentsMargins(16, 8, 16, 8)
        foot_row.setSpacing(12)
        self._status = QLabel(foot)
        self._status.setObjectName("Feedback")
        self._status.setWordWrap(True)
        foot_row.addWidget(self._status, stretch=2)
        self._progress = QProgressBar(foot)
        self._progress.setTextVisible(False)
        self._progress.setVisible(False)
        foot_row.addWidget(self._progress, stretch=1)
        self._index_btn = QPushButton(foot)
        self._index_btn.setObjectName("SecondaryButton")
        self._index_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._index_btn.clicked.connect(self._on_index_clicked)
        foot_row.addWidget(self._index_btn)
        self._pane.body.addWidget(foot)

        desk.addWidget(self._build_info(), alignment=Qt.AlignmentFlag.AlignTop)
        self.retranslate()

    WIDTHS: ClassVar[list[int]] = [112, 128]
    MAX_SHOWN = 200  # documents listed per folder
    OPEN_UP_TO = 15  # folders with more documents start closed

    def _build_info(self) -> Pane:
        """What is known about the chosen document."""
        self._info = Pane(closable=True, parent=self)
        self._info.setFixedWidth(px(276))
        self._info.strip.close_requested.connect(lambda: self._choose(None))
        inside = QVBoxLayout()
        inside.setContentsMargins(16, 16, 16, 16)
        inside.setSpacing(12)
        self._info.body.addLayout(inside)
        top = QHBoxLayout()
        top.setSpacing(12)
        self._info_icon = PixelIcon("ic-doc", px(32), self._info)
        top.addWidget(self._info_icon, alignment=Qt.AlignmentFlag.AlignTop)
        self._info_name = QLabel(self._info)
        self._info_name.setObjectName("SettingTitle")
        self._info_name.setWordWrap(True)
        top.addWidget(self._info_name, stretch=1)
        inside.addLayout(top)
        self._info_facts = QLabel(self._info)
        self._info_facts.setObjectName("SectionHint")
        self._info_facts.setWordWrap(True)
        self._info_facts.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        inside.addWidget(self._info_facts)
        self._ask_btn = QPushButton(self._info)
        self._ask_btn.setObjectName("PrimaryButton")
        self._ask_btn.clicked.connect(lambda: self.ask_document.emit(self._info_name.text()))
        self._open_btn = QPushButton(self._info)
        self._open_btn.setObjectName("SecondaryButton")
        self._open_btn.clicked.connect(self._open_document)
        for button in (self._ask_btn, self._open_btn):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            inside.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        self._info.setVisible(False)
        return self._info

    def _choose(self, path: str | None) -> None:
        self._chosen = path
        self.refresh()

    def _open_document(self) -> None:
        if self._chosen:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._chosen))

    # ----- a folder dropped on the page ---------------------------------------------------------

    @staticmethod
    def _dropped_folders(event) -> list[str]:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        return [path for path in paths if Path(path).is_dir()]

    def dragEnterEvent(self, event) -> None:
        if self._dropped_folders(event):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for folder in self._dropped_folders(event):
            self._include(folder)
        event.acceptProposedAction()

    # ----- folders -----------------------------------------------------------

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, self._i18n.t("knowledge.choose_folder"))
        if not folder:
            return
        self._include(folder)

    def _include(self, folder: str) -> None:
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

    # ----- search ------------------------------------------------------------------

    def _on_search(self) -> None:
        """Passages that answer the words typed, instead of the list (Enter searches)."""
        query = self._search_input.text().strip()
        clear_layout(self._results)
        self._tree.setVisible(not query)
        self._head.setVisible(not query)
        if not query:
            return
        hits = self._orchestrator.knowledge.search(query, max_results=8)
        if not hits:
            self._results.addWidget(empty_state(self._i18n.t("knowledge.no_results"), animation="searching"))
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
        folders = self._orchestrator.settings.knowledge_directories
        documents = self._orchestrator.knowledge.documents(limit=5000)
        clear_layout(self._docs_layout)
        if not folders and not documents:
            self._docs_layout.addWidget(empty_state(t("knowledge.empty_title"), t("knowledge.empty_body"), "reading"))
        self._bardo.setVisible(bool(folders or documents))  # the empty page already shows him
        chosen = next((d for d in documents if d[1] == self._chosen), None)
        rest = list(documents)
        for folder in folders:
            root = Path(folder).expanduser().resolve()
            inside = [d for d in rest if Path(d[1]).is_relative_to(root)]
            rest = [d for d in rest if d not in inside]
            self._add_folder(folder, inside)
        for document in rest[: self.MAX_SHOWN]:  # e.g. notes written by Bardo
            self._docs_layout.addWidget(self._document_row(document, 0))

        self._info.setVisible(chosen is not None and self.width() >= px(820))
        if chosen is not None:
            self._show_info(chosen)
        self._index_btn.setEnabled(bool(folders))
        if self._worker is None and self._last_report is None:
            when = stats.last_indexed.astimezone() if isinstance(stats.last_indexed, datetime) else None
            self._status.setText(
                t("knowledge.summary", count=stats.documents, date=f"{when:%d/%m, %H:%M}") if when else ""
            )

    def _add_folder(self, folder: str, inside: list[tuple[str, str, int]]) -> None:
        t = self._i18n.t
        is_open = self._open.get(folder, len(inside) <= self.OPEN_UP_TO)
        row = ListRow(
            "sm-folder",
            f"{'▾' if is_open else '▸'}  {Path(folder).name or folder}",
            [
                t("knowledge.kind_folder"),
                t("knowledge.doc_count", count=len(inside)) if inside else t("knowledge.unread"),
            ],
            self.WIDTHS,
        )
        row.setToolTip(folder)
        row.clicked.connect(lambda: self._toggle_folder(folder, not is_open))
        remove = QPushButton(row)
        remove.setObjectName("IconButton")
        remove.setProperty("danger", True)
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.setIcon(make_icon("trash", PALETTE["text_muted"], 15))
        remove.setIconSize(icon_size(15))
        remove.setFixedSize(px(26), px(26))
        remove.setToolTip(t("knowledge.remove_folder"))
        remove.clicked.connect(lambda _checked=False: self._remove_folder(folder))
        row.row.insertWidget(2, remove)
        self._docs_layout.addWidget(row)
        if not is_open:
            return
        for document in inside[: self.MAX_SHOWN]:
            self._docs_layout.addWidget(self._document_row(document, 24))
        if len(inside) > self.MAX_SHOWN:
            more = QLabel(t("knowledge.more", count=len(inside) - self.MAX_SHOWN))
            more.setObjectName("SectionHint")
            more.setContentsMargins(68, 8, 0, 8)
            self._docs_layout.addWidget(more)

    def _toggle_folder(self, folder: str, is_open: bool) -> None:
        self._open[folder] = is_open
        self.refresh()

    def _document_row(self, document: tuple[str, str, int], indent: int) -> ListRow:
        title, path, _chunks = document
        gone = not Path(path).exists()
        row = ListRow(
            "sm-pdf" if path.lower().endswith(".pdf") else "sm-doc",
            title,
            [self._kind(path), self._i18n.t("knowledge.gone" if gone else "knowledge.ready")],
            self.WIDTHS,
            indent=indent,
        )
        row.setToolTip(path)
        row.set_selected(path == self._chosen)
        row.clicked.connect(lambda: self._choose(path))
        return row

    def _kind(self, path: str) -> str:
        suffix = Path(path).suffix.lower().lstrip(".")
        return {"pdf": "PDF", "docx": "Word", "md": "Markdown"}.get(suffix) or suffix.upper() or "—"

    def _show_info(self, document: tuple[str, str, int]) -> None:
        title, path, chunks = document
        t = self._i18n.t
        self._info_icon.set_name("ic-pdf" if path.lower().endswith(".pdf") else "ic-doc")
        self._info_name.setText(title)
        file = Path(path)
        facts = [f"{t('knowledge.kind_folder')}: {file.parent}", f"{t('list.kind')}: {self._kind(path)}"]
        if file.is_file():
            stat = file.stat()
            facts.append(t("knowledge.size", size=f"{stat.st_size / 1024:,.0f} KB".replace(",", ".")))
            facts.append(t("knowledge.changed", date=f"{datetime.fromtimestamp(stat.st_mtime):%d/%m/%Y}"))
        facts.append(t("knowledge.chunks", count=chunks))
        self._info_facts.setText("\n".join(facts))
        self._open_btn.setEnabled(file.is_file())

    def retranslate(self) -> None:
        t = self._i18n.t
        self._pane.set_title(t("knowledge.title"))
        self._info.set_title(t("knowledge.info"))
        for label, key in zip(self._heads, ("list.name", "list.kind", "list.state"), strict=True):
            label.setText(t(key))
        self._drop_title.setText(t("knowledge.drop_title"))
        self._hint.setText(t("knowledge.hint"))
        self._add_btn.setText(t("knowledge.add_folder"))
        self._ask_btn.setText(t("knowledge.ask_short"))
        self._ask_btn.setToolTip(t("knowledge.ask_document"))
        self._open_btn.setText(t("knowledge.open"))
        self._index_btn.setText(t("knowledge.cancel") if self._worker else t("knowledge.index_now"))
        self._search_input.setPlaceholderText(t("knowledge.search_placeholder"))
        self.refresh()
