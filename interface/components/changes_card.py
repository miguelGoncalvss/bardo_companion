"""Under BardoCode's reply: the files it changed; a click on one shows the lines."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.changes import FileChange, RoundChanges
from interface.components.icons import icon_size, make_icon
from interface.styles.theme import PALETTE
from localization.i18n import TranslationManager

MAX_FILES = 12
MAX_VISIBLE_LINES = 18


class _DiffView(QPlainTextEdit):
    """The changed lines, green and red; the "+"/"-" says the same without colour."""

    def __init__(self, change: FileChange, i18n: TranslationManager, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("DiffView")
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setAccessibleName(change.path)
        shown = [("@", "⋯") if kind == "@" else (kind, f"{kind} {text}") for kind, text in change.lines]
        if change.hidden:
            shown.append(("@", i18n.t("changes.hidden", count=change.hidden)))
        self.setPlainText("\n".join(text for _kind, text in shown))
        marks: list[QTextEdit.ExtraSelection] = []
        for number, (kind, _text) in enumerate(shown):
            tone = {"+": "success", "-": "danger"}.get(kind)
            if tone is None:
                continue
            colour = QColor(PALETTE[tone])
            colour.setAlphaF(0.18)
            mark = QTextEdit.ExtraSelection()
            mark.format.setBackground(colour)  # type: ignore[attr-defined]
            mark.format.setProperty(QTextFormat.Property.FullWidthSelection, True)  # type: ignore[attr-defined]
            mark.cursor = QTextCursor(self.document().findBlockByNumber(number))  # type: ignore[attr-defined]
            marks.append(mark)
        self.setExtraSelections(marks)
        self._rows = min(len(shown), MAX_VISIBLE_LINES)
        self.fit()

    def fit(self) -> None:
        self.ensurePolished()
        bar = self.horizontalScrollBar().sizeHint().height()
        self.setFixedHeight(self._rows * self.fontMetrics().lineSpacing() + bar + 20)

    def wheelEvent(self, event) -> None:
        # Nothing to scroll here: let the conversation scroll instead of swallowing the wheel.
        bar = self.verticalScrollBar()
        if bar.maximum() == 0 and not event.angleDelta().x():
            event.ignore()
        else:
            super().wheelEvent(event)


class ChangesCard(QFrame):
    def __init__(self, changes: RoundChanges, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ChangesCard")
        self._i18n = i18n
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 12)
        column.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.title = QLabel(i18n.t("changes.title", count=len(changes.files)), self)
        self.title.setObjectName("ConfirmTitle")
        head.addWidget(self.title)
        self._counts(head, changes.added, changes.removed, self)
        head.addStretch(1)
        column.addLayout(head)
        self._body = QWidget(self)
        self._files = QVBoxLayout(self._body)
        self._files.setContentsMargins(0, 0, 0, 0)
        self._files.setSpacing(4)
        self.file_buttons: list[QPushButton] = []
        for change in changes.files[:MAX_FILES]:
            self._add_file(change)
        if len(changes.files) > MAX_FILES:
            more = QLabel(i18n.t("changes.more_files", count=len(changes.files) - MAX_FILES), self._body)
            more.setObjectName("SectionHint")
            self._files.addWidget(more)
        column.addWidget(self._body)

    @staticmethod
    def _counts(row: QHBoxLayout, added: int, removed: int, parent: QWidget) -> None:
        for sign, count, tone in (("+", added, "success"), ("−", removed, "danger")):
            if count:
                label = QLabel(f"{sign}{count}", parent)
                label.setObjectName("DiffCount")
                label.setProperty("tone", tone)
                row.addWidget(label)

    def _add_file(self, change: FileChange) -> None:
        line = QWidget(self._body)
        row = QHBoxLayout(line)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        button = QPushButton(change.path.replace("&", "&&"), line)
        button.setObjectName("DiffFile")
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIconSize(icon_size(14))
        button.setToolTip(change.path)
        button.setAccessibleName(self._i18n.t("changes.show_file", name=change.path))
        # A long path gives way instead of widening the conversation.
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._point(button, False)
        row.addWidget(button, stretch=1)
        if change.created:
            badge = QLabel(self._i18n.t("changes.new"), line)
            badge.setObjectName("SectionHint")
            row.addWidget(badge)
        self._counts(row, change.added, change.removed, line)
        self._files.addWidget(line)
        self.file_buttons.append(button)
        # Built on the first click: a round may touch many long files.
        view: list[QWidget] = []

        def toggle(shown: bool) -> None:
            self._point(button, shown)
            if shown and not view:
                view.append(self._content(change))
                self._files.insertWidget(self._files.indexOf(line) + 1, view[0])
            if view:
                view[0].setVisible(shown)

        button.toggled.connect(toggle)

    def _content(self, change: FileChange) -> QWidget:
        if change.compared and change.lines:
            return _DiffView(change, self._i18n, self._body)
        note = QLabel(self._i18n.t("changes.empty" if change.compared else "changes.too_big"), self._body)
        note.setObjectName("SectionHint")
        note.setWordWrap(True)
        return note

    @staticmethod
    def _point(button: QPushButton, shown: bool) -> None:
        button.setIcon(make_icon("chevron-down" if shown else "chevron-right", PALETTE["text_secondary"], 14))

    def mark_undone(self) -> None:
        self.title.setText(self._i18n.t("changes.undone"))
        self._body.hide()
