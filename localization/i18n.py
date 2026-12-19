"""Centralized translation manager supporting runtime language switching."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

logger = logging.getLogger(__name__)

LanguageChangeCallback = Callable[[str], None]


class TranslationManager:
    """Loads JSON locale dictionaries and notifies listeners on language changes."""

    DEFAULT_LANGUAGE = "pt_BR"
    SUPPORTED_LANGUAGES: ClassVar[dict[str, str]] = {
        "pt_BR": "Português (Brasil)",
        "en_US": "English (US)",
    }

    def __init__(
        self,
        initial_language: str = DEFAULT_LANGUAGE,
        locales_dir: Path | None = None,
    ) -> None:
        self._locales_dir = locales_dir or Path(__file__).resolve().parent
        self._catalogs: dict[str, dict[str, str]] = {}
        self._listeners: list[LanguageChangeCallback] = []
        self._load_all_catalogs()

        if initial_language not in self._catalogs:
            logger.warning(
                "Requested language '%s' not found; falling back to '%s'.",
                initial_language,
                self.DEFAULT_LANGUAGE,
            )
            initial_language = self.DEFAULT_LANGUAGE
        self._language = initial_language

    def _load_all_catalogs(self) -> None:
        for code in self.SUPPORTED_LANGUAGES:
            path = self._locales_dir / f"{code}.json"
            if not path.exists():
                logger.error("Missing translation catalog: %s", path)
                self._catalogs[code] = {}
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError(f"Catalog {path} must be a JSON object")
                self._catalogs[code] = {str(k): str(v) for k, v in data.items()}
            except Exception as exc:
                logger.exception("Failed to parse translation catalog %s: %s", path, exc)
                self._catalogs[code] = {}

    @property
    def language(self) -> str:
        """Return the currently active locale code."""
        return self._language

    @property
    def available_languages(self) -> dict[str, str]:
        """Return mapping of supported locale codes to display names."""
        return dict(self.SUPPORTED_LANGUAGES)

    def set_language(self, language_code: str) -> None:
        """Change the active language and notify registered listeners."""
        if language_code not in self._catalogs:
            raise ValueError(f"Unsupported language: {language_code}")
        if language_code == self._language:
            return
        self._language = language_code
        logger.info("Interface language changed to %s", language_code)
        for listener in list(self._listeners):
            try:
                listener(language_code)
            except Exception as exc:
                logger.exception("Error in language change listener: %s", exc)

    def subscribe(self, callback: LanguageChangeCallback) -> None:
        """Register a callback invoked whenever the language changes."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unsubscribe(self, callback: LanguageChangeCallback) -> None:
        """Remove a previously registered callback."""
        if callback in self._listeners:
            self._listeners.remove(callback)

    def t(self, key: str, **kwargs: object) -> str:
        """Translate a key using the active locale, falling back to default locale then key."""
        catalog = self._catalogs.get(self._language, {})
        text = catalog.get(key)
        if text is None:
            fallback_catalog = self._catalogs.get(self.DEFAULT_LANGUAGE, {})
            text = fallback_catalog.get(key, key)
        if kwargs:
            try:
                return text.format(**kwargs)
            except Exception as exc:
                logger.warning("Failed formatting translation key '%s': %s", key, exc)
                return text
        return text

    def keys_for(self, language_code: str) -> set[str]:
        """Return the set of translation keys available in a locale."""
        return set(self._catalogs.get(language_code, {}).keys())
