"""Pydantic data models for the AI engine and Ollama protocol."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

MessageRole = Literal["system", "user", "assistant", "tool"]


class ToolFunctionCall(BaseModel):
    """Structured function invocation returned by a model supporting tool calls."""

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolCall(BaseModel):
    """Represents a single structured tool call in an Ollama response."""

    function: ToolFunctionCall


class GenerationStats(BaseModel):
    """Performance figures for one assistant reply, shown discreetly in the chat."""

    # Model that produced the reply (set when routing picked a non-default model).
    model: str = ""

    first_token_seconds: float | None = None  # time until the first visible token ("thinking")
    used_thinking: bool = False  # the model emitted reasoning before answering
    total_seconds: float = 0.0
    output_tokens: int | None = None
    tokens_per_second: float | None = None
    prompt_tokens: int | None = None
    cpu_avg_percent: float | None = None
    cpu_peak_percent: float | None = None
    gpu_avg_percent: float | None = None
    gpu_peak_percent: float | None = None
    gpu_name: str = ""
    vram_peak_mb: float | None = None
    vram_total_mb: float | None = None


class Source(BaseModel):
    """A file or web page a reply was based on (shown as a clickable chip)."""

    title: str
    target: str  # local file path or http(s) URL


class ChatMessage(BaseModel):
    """Single message within a conversation."""

    role: MessageRole
    content: str = ""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_name: str | None = None
    # Local-only metadata; never sent to Ollama (see to_ollama_payload).
    stats: GenerationStats | None = None
    thinking: str = ""  # the model's visible reasoning for this reply, if any
    # Files / pages the reply was based on (from search_knowledge / web_search).
    sources: list[Source] = Field(default_factory=list)
    # Local image file paths attached to this message (sent base64 to vision models).
    images: list[str] = Field(default_factory=list)
    # Attached documents (copies in the attachments folder); their extracted text is sent
    # to the model with the message.
    files: list[str] = Field(default_factory=list)
    # Database row id once persisted (lets the store update this message in place).
    record_id: int | None = Field(default=None, exclude=True)

    def to_ollama_payload(self) -> dict[str, Any]:
        """Serialize message into the schema expected by Ollama /api/chat."""
        payload: dict[str, Any] = {
            "role": self.role,
            "content": self.content,
        }
        if self.tool_calls:
            payload["tool_calls"] = [call.model_dump(mode="json") for call in self.tool_calls]
        if self.tool_name:
            payload["tool_name"] = self.tool_name
        if self.files:
            blocks = [attachment_block(path) for path in self.files]
            payload["content"] = "\n\n".join([self.content, *[b for b in blocks if b]])
        if self.images:
            encoded = [_encode_image(path) for path in self.images]
            payload["images"] = [img for img in encoded if img]
        return payload


# Characters of an attached document sent to the model (~3k tokens, fits an 8k window).
MAX_ATTACHED_CHARS = 12_000


def attachment_text(path: str) -> str:
    """Extracted text of an attached document (stored beside it as ``<file>.txt``)."""
    try:
        return Path(f"{path}.txt").read_text(encoding="utf-8")[:MAX_ATTACHED_CHARS]
    except OSError:
        return ""


def attachment_block(path: str) -> str:
    text = attachment_text(path)
    if not text.strip():
        return ""
    name = Path(path).name.split("-", 1)[-1]
    return f"[Attached file: {name}]\n```\n{text}\n```"


def _encode_image(path: str) -> str:
    """Base64 of an attached image file ('' if it no longer exists)."""
    try:
        return base64.b64encode(Path(path).read_bytes()).decode("ascii")
    except OSError:
        return ""


class ChatOptions(BaseModel):
    """Model-agnostic inference options passed to Ollama."""

    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    num_ctx: int | None = Field(default=None, ge=256)
    # Top-level `think` flag for /api/chat (not part of the "options" object).
    # None = let the model use its default.
    think: bool | None = None
    # Top-level `keep_alive` (e.g. "30m"); None = Ollama default.
    keep_alive: str | None = None
    # Layers on the GPU and CPU threads (from "Calibrar desempenho"); None = Ollama decides.
    num_gpu: int | None = Field(default=None, ge=0, le=999)
    num_thread: int | None = Field(default=None, ge=1, le=256)

    def to_ollama_payload(self) -> dict[str, Any]:
        options: dict[str, Any] = {"temperature": self.temperature}
        if self.num_ctx is not None:
            options["num_ctx"] = self.num_ctx
        if self.num_gpu is not None:
            options["num_gpu"] = self.num_gpu
        if self.num_thread is not None:
            options["num_thread"] = self.num_thread
        return options


class ThinkingSupport(BaseModel):
    """What a model allows for the `think` flag (from Ollama /api/show)."""

    capable: bool = False  # model has the "thinking" capability at all
    can_disable: bool = False  # accepts think=false (answers directly)
    can_enable: bool = False  # accepts think=true


class StreamChunk(BaseModel):
    """Incremental chunk emitted during a streaming /api/chat response."""

    content: str = ""
    thinking: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    done: bool = False
    done_reason: str | None = None
    model: str | None = None
    eval_count: int | None = None
    eval_duration: int | None = None  # nanoseconds
    prompt_eval_count: int | None = None


class ModelInfo(BaseModel):
    """Metadata describing a model installed in Ollama."""

    name: str
    size: int = 0
    digest: str = ""
    modified_at: str = ""
    family: str = ""
    parameter_size: str = ""
    quantization_level: str = ""


class HealthStatus(BaseModel):
    """Result of probing the local Ollama runtime."""

    available: bool
    base_url: str
    version: str | None = None
    models: list[ModelInfo] = Field(default_factory=list)
    error: str | None = None
