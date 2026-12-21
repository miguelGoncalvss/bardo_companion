"""BardoCode runs the project's tests: fixed command, the user's OK each time, then it fixes."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from core.permissions import PermissionLevel, ToolConfirmationRequest
from core.workspace import Workspace, WorkspaceError
from tests.test_workspace import _names, _orchestrator
from tools import project_tests
from tools.project_tests import TestCommand, find_command, run_command

BROKEN = "def soma(a, b):\n    return a - b\n"
TEST = "from calc import soma\n\ndef test_soma():\n    assert soma(2, 2) == 4\n"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "calc"
    folder.mkdir()
    return folder


def test_it_runs_fails_fixes_and_runs_again(tmp_path: Path, root: Path) -> None:
    seen: list[dict] = []
    steps: list = [
        ("write_project_file", {"path": "calc.py", "content": BROKEN}),
        ("write_project_file", {"path": "test_calc.py", "content": TEST}),
        ("run_project_tests", {}),
        ("edit_project_file", {"path": "calc.py", "old_text": "a - b", "new_text": "a + b"}),
        ("run_project_tests", {}),
        ("run_project_tests", {}),  # nothing changed since: the user is not asked again
        "Corrigi e os testes passam.",
    ]
    orch = _orchestrator(tmp_path, steps, seen)
    orch.choose_workspace(str(root))
    asked: list[ToolConfirmationRequest] = []
    result = orch.assistant.generate_reply("crie calc.py", confirmation_callback=lambda r: asked.append(r) or True)
    runs = [r for r in result.tool_results if r.tool_name == "run_project_tests"]
    assert [r.data.get("passed") for r in runs] == [False, True, None]
    assert "already PASSED" in runs[2].summary
    assert "assert" in runs[0].data["output"]  # the model sees why it failed
    # Asked both times, with the exact command and folder.
    assert [a.preview for a in asked] == [{"command": "python -m pytest -q", "folder": str(root.resolve())}] * 2


def test_no_means_no_and_nothing_runs(tmp_path: Path, root: Path) -> None:
    (root / "test_x.py").write_text("open('rodou.txt', 'w').close()\ndef test_x(): pass\n", encoding="utf-8")
    seen: list[dict] = []
    orch = _orchestrator(tmp_path, [("run_project_tests", {}), "Não testei."], seen)
    orch.choose_workspace(str(root))
    result = orch.assistant.generate_reply("rode", confirmation_callback=lambda _r: False)
    assert result.tool_results[0].denied and not (root / "rodou.txt").exists()
    assert "run_project_tests" in _names(seen[0]) and "run_project_tests" not in _names(seen[1])
    # Without anyone to ask, it does not run either.
    assert orch.tool_registry.execute_tool("run_project_tests", {}).success is False


def test_only_the_projects_own_tests_can_be_run(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = Workspace(root, tmp_path / "j")
    with pytest.raises(WorkspaceError):
        find_command(workspace)  # nothing to run yet
    with pytest.raises(WorkspaceError):
        find_command(workspace, "../fora")
    with pytest.raises(WorkspaceError):
        find_command(workspace, "--version")  # not an option: a path that does not exist
    (root / "app").mkdir()
    (root / "app" / "app.py").write_text("x = 1", encoding="utf-8")
    for untested in ("app", "app/app.py"):
        with pytest.raises(WorkspaceError):
            find_command(workspace, untested)  # the user is not asked to run nothing
    (root / "app" / "test_app.py").write_text("def test_a(): pass", encoding="utf-8")
    assert find_command(workspace, "app").shown == "python -m pytest -q app"
    (root / "app" / "test_app.py").unlink()
    (root / "package.json").write_text('{"scripts": {"test": "node prova.js"}}', encoding="utf-8")
    monkeypatch.setattr(project_tests.shutil, "which", lambda name: f"C:/node/{name}")
    command = find_command(workspace)
    assert command.argv[1:] == ["test"] and command.script == "node prova.js"  # the user sees what npm runs


def test_endless_programs_are_stopped_with_their_children(root: Path) -> None:
    code = "import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    (root / "loop.py").write_text(code + "print('comecei', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
    command = TestCommand([str(project_tests._python(root)), str(root / "loop.py")], "loop")
    started = time.monotonic()
    exit_code, output = run_command(command, root, lambda: False, timeout=2)
    assert exit_code is None and "comecei" in output and time.monotonic() - started < 15
    assert run_command(command, root, lambda: True)[0] is None  # the stop button


def test_passwords_in_the_environment_are_not_passed_on(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINHA_API_KEY", "abc123")
    (root / "e.py").write_text("import os\nprint(os.environ.get('MINHA_API_KEY'))", encoding="utf-8")
    command = TestCommand([str(project_tests._python(root)), str(root / "e.py")], "e")
    assert (
        run_command(command, root, lambda: False) == (0, "None\r\n")
        or "abc123" not in run_command(command, root, lambda: False)[1]
    )


def _window(tmp_path: Path):
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    window = MainWindow(_orchestrator(tmp_path, ["ok"], []))
    window._switch_page(window.PAGE_CHAT)
    return window


def _ask(window, request: ToolConfirmationRequest):
    done, decision = threading.Event(), [False]
    window._chat_page._on_tool_confirmation_requested(request, done, decision)
    return done, decision


RUN = {"command": "npm test  →  <b>x</b>", "folder": "C:/p"}


def test_permission_is_asked_inside_the_chat(tmp_path: Path) -> None:
    window = _window(tmp_path)
    page = window._chat_page
    request = ToolConfirmationRequest("run_project_tests", "", PermissionLevel.SENSITIVE_ACTION, {}, RUN)
    for allow in (True, False):
        done, decision = _ask(window, request)
        card = page._confirm_card
        assert card is not None and page._messages_layout.indexOf(card) >= 0
        assert card.what.text() == RUN["command"] and card.details.text() == "C:/p"
        assert not done.is_set()  # Bardo waits
        (card.allow_button if allow else card.deny_button).click()
        assert done.is_set() and decision == [allow]
        assert page._confirm_card is None and card._buttons.isHidden()
        assert "npm test → <b>x</b>" in card.title.text()  # one line stays as a record
        card.allow_button.click()  # too late: the answer does not change
        assert decision == [allow]
    window.close()


def test_other_permissions_are_readable_and_stopping_closes_the_question(tmp_path: Path) -> None:
    window = _window(tmp_path)
    page = window._chat_page
    arguments = {"title": "Compras", "content": "x" * 900, "tags": []}
    _done, decision = _ask(
        window, ToolConfirmationRequest("save_note", "", PermissionLevel.SENSITIVE_ACTION, arguments)
    )
    card = page._confirm_card
    assert "Salvar anotações" in card.title.text() and "title: Compras" in card.what.text()
    assert "(900)" in card.what.text() and "tags" not in card.what.text()
    page._set_generating_ui(False)  # the user pressed stop
    assert page._confirm_card is None and card._buttons.isHidden() and decision == [False]
    window.close()


def test_the_question_is_found_from_another_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    window = _window(tmp_path)
    window._switch_page(window.PAGE_HOME)
    monkeypatch.setattr(window, "isActiveWindow", lambda: False)
    noticed: list[str] = []
    monkeypatch.setattr(window, "notify", lambda title, body: noticed.append(body))
    window._chat_page.attention_requested.emit("Rodar?", "python -m pytest -q")
    assert window._stack.currentIndex() == window.PAGE_CHAT and noticed == ["python -m pytest -q"]
    window.close()
