"""Model routing: rules, the request's model, and the stats line naming it."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from ai.ollama_client import OllamaClient
from ai.schemas import GenerationStats, ModelInfo
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from core.router import LONG_MESSAGE_CHARS, choose_model

FAST, STRONG = "qwen3.5:4b", "qwen3:14b"


def _route(text: str = "oi", **overrides):
    args = dict(
        enabled=True,
        think=False,
        has_documents=False,
        has_images=False,
        strong_installed=True,
        strong_has_vision=False,
        fast_has_vision=True,
    )
    args.update(overrides)
    return choose_model(text, FAST, STRONG, **args)


def test_rules() -> None:
    assert _route("quanto é 8+8?").model == FAST
    assert _route(think=True).reason == "think"
    assert _route(has_documents=True).reason == "document"
    assert _route("x" * LONG_MESSAGE_CHARS).reason == "long"
    assert _route("por que isso quebra?\n```py\nx = 1/0\n```").reason == "code"
    assert _route("analise detalhadamente esse algoritmo").reason == "hard"
    assert _route("me explica o traceback").model == STRONG


def test_never_routes_where_it_cannot() -> None:
    assert _route(think=True, enabled=False).model == FAST
    assert _route(think=True, strong_installed=False).model == FAST
    # Images stay with the model that can see them, even when the request looks hard.
    assert _route("analise esta imagem", has_images=True).model == FAST
    assert _route("o que é isso?", has_images=True, strong_has_vision=True, fast_has_vision=False).model == STRONG


def test_reply_goes_to_the_routed_model_and_stats_name_it(tmp_path: Path) -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["model"])
        lines = [
            json.dumps({"message": {"role": "assistant", "content": "ok"}, "done": False}),
            json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}),
        ]
        return httpx.Response(200, content=("\n".join(lines) + "\n").encode())

    client = OllamaClient(http_client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))
    orch = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "s.json"), client=client, db_path=tmp_path / "r.db"
    )
    orch.update_settings(model_routing=True, strong_model=STRONG)
    orch.model_manager._installed_models = [ModelInfo(name=FAST), ModelInfo(name=STRONG)]
    route = orch.route("analise detalhadamente este código")
    assert route.model == STRONG
    result = orch.assistant.generate_reply("analise", options=orch.chat_options_for(route.model), model=route.model)
    assert sent == [STRONG] and result.stats is not None and result.stats.model == STRONG
    assert orch.route("oi").model == orch.model_manager.active_model
    orch.shutdown()


def test_stats_line_names_a_non_default_model() -> None:
    import pytest

    pytest.importorskip("PySide6")
    from interface.components.live_stats import ReplyStatsTracker
    from localization.i18n import TranslationManager

    tracker = ReplyStatsTracker(TranslationManager("pt_BR"))
    tracker.default_model = FAST
    assert STRONG in tracker.final_text(GenerationStats(model=STRONG, total_seconds=2, output_tokens=10))[0]
    assert FAST not in tracker.final_text(GenerationStats(model=FAST, total_seconds=2, output_tokens=10))[0]
