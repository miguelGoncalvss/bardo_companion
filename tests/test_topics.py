"""The mascot's topic accessory: detection, sprite layering and the chat signal."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.topics import detect_topic


def test_detect_topic() -> None:
    assert detect_topic(["me passa uma receita de brigadeiro"]) == "chef_hat"
    assert detect_topic(["vou viajar para a praia nas férias"]) == "sunglasses"
    assert detect_topic(["me indica uma playlist de música"]) == "headphones"
    assert detect_topic(["tenho prova de cálculo amanhã, me ajuda a estudar"]) == "grad_cap"
    assert detect_topic(["quanto é 8 + 8?"]) is None
    # The newest message weighs more than older ones.
    assert detect_topic(["receita de bolo", "e qual hotel na praia você recomenda?"]) == "sunglasses"


def test_accessories_layer_over_any_frame() -> None:
    pytest.importorskip("PySide6")
    from interface.components import mascot_sprites as sprites

    for accessory in sprites.ACCESSORIES:
        for frames in sprites.FRAMES.values():
            layered = sprites.with_accessory(frames[0], accessory)
            assert len(layered) == sprites.HEIGHT and all(len(r) == sprites.WIDTH for r in layered)
            assert all(ch in sprites.PALETTE or ch == "." for row in layered for ch in row)
    chef = sprites.with_accessory(sprites.IDLE, "chef_hat")
    assert "F" not in "".join(chef[:3])  # the feather is gone under the toque
    assert sprites.with_accessory(sprites.IDLE, None) == sprites.IDLE


def test_chat_announces_the_topic(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from ai.schemas import ChatMessage
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "t.db")
    window = MainWindow(orch)
    page = window._chat_page
    topics: list[object] = []
    page.topic_changed.connect(topics.append)
    orch.context.append_message(ChatMessage(role="user", content="me ajuda com uma receita de lasanha"))
    page._render_active_conversation()
    assert topics[-1] == "chef_hat"
    assert page.stage._accessory == "chef_hat"  # the bard on the stage wears it (the sidebar shows his lute)
    page._create_new_conversation()
    assert topics[-1] is None
    window.close()
