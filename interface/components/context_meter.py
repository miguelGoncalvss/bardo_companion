"""Compact meter of how much of the model's context window the conversation fills."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QWidget

from core.assistant import ContextUsage
from interface.styles.theme import repolish
from localization.i18n import TranslationManager


def short_tokens(value: int, portuguese: bool) -> str:
    """3100 → "3,1 mil" (pt) / "3.1k" (en); small numbers stay as they are."""
    if value < 1000:
        return str(value)
    thousands = value / 1000
    text = f"{thousands:.1f}" if thousands < 10 else f"{thousands:.0f}"
    text = text.removesuffix(".0")
    return f"{text.replace('.', ',')} mil" if portuguese else f"{text}k"


def short_window(window: int, portuguese: bool) -> str:
    """Context sizes are powers of two: 8192 reads as "8 mil" / "8k", not "8,2 mil"."""
    if window >= 1024 and window % 1024 == 0:
        return f"{window // 1024} mil" if portuguese else f"{window // 1024}k"
    return short_tokens(window, portuguese)


class ContextMeter(QWidget):
    WARNING_AT = 0.70
    CRITICAL_AT = 0.90

    def __init__(self, i18n: TranslationManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self._usage: ContextUsage | None = None
        self._fits = True  # the header has room for it (it is the first thing to go)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(8)
        self._bar = QProgressBar(self)
        self._bar.setObjectName("ContextBar")
        self._bar.setRange(0, 1000)
        self._bar.setTextVisible(False)
        self._bar.setFixedSize(56, 5)
        layout.addWidget(self._bar, alignment=Qt.AlignmentFlag.AlignVCenter)
        self._label = QLabel(self)
        self._label.setObjectName("ContextLabel")
        layout.addWidget(self._label)
        self.setVisible(False)

    @property
    def has_usage(self) -> bool:
        return self._usage is not None and self._usage.used > 0

    def set_fits(self, fits: bool) -> None:
        """Hide while the header is too narrow (keeps its data for when it fits again)."""
        self._fits = fits
        self.setVisible(fits and self.has_usage)

    def set_usage(self, usage: ContextUsage | None) -> None:
        self._usage = usage
        if usage is None or usage.used <= 0:
            self.setVisible(False)
            return
        t = self._i18n.t
        pt = self._i18n.language.startswith("pt")
        self._label.setText(f"{short_tokens(usage.used, pt)} / {short_window(usage.window, pt)}")
        self._bar.setValue(int(usage.fraction * 1000))
        level = (
            "critical"
            if usage.fraction >= self.CRITICAL_AT
            else "warning"
            if usage.fraction >= self.WARNING_AT
            else "normal"
        )
        if self._bar.property("level") != level:
            self._bar.setProperty("level", level)
            repolish(self._bar)
        lines = [
            t(
                "context.tooltip_used",
                used=f"{usage.used:,}".replace(",", "." if pt else ","),
                window=f"{usage.window:,}".replace(",", "." if pt else ","),
                percent=round(usage.fraction * 100),
            ),
            t("context.measured" if usage.measured else "context.estimated"),
        ]
        if usage.dropped:
            lines.append(t("context.dropped", count=usage.dropped, summarized=usage.summarized))
        else:
            lines.append(t("context.all_fits"))
        lines.append(t("context.hint"))
        self.setToolTip("\n".join(lines))
        self.setVisible(self._fits)

    def retranslate(self) -> None:
        self.set_usage(self._usage)
