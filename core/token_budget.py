"""Token-aware context selection.

The chat used to keep "the last 30 messages" regardless of size, so one long reply
with code could overflow Ollama's context window and the start of the prompt was
silently cut. Here messages are chosen newest-first until a token budget is spent.

Tokens are *estimated* from characters; the ratio is calibrated with the real
``prompt_eval_count`` Ollama reports after each request.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from ai.schemas import ChatMessage, attachment_block

# Per-message framing tokens (role markers, separators) added by chat templates.
MESSAGE_OVERHEAD_TOKENS = 4
# Rough cost of one attached image (≤1024 px side) for vision models.
IMAGE_TOKENS = 600
# A tool result shortened below this is not worth sending.
MIN_TOOL_RESULT_TOKENS = 150


class TokenEstimator:
    """Estimates token counts from text length; learns the chars-per-token ratio."""

    MIN_RATIO = 2.0
    MAX_RATIO = 6.0

    def __init__(self, chars_per_token: float = 3.6) -> None:
        self.chars_per_token = chars_per_token

    def estimate(self, text: str) -> int:
        return int(len(text) / self.chars_per_token) + 1 if text else 0

    def estimate_message(self, message: ChatMessage) -> int:
        tokens = self.estimate(message.content) + MESSAGE_OVERHEAD_TOKENS
        tokens += IMAGE_TOKENS * len(message.images)
        for path in message.files:
            tokens += self.estimate(attachment_block(path))
        if message.tool_calls:
            tokens += self.estimate(json.dumps([c.model_dump(mode="json") for c in message.tool_calls]))
        return tokens

    def estimate_json(self, payload: object) -> int:
        return self.estimate(json.dumps(payload, ensure_ascii=False)) if payload else 0

    def calibrate(self, sent_chars: int, prompt_tokens: int | None) -> None:
        """Blend in a measured ratio; implausible samples (e.g. KV-cache hits) are ignored."""
        if not prompt_tokens or sent_chars <= 0:
            return
        measured = sent_chars / prompt_tokens
        if self.MIN_RATIO <= measured <= self.MAX_RATIO:
            self.chars_per_token = 0.7 * self.chars_per_token + 0.3 * measured


def select_window(
    messages: Sequence[ChatMessage],
    budget_tokens: int,
    estimator: TokenEstimator,
    max_messages: int | None = None,
) -> tuple[list[ChatMessage], int]:
    """Pick the newest messages that fit in ``budget_tokens``.

    Returns ``(kept, dropped)`` where ``dropped`` is how many of the oldest messages
    were left out. The newest message is always kept, and the window never starts
    with a tool result whose tool call was cut away. A tool result too big for what is
    left of the budget is shortened to fit instead (a search can return pages of text).
    """
    if not messages:
        return [], 0
    limit = len(messages) if max_messages is None else max(1, min(max_messages, len(messages)))
    kept_reversed: list[ChatMessage] = []
    spent = 0
    for message in reversed(messages[-limit:]):
        cost = estimator.estimate_message(message)
        if spent + cost > budget_tokens and message.role == "tool":
            room = budget_tokens - spent - MESSAGE_OVERHEAD_TOKENS
            if room >= MIN_TOOL_RESULT_TOKENS:
                message = shrink_tool_message(message, int(room * estimator.chars_per_token))
                cost = estimator.estimate_message(message)
        if kept_reversed and spent + cost > budget_tokens:
            break
        kept_reversed.append(message)
        spent += cost
    kept = list(reversed(kept_reversed))
    while len(kept) > 1 and kept[0].role == "tool":
        kept.pop(0)
    return kept, len(messages) - len(kept)


def shrink_tool_message(message: ChatMessage, max_chars: int) -> ChatMessage:
    """A copy of a tool message whose result fits in ``max_chars`` (stays valid JSON)."""
    if len(message.content) <= max_chars:
        return message
    from tools.registry import TRUNCATION_NOTE, ToolResult

    try:
        content = ToolResult.model_validate(json.loads(message.content)).to_llm_json(max_chars=max_chars)
    except (ValueError, TypeError):
        content = message.content[: max(0, max_chars - len(TRUNCATION_NOTE) - 1)] + " " + TRUNCATION_NOTE
    return message.model_copy(update={"content": content})
