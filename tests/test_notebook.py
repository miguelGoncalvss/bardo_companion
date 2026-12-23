"""The notebook: understanding when, keeping notes, ringing once, repeating."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from core.when import next_time, parse_when
from memory.database import DatabaseManager
from memory.notebook import Notebook
from memory.reminders import ReminderStore

NOW = datetime(2026, 12, 23, 10, 0).astimezone()  # a Wednesday, ten in the morning


@pytest.mark.parametrize(
    ("text", "due", "repeat", "rest"),
    [
        ("dentista amanhã às 15h", "24/12 15:00", "", "Dentista"),
        ("me lembra de tomar água em 20 minutos", "23/12 10:20", "", "Tomar água"),
        ("Reunião hoje às 14:30 com o time", "23/12 14:30", "", "Reunião com o time"),
        ("remédio todo dia às 8", "24/12 08:00", "daily", "Remédio"),
        ("academia toda segunda às 7h", "28/12 07:00", "weekly", "Academia"),
        ("bater ponto nos dias úteis às 9h", "24/12 09:00", "weekdays", "Bater ponto"),
        ("entregar o trabalho na sexta", "25/12 09:00", "", "Entregar o trabalho"),
        ("prova quarta-feira às 19h", "30/12 19:00", "", "Prova"),
        ("pagar a luz dia 28", "28/12 09:00", "", "Pagar a luz"),
        ("viagem 05/01 às 6h da manhã", "05/01 06:00", "", "Viagem"),
        ("ligar pra mãe às 3", "23/12 15:00", "", "Ligar pra mãe"),
        ("ligar às 9", "24/12 09:00", "", "Ligar"),
        ("comprar pão hoje", "23/12 18:00", "", "Comprar pão"),
        ("estudar depois de amanhã à noite", "25/12 19:00", "", "Estudar"),
        ("almoço ao meio-dia", "23/12 12:00", "", "Almoço"),
        ("daqui a meia hora tirar o bolo", "23/12 10:30", "", "Tirar o bolo"),
        ("call mom tomorrow at 5pm", "24/12 17:00", "", "Call mom"),
        ("water the plants every monday at 8", "28/12 08:00", "weekly", "Water the plants"),
    ],
)
def test_it_understands_when(text: str, due: str, repeat: str, rest: str) -> None:
    when = parse_when(text, NOW)
    assert when is not None
    assert (f"{when.due:%d/%m %H:%M}", when.repeat, when.rest) == (due, repeat, rest)


@pytest.mark.parametrize(
    "text",
    ["comprar 3 pães", "a segunda parte do livro", "ideia: um jogo em Java", "capítulo 12", "nota 8 em 10", "31/02 x"],
)
def test_ordinary_words_are_not_a_time(text: str) -> None:
    assert parse_when(text, NOW) is None


def test_repeating_skips_what_it_should() -> None:
    friday = datetime(2026, 12, 25, 9, 0).astimezone()
    assert next_time(friday, "weekdays", friday).strftime("%d/%m") == "28/12"
    assert next_time(friday, "weekly", friday + timedelta(days=20)).strftime("%d/%m") == "15/01"


@pytest.fixture
def notebook(tmp_path: Path) -> Notebook:
    return Notebook(DatabaseManager(db_path=tmp_path / "n.db"))


def test_notes_keep_the_order_the_user_gives_them(notebook: Notebook) -> None:
    changes: list[int] = []
    notebook.listeners.append(lambda: changes.append(1))
    a, b, c = (notebook.add(text) for text in "abc")
    assert [s.text for s in notebook.open()] == ["c", "b", "a"]  # the newest first
    notebook.move(a.id, before=c.id)
    assert [s.text for s in notebook.open()] == ["a", "c", "b"]
    notebook.move(a.id, before=None)
    assert [s.text for s in notebook.open()] == ["c", "b", "a"]
    notebook.set_done(b.id)
    assert [s.text for s in notebook.open()] == ["c", "a"] and notebook.finished()[0].id == b.id
    notebook.set_done(b.id, False)
    assert len(notebook.open()) == 3
    assert notebook.delete(c.id) and not notebook.delete(c.id)
    assert len(changes) == 8
    with pytest.raises(ValueError):
        notebook.add("   ")
    assert notebook.write(a.id, "  ") is None and notebook.get(a.id).text == "a"  # never emptied by accident


def test_a_reminder_rings_once_and_waits_to_be_done(notebook: Notebook) -> None:
    due = NOW + timedelta(hours=1)
    sticky = notebook.add("dentista", task=True, due_at=due)
    assert notebook.ringing(NOW) == [] and [s.id for s in notebook.today(NOW)] == [sticky.id]
    later = due + timedelta(minutes=1)
    assert [s.id for s in notebook.ringing(later)] == [sticky.id]
    notebook.rang(sticky.id)
    assert notebook.ringing(later) == []
    assert notebook.get(sticky.id).late(later)  # still there, asking to be ticked
    notebook.remind(sticky.id, due + timedelta(days=1))  # moved: it will ring again
    assert notebook.ringing(due + timedelta(days=2))


def test_what_repeats_goes_on_to_the_next_time(notebook: Notebook) -> None:
    sticky = notebook.add("remédio", task=True, due_at=NOW.replace(hour=8), repeat="daily")
    notebook.rang(sticky.id)
    after = notebook.set_done(sticky.id, now=NOW)
    assert not after.done and not after.notified
    assert after.due_at.astimezone().strftime("%d/%m %H:%M") == "24/12 08:00"
    ahead = notebook.set_done(sticky.id, now=NOW)  # ticked before its time: today's is done, on to the next
    assert ahead.due_at.astimezone().strftime("%d/%m %H:%M") == "25/12 08:00"


def test_a_daily_reminder_rings_every_day_even_when_ignored(notebook: Notebook) -> None:
    sticky = notebook.add("remédio", task=True, due_at=NOW, repeat="daily")
    notebook.rang(sticky.id)
    assert notebook.ringing(NOW + timedelta(hours=20)) == []
    again = notebook.ringing(NOW + timedelta(days=3, hours=1))  # Bardo was closed for days: one ring, not three
    assert [s.id for s in again] == [sticky.id] and again[0].due_at == NOW + timedelta(days=3)


def test_old_reminders_move_into_the_notebook(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    DatabaseManager(db_path=path).close()
    db = sqlite3.connect(path)
    columns = "id INTEGER PRIMARY KEY, message TEXT, due_at DATETIME, done BOOLEAN, created_at DATETIME"
    db.execute(f"CREATE TABLE reminders ({columns})")
    row = "INSERT INTO reminders VALUES (?, ?, '2026-12-30 12:00:00.000000', ?, '2026-12-20 12:00:00.000000')"
    db.executemany(row, [(1, "dentista", 0), (2, "já foi", 1)])
    db.execute("PRAGMA user_version = 7")
    db.commit()
    db.close()
    for _ in range(2):  # opening again does not copy it twice
        manager = DatabaseManager(db_path=path)
        assert [r.message for r in ReminderStore(manager).pending()] == ["dentista"]
        manager.close()


# ----- what Bardo can do in the conversation ----------------------------------------------------


def _run(tool, **args):
    from core.permissions import PermissionManager
    from tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager())
    registry.register(tool)
    return registry.execute_tool(tool.name, args)


def test_bardo_writes_reads_and_ticks(notebook: Notebook) -> None:
    from tools.notebook import NotebookAddTool, NotebookDoneTool, NotebookListTool

    made = _run(NotebookAddTool(notebook), items=["leite", "pão", "dentista amanhã às 15h"])
    assert made.success and [i["text"] for i in made.data["added"]] == ["leite", "pão", "Dentista"]
    assert [s.text for s in notebook.open()] == ["leite", "pão", "Dentista"]  # the order they were said in
    assert notebook.open()[2].due_at is not None and all(s.task for s in notebook.open())
    idea = _run(NotebookAddTool(notebook), items="ideia: um jogo", kind="note")
    assert idea.data["added"][0]["kind"] == "note"  # a single item is fine too
    listed = _run(NotebookListTool(notebook)).data["notebook"]
    milk = next(i["id"] for i in listed if i["text"] == "leite")
    assert _run(NotebookDoneTool(notebook), id=milk).success
    assert not _run(NotebookDoneTool(notebook), id=milk).success  # already done
    assert not _run(NotebookAddTool(notebook), items=["  "]).success


def test_reminders_take_the_users_words(tmp_path: Path) -> None:
    from tools.reminders import SetReminderTool

    store = ReminderStore(DatabaseManager(db_path=tmp_path / "r.db"))
    daily = _run(SetReminderTool(store), message="remédio", when="todo dia às 8")
    assert daily.success and daily.data["repeats"] == "daily"
    assert _run(SetReminderTool(store), message="ligar", at="amanhã às 9h").success  # words in the wrong place
    assert not _run(SetReminderTool(store), message="x", when="qualquer hora dessas").success
    assert store.cancel(daily.data["id"]) and [r.message for r in store.pending()] == ["Ligar"]


def test_the_notebook_tools_come_when_they_are_needed() -> None:
    from core.tool_selection import groups_for_text

    for text in (
        "anota aí: comprar pão",
        "o que tenho pra fazer hoje?",
        "minha lista de compras",
        "terminei a tarefa 3",
    ):
        assert "routine" in groups_for_text(text), text


MILK = [("Leite", 1), ("Pagar a luz", 2), ("Ligar para a mãe", 3)]


@pytest.mark.parametrize(
    ("said", "items", "kind"),
    [
        ("anota na lista: leite, pão e ovos", ["leite", "pão", "ovos"], "task"),
        ("adiciona café e açúcar na lista de compras", ["café", "açúcar"], "task"),
        ("Bardo, anota aí que a senha do wi-fi é bardo e lira", ["a senha do wi-fi é bardo e lira"], "note"),
        ("anota: estudar, treinar", ["estudar", "treinar"], "task"),
        ("me lembra do dentista amanhã às 15h", ["dentista amanhã às 15h"], "task"),
        ("me lembra de tomar o remédio todo dia às 8 da manhã", ["tomar o remédio todo dia às 8 da manhã"], "task"),
        ("remind me to call mom tomorrow at 5pm", ["call mom tomorrow at 5pm"], "task"),
        ("add milk and bread to my shopping list", ["milk", "bread"], "task"),
        ("adiciona comprar pão às minhas tarefas", ["comprar pão"], "task"),
        ("adiciona uma tarefa: estudar java", ["estudar java"], "task"),
        ("cria uma tarefa para estudar java amanhã", ["estudar java amanhã"], "task"),
        ("anote que a reunião mudou de sala", ["a reunião mudou de sala"], "note"),
        ("anota essa ideia: um RPG de cartas", ["um RPG de cartas"], "note"),
    ],
)
def test_clear_requests_do_not_need_the_model(said: str, items: list[str], kind: str) -> None:
    from core.notebook_commands import parse_command

    command = parse_command(said, [])
    assert command is not None and (command.action, command.items, command.kind) == ("add", items, kind)


def test_only_clear_requests_are_taken_from_the_model() -> None:
    from core.notebook_commands import parse_command
    from memory.notebook import Sticky

    notes = [Sticky(number, text, task=True) for text, number in MILK]
    for said, number in (
        ("já comprei o leite, pode marcar", 1),
        ("já paguei a luz", 2),
        ("marca ligar para a mãe como feito", 3),
    ):
        command = parse_command(said, notes)
        assert command is not None and command.done_id == number, said
    for said in (
        "me lembra o que falamos ontem",
        "me lembra como faz um for em Java",
        "me lembra de ligar",  # when? he asks
        "coloca um botão azul na tela",
        "escreve uma função que soma dois números na lista",
        "adiciona um método na classe Lista",
        "anota isso",
        "anota tudo que eu disse",
        "anota no arquivo teste.md: oi",
        "coloca a música na lista de reprodução",
        "marca uma consulta",
        "já fiz o exercício do livro",
        "o que você anotou na lista?",
        "como eu adiciono um item na lista em Python?",
    ):
        assert parse_command(said, notes) is None, said


def test_reminders_survive_a_model_that_forgets_half(tmp_path: Path) -> None:
    from tools.reminders import SetReminderTool

    store = ReminderStore(DatabaseManager(db_path=tmp_path / "m.db"))
    made = _run(SetReminderTool(store), message="Me lembra de tomar o remédio todo dia às 8h", at="08:00")
    assert made.data["message"] == "Tomar o remédio" and made.data["repeats"] == "daily"
    kept = _run(SetReminderTool(store), message="Revisar a ata da reunião", at="14:00")
    assert kept.data["message"] == "Revisar a ata da reunião" and kept.data["repeats"] == "no"


def test_the_leftover_words_read_well() -> None:
    from core.when import parse_when

    now = datetime(2026, 12, 23, 14, 0).astimezone()
    for said, left in (
        ("em 20 minutos de tirar o bolo", "Tirar o bolo"),
        ("amanhã de levar o guarda-chuva", "Levar o guarda-chuva"),
        ("dentista amanhã às 15h", "Dentista"),
    ):
        when = parse_when(said, now)
        assert when is not None and when.rest == left


def test_only_real_promises_count() -> None:
    from core.notebook_commands import claims_to_have_written

    assert claims_to_have_written("Há! Já adicionei leite e pão à sua lista de tarefas.")
    assert claims_to_have_written("O lembrete foi criado com sucesso.")
    assert not claims_to_have_written("Adicionei um exemplo abaixo no código.")
    assert not claims_to_have_written("Você pode anotar isso em um papel.")


def test_a_false_promise_is_corrected(tmp_path: Path) -> None:
    """ "Anotado!" without a tool call is followed by the truth, also in what is saved."""
    import json

    import httpx

    from core.permissions import PermissionManager
    from tests.test_trust import _assistant
    from tools.notebook import NotebookAddTool
    from tools.registry import ToolRegistry

    said = ["Já adicionei o leite à sua lista!", "Leite faz bem para os ossos."]

    def handler(_request: httpx.Request) -> httpx.Response:
        message = {"role": "assistant", "content": said.pop(0)}
        return httpx.Response(200, content=json.dumps({"message": message, "done": True}) + "\n")

    registry = ToolRegistry(PermissionManager())
    registry.register(NotebookAddTool(Notebook(DatabaseManager(db_path=tmp_path / "f.db"))))
    assistant = _assistant(tmp_path, handler, registry)
    assistant.nothing_written_note = "Nada foi gravado."
    shown: list[str] = []
    first = assistant.generate_reply("põe leite na minha lista", on_chunk=lambda c: shown.append(c.content or ""))
    assert first.content.endswith("Nada foi gravado.") and "".join(shown) == first.content
    assert assistant._context.active_conversation.messages[-1].content == first.content
    assert "gravado" not in assistant.generate_reply("e a lista, leite faz bem?").content


# ----- on the screen ----------------------------------------------------------------------------


@pytest.fixture
def window(tmp_path: Path):
    pytest.importorskip("PySide6")
    from tests.layout_audit import demo_window
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    w = demo_window(tmp_path)
    w._switch_page(w.PAGE_NOTEBOOK)
    yield w
    w.close()


def _texts(page) -> list[str]:
    return [widget.sticky.text for widget in page._board.items()]


def test_writing_ticking_and_filtering(window) -> None:
    from tests.layout_audit import pump

    page, book = window._notebook_page, window._orchestrator.notebook
    assert _texts(page) == ["Reunião com o time"]  # the demo's reminder
    page.input.setText("dentista amanhã às 15h")
    assert page._understood.isVisibleTo(page) and "15:00" in page._understood_text.text()
    page.add_written()
    page.input.setText("sala 15h de aula")
    page._drop_time()  # "it is not a reminder"
    page.add_written()
    assert _texts(page) == ["sala 15h de aula", "Dentista", "Reunião com o time"]
    assert not book.open()[0].task and book.open()[1].due_at is not None
    page._tabs.set_current(page.FILTERS.index("tasks"))
    assert _texts(page) == ["Dentista", "Reunião com o time"]
    dentist = page._widgets[book.open()[1].id]
    dentist.box.click()
    pump(500)
    assert _texts(page) == ["Reunião com o time"]
    page._tabs.set_current(page.FILTERS.index("done"))
    assert _texts(page) == ["Dentista"] and page._board.items()[0].edit.isReadOnly()


def test_editing_in_place_saves_and_never_empties(window) -> None:
    page, book = window._notebook_page, window._orchestrator.notebook
    widget = page._board.items()[0]
    widget.edit.setPlainText("Reunião com o cliente")
    widget.save()
    assert book.open()[0].text == "Reunião com o cliente"
    widget.edit.setPlainText("")
    widget.save()
    assert book.open()[0].text == "Reunião com o cliente"


def test_dragging_a_note_changes_the_order(window) -> None:
    from PySide6.QtCore import QPoint

    from tests.layout_audit import pump

    page, book = window._notebook_page, window._orchestrator.notebook
    for text in ("a", "b"):
        book.add(text)
    pump(50)
    assert _texts(page) == ["b", "a", "Reunião com o time"]
    board = page._board
    first = board.items()[0]
    board.grab_item(first, QPoint(10, 10))
    page.refresh()  # the clock ticking meanwhile does not undo the drag
    board.drag_to(board._place(1).topLeft() + QPoint(10, 10))
    board.drop()
    pump(300)
    assert _texts(page) == ["a", "b", "Reunião com o time"] == [s.text for s in book.open()]


def test_deleting_can_be_undone(window) -> None:
    from interface.undo import pending_deletes

    page, book = window._notebook_page, window._orchestrator.notebook
    sticky = book.open()[0]
    labels = [action.text() for action in page.menu_for(sticky).actions()]
    assert "Apagar" in labels and "Perguntar ao Bardo" in labels
    page._delete(sticky.id)
    assert _texts(page) == [] and book.get(sticky.id) is not None
    pending_deletes().cancel(f"sticky:{sticky.id}")
    assert _texts(page) == ["Reunião com o time"]


def test_today_shows_on_home_and_what_bardo_writes_appears(window) -> None:
    import threading

    from PySide6.QtWidgets import QCheckBox

    from tests.layout_audit import pump

    home, book = window._home_page, window._orchestrator.notebook
    due = datetime.now().astimezone() - timedelta(minutes=5)
    worker = threading.Thread(target=lambda: book.add("beber água", task=True, due_at=due))  # as the chat does
    worker.start()
    worker.join()
    pump(100)
    assert "beber água" in _texts(window._notebook_page)
    window._switch_page(window.PAGE_HOME)
    boxes = {box.toolTip().split(": ")[-1]: box for box in home._briefing.findChildren(QCheckBox)}
    assert home._briefing.isVisible() and "beber água" in boxes
    window._check_reminders()
    assert "beber água" in window._toast._text.text() and book.ringing() == []
    boxes["beber água"].click()
    pump(100)
    assert "beber água" not in [s.text for s in book.open()]


def test_asking_bardo_about_a_note_only_drafts_the_message(window) -> None:
    window._notebook_page.ask_requested.emit("organizar o quarto")
    assert window._stack.currentIndex() == window.PAGE_CHAT
    assert "organizar o quarto" in window._chat_page._composer.text()
    assert not window._chat_page.is_generating


def test_asking_in_the_chat_writes_at_once(window) -> None:
    chat, book = window._chat_page, window._orchestrator.notebook
    window._switch_page(window.PAGE_CHAT)
    assert chat.send_prompt("anota na lista: leite, pão e ovos")
    assert not chat.is_generating  # no model involved
    assert [s.text for s in book.open()][:3] == ["leite", "pão", "ovos"]
    assert "**leite**" in chat._message_widgets[-1].content
    chat.send_prompt("me lembra de tomar o remédio todo dia às 8")
    assert "todo dia" in chat._message_widgets[-1].content and book.open()[0].repeat == "daily"
    chat.send_prompt("já comprei o leite")
    assert "leite" not in [s.text for s in book.open()]
    roles = [m.role for m in window._orchestrator.context.active_conversation.messages[-2:]]
    assert roles == ["user", "assistant"]
