"""BardoCode: works by itself inside one folder, can never leave it, and can be undone."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from ai.ollama_client import OllamaClient
from ai.schemas import ChatMessage
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from core.permissions import PermissionManager
from core.workspace import Workspace, WorkspaceError, folder_problem


@pytest.fixture
def project(tmp_path: Path) -> Workspace:
    root = tmp_path / "projeto"
    root.mkdir()
    (tmp_path / "segredo.txt").write_text("fora", encoding="utf-8")
    return Workspace(root, tmp_path / "journal")


@pytest.mark.parametrize(
    "path",
    ["../segredo.txt", "src/../../segredo.txt", "..\\segredo.txt", "C:/Windows/win.ini", "\\\\servidor\\pasta\\x.txt",
     "a.txt:oculto", "con", "nul.txt"],
)  # fmt: skip
def test_nothing_outside_the_folder_can_be_reached(project: Workspace, path: str) -> None:
    with pytest.raises(WorkspaceError):
        project.write(path, "x")
    with pytest.raises(WorkspaceError):
        project.read(path)
    assert (project.root.parent / "segredo.txt").read_text(encoding="utf-8") == "fora"


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_a_junction_leading_out_is_refused(project: Workspace, tmp_path: Path) -> None:
    outside = tmp_path / "fora"
    outside.mkdir()
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(project.root / "atalho"), str(outside)], check=True, capture_output=True
    )
    with pytest.raises(WorkspaceError):
        project.write("atalho/x.txt", "x")
    assert not list(outside.iterdir())


@pytest.mark.parametrize("path", [".git/hooks/pre-commit", ".vscode/tasks.json", ".VSCODE/settings.json"])
def test_files_that_could_run_commands_are_protected(project: Workspace, path: str) -> None:
    with pytest.raises(WorkspaceError):
        project.write(path, "x")


def test_broad_folders_are_refused(tmp_path: Path) -> None:
    for folder in (Path.home(), Path.home().parent, Path(Path.home().anchor), Path.home() / "AppData" / "Roaming"):
        assert folder_problem(folder) == "broad"
    assert folder_problem(tmp_path / "nada") == "missing"
    (tmp_path / "ok").mkdir()
    assert folder_problem(tmp_path / "ok") is None


def test_write_edit_and_undo_a_round(project: Workspace) -> None:
    existing = project.root / "app.py"
    existing.write_bytes(b"a = 1\r\nb = 2\r\n")
    project.begin_round()
    assert project.write("src/util/novo.py", "print('oi')\n") is True
    assert project.edit("app.py", "a = 1\nb = 2", "a = 10\nb = 2") == 1
    project.edit("app.py", "b = 2", "b = 20")
    assert existing.read_bytes() == b"a = 10\r\nb = 20\r\n"  # the file keeps its line endings
    assert project.changed == ["src/util/novo.py", "app.py"]

    # Another run of Bardo (new object, same journal) can still undo it.
    report = Workspace(project.root, project._journal).undo_last()
    assert report is not None and (report.removed, report.restored) == (["src/util/novo.py"], ["app.py"])
    assert existing.read_bytes() == b"a = 1\r\nb = 2\r\n"
    assert not (project.root / "src").exists()
    assert not project.can_undo


def test_undo_leaves_what_the_user_changed_afterwards(project: Workspace) -> None:
    project.begin_round()
    project.write("a.py", "do bardo")
    (project.root / "a.py").write_text("editado por mim no VS Code", encoding="utf-8")
    report = project.undo_last()
    assert report is not None and report.kept == ["a.py"]
    assert (project.root / "a.py").read_text(encoding="utf-8") == "editado por mim no VS Code"


def test_edit_must_be_unambiguous(project: Workspace) -> None:
    project.write("a.py", "x = 1\nx = 1\n")
    for old in ("x = 1", "não existe", ""):
        with pytest.raises(WorkspaceError):
            project.edit("a.py", old, "y")
    assert project.edit("a.py", "x = 1", "y = 2", every=True) == 2


# ----- the whole loop, with a scripted model --------------------------------------------------


def _orchestrator(tmp_path: Path, steps: list, seen: list[dict]) -> BardoOrchestrator:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/api/chat":
            return httpx.Response(404, json={})
        body = json.loads(request.content)
        seen.append(body)
        step = steps[min(len(seen) - 1, len(steps) - 1)]
        if isinstance(step, tuple) and body.get("tools"):
            message = {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"function": {"name": step[0], "arguments": step[1]}}],
            }
        else:
            message = {"role": "assistant", "content": step if isinstance(step, str) else "fim"}
        return httpx.Response(200, content=(json.dumps({"message": message, "done": True}) + "\n").encode())

    client = OllamaClient(
        base_url="http://localhost:11434",
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler)),
    )
    return BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "s.json"), client=client, db_path=tmp_path / "w.db"
    )


def _names(body: dict) -> set[str]:
    return {t["function"]["name"] for t in body.get("tools") or []}


def test_bardocode_works_through_many_steps_and_keeps_the_request_in_view(tmp_path: Path) -> None:
    root = tmp_path / "site"
    root.mkdir()
    steps: list = [
        ("write_project_file", {"path": f"p{i}.txt", "content": f"arquivo {i} " + "x" * 1500}) for i in range(30)
    ]
    steps.append("Pronto, criei tudo.")
    seen: list[dict] = []
    orch = _orchestrator(tmp_path, steps, seen)
    assert orch.choose_workspace(str(root)) is None
    result = orch.assistant.generate_reply("PEDIDO ORIGINAL: crie 30 arquivos")
    assert result.content == "Pronto, criei tudo."
    assert len(list(root.iterdir())) == 30
    for body in seen:  # even after 60 messages the model still sees what it was asked
        assert any("PEDIDO ORIGINAL" in m["content"] for m in body["messages"])
    # Web search is off in Bardo, but BardoCode may use it, and only while it answers.
    assert {"write_project_file", "web_search", "read_web_page"} <= _names(seen[0])
    assert "save_note" not in _names(seen[0])
    assert not orch.permissions.is_tool_enabled("web_search")

    # Remembered with the conversation; another conversation has no access.
    conversation = orch.context.active_conversation.id
    reopened = _orchestrator(tmp_path, ["ok"], [])
    reopened.context.select_conversation(conversation)
    assert reopened.context.active_conversation.workspace == str(root.resolve())
    reopened.context.create_conversation(persist=False)
    other: list[dict] = []
    fresh = _orchestrator(tmp_path, [("write_project_file", {"path": "x.txt", "content": "x"}), "ok"], other)
    fresh.context.create_conversation(persist=False)
    fresh.assistant.generate_reply("crie x.txt")
    assert not {"write_project_file", "read_web_page"} & _names(other[0])
    assert not (root / "x.txt").exists()


def test_a_stuck_model_is_stopped(tmp_path: Path) -> None:
    root = tmp_path / "p"
    root.mkdir()
    seen: list[dict] = []
    orch = _orchestrator(tmp_path, [("read_project_file", {"path": "nao_existe.py"})], seen)
    orch.choose_workspace(str(root))
    orch.assistant.generate_reply("arrume o código")
    assert len(seen) == 4  # three identical failures, then it must answer


def test_an_empty_answer_is_asked_again_and_broken_files_are_reported(tmp_path: Path) -> None:
    root = tmp_path / "p"
    root.mkdir()
    seen: list[dict] = []
    steps: list = ["", ("write_project_file", {"path": "a.py", "content": "def f(:\n"}), "Feito."]
    orch = _orchestrator(tmp_path, steps, seen)
    orch.choose_workspace(str(root))
    result = orch.assistant.generate_reply("crie a.py")
    assert result.content == "Feito." and len(seen) == 3
    assert "line 1" in result.tool_results[0].data["code_error"]
    assert "has an error" in seen[2]["messages"][-1]["content"]  # the model is told to fix it


def test_a_missing_import_is_noticed_without_running_the_code() -> None:
    import core.assistant
    import interface.pages.chat_page
    from tools.project_files import syntax_problem

    assert "json" in str(syntax_problem("a.py", "def f():\n    return json.loads('1')\n"))
    assert syntax_problem("a.py", "from x import *\nprint(qualquer)\n") is None
    code = "def f(a, *b, **c):\n    try:\n        [d for d in a]\n    except OSError as e:\n        print(e, b, c, __name__)\n"
    assert syntax_problem("a.py", code) is None
    for module in (core.assistant, interface.pages.chat_page):  # no false alarms on big real files
        assert syntax_problem("m.py", Path(str(module.__file__)).read_text(encoding="utf-8")) is None


def test_the_audit_log_does_not_store_whole_files(tmp_path: Path) -> None:
    entry = PermissionManager(db=None).log_audit("write_project_file", {"content": "x" * 9000}, "auto", "success", "ok")
    assert len(entry.arguments["content"]) < 600


def test_only_public_search_results_can_be_opened() -> None:
    from tools.web_search import ReadWebPageTool, WebSearchTool

    pages = {"/ok": "<html><script>x()</script><p>Use  isto</p><pre>a = 1\n  b = 2</pre></html>"}
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: (
                httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})
                if r.url.path == "/foge"
                else httpx.Response(200, html=pages.get(r.url.path, ""))
            )
        )
    )
    search = WebSearchTool()
    tool = ReadWebPageTool(search, http)
    permissions = PermissionManager(db=None)
    read = lambda url: tool.execute(tool.args_schema(url=url), permissions)  # noqa: E731
    assert not read("https://1.1.1.1/ok").success  # not returned by a search
    search.offered |= {"https://1.1.1.1/ok", "http://127.0.0.1:11434/", "https://1.1.1.1/foge"}
    page = read("https://1.1.1.1/ok")
    assert page.success and "Use isto" in page.data["text"] and "a = 1\n  b = 2" in page.data["text"]
    assert "x()" not in page.data["text"]
    assert not read("http://127.0.0.1:11434/").success  # this computer
    assert not read("https://1.1.1.1/foge").success  # a redirect into this computer


def test_project_bar_follows_the_conversation(tmp_path: Path) -> None:
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    app = _get_qapp()
    root = tmp_path / "loja"
    root.mkdir()
    orch = _orchestrator(tmp_path, ["ok"], [])
    window = MainWindow(orch)
    page = window._chat_page
    assert page._project_bar.isHidden()
    assert not page.set_project_folder(str(Path.home()))  # too broad
    assert page.set_project_folder(str(root))
    assert not page._project_bar.isHidden() and "loja" in page._project_bar.label.text()
    workspace = orch.workspace_for(orch.context.active_conversation)
    assert workspace is not None
    orch.context.append_message(ChatMessage(role="user", content="oi"))
    workspace.begin_round()
    workspace.write("index.html", "<h1>oi</h1>")
    page._refresh_project_bar()
    assert not page._project_bar.undo_button.isHidden()
    page._project_bar.undo_button.click()
    assert not (root / "index.html").exists()
    page._create_new_conversation()
    assert page._project_bar.isHidden()
    window.close()
    app.processEvents()
