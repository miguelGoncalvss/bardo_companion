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
        self._capabilities: dict[str, list[str]] = {}
        # Other models whose capabilities each health check should read (routing target).
        self.extra_models: list[str] = []
        self._gpu_fraction: float | None = None
        self._vram_bytes: int = 0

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
            for extra in self.extra_models:  # e.g. the routing target
                if extra and extra != self._active_model:
                    self._refresh_thinking_support(extra)
            self.refresh_residency()
        else:
            self._installed_models = []
        return status

    def _refresh_thinking_support(self, model_name: str) -> None:
        """Cache what the model allows for `think` (runs on the health-check worker thread)."""
        try:
            details = self._client.show_model(model_name)
            self._capabilities[model_name] = [str(c) for c in details.get("capabilities") or []]
            self._thinking_support[model_name] = self._client.get_thinking_support(model_name, details)
        except Exception as exc:
            logger.info("Could not read thinking support for '%s': %s", model_name, exc)
            self._thinking_support.pop(model_name, None)

    def refresh_residency(self) -> float | None:
        """Read how much of the active model sits in VRAM (None when it is not loaded)."""
        try:
            running = self._client.list_running()
        except Exception as exc:
            logger.debug("Could not read loaded models: %s", exc)
            return self._gpu_fraction
        target = self._active_model.lower()
        self._gpu_fraction = None
        # Everything Ollama holds in VRAM (chat + embedding models) is "ours".
        self._vram_bytes = sum(size_vram for _size, size_vram in running.values())
        for name, (size, size_vram) in running.items():
            lowered = name.lower()
            if (lowered == target or lowered == f"{target}:latest") and size > 0:
                self._gpu_fraction = max(0.0, min(1.0, size_vram / size))
        return self._gpu_fraction

    @property
    def ollama_vram_mb(self) -> float:
        """VRAM held by models Ollama has loaded (from the last refresh)."""
        return self._vram_bytes / 2**20

    @property
    def gpu_fraction(self) -> float | None:
        """Share of the active model held in GPU memory (from the last refresh)."""
        return self._gpu_fraction

    def supports_vision(self, model_name: str | None = None) -> bool | None:
        """True/False once known from /api/show (None until a health check has read it)."""
        caps = self._capabilities.get((model_name or self._active_model).strip())
        return None if caps is None else "vision" in caps

    def thinking_support(self, model_name: str | None = None) -> ThinkingSupport | None:
        """Cached thinking support for the model (None until a health check has read it)."""
        return self._thinking_support.get((model_name or self._active_model).strip())

    def ensure_model_info(self, model_name: str) -> None:
        """Read capabilities/thinking levels of another model once (e.g. the routing target)."""
        if model_name and model_name not in self._capabilities:
            self._refresh_thinking_support(model_name)

    def resolve_think(self, requested: bool, model_name: str | None = None) -> bool | None:
        """Translate the user's "Pensar" toggle into the `think` flag for the active model.

        Returns None (send nothing, model default) when the model cannot honour the
        request or its support is still unknown, so a request never fails because of it.
        """
        support = self.thinking_support(model_name)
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
            if name_lower in (target_lower, target_with_latest):
                return True
        return False
