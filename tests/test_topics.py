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


def test_accessories_show_on_the_mascot_in_any_pose() -> None:
    pytest.importorskip("PySide6")
    from interface.components import bard_art, bard_pose, mascot_sprites
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    for name in ("idle", "wave", "thinking"):
        pose = bard_pose.pose_at(name, 0.5)
        pictures = [bard_art.bard_image(pose, accessory) for accessory in (None, *mascot_sprites.ACCESSORIES)]
        for i, picture in enumerate(pictures):
            assert all(picture != other for other in pictures[i + 1 :])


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
