"""Dialog showing Bardo's recent log lines (to diagnose problems without opening files)."""

from __future__ import annotations

from collections import deque
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QTextCursor
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from localization.i18n import TranslationManager

MAX_LINES = 1000
_PROBLEM_LEVELS = ("| WARNING", "| ERROR", "| CRITICAL", "Traceback", '  File "')


def read_log_tail(path: Path, max_lines: int = MAX_LINES, problems_only: bool = False) -> list[str]:
    """Last ``max_lines`` lines (optionally only warnings/errors and their tracebacks)."""
    if not path.exists():
        return []
    lines: deque[str] = deque(maxlen=max_lines)
    with path.open(encoding="utf-8", errors="replace") as handle:
        in_problem = False
        for raw in handle:
            line = raw.rstrip("\n")
            if problems_only:
                starts_entry = line[:4].isdigit()  # "2026-12-19 …" starts a new entry
                if starts_entry:
                    in_problem = any(level in line for level in _PROBLEM_LEVELS[:3])
                if not (in_problem or any(marker in line for marker in _PROBLEM_LEVELS[3:])):
                    continue
            lines.append(line)
    return list(lines)


class LogViewerDialog(QDialog):
    def __init__(self, log_path: Path, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = log_path
        t = i18n.t
        self.setWindowTitle(t("logs.title"))
        self.resize(900, 560)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self._filter = QComboBox(self)
        self._filter.addItem(t("logs.all"), userData=False)
        self._filter.addItem(t("logs.problems"), userData=True)
        self._filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(self._filter)
        bar.addStretch(1)
        refresh = QPushButton(t("logs.refresh"), self)
        refresh.setObjectName("SecondaryButton")
        refresh.clicked.connect(self.reload)
        bar.addWidget(refresh)
        open_folder = QPushButton(t("logs.open_folder"), self)
        open_folder.setObjectName("GhostButton")
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path.parent))))
        bar.addWidget(open_folder)
        layout.addLayout(bar)
        self._text = QPlainTextEdit(self)
        self._text.setReadOnly(True)
        self._text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._text.setFont(QFont("Consolas", 9))
        layout.addWidget(self._text)
        self._empty = t("logs.empty")
        self.reload()

    def reload(self) -> None:
        lines = read_log_tail(self._path, problems_only=bool(self._filter.currentData()))
        self._text.setPlainText("\n".join(lines) if lines else self._empty)
        self._text.moveCursor(QTextCursor.MoveOperation.End)
        self._text.setFocus(Qt.FocusReason.OtherFocusReason)
