"""The indexing queue: every file with its state, how far along, and the time left."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from interface.components.layout import clear_layout, divider
from interface.styles.theme import set_tone
from localization.i18n import TranslationManager

# Rows shown at most (a folder of thousands of files still reads at a glance).
MAX_ROWS = 40


class _ElidedLabel(QLabel):
    """Shows as much of a file name as fits, the middle replaced by "…" when needed."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideMiddle, self.width()))


def _number(value: int, portuguese: bool) -> str:
    return f"{value:,}".replace(",", "." if portuguese else ",")


class IndexQueue(QFrame):
    def __init__(self, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        head = QHBoxLayout()
        self._title = QLabel(self)
        self._title.setObjectName("CardHeading")
        head.addWidget(self._title, stretch=1)
        self._summary = QLabel(self)
        self._summary.setObjectName("MutedText")
        head.addWidget(self._summary)
        layout.addLayout(head)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(0)
        layout.addLayout(self._rows)
        self._more = QLabel(self)
        self._more.setObjectName("MutedText")
        self._more.setVisible(False)
        layout.addWidget(self._more)
        self._files: dict[str, dict] = {}
        self._order: list[str] = []
        self._started = 0.0
        self._running = False
        self.setVisible(False)

    # ----- events from the indexer ---------------------------------------------------

    def start(self) -> None:
        self._files.clear()
        self._order.clear()
        self._started = time.monotonic()
        self._running = True
        clear_layout(self._rows)
        self._title.setText(self._i18n.t("queue.title"))
        self._summary.setText(self._i18n.t("queue.scanning"))
        self.setVisible(True)

    def handle(self, kind: str, name: str, detail: object) -> None:
        if kind == "queue":
            for file_name, size in detail if isinstance(detail, list) else []:
                self._add(str(file_name), int(size))
        elif kind == "skipped":
            self._add(name, int(detail) if isinstance(detail, int) else 0, state="skipped")
        elif name in self._files:
            entry = self._files[name]
            if kind == "start":
                entry.update(state="reading")
            elif kind in ("ocr", "embed"):
                step = tuple(detail) if isinstance(detail, (tuple, list)) else (0, 1)
                entry.update(state=kind, step=(int(step[0]), int(step[1])))
                if kind == "ocr":
                    entry["ocr"] = True
            elif kind == "done":
                entry.update(state="done", chunks=int(detail) if isinstance(detail, int) else 0)
            elif kind == "unchanged":
                entry.update(state="unchanged")
            elif kind == "failed":
                entry.update(state="failed", error=str(detail))
            self._paint(name)
        self._update_summary()

    def finish(self, cancelled: bool = False) -> None:
        self._running = False
        for name, entry in self._files.items():
            if entry["state"] in ("queued", "reading", "ocr", "embed"):
                entry["state"] = "cancelled" if cancelled else "queued"
                self._paint(name)
        self._update_summary()

    # ----- view ----------------------------------------------------------------------

    def _add(self, name: str, size: int, state: str = "queued") -> None:
        if name in self._files:
            return
        entry: dict = {"size": size, "state": state, "step": None, "ocr": False, "chunks": 0, "error": ""}
        self._files[name] = entry
        self._order.append(name)
        if len(self._order) > MAX_ROWS:
            self._more.setText(self._i18n.t("queue.more", count=len(self._order) - MAX_ROWS))
            self._more.setVisible(True)
            return
        if len(self._order) > 1:
            self._rows.addWidget(divider(self))
        row = QWidget(self)
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 8, 0, 8)
        line.setSpacing(12)
        label = _ElidedLabel(name, row)
        label.setObjectName("BodyText")
        label.setToolTip(name)
        line.addWidget(label, stretch=1)
        badge = QLabel(row)
        badge.setObjectName("Badge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        line.addWidget(badge)
        entry["label"], entry["badge"] = label, badge
        self._rows.addWidget(row)
        self._paint(name)

    def _paint(self, name: str) -> None:
        entry = self._files[name]
        badge = entry.get("badge")
        if badge is None:
            return
        t = self._i18n.t
        pt = self._i18n.language.startswith("pt")
        state = entry["state"]
        tone = {"done": "success", "skipped": "warning", "failed": "danger", "ocr": "info", "embed": "info"}.get(
            state, "muted"
        )
        if state in ("ocr", "embed"):
            done, total = entry["step"]
            text = t(f"queue.state.{state}", done=_number(done, pt), total=_number(total, pt))
        elif state == "done":
            text = t("queue.state.done", chunks=_number(entry["chunks"], pt))
        else:
            text = t(f"queue.state.{state}")
        badge.setText(text)
        badge.setToolTip(entry["error"] or "")
        set_tone(badge, tone)

    def _fraction(self, entry: dict) -> float:
        """How much of one file is done (OCR counts half when the file needed it)."""
        state = entry["state"]
        if state in ("done", "unchanged", "failed"):
            return 1.0
        if state == "ocr" and entry["step"]:
            page, pages = entry["step"]
            return 0.5 * page / max(1, pages)
        if state == "embed" and entry["step"]:
            batch, batches = entry["step"]
            base = 0.5 if entry["ocr"] else 0.0
            return base + (1 - base) * batch / max(1, batches)
        return 0.0

    def _update_summary(self) -> None:
        t = self._i18n.t
        work = [e for e in self._files.values() if e["state"] not in ("skipped", "unchanged")]
        handled = sum(1 for e in self._files.values() if e["state"] in ("done", "unchanged", "failed", "skipped"))
        total = len(self._files)
        parts = [t("queue.count", done=handled, total=total)] if total else []
        total_bytes = sum(e["size"] for e in work) or 1
        done_bytes = sum(e["size"] * self._fraction(e) for e in work)
        fraction = done_bytes / total_bytes
        if self._running and 0.02 <= fraction < 1:
            elapsed = time.monotonic() - self._started
            minutes = round(elapsed * (1 - fraction) / fraction / 60)
            parts.append(t("queue.eta_minutes", minutes=minutes) if minutes >= 1 else t("queue.eta_soon"))
        elif not self._running and total:
            parts.append(t("queue.finished"))
        self._summary.setText("  ·  ".join(parts))

    def retranslate(self) -> None:
        self._title.setText(self._i18n.t("queue.title"))
        for name in self._order[:MAX_ROWS]:
            self._paint(name)
        self._update_summary()
