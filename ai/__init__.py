"""Independent AI engine package for communicating with Ollama."""

from ai.model_manager import ModelManager
from ai.ollama_client import (
    GenerationCancelledError,
    OllamaClient,
    OllamaConnectionError,
    OllamaError,
    OllamaModelError,
    OllamaResponseError,
    OllamaTimeoutError,
)
from ai.prompts import PersonalityProfile, PromptBuilder
from ai.schemas import (
    ChatMessage,
    ChatOptions,
    HealthStatus,
    ModelInfo,
    StreamChunk,
    ToolCall,
    ToolFunctionCall,
)

__all__ = [
    "ChatMessage",
    "ChatOptions",
    "GenerationCancelledError",
    "HealthStatus",
    "ModelInfo",
    "ModelManager",
    "OllamaClient",
    "OllamaConnectionError",
    "OllamaError",
    "OllamaModelError",
    "OllamaResponseError",
    "OllamaTimeoutError",
    "PersonalityProfile",
    "PromptBuilder",
    "StreamChunk",
    "ToolCall",
    "ToolFunctionCall",
]
