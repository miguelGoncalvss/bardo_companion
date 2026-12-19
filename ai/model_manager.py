"""Model selection and availability tracking for Bardo."""

from __future__ import annotations

import logging

from ai.ollama_client import OllamaClient
from ai.schemas import HealthStatus, ModelInfo, ThinkingSupport

logger = logging.getLogger(__name__)


class ModelManager:
    """Manages the active Ollama model and caches discovered local models."""

    DEFAULT_MODEL = "qwen3.5:4b"

    def __init__(
        self,
        client: OllamaClient,
        active_model: str = DEFAULT_MODEL,
    ) -> None:
        self._client = client
        self._active_model = active_model.strip() or self.DEFAULT_MODEL
        self._installed_models: list[ModelInfo] = []
        self._thinking_support: dict[str, ThinkingSupport] = {}

    @property
    def active_model(self) -> str:
        return self._active_model

    @property
    def installed_models(self) -> list[ModelInfo]:
        return list(self._installed_models)

    @property
    def installed_model_names(self) -> list[str]:
        return [model.name for model in self._installed_models]

    def set_active_model(self, model_name: str) -> None:
        cleaned = model_name.strip()
        if not cleaned:
            raise ValueError("Model name cannot be empty.")
        self._active_model = cleaned
        logger.info("Active model set to '%s'", self._active_model)

    def refresh_models(self) -> list[ModelInfo]:
        """Fetch installed models from Ollama and update the local cache."""
        self._installed_models = self._client.list_models()
        return list(self._installed_models)

    def check_status(self) -> HealthStatus:
        """Probe Ollama health and update the cached model list if reachable."""
        status = self._client.check_health()
        if status.available:
            self._installed_models = list(status.models)
            self._refresh_thinking_support(self._active_model)
        else:
            self._installed_models = []
        return status

    def _refresh_thinking_support(self, model_name: str) -> None:
        """Cache what the model allows for `think` (runs on the health-check worker thread)."""
        try:
            self._thinking_support[model_name] = self._client.get_thinking_support(model_name)
        except Exception as exc:  # noqa: BLE001 - model missing, old Ollama, network blip
            logger.info("Could not read thinking support for '%s': %s", model_name, exc)
            self._thinking_support.pop(model_name, None)

    def thinking_support(self, model_name: str | None = None) -> ThinkingSupport | None:
        """Cached thinking support for the model (None until a health check has read it)."""
        return self._thinking_support.get((model_name or self._active_model).strip())

    def resolve_think(self, requested: bool) -> bool | None:
        """Translate the user's "Pensar" toggle into the `think` flag for the active model.

        Returns None (send nothing, model default) when the model cannot honour the
        request or its support is still unknown, so a request never fails because of it.
        """
        support = self.thinking_support()
        if support is None or not support.capable:
            return None
        if requested:
            return True if support.can_enable else None
        return False if support.can_disable else None

    def is_model_installed(self, model_name: str | None = None) -> bool:
        """Return True if the target (or active) model is present in the cached model list."""
        target = (model_name or self._active_model).strip()
        if not target or not self._installed_models:
            return False

        target_lower = target.lower()
        target_with_latest = target_lower if ":" in target_lower else f"{target_lower}:latest"

        for model in self._installed_models:
            name_lower = model.name.lower()
            if name_lower == target_lower or name_lower == target_with_latest:
                return True
        return False
