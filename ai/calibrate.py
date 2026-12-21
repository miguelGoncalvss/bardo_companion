"""Find how many layers fit on the GPU and how many CPU threads run fastest.

Ollama is cautious: on a 4 GB card it keeps about half of a 4B model on the CPU. Here a
short benchmark tries more layers until the card overflows (prompt reading then collapses,
because the driver spills into system RAM) and keeps the fastest setting that does not.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

PROMPT = (
    "Contexto: o Bardo é um assistente local que roda no computador do usuário, lê documentos, "
    "lembra preferências e usa ferramentas com permissão. "
) * 45 + "\n\nExplique em detalhes, em português, como funciona um assistente local."
GENERATE_TOKENS = 80
LAYER_CANDIDATES = (20, 24, 26, 28, 30, 32)
# Prompt reading this much slower than the best run means the GPU memory overflowed.
SPILL_RATIO = 0.5


@dataclass
class Trial:
    layers: int | None  # None = Ollama's own choice
    threads: int | None
    generate_tps: float = 0.0
    read_tps: float = 0.0
    error: str = ""


@dataclass
class Calibration:
    layers: int | None = None
    threads: int | None = None
    generate_tps: float = 0.0
    read_tps: float = 0.0
    baseline_tps: float = 0.0
    trials: list[Trial] = field(default_factory=list)

    @property
    def speedup(self) -> float:
        return self.generate_tps / self.baseline_tps if self.baseline_tps else 0.0


def thread_candidates() -> list[int]:
    cores = os.cpu_count() or 8
    return sorted({max(2, cores // 3), max(2, cores // 2), max(2, (cores * 2) // 3)})


def measure(run: Callable[[dict[str, Any]], dict[str, Any]], options: dict[str, Any]) -> Trial:
    trial = Trial(options.get("num_gpu"), options.get("num_thread"))
    try:
        answer = run(options)
        trial.generate_tps = answer["eval_count"] / max(1e-9, answer["eval_duration"] / 1e9)
        trial.read_tps = answer["prompt_eval_count"] / max(1e-9, answer["prompt_eval_duration"] / 1e9)
    except Exception as exc:  # out of memory, timeout…: this setting is simply not usable
        trial.error = str(exc)[:200]
    return trial


def pick(trials: list[Trial]) -> Trial | None:
    """Fastest generation among the runs whose prompt reading did not collapse."""
    usable = [t for t in trials if not t.error and t.generate_tps > 0]
    if not usable:
        return None
    best_read = max(t.read_tps for t in usable)
    healthy = [t for t in usable if t.read_tps >= SPILL_RATIO * best_read]
    return max(healthy, key=lambda t: t.generate_tps)


def calibrate(
    run: Callable[[dict[str, Any]], dict[str, Any]],
    num_ctx: int,
    progress: Callable[[int, int, str], None] | None = None,
    cancel: threading.Event | None = None,
) -> Calibration:
    """``run(options)`` performs one benchmark request with a freshly loaded model."""
    threads = thread_candidates()
    steps = 1 + len(LAYER_CANDIDATES) + len(threads)
    done = 0
    result = Calibration()

    def step(label: str, options: dict[str, Any]) -> Trial:
        nonlocal done
        if progress is not None:
            progress(done, steps, label)
        trial = measure(run, {"num_ctx": num_ctx, "num_predict": GENERATE_TOKENS, "temperature": 0, **options})
        result.trials.append(trial)
        done += 1
        return trial

    baseline = step("auto", {})
    result.baseline_tps = baseline.generate_tps
    layer_trials = [baseline]
    for layers in LAYER_CANDIDATES:
        if cancel is not None and cancel.is_set():
            return result
        best_read_so_far = max(t.read_tps for t in layer_trials)
        trial = step(f"layers:{layers}", {"num_gpu": layers})
        layer_trials.append(trial)
        if trial.error or trial.read_tps < SPILL_RATIO * best_read_so_far:
            break  # it overflowed: more layers will not fit either
    best_layers = pick(layer_trials)
    if best_layers is None:
        return result
    thread_trials = [best_layers]
    for count in threads:
        if cancel is not None and cancel.is_set():
            break
        options: dict[str, Any] = {"num_thread": count}
        if best_layers.layers is not None:
            options["num_gpu"] = best_layers.layers
        thread_trials.append(step(f"threads:{count}", options))
    best = pick(thread_trials) or best_layers
    result.layers, result.threads = best.layers, best.threads
    result.generate_tps, result.read_tps = best.generate_tps, best.read_tps
    if progress is not None:
        progress(steps, steps, "done")
    return result
