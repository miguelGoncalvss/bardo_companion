"""First-run assistant: checks Ollama and downloads the models Bardo needs."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from core.orchestrator import BardoOrchestrator
from interface.components.mascot import MascotWidget
from interface.styles.theme import set_tone

OLLAMA_DOWNLOAD_URL = "https://ollama.com/download"
# Approximate download sizes shown before pulling.
MODEL_SIZES = {"qwen3.5:4b": "3,3 GB", "qwen3:4b": "2,5 GB", "nomic-embed-text": "274 MB", "bge-m3": "1,2 GB"}


class PullWorker(QThread):
    progress = Signal(str, int, int)  # status, completed, total
    done = Signal()
    failed = Signal(str)

    def __init__(self, orchestrator: BardoOrchestrator, model: str, parent=None) -> None:
        super().__init__(parent)
        self._orchestrator, self._model = orchestrator, model
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            self._orchestrator.client.pull_model(self._model, self.progress.emit, self._cancel)
            self.done.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class _CheckWorker(QThread):
    done = Signal(object)

    def __init__(self, orchestrator: BardoOrchestrator, parent=None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator

    def run(self) -> None:
        self._orchestrator.ensure_ollama(cancelled=self.isInterruptionRequested)
        self.done.emit(self._orchestrator.model_manager.check_status())


def missing_requirements(orchestrator: BardoOrchestrator) -> list[str]:
    """What is still missing: 'ollama', the chat model and/or the embedding model."""
    status = orchestrator.last_health
    if status is None or not status.available:
        return ["ollama"]
    missing = []
    manager = orchestrator.model_manager
    if not manager.is_model_installed(manager.active_model):
        missing.append(manager.active_model)
    embedding = orchestrator.settings.embedding_model.strip()
    if orchestrator.settings.semantic_search and embedding and not manager.is_model_installed(embedding):
        missing.append(embedding)
    return missing


class _StepRow(QFrame):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(8)
        top = QHBoxLayout()
        self.title = QLabel(self)
        self.title.setObjectName("SettingTitle")
        self.title.setWordWrap(True)
        top.addWidget(self.title, stretch=1)
        self.status = QLabel(self)
        self.status.setObjectName("Feedback")
        top.addWidget(self.status)
        self.action = QPushButton(self)
        self.action.setObjectName("SecondaryButton")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action.setVisible(False)
        top.addWidget(self.action)
        layout.addLayout(top)
        self.progress = QProgressBar(self)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)


class FirstRunDialog(QDialog):
    """Shown once when something Bardo needs is missing; can be skipped."""

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._t = orchestrator.i18n.t
        self._pulls: dict[str, PullWorker] = {}
        self._check: _CheckWorker | None = None
        self.setWindowTitle(self._t("first_run.title"))
        self.setMinimumWidth(560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        head = QHBoxLayout()
        mascot = MascotWidget(height=108, parent=self)
        mascot.flash("wave", 3000)
        head.addWidget(mascot)
        titles = QVBoxLayout()
        title = QLabel(self._t("first_run.title"), self)
        title.setObjectName("PageTitle")
        subtitle = QLabel(self._t("first_run.subtitle"), self)
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles, stretch=1)
        layout.addLayout(head)
        layout.addSpacing(8)

        self._rows: dict[str, _StepRow] = {}
        manager = orchestrator.model_manager
        steps = [
            ("ollama", self._t("first_run.ollama")),
            (manager.active_model, self._t("first_run.chat_model", model=manager.active_model)),
        ]
        embedding = orchestrator.settings.embedding_model.strip()
        if orchestrator.settings.semantic_search and embedding:
            steps.append((embedding, self._t("first_run.embedding_model", model=embedding)))
        for key, label in steps:
            row = _StepRow(self)
            row.title.setText(label)
            row.action.clicked.connect(lambda _c=False, k=key: self._on_action(k))
            self._rows[key] = row
            layout.addWidget(row)

        layout.addSpacing(8)
        buttons = QHBoxLayout()
        self._recheck = QPushButton(self._t("first_run.recheck"), self)
        self._recheck.setObjectName("GhostButton")
        self._recheck.clicked.connect(self.recheck)
        buttons.addWidget(self._recheck)
        buttons.addStretch(1)
        self._skip = QPushButton(self._t("first_run.skip"), self)
        self._skip.setObjectName("GhostButton")
        self._skip.clicked.connect(self._finish)
        buttons.addWidget(self._skip)
        self._done = QPushButton(self._t("first_run.done"), self)
        self._done.setObjectName("PrimaryButton")
        self._done.clicked.connect(self._finish)
        buttons.addWidget(self._done)
        layout.addLayout(buttons)
        self.refresh()

    # ----- state -----------------------------------------------------------------

    def refresh(self) -> None:
        missing = missing_requirements(self._orchestrator)
        ollama_ok = "ollama" not in missing
        for key, row in self._rows.items():
            if key in self._pulls:
                continue
            if key == "ollama":
                ok = ollama_ok
                row.action.setText(self._t("first_run.install_ollama"))
            else:
                ok = ollama_ok and key not in missing
                row.action.setText(self._t("first_run.download", size=MODEL_SIZES.get(key.split(":latest")[0], "?")))
            optional = key == self._orchestrator.settings.embedding_model.strip()  # nothing is wrong without it
            row.status.setText(
                self._t("first_run.ok" if ok else "first_run.optional" if optional else "first_run.missing")
            )
            set_tone(row.status, "success" if ok else "info" if optional else "warning")
            row.action.setVisible(not ok and (key == "ollama" or ollama_ok))
        self._done.setEnabled(not missing or missing == [self._orchestrator.settings.embedding_model.strip()])

    def recheck(self) -> None:
        if self._check is not None:
            return
        self._check = _CheckWorker(self._orchestrator, self)
        self._check.done.connect(self._on_checked)
        self._check.finished.connect(self._on_check_finished)
        self._check.start()

    def _on_checked(self, status) -> None:
        self._orchestrator.update_health(status)
        self.refresh()

    def _on_check_finished(self) -> None:
        if self._check is not None:
            self._check.deleteLater()
            self._check = None

    # ----- actions -------------------------------------------------------------------

    def _on_action(self, key: str) -> None:
        if key == "ollama":
            QDesktopServices.openUrl(QUrl(OLLAMA_DOWNLOAD_URL))
            return
        if key in self._pulls:
            return
        row = self._rows[key]
        row.action.setVisible(False)
        row.progress.setVisible(True)
        row.progress.setRange(0, 0)
        row.status.setText(self._t("first_run.downloading"))
        set_tone(row.status, "info")
        worker = PullWorker(self._orchestrator, key, self)
        worker.progress.connect(lambda status, done, total, r=row: self._on_progress(r, status, done, total))
        worker.done.connect(self.recheck)
        worker.failed.connect(lambda error, r=row: self._on_pull_failed(r, error))
        worker.finished.connect(lambda k=key: self._on_pull_finished(k))
        self._pulls[key] = worker
        worker.start()

    def _on_progress(self, row: _StepRow, status: str, done: int, total: int) -> None:
        if total:
            row.progress.setRange(0, 1000)
            row.progress.setValue(int(done / total * 1000))
            row.status.setText(f"{done / total:.0%}")
        elif status:
            row.status.setText(status)

    def _on_pull_failed(self, row: _StepRow, error: str) -> None:
        row.status.setText(self._t("first_run.failed", error=error[:80]))
        set_tone(row.status, "danger")

    def _on_pull_finished(self, key: str) -> None:
        worker = self._pulls.pop(key, None)
        if worker is not None:
            worker.deleteLater()
        self._rows[key].progress.setVisible(False)
        self.refresh()

    def _finish(self) -> None:
        for worker in self._pulls.values():
            worker.cancel()
            worker.wait(3000)
        self._orchestrator.update_settings(first_run_done=True)
        self.accept()

    def reject(self) -> None:  # Esc / close button behave like "skip"
        self._finish()
