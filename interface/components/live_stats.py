"""Per-reply metrics: timing, token rate and CPU/GPU load while a reply streams."""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from ai.schemas import GenerationStats
from localization.i18n import TranslationManager
from monitoring.gpu_monitor import GpuUsageSampler
from monitoring.system_monitor import CpuUsageSampler


class ReplyStatsTracker(QObject):
    """Measures one reply and formats the discreet stats line shown under it.

    Ollama runs inference on the GPU, so GPU load is the headline figure; CPU is still
    sampled (tooltip, or headline when no NVIDIA GPU is present).
    """

    tick = Signal()  # every 500 ms while a reply is running

    def __init__(self, i18n: TranslationManager, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._i18n = i18n
        self._cpu = CpuUsageSampler()
        self._gpu = GpuUsageSampler()
        self._started_at = 0.0
        self._first_chunk_at: float | None = None
        self.chunk_count = 0
        self.expect_thinking = True
        self.default_model = ""  # set by the page; replies from other models show their name
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.tick.emit)

    # ----- lifecycle ---------------------------------------------------------

    def start(self, expect_thinking: bool) -> None:
        """``expect_thinking``: False when reasoning was switched off for this reply."""
        self.expect_thinking = expect_thinking
        self._started_at = time.perf_counter()
        self._first_chunk_at = None
        self.chunk_count = 0
        self._cpu.reset()
        self._gpu.reset()
        self._timer.start()

    def stop(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
            self._cpu.sample()
            self._gpu.sample()

    def on_content_chunk(self) -> bool:
        """Count a streamed answer chunk; returns True for the first one."""
        self.chunk_count += 1
        if self._first_chunk_at is None:
            self._first_chunk_at = time.perf_counter()
            return True
        return False

    def fill_hardware(self, stats: GenerationStats) -> None:
        """Copy the CPU/GPU figures measured during the reply into ``stats``."""
        stats.cpu_avg_percent = self._cpu.average
        stats.cpu_peak_percent = self._cpu.peak
        if self._gpu.available:
            stats.gpu_avg_percent = self._gpu.average
            stats.gpu_peak_percent = self._gpu.peak
            stats.gpu_name = self._gpu.name
            stats.vram_peak_mb = self._gpu.vram_peak_mb
            stats.vram_total_mb = self._gpu.vram_total_mb

    # ----- formatting --------------------------------------------------------

    def num(self, value: float, decimals: int = 1) -> str:
        text = f"{value:.{decimals}f}"
        return text.replace(".", ",") if self._i18n.language.startswith("pt") else text

    def live_text(self, reasoning_visible: bool, sample: bool = True) -> str:
        """Line shown while streaming. ``reasoning_visible``: the reasoning block is
        already showing "Pensando…", so only the clock is needed before the answer."""
        t = self._i18n.t
        # Live view shows the latest reading; the final line shows the average.
        cpu = self._cpu.sample() if sample else None
        gpu = self._gpu.sample() if sample else None
        cpu = cpu if cpu is not None else self._cpu.average
        gpu = gpu if gpu is not None else self._gpu.average
        now = time.perf_counter()
        parts: list[str] = []
        if self._first_chunk_at is None:
            elapsed = self.num(now - self._started_at)
            if reasoning_visible:
                parts.append(f"{elapsed} s")
            else:
                key = "chat.stats.thinking_live" if self.expect_thinking else "chat.stats.preparing_live"
                parts.append(t(key, seconds=elapsed))
        else:
            if self.expect_thinking:
                parts.append(t("chat.stats.thought", seconds=self.num(self._first_chunk_at - self._started_at)))
            parts.append(t("chat.stats.tokens", count=self.chunk_count))
            generating_for = now - self._first_chunk_at
            if generating_for > 0.3:
                parts.append(t("chat.stats.rate", rate=self.num(self.chunk_count / generating_for)))
        if self._gpu.available:
            if gpu is not None:
                parts.append(t("chat.stats.gpu", percent=f"{gpu:.0f}"))
        elif cpu is not None:
            parts.append(t("chat.stats.cpu", percent=f"{cpu:.0f}"))
        return "  ·  ".join(parts)

    def final_text(self, stats: GenerationStats) -> tuple[str, str]:
        """(line, tooltip) for a finished reply."""
        t = self._i18n.t
        parts: list[str] = []
        if stats.used_thinking and stats.first_token_seconds is not None:
            parts.append(t("chat.stats.thought", seconds=self.num(stats.first_token_seconds)))
        elif stats.total_seconds:
            parts.append(t("chat.stats.answered", seconds=self.num(stats.total_seconds)))
        if stats.output_tokens:
            parts.append(t("chat.stats.tokens", count=stats.output_tokens))
        if stats.tokens_per_second:
            parts.append(t("chat.stats.rate", rate=self.num(stats.tokens_per_second)))
        if stats.gpu_avg_percent is not None:
            parts.append(t("chat.stats.gpu", percent=f"{stats.gpu_avg_percent:.0f}"))
        elif stats.cpu_avg_percent is not None:
            parts.append(t("chat.stats.cpu", percent=f"{stats.cpu_avg_percent:.0f}"))
        if stats.model and stats.model != self.default_model:
            parts.append(stats.model)  # routing sent this reply to another model

        tooltip = [t("chat.stats.tooltip_total", seconds=self.num(stats.total_seconds))]
        if stats.prompt_tokens:
            tooltip.append(t("chat.stats.tooltip_prompt", count=stats.prompt_tokens))
        if stats.gpu_avg_percent is not None:
            if stats.gpu_name:
                tooltip.append(stats.gpu_name)
            if stats.gpu_peak_percent is not None:
                tooltip.append(t("chat.stats.tooltip_gpu_peak", percent=f"{stats.gpu_peak_percent:.0f}"))
            if stats.vram_peak_mb is not None and stats.vram_total_mb:
                tooltip.append(
                    t(
                        "chat.stats.tooltip_vram",
                        used=self.num(stats.vram_peak_mb / 1024),
                        total=self.num(stats.vram_total_mb / 1024),
                    )
                )
            if stats.cpu_avg_percent is not None:
                tooltip.append(t("chat.stats.tooltip_cpu_avg", percent=f"{stats.cpu_avg_percent:.0f}"))
        elif stats.cpu_peak_percent is not None:
            tooltip.append(t("chat.stats.tooltip_cpu_peak", percent=f"{stats.cpu_peak_percent:.0f}"))
        return "  ·  ".join(parts), "\n".join(tooltip)
