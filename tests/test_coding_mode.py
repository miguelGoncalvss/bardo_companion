"""Programming mode: code requests go to the coding model; "@arquivo.py" reads project files."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from core.router import is_code_request
from interface.mentions import find_mentions, resolve


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("escreve uma função em Python que soma uma lista", True),
        ("por que dá esse traceback?", True),
        ("```\nprint(1)\n```", True),
        ("como faço essa consulta SQL?", True),
        ("oi, tudo bem?", False),
        ("qual a capital da França?", False),
        ("me empresta um livro da biblioteca", False),
        ("o que é uma classe social?", False),
    ],
)
def test_code_requests_are_recognised_strictly(text: str, expected: bool) -> None:
    assert is_code_request(text) is expected


def test_code_goes_to_the_coding_model_only_when_it_is_installed(tmp_path: Path, monkeypatch) -> None:
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "c.db")
    orch.update_settings(coding_model="qwen2.5-coder:7b")
    installed = {"qwen2.5-coder:7b": False}
    monkeypatch.setattr(orch.model_manager, "is_model_installed", lambda name: installed.get(name, True))
    assert orch.route("escreve uma função em Python").reason != "coding"  # not installed yet
    installed["qwen2.5-coder:7b"] = True
    assert orch.route("escreve uma função em Python").model == "qwen2.5-coder:7b"
    assert orch.route("oi, tudo bem?").reason != "coding"
    assert orch.route("oi, tudo bem?", force_coding=True).model == "qwen2.5-coder:7b"  # "Programador" on
    assert orch.route("o que tem nesta foto?", has_images=True, force_coding=True).reason != "coding"
    orch.update_settings(auto_coding=False)
    assert orch.route("escreve uma função em Python").reason != "coding"
    assert "qwen2.5-coder:7b" in orch.models_to_calibrate()

    # "Programador" uses its own, slower model and lets it reason first.
    orch.update_settings(coding_model_heavy="qwen3.5:9b", think_enabled=False)
    asked: list[tuple[bool, str]] = []
    monkeypatch.setattr(orch.model_manager, "resolve_think", lambda want, model=None: asked.append((want, model)))
    route = orch.route("oi", force_coding=True)
    assert (route.model, route.reason) == ("qwen3.5:9b", "coding_heavy")
    orch.chat_options_for(route.model, "oi", reason=route.reason)
    orch.chat_options_for("qwen2.5-coder:7b", "escreve uma função em Python", reason="coding")
    assert asked[-2] == (True, "qwen3.5:9b") or (True, "qwen3.5:9b") in asked
    assert asked[-1] == (False, "qwen2.5-coder:7b")  # everyday code requests answer directly


def test_mentions_find_project_files_but_not_emails(tmp_path: Path) -> None:
    assert find_mentions("veja @main.py e @src/app.py; fale com ana@exemplo.com") == ["main.py", "src/app.py"]
    project = tmp_path / "projeto"
    (project / "src").mkdir(parents=True)
    (project / "node_modules" / "x").mkdir(parents=True)
    (project / "src" / "app.py").write_text("print('oi')", encoding="utf-8")
    (project / "node_modules" / "x" / "lixo.py").write_text("", encoding="utf-8")
    assert resolve("src/app.py", [project]) == project / "src" / "app.py"
    assert resolve("app.py", [project]) == project / "src" / "app.py"  # by name, anywhere inside
    assert resolve("lixo.py", [project]) is None  # dependency folders are skipped
    assert resolve("app.py", [tmp_path / "outra"]) is None


def test_mentioned_file_is_attached_to_the_question(tmp_path: Path) -> None:
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    project = tmp_path / "projeto"
    project.mkdir()
    (project / "calc.py").write_text("def soma(a, b):\n    return a - b\n", encoding="utf-8")
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "m.db")
    orch.update_settings(project_directory=str(project))
    window = MainWindow(orch)
    attached, missing = window._chat_page.files.attach_mentions("por que @calc.py está errado? e @nada.py?")
    assert missing == ["nada.py"]
    assert len(attached) == 1 and Path(f"{attached[0]}.txt").read_text(encoding="utf-8").startswith("def soma")
    window.close()
