"""What the model is told about the workshop: the right lines, already worked out."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from config.settings import WorkshopRules
from core.workshop import Printer, PrintJob, Resin, parse_step
from core.workshop_facts import Facts, Shop, about_workshop, briefing, wants_action
from core.workshop_guide import advice

NOW = datetime(2026, 12, 23, 14, 0).astimezone()  # a Wednesday


def _days(count: float) -> datetime:
    return NOW + timedelta(days=count)


@pytest.fixture
def shop() -> Shop:
    return Shop(
        open=[
            PrintJob(
                5,
                "Miniaturas de RPG",
                "Loja Taverna",
                "todo",
                _days(5),
                resin_id=2,
                ml=75,
                minutes=420,
                price=240,
                cost=120,
                pieces=6,
            ),
            PrintJob(
                1,
                "Dragão ancião",
                "João",
                "doing",
                _days(2),
                resin_id=3,
                ml=95,
                minutes=400,
                price=180,
                cost=110,
                started_at=NOW - timedelta(minutes=100),
            ),
            PrintJob(
                4,
                "Cavaleiro",
                "Ana",
                "finish",
                _days(-2),
                resin_id=1,
                ml=30,
                minutes=180,
                price=70,
                cost=35,
                counted=True,
            ),
            PrintJob(
                3,
                "Goblin",
                "Pedro",
                "paint",
                resin_id=1,
                ml=14,
                minutes=120,
                price=45,
                cost=20,
                counted=True,
                failures=2,
            ),
            PrintJob(
                2,
                "Busto do Batman",
                "Carla",
                "paint",
                _days(0),
                resin_id=1,
                ml=130,
                minutes=520,
                price=220,
                cost=130,
                counted=True,
            ),
            PrintJob(
                7,
                "Chaveiros",
                "Escola Aurora",
                "deliver",
                _days(1),
                resin_id=1,
                ml=40,
                minutes=240,
                price=150,
                counted=True,
            ),
        ],
        delivered=[
            PrintJob(
                8,
                "Vaso",
                "Carla",
                "delivered",
                price=100,
                cost=40,
                ml=60,
                minutes=300,
                resin_id=1,
                delivered_at=_days(-1),
                counted=True,
            ),
            PrintJob(
                10,
                "Torre",
                "Loja Taverna",
                "delivered",
                price=300,
                cost=150,
                ml=210,
                minutes=800,
                resin_id=3,
                delivered_at=_days(-40),
                counted=True,
            ),
            PrintJob(
                11,
                "Orc",
                "Pedro",
                "delivered",
                price=90,
                cost=50,
                ml=33,
                minutes=200,
                resin_id=1,
                delivered_at=_days(-45),
                counted=True,
            ),
        ],
        printer=replace(Printer(), display_hours=1240, film_layers=26500, total_hours=1240),
        resins=[
            Resin(1, "Cinza", "grey", 140, 1000, 620),
            Resin(2, "Roxa", "purple", 170, 1000, 50),
            Resin(3, "Verde", "green", 180, 1000, 900),
        ],
        rules=WorkshopRules(),
        now=NOW,
    )


@pytest.mark.parametrize(
    ("question", "there", "absent"),
    [
        (
            "quanto lucrei este mês?",
            ["ESTE MÊS (dezembro): 1 pedido(s) ENTREGUE(S)", "LUCRO R$ 60,00"],
            ["novembro", "Goblin"],
        ),
        (
            "quanto entrou de dinheiro em novembro?",
            ["novembro de 2026): 2 pedido(s)", "R$ 390,00", "R$ 190,00"],
            ["ESTE MÊS"],
        ),
        ("quanto faturei desde o começo?", ["R$ 490,00"], ["ESTE MÊS"]),
        (
            "quanto vou receber se entregar tudo que está aberto?",
            ["entregar todos eles: R$ 905,00"],
            ["ESTE MÊS", "Torre"],
        ),
        (
            "o que tenho para entregar hoje?",
            ["entregar HOJE (1): Busto do Batman", "ATRASADOS (1): Cavaleiro"],
            ["Chaveiros", "RESINAS"],
        ),
        ("tem algum pedido atrasado?", ["ATRASADOS (1): Cavaleiro", "há 2 dias"], ["HOJE"]),
        ("e amanhã, tem entrega?", ["AMANHÃ (1): Chaveiros"], ["Batman"]),
        ("o que falta pintar?", ["falta pintar (2): Goblin (Pedro); Busto do Batman (Carla)"], ["DINHEIRO"]),
        ("tem resina suficiente para a fila?", ["NÃO É SUFICIENTE", "faltam 25 ml da Roxa"], ["Cinza:"]),
        ("quanto resta de resina cinza?", ["Cinza: restam 620 ml (62%"], ["Verde", "Roxa"]),
        ("quando troco a película?", ["ainda aguenta 3.500 camadas", "TROCAR EM BREVE"], ["PEDIDOS"]),
        ("o que está imprimindo e quando termina?", ["Dragão ancião: 25% pronto, faltam 5h", "às 19:00"], ["DINHEIRO"]),
        (
            "quem é meu melhor cliente?",
            ["MELHOR CLIENTE, quem mais compra: Loja Taverna, R$ 540,00", "quantidade de clientes: 6"],
            ["RESINAS"],
        ),
        ("quanto a Carla já comprou?", ["Carla já gastou com você R$ 320,00 em 2 pedido(s)"], ["Pedro"]),
        ("quanto custou para fazer o batman?", ["quanto custou para fazer: R$ 130,00"], ["R$ 220,00", "lucro"]),
        ("quanto cobrei da Carla no Batman?", ["preço cobrado do cliente: R$ 220,00"], ["R$ 130,00", "Vaso"]),
        ("quantas peças tem no pedido da taverna?", ["quantidade de peças: 6"], ["R$"]),
        ("os chaveiros já estão prontos?", ["ESTÁ PRONTO, já pode ser entregue"], ["AINDA"]),
        ("o orc demorou quanto?", ["tempo de impressão: 3h20"], ["Goblin"]),
        ("quanto cobro por hora de pintura?", ["hora de pintura: R$ 30,00"], ["DINHEIRO"]),
        ("qual pedido deu mais lucro?", ["mais lucro: Torre (Loja Taverna), R$ 150,00"], []),
    ],
)
def test_each_question_gets_its_own_lines(shop: Shop, question: str, there: list[str], absent: list[str]) -> None:
    assert about_workshop(question, shop, True), question
    text = Facts(shop).about(question)
    for words in there:
        assert words in text, f"{words!r} not in:\n{text}"
    for words in absent:
        assert words not in text, f"{words!r} in:\n{text}"
    assert len(text) < 2600 and text.startswith("AGORA: quarta, 23/12/2026 14:00")


def test_questions_that_lean_on_the_one_before(shop: Shop) -> None:
    facts = Facts(shop)
    assert (
        "MÊS PASSADO" in (last := facts.about("e no mês passado?", "quanto lucrei este mês?"))
        and "ESTE MÊS" not in last
    )
    said = ("O que mais lucrou foi a Torre (Loja Taverna).", "qual pedido deu mais lucro?")
    assert "Torre (cliente Loja Taverna):\n- tempo de impressão: 13h20" in facts.about(
        "quanto tempo demorou?", said[1], said
    )
    assert "- cliente: Loja Taverna" in facts.about(
        "quem pediu?", "e custou quanto?", ("R$ 150,00", "e custou quanto?", *said)
    )
    two = facts.about("qual deles é mais urgente?", "o que falta pintar?", ("Falta pintar Goblin e Busto do Batman.",))
    assert "Goblin" in two and "23/12 (hoje)" in two and "Cavaleiro" not in two


def test_orders_without_a_cost_are_not_profit(shop: Shop) -> None:
    text = Facts(shop).text()
    assert "sem custo registrado" not in Facts(replace(shop, open=[])).text().split("CLIENTES")[0]
    assert "com lucro de R$ 340,00" in text  # the key rings have no cost: out of the profit, in the income
    assert len(text) < 9000


def test_other_subjects_are_left_alone(shop: Shop) -> None:
    for text in (
        "como imprimir uma lista no console em Java?",
        "qual a capital da França?",
        "me conta uma piada",
        "escreve uma função em python que calcula o lucro",
        "obrigado!",
        "resume o capítulo 3 do livro",
    ):
        assert not about_workshop(text, shop), text
    assert about_workshop("e no mês passado?", shop, before=True)
    assert not about_workshop(
        "qual a capital da Itália e o que tem de bom para fazer por lá no verão?", shop, before=True
    )


def test_an_empty_workshop_says_so() -> None:
    empty = Shop([], [], Printer(), [], WorkshopRules(), NOW)
    text = Facts(empty).text()
    assert "PEDIDOS ABERTOS: nenhum" in text and "nada entregue, R$ 0,00" in text and "nenhuma cadastrada" in text
    english = Facts(replace(empty, language="en_US")).text()
    assert "OPEN ORDERS: none" in english and "PEDIDOS" not in english


def test_technique_questions_get_the_guide() -> None:
    assert "nivelar" in advice("por que minha peça não gruda na mesa?")
    assert "3 a 5 minutos" in advice("quanto tempo devo lavar a peça no álcool?")
    assert "gloves" in advice("how can I handle the fumes of resin?", "en_US")
    assert advice("quanto lucrei este mês?") == ""


def test_moving_is_done_by_rule_and_never_pretended(shop: Shop, tmp_path: Path) -> None:
    for text, meant in (
        ("passa o goblin para entrega", (3, "deliver")),
        ("move o batman pra cura e acabamento", (2, "finish")),
        ("manda o dragão do João para a pintura por favor", (1, "paint")),
        ("coloca leite na lista", None),
        ("move o arquivo para a pasta de entrega", None),
    ):
        assert parse_step(text, shop.open) == meant, text
    assert wants_action("cria um pedido para a Ana") and not wants_action("quanto a Ana gastou?")
    from core.permissions import PermissionManager
    from memory.database import DatabaseManager
    from memory.workshop import Workshop
    from tools.workshop import PrintJobMoveTool

    kept = Workshop(DatabaseManager(db_path=tmp_path / "w.db"))
    job = kept.add_job(PrintJob(0, "Goblin"))
    tool = PrintJobMoveTool(kept)
    same = tool.execute(tool.args_schema(id=job.id, step="todo"), PermissionManager())
    assert not same.success and "Nothing was moved" in same.summary


def test_when_it_was_delivered_and_how_often_it_failed(tmp_path: Path) -> None:
    import sqlite3

    from memory.database import DatabaseManager
    from memory.workshop import Workshop

    path = tmp_path / "w.db"
    kept = Workshop(DatabaseManager(db_path=path))
    job = kept.add_job(PrintJob(0, "Busto", ml=10, minutes=60))
    kept.move(job.id, "doing")
    kept.print_again(job.id)
    kept.move(job.id, "delivered")
    done = kept.delivered()[0]
    assert done.failures == 1 and done.delivered_at is not None
    kept.update_job(job.id, client="Ana")  # a later change is not the delivery
    assert kept.delivered()[0].delivered_at == done.delivered_at
    kept.move(job.id, "paint")
    assert kept.job(job.id).delivered_at is None
    kept.move(job.id, "delivered")
    with sqlite3.connect(path) as old:  # as it was before these columns
        old.execute("ALTER TABLE print_jobs DROP COLUMN delivered_at")
        old.execute("ALTER TABLE print_jobs DROP COLUMN failures")
        old.execute("PRAGMA user_version = 9")
    old.close()
    again = Workshop(DatabaseManager(db_path=path)).delivered()[0]
    assert again.delivered_at is not None and again.failures == 0


def test_the_model_gets_the_facts_and_no_tools_to_get_lost_in(tmp_path: Path) -> None:
    import json

    import httpx

    from ai.ollama_client import OllamaClient
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator

    asked: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/api/chat":
            return httpx.Response(200, json={"models": [], "version": "0.12.0"})
        asked.append(json.loads(request.content))
        return httpx.Response(
            200, content=json.dumps({"message": {"role": "assistant", "content": "R$ 60,00"}, "done": True}) + "\n"
        )

    client = OllamaClient(
        http_client=httpx.Client(base_url="http://localhost:11434", transport=httpx.MockTransport(handler))
    )
    orch = BardoOrchestrator(
        settings_store=SettingsStore(path=tmp_path / "s.json"), client=client, db_path=tmp_path / "b.db"
    )
    orch.embedder = None
    job = orch.workshop.add_job(PrintJob(0, "Vaso", "Carla", price=100, cost=40))
    orch.workshop.move(job.id, "delivered")
    options = orch.current_chat_options()

    def told(text: str) -> tuple[str, list[str]]:
        orch.assistant.generate_reply(text, options=options)
        names = [tool["function"]["name"] for tool in asked[-1].get("tools") or []]
        return " ".join(m["content"] for m in asked[-1]["messages"][:-1]), names

    notes, tools = told("quanto lucrei este mês?")
    assert "LUCRO R$ 60,00" in notes and tools == [] and asked[-1]["options"]["temperature"] == 0.1
    notes, tools = told("e no mês passado?")
    assert "MÊS PASSADO" in notes and "nada entregue" in notes
    _notes, tools = told("cria um pedido de um goblin para a Carla")
    assert set(tools) == {"print_quote", "print_job_add", "print_job_move"}
    notes, tools = told("me conta uma piada")
    assert "DADOS DA OFICINA" not in notes and "search_knowledge" in tools
    assert "DADOS DA OFICINA" in briefing("x") and "WORKSHOP" in briefing("x", "en_US")
