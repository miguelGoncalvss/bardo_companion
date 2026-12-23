"""One answer being written: what was asked, what came back so far and how long it took."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ai.schemas import ChatOptions, GenerationStats, StreamChunk, ToolCall
from core.permissions import ConfirmationCallback
from core.workspace import Workspace
from memory.long_term import MemoryItem
from tools.registry import ToolResult


@dataclass
class TurnCallbacks:
    """Who is told about what happens while the answer is written."""

    on_chunk: Callable[[StreamChunk], None] | None = None
    on_tool_start: Callable[[str, dict[str, Any]], None] | None = None
    on_tool_result: Callable[[ToolResult], None] | None = None
    confirm: ConfirmationCallback | None = None


@dataclass
class Turn:
    """State of one answer. A *round* is one request to the model; tools add rounds."""

    model: str
    options: ChatOptions | None = None
    callbacks: TurnCallbacks = field(default_factory=TurnCallbacks)
    workspace: Workspace | None = None
    memories: list[MemoryItem] = field(default_factory=list)
    system_prompt: str = ""
    instructions: list[str] = field(default_factory=list)  # placed right before the question
    notes: str | None = None  # the instructions as sent
    tools: list[dict[str, Any]] | None = None
    allow_tools: bool = False

    text: list[str] = field(default_factory=list)  # answer text of the finished rounds
    round_text: list[str] = field(default_factory=list)  # of the round being written
    thinking: list[str] = field(default_factory=list)
    calls: list[ToolCall] = field(default_factory=list)
    results: list[ToolResult] = field(default_factory=list)
    repeated: dict[str, int] = field(default_factory=dict)  # same tool call -> times
    empty_replies: int = 0

    budget_scale: float = 1.0  # shrinks when the prompt did not fit the window
    overflow_retries: int = 0
    prompt_size: int | None = None  # tokens of the last request

    started_at: float = field(default_factory=time.perf_counter)
    first_token_at: float | None = None
    content_chunks: int = 0
    eval_count: int = 0
    eval_ns: int = 0
    prompt_eval_count: int | None = None  # last one Ollama reported
    round_prompt_eval: int | None = None  # reported for this round
    stats: GenerationStats | None = None

    def set_notes(self, *extra: str) -> None:
        self.notes = "\n\n".join([*self.instructions, *extra]) or None

    def begin_round(self) -> None:
        self.round_text = []
        self.round_prompt_eval = None

    def take(self, chunk: StreamChunk) -> None:
        """Add one piece of the stream."""
        if chunk.content:
            if self.first_token_at is None:
                self.first_token_at = time.perf_counter()
            self.content_chunks += 1
            self.round_text.append(chunk.content)
        if chunk.thinking:
            self.thinking.append(chunk.thinking)
        if chunk.done:
            self.eval_count += chunk.eval_count or 0
            self.eval_ns += chunk.eval_duration or 0
            if chunk.prompt_eval_count is not None:
                self.prompt_eval_count = self.round_prompt_eval = chunk.prompt_eval_count

    def end_round(self) -> str:
        """Move the text of the round into the answer; returns that text."""
        written = "".join(self.round_text)
        self.round_text = []
        if written:
            if self.workspace is not None and self.text:
                self.text.append("\n\n")
            self.text.append(written)
        return written

    def finish(self, cancelled: bool = False) -> GenerationStats:
        """Measure the answer now that it ended (or was stopped)."""
        now = time.perf_counter()
        first = self.first_token_at
        tokens = self.content_chunks or None
        speed: float | None = None
        if not cancelled:
            tokens = self.eval_count or tokens
            if tokens and self.eval_ns > 0:
                speed = tokens / (self.eval_ns / 1_000_000_000.0)
            elif tokens and first is not None and now > first:
                speed = tokens / (now - first)
        self.stats = GenerationStats(
            model=self.model,
            used_thinking=bool(self.thinking),
            first_token_seconds=max(0.0, first - self.started_at) if first is not None else None,
            total_seconds=max(0.0, now - self.started_at),
            output_tokens=tokens,
            tokens_per_second=speed,
            prompt_tokens=None if cancelled else self.prompt_eval_count,
        )
        return self.stats
