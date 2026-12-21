"""Performance: calibration picks the fastest setting that fits; options reach Ollama."""

from __future__ import annotations

from pathlib import Path

from ai.calibrate import Trial, calibrate, pick
from ai.schemas import ChatOptions
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator


def _fake_gpu(fits: int):
    """A pretend 4 GB card: faster with more layers until ``fits``, then it spills to RAM."""

    def run(options: dict) -> dict:
        layers = options.get("num_gpu", 18)
        threads = options.get("num_thread", 8)
        spilled = layers > fits
        generate = (10 + layers / 2) * (0.6 if spilled else 1.0) * (1.1 if threads == 6 else 1.0)
        read = 100 if spilled else 600 + layers * 10
        return {
            "eval_count": 80,
            "eval_duration": 80 / generate * 1e9,
            "prompt_eval_count": 1800,
            "prompt_eval_duration": 1800 / read * 1e9,
        }

    return run


def test_calibration_keeps_the_fastest_setting_that_does_not_spill() -> None:
    result = calibrate(_fake_gpu(fits=28), num_ctx=16384)
    assert result.layers == 28
    assert result.generate_tps > result.baseline_tps
    tried = [t.layers for t in result.trials]
    assert 30 in tried and 32 not in tried  # stopped right after the card overflowed


def test_pick_ignores_failures_and_spills() -> None:
    trials = [
        Trial(None, None, 12, 600),
        Trial(30, None, 25, 950),
        Trial(33, None, 29, 100),
        Trial(32, None, error="oom"),
    ]
    assert pick(trials).layers == 30


def test_options_are_sent_only_for_the_calibrated_model(tmp_path: Path) -> None:
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "p.db")
    assert orch.current_chat_options().num_gpu is None  # not calibrated: Ollama decides
    orch.update_settings(gpu_layers=28, cpu_threads=6, calibrated_for=orch._calibration_key())
    options = orch.current_chat_options()
    assert options.to_ollama_payload()["num_gpu"] == 28 and options.to_ollama_payload()["num_thread"] == 6
    assert orch.chat_options_for("outro-modelo:1b").num_gpu is None
    orch.update_settings(context_window=32768)  # another context size: calibrate again
    assert orch.current_chat_options().num_gpu is None
    assert ChatOptions().to_ollama_payload() == {"temperature": 0.7}


def test_model_stays_ready_while_bardo_is_open(tmp_path: Path) -> None:
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "k.db")
    assert orch.current_chat_options().keep_alive == "-1m"  # Ollama rejects "-1" (no unit)
    orch.update_settings(keep_model_ready=False, keep_alive_minutes=30)
    assert orch.current_chat_options().keep_alive == "30m"


def test_thinking_only_where_it_pays_off(tmp_path: Path) -> None:
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "t.db")
    orch.update_settings(think_enabled=False, auto_think=True)
    assert not orch.wants_thinking("oi, tudo bem?")
    assert orch.wants_thinking("compare os dois planos de saúde e analise o custo de cada um")
    assert not orch.wants_thinking("```\nprint(1/0)\n```")  # measured: code answers got worse and slower
    orch.update_settings(auto_think=False)
    assert not orch.wants_thinking("compare Python e Java")
    orch.update_settings(think_enabled=True)
    assert orch.wants_thinking("oi")


def test_tools_follow_the_topic_and_stick_within_a_chat() -> None:
    from core.tool_selection import CORE, groups_for_text, select_tools

    every = [
        {"function": {"name": n}}
        for n in (
            "search_knowledge",
            "list_knowledge_documents",
            "search_conversations",
            "web_search",
            "get_system_info",
            "set_reminder",
            "search_files",
            "my_plugin",
        )
    ]
    names = lambda tools: {t["function"]["name"] for t in tools}  # noqa: E731
    assert names(select_tools(every, set())) == set(CORE) | {"my_plugin"}  # plugins always go
    assert "get_system_info" in names(select_tools(every, groups_for_text("meu pc está lento, olha a CPU")))
    assert "set_reminder" in names(select_tools(every, groups_for_text("me lembra amanhã às 9")))
    assert "get_system_info" not in names(select_tools(every, groups_for_text("me conta uma piada")))


def test_each_model_keeps_its_own_calibration_and_the_strong_one_is_freed(tmp_path: Path) -> None:
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "c.db")
    fast = orch.model_manager.active_model
    orch.update_settings(model_routing=True, strong_model="forte:4b")
    assert orch.models_to_calibrate() == [fast, "forte:4b"]
    orch.update_settings(
        calibrations={
            orch._calibration_key(fast): {"num_gpu": 24, "num_thread": None, "summary": "rápido"},
            orch._calibration_key("forte:4b"): {"num_gpu": 20, "num_thread": 6, "summary": "forte"},
        }
    )
    assert orch.chat_options_for(fast).num_gpu == 24
    strong = orch.chat_options_for("forte:4b")
    assert (strong.num_gpu, strong.num_thread) == (20, 6)
    assert orch.chat_options_for(fast).keep_alive == "-1m"  # the everyday model stays ready
    assert strong.keep_alive == "5m"  # the strong one leaves memory soon after
