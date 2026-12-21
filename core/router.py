"""Model routing: answer simple messages with the fast model, hard ones with a stronger one.

Pure logic (no I/O); the orchestrator feeds it the settings and what Ollama reports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Requests that benefit from a bigger model even when short.
_HARD_HINTS = re.compile(
    r"\b(passo a passo|detalhad|aprofund|analis|compar|demonstr|prov[ae]|otimiz|refator|arquitetur|"
    r"depur|debug|traceback|stack ?trace|exce[cç][aã]o|erro|bug|algoritmo|complexidade|"
    r"step by step|in detail|analy[sz]|compare|prove|optimi[sz]|refactor|architecture|exception|error)\w*",
    re.IGNORECASE,
)
LONG_MESSAGE_CHARS = 1200


# A request about programming (stricter than "mentions a class": a false hit sends a chat
# line to a much slower model).
_CODE_REQUEST = re.compile(
    r"```|\b(c[óo]digo|programa[rç]|programa[cç][aã]o|script|python|javascript|typescript|java|kotlin|"
    r"golang|rust|php|sql|regex|express[aã]o regular|traceback|stack ?trace|compila\w*|debug\w*|depura\w*|"
    r"bug|refator\w*|algoritmo|html|css|react|django|flask|fastapi|pyside|endpoint|"
    r"fun[cç][aã]o (em|que|para|python|java)|classe (em|que|para|python|java)|c\+\+|c#)(?!\w)",
    re.IGNORECASE,
)


def is_code_request(text: str) -> bool:
    return bool(_CODE_REQUEST.search(text))


def needs_thinking(text: str) -> bool:
    """A request worth reasoning about first (analysis, comparison, debugging, code, long text)."""
    return (
        len(text) >= LONG_MESSAGE_CHARS
        or "```" in text
        or bool(re.search(r"^\s{4}\S", text, re.MULTILINE))
        or bool(_HARD_HINTS.search(text))
    )


@dataclass(frozen=True)
class RouteDecision:
    model: str
    reason: str  # "default" | "think" | "document" | "long" | "code" | "hard" | "vision"


def choose_model(
    text: str,
    fast_model: str,
    strong_model: str,
    *,
    enabled: bool,
    think: bool,
    has_documents: bool,
    has_images: bool,
    strong_installed: bool,
    strong_has_vision: bool | None,
    fast_has_vision: bool | None,
) -> RouteDecision:
    """Pick the model for one message."""
    strong = strong_model.strip()
    if not enabled or not strong or strong == fast_model or not strong_installed:
        return RouteDecision(fast_model, "default")
    if has_images:
        # Only a model that can see may receive images.
        if strong_has_vision and not fast_has_vision:
            return RouteDecision(strong, "vision")
        if strong_has_vision is False:
            return RouteDecision(fast_model, "vision")
    if think:
        return RouteDecision(strong, "think")
    if has_documents:
        return RouteDecision(strong, "document")
    if len(text) >= LONG_MESSAGE_CHARS:
        return RouteDecision(strong, "long")
    if "```" in text or re.search(r"^\s{4}\S", text, re.MULTILINE):
        return RouteDecision(strong, "code")
    if _HARD_HINTS.search(text):
        return RouteDecision(strong, "hard")
    return RouteDecision(fast_model, "default")
