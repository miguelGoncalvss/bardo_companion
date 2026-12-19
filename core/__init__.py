"""Core business logic and orchestration package for Bardo.

Names are re-exported lazily (PEP 562) so importing this package never triggers a
cascade of submodule imports — that cascade caused a circular import between
``core`` and ``memory``.
"""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS: dict[str, str] = {
    "ActivityEntry": "core.events",
    "ActivityLog": "core.events",
    "BardoAssistant": "core.assistant",
    "BardoOrchestrator": "core.orchestrator",
    "BardoState": "core.states",
    "ConfirmationCallback": "core.permissions",
    "ContextManager": "core.context",
    "Conversation": "core.context",
    "GenerationResult": "core.assistant",
    "JsonConversationRepository": "core.context",
    "PermissionLevel": "core.permissions",
    "PermissionManager": "core.permissions",
    "ToolAuditEntry": "core.permissions",
    "ToolConfirmationRequest": "core.permissions",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(module), name)
