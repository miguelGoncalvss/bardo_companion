"""Unit tests for the centralized internationalization system."""

from __future__ import annotations

import pytest

from localization.i18n import TranslationManager


def test_default_language_is_portuguese() -> None:
    i18n = TranslationManager()
    assert i18n.language == "pt_BR"
    assert i18n.t("nav.settings") == "Configurações"


def test_locale_catalogs_have_identical_keys() -> None:
    i18n = TranslationManager()
    pt_keys = i18n.keys_for("pt_BR")
    en_keys = i18n.keys_for("en_US")

    assert len(pt_keys) > 40
    assert pt_keys == en_keys, f"Key mismatch: PT-only={pt_keys - en_keys}, EN-only={en_keys - pt_keys}"


def test_language_switch_and_listener_notification() -> None:
    i18n = TranslationManager(initial_language="pt_BR")
    events: list[str] = []
    i18n.subscribe(events.append)

    i18n.set_language("en_US")
    assert i18n.language == "en_US"
    assert i18n.t("nav.settings") == "Settings"
    assert events == ["en_US"]


def test_unknown_language_raises_value_error() -> None:
    i18n = TranslationManager()
    with pytest.raises(ValueError):
        i18n.set_language("fr_FR")


def test_missing_key_falls_back_to_key_name() -> None:
    i18n = TranslationManager()
    assert i18n.t("non.existent.key") == "non.existent.key"
