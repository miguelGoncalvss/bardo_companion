"""Personality styles made by the user."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai.prompts import CUSTOM_PREFIX, PERSONALITY_PRESETS, PersonalityProfile, clean_style


def test_clean_style_and_profile() -> None:
    style = clean_style("  Mestre   de RPG ", "", "- Narra como mestre de RPG\n\n• Termina com uma pergunta\n")
    assert style == {
        "name": "Mestre de RPG",
        "description": "",
        "traits": ["Narra como mestre de RPG", "Termina com uma pergunta"],
    }
    with pytest.raises(ValueError, match="name"):
        clean_style(" ", "", "algo")
    with pytest.raises(ValueError, match="traits"):
        clean_style("X", "", "\n \n")
    profile = PersonalityProfile.from_preset(CUSTOM_PREFIX + "Mestre de RPG", "", [style])
    assert profile.traits == style["traits"]
    # Missing style falls back to the balanced preset.
    assert PersonalityProfile.from_preset(CUSTOM_PREFIX + "sumiu", "", []).traits == list(
        PERSONALITY_PRESETS["balanced"]
    )


def test_orchestrator_saves_renames_and_deletes(tmp_path: Path) -> None:
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator

    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    orch.save_custom_style(clean_style("Pirata", "", "Fala como um pirata"))
    orch.update_settings(personality_preset=CUSTOM_PREFIX + "Pirata")
    orch.refresh_personality()
    assert "Fala como um pirata" in orch.prompt_builder.build_system_prompt()
    orch.save_custom_style(clean_style("Capitão", "", "Fala como um capitão pirata"), replaces="Pirata")
    assert orch.settings.personality_preset == CUSTOM_PREFIX + "Capitão"
    assert [s["name"] for s in orch.settings.custom_styles] == ["Capitão"]
    assert "capitão pirata" in orch.prompt_builder.build_system_prompt()
    orch.delete_custom_style("Capitão")
    assert orch.settings.personality_preset == "balanced" and orch.settings.custom_styles == []


def test_settings_page_lists_custom_styles(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.pages.settings_page import SettingsPage
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    orch.save_custom_style(clean_style("Pirata", "Arr!", "Fala como um pirata"))
    page = SettingsPage(orch)
    page._fill_presets(CUSTOM_PREFIX + "Pirata")
    assert page._preset_combo.currentText() == "★ Pirata"
    assert page._preset_hint.text() == "Arr!" and page._style_edit_btn.isEnabled()
    page._fill_presets("balanced")
    assert not page._style_delete_btn.isEnabled()
