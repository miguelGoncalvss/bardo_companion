"""Export a conversation as Markdown (the PDF export renders this same text)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

from ai.schemas import ChatMessage
from core.context import Conversation


@dataclass(frozen=True)
class Step:
    """One tool Bardo used while answering."""

    tool: str
    success: bool
    denied: bool
    subject: str = ""  # the file, search or command
    # Tests only: the runner's own last line ("3 passed in 0.46s").
    outcome: str = ""


def _step(message: ChatMessage, arguments: dict) -> Step:
    try:
        result = json.loads(message.content)
    except ValueError:  # a very long result that was cut when saved
        result = {}
    if not isinstance(result, dict):
        result = {}
    raw = result.get("data")
    data: dict = raw if isinstance(raw, dict) else {}
    subject = data.get("command") or next(
        (arguments[k] for k in ("path", "query", "url", "text", "title") if arguments.get(k)), ""
    )
    output = str(data.get("output") or "").strip().splitlines()
    success = bool(result.get("success", True)) and data.get("passed") is not False
    return Step(
        tool=message.tool_name or str(result.get("tool_name") or ""),
        success=success,
        denied=bool(result.get("denied")),
        subject=" ".join(str(subject).split())[:160],
        outcome=output[-1].strip("= ")[:120] if output else "",
    )


def conversation_to_markdown(
    conv: Conversation,
    user_label: str,
    assistant_label: str,
    untitled: str,
    steps_label: str = "",
    describe: Callable[[Step], str] | None = None,
) -> str:
    """Readable Markdown: title, then each turn with its speaker and local time.

    With ``describe``, what Bardo did between his messages (files, tests, searches and what
    the user allowed) is listed too, one line per step.
    """
    lines = [f"# {conv.title or untitled}", ""]
    steps: list[str] = []
    calls: list[dict] = []

    def flush() -> None:
        if steps:
            lines.extend([f"**{steps_label}**", "", *(f"- {step}" for step in steps), "", "---", ""])
            steps.clear()

    for message in conv.messages:
        if message.role == "tool" and describe is not None:
            steps.append(describe(_step(message, calls.pop(0) if calls else {})))
            continue
        if message.role == "assistant":
            calls = [dict(call.function.arguments) for call in message.tool_calls]
        if message.role not in ("user", "assistant") or not message.content.strip():
            continue
        flush()
        speaker = user_label if message.role == "user" else assistant_label
        stamp = message.timestamp.astimezone().strftime("%d/%m/%Y %H:%M")
        lines += [f"**{speaker}** · {stamp}", ""]
        lines += [message.content.strip(), ""]
        for path in message.images:
            lines += [f"*[imagem: {path}]*", ""]
        for path in message.files:
            lines += [f"*[arquivo: {path}]*", ""]
        if message.sources:
            lines += [" · ".join(f"[{s.title}]({s.target})" for s in message.sources), ""]
        lines += ["---", ""]
    flush()
    return "\n".join(lines).rstrip("-\n ") + "\n"


def safe_filename(title: str, fallback: str = "conversa") -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in " -_" else " " for ch in title).strip()
    return "_".join(cleaned.split())[:60] or fallback
