"""Turn a Markdown reply into something pleasant to listen to."""

from __future__ import annotations

import re

_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE = re.compile(r"`([^`]*)`")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_URL = re.compile(r"https?://\S+")
_MARKUP = re.compile(r"[*_#>|~]+")
_EMOJI = re.compile("[\U0001f300-\U0001faff\u2600-\u27bf]")


def speakable_text(markdown_text: str, code_placeholder: str = "") -> str:
    """Drop code blocks, links' targets, URLs, markup and emojis; keep the prose."""
    text = _CODE_BLOCK.sub(f" {code_placeholder} " if code_placeholder else " ", markdown_text)
    text = _INLINE_CODE.sub(r"\1", text)
    text = _LINK.sub(r"\1", text)
    text = _URL.sub("", text)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.MULTILINE)
    text = _MARKUP.sub("", text)
    text = _EMOJI.sub("", text)
    return " ".join(text.split())
