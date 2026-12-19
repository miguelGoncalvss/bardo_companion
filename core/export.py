"""Export a conversation as Markdown (the PDF export renders this same text)."""

from __future__ import annotations

from core.context import Conversation


def conversation_to_markdown(conv: Conversation, user_label: str, assistant_label: str, untitled: str) -> str:
    """Readable Markdown: title, then each turn with its speaker and local time."""
    lines = [f"# {conv.title or untitled}", ""]
    for message in conv.messages:
        if message.role not in ("user", "assistant") or not message.content.strip():
            continue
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
    return "\n".join(lines).rstrip("-\n ") + "\n"


def safe_filename(title: str, fallback: str = "conversa") -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in " -_" else " " for ch in title).strip()
    return ("_".join(cleaned.split())[:60] or fallback)
