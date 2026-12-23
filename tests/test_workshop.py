"""3D printing: prices, sliced files, wear and the production board."""

from __future__ import annotations

import struct
import zipfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from config.settings import SettingsStore, WorkshopRules
from core.print_files import PrintFileError, read_print_file
from core.workshop import (
    BOARD_STAGES,
    Printer,
    PrintInputs,
    PrintJob,
    Resin,
    duration,
    make_quote,
    money,
    parse_quote,
    parse_step,
)
from memory.database import DatabaseManager
from memory.workshop import Workshop

PLAIN = WorkshopRules(
    kwh_price=1, waste_percent=0, failure_percent=0, supplies_per_print=0, margin_percent=0, round_to=0
)


@pytest.fixture
def shop(tmp_path: Path) -> Workshop:
    return Workshop(DatabaseManager(db_path=tmp_path / "w.db"))


# ----- the arithmetic -----------------------------------------------------------------------------


def test_every_cost_is_what_it_should_be() -> None:
    printer = Printer(
        price=1000, life_hours=1000, watts=100, display_price=300, display_life=3000, film_price=60, film_life=30000
    )
    resin = Resin(price=150, bottle_ml=1000)
    inputs = PrintInputs(ml=50, minutes=600, layers=1000, work_minutes=30, paint_minutes=60, extras=5)
    rules = PLAIN.model_copy(update={"hour_price": 20, "paint_hour_price": 30})
    quote = make_quote(inputs, printer, resin, rules)
    expected = {"resin": 7.5, "energy": 1, "machine": 10, "display": 1, "film": 2, "work": 10, "paint": 30, "extras": 5}
    assert dict(quote.lines) == pytest.approx(expected)
    assert quote.cost == quote.price == pytest.approx(66.5) and quote.profit == pytest.approx(0)


def test_waste_failures_margin_and_fee() -> None:
    printer = replace(Printer(), price=0, watts=0, display_price=0, film_price=0)
    resin = Resin(price=100, bottle_ml=1000)
    rules = PLAIN.model_copy(update={"waste_percent": 10.0, "failure_percent": 20.0, "margin_percent": 50.0})
    quote = make_quote(PrintInputs(ml=100, minutes=60), printer, resin, rules)
    assert quote.line("resin") == pytest.approx(11) and quote.line("failure") == pytest.approx(2.2)
    assert quote.price == pytest.approx(19.8)
    # The shop's cut comes out of the price, so the profit stays what was asked.
    selling = make_quote(
        PrintInputs(ml=100, minutes=60), printer, resin, rules.model_copy(update={"fee_percent": 20.0})
    )
    assert selling.price == pytest.approx(24.75) and selling.profit == pytest.approx(quote.profit)
    rounded = make_quote(PrintInputs(ml=100, minutes=60), printer, resin, rules.model_copy(update={"round_to": 5.0}))
    assert rounded.price == 20  # always up
    assert make_quote(PrintInputs(ml=100, minutes=60, margin=0), printer, resin, rules).profit == pytest.approx(0)


def test_plates_pieces_and_nothing_at_all() -> None:
    one = make_quote(PrintInputs(ml=30, minutes=120), Printer(), Resin(), PLAIN)
    four = make_quote(PrintInputs(ml=30, minutes=120, prints=4, pieces=8), Printer(), Resin(), PLAIN)
    assert four.cost == pytest.approx(one.cost * 4, abs=0.05) and four.per_piece == pytest.approx(four.price / 8)
    empty = make_quote(PrintInputs(), Printer(), Resin(), WorkshopRules())
    assert empty.lines == () and empty.price == 0
    broken = Printer(life_hours=0, display_life=0, film_life=0, layer_seconds=0)
    assert make_quote(PrintInputs(ml=1, minutes=1), broken, Resin(bottle_ml=0), WorkshopRules()).cost > 0


def test_numbers_people_read() -> None:
    assert money(1234.5) == "R$ 1.234,50" and money(1234.5, "en_US") == "R$ 1,234.50"
    assert [duration(m) for m in (45, 390, 120)] == ["45 min", "6h30", "2h"]


def test_quotes_and_steps_said_in_the_chat() -> None:
    asked = parse_quote("quanto cobrar por 45 ml e 6h30, com 2h de pintura?")
    assert asked == PrintInputs(ml=45, minutes=390, paint_minutes=120)
    several = parse_quote("orçamento: 120ml, 9 horas, 4 peças")
    assert several is not None and (several.ml, several.minutes, several.pieces) == (120, 540, 4)
    for text in ("quanto custa 30 ml de resina", "bebi 300 ml de água em 2 horas", "quanto custa um PS5?"):
        assert parse_quote(text) is None, text
    jobs = [PrintJob(1, "Dragão", "João"), PrintJob(2, "Busto do Batman"), PrintJob(3, "Busto do Goku")]
    assert parse_step("terminei de imprimir o dragão", jobs) == (1, "finish")
    assert parse_step("terminei de lixar o dragão", jobs) == (1, "paint")
    assert parse_step("entreguei o dragão do João!", jobs) == (1, "delivered")
    assert parse_step("já pintei o batman", jobs) == (2, "deliver")
    assert parse_step("já pintei o busto", jobs) is None  # which one?
    assert parse_step("terminei de pintar a parede", jobs) is None


# ----- files -----------------------------------------------------------------------------------------


def _string(text: str, encoding: str = "ascii") -> bytes:
    raw = text.encode(encoding)
    return struct.pack(">I", len(raw)) + raw


def _cxdlp(version: int = 2, layers: int = 100, lit: tuple[int, int] = (10, 109), gray: int = 255) -> bytes:
    """As the Halot R6's slicer writes it: each layer has 50 columns of ``lit`` pixels."""
    data = struct.pack(">I", 9) + b"CXSW3DV2\0" + struct.pack(">H", version) + _string("CL-60RS\0")
    data += struct.pack(">3H", layers, 1620, 2560) + bytes(64)
    data += bytes(116 * 116 * 2 + 2) + bytes(290 * 290 * 2 + 2) * 2
    data += b"".join(_string(text, "utf-16-be") for text in ("81.0", "128.0", "0.05"))
    data += struct.pack(">11H", 30, 4, 40, 2, 6, 1, 6, 1, 1, 255, 255) + bytes(layers * 4) + b"\r\n"
    if version == 3:
        data += _string("HALOT BOX\0") + _string("Resina\0") + bytes(20) + b"\r\n"
    start, end = lit
    runs = b""
    for x in range(700, 750):
        packed = (start << 27) | (end << 14) | x
        runs += packed.to_bytes(5, "big") + bytes([gray])
    return data + (struct.pack(">II", 0, 50) + runs + b"\r\n") * layers + _string("CXSW3DV2\0") + bytes(4)


@pytest.mark.parametrize("version", [2, 3])
def test_creality_files_are_measured_from_what_they_draw(tmp_path: Path, version: int) -> None:
    path = tmp_path / "Dragão.cxdlp"
    path.write_bytes(_cxdlp(version))
    found = read_print_file(path)
    # 5000 pixels of 0.05 × 0.05 mm, 100 layers of 0.05 mm
    assert found.ml == pytest.approx(5000 * 0.05 * 0.05 * 5 / 1000, rel=1e-3)
    assert found.minutes == pytest.approx((2 * (40 + 4 + 12) + 98 * (3 + 4 + 12)) / 60)
    assert (found.layers, found.height_mm, found.machine, found.sliced) == (100, 5.0, "CL-60RS", True)


def test_other_sliced_files(tmp_path: Path) -> None:
    v4 = struct.pack(">I", 9) + b"CXSW3DV2\0" + struct.pack(">H", 4) + _string("R004\0")
    start = len(v4)
    v4 += struct.pack("<HH5fIIIIIII", 1620, 2560, 82, 130, 160, 42.5, 0.05, 4, 0, 0, 850, 0, 14400, 0)
    v4 += struct.pack("<II", start + 64, 60)
    v4 = v4.ljust(start + 64, b"\0") + struct.pack("<8f", 6, 60, 6, 60, 60, 38.5, 42, 0)
    ctb = bytearray(200)
    struct.pack_into("<II", ctb, 0, 0x12FD0086, 3)
    struct.pack_into("<f", ctb, 28, 42.5)
    struct.pack_into("<I", ctb, 68, 850)
    struct.pack_into("<I", ctb, 76, 14400)
    struct.pack_into("<I", ctb, 84, 120)
    struct.pack_into("<f", ctb, 140, 38.5)
    goo = bytearray(195_477)
    goo[4:12] = b"\x07\x00\x00\x00DLP\x00"
    struct.pack_into(">I", goo, 195_310, 850)
    struct.pack_into(">f", goo, 195_332, 0.05)
    struct.pack_into(">Iff", goo, 195_446, 14400, 38_500, 42)  # mm³
    anycubic = bytearray(400)
    anycubic[:8] = b"ANYCUBIC"
    struct.pack_into("<I", anycubic, 20, 100)
    struct.pack_into("<I", anycubic, 36, 300)
    struct.pack_into("<f", anycubic, 120, 0.05)
    struct.pack_into("<f", anycubic, 152, 38.5)
    struct.pack_into("<I", anycubic, 184, 14400)
    struct.pack_into("<I", anycubic, 316, 850)
    for name, data in (("a.cxdlpv4", v4), ("a.ctb", ctb), ("a.goo", goo), ("a.pwmx", anycubic)):
        (tmp_path / name).write_bytes(bytes(data))
        found = read_print_file(tmp_path / name)
        assert (found.ml, found.minutes, found.layers) == (pytest.approx(38.5), 240, 850), name
        assert found.height_mm == pytest.approx(42.5), name
    # HALOT BOX writes no time: it comes from the layers and the speeds.
    untimed = bytearray(v4[: start + 60]).ljust(start + 400, b"\0")
    struct.pack_into("<I", untimed, start + 32, start + 400)  # the layers
    struct.pack_into("<I", untimed, start + 36, 100)
    struct.pack_into("<I", untimed, start + 44, 0)
    struct.pack_into("<I", untimed, start + 52, start + 100)  # the speeds
    struct.pack_into("<I", untimed, start + 72, start + 200)
    struct.pack_into("<6f", untimed, start + 100, 5, 60, 4, 65, 150, 38.5)
    struct.pack_into("<I", untimed, start + 140, 10)
    struct.pack_into("<7f", untimed, start + 200, 5, 100, 4, 150, 1, 65, 0)
    struct.pack_into("<2f", untimed, start + 244, 1, 0)
    for number in range(100):
        untimed += struct.pack("<3f7I", number * 0.05, 38 if number < 10 else 5, 0, *[0] * 7)
    (tmp_path / "zero.cxdlpv4").write_bytes(bytes(untimed))
    first = 60 * (5 / 100 + 4 / 150 + 1 / 65)
    usual = 60 * (4 / 150 + 3 / 150 + 1 / 65)
    seconds = 10 * 38 + 90 * 5 + 100 * 1 + 10 * first + 90 * usual
    assert read_print_file(tmp_path / "zero.cxdlpv4").minutes == pytest.approx(seconds / 60)
    with zipfile.ZipFile(tmp_path / "a.sl1", "w") as archive:
        archive.writestr("config.ini", "usedMaterial = 38.5\nprintTime = 14400\nnumFast = 840\nnumSlow = 10\n")
    assert read_print_file(tmp_path / "a.sl1").ml == 38.5


def _cube(size: float) -> list[tuple]:
    points = [(x, y, z) for x in (0, size) for y in (0, size) for z in (0, size)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return [tuple(points[i] for i in face) for a, b, c, d in quads for face in ((a, b, c), (a, c, d))]


def test_an_stl_is_measured(tmp_path: Path) -> None:
    faces = _cube(20)
    raw = bytes(80) + struct.pack("<I", len(faces))
    raw += b"".join(struct.pack("<12fH", 0, 0, 0, *(v for point in face for v in point), 0) for face in faces)
    text = "solid cubo\n" + "".join(
        "facet normal 0 0 0\nouter loop\n"
        + "".join(f"vertex {x} {y} {z}\n" for x, y, z in face)
        + "endloop\nendfacet\n"
        for face in faces
    )
    (tmp_path / "b.stl").write_bytes(raw)
    (tmp_path / "t.stl").write_text(text, encoding="ascii")
    for name in ("b.stl", "t.stl"):
        found = read_print_file(tmp_path / name, layer_mm=0.05, layer_seconds=6)
        assert found.ml == pytest.approx(8) and found.height_mm == pytest.approx(20)
        assert found.layers == 400 and found.minutes == pytest.approx(40) and not found.sliced


def test_bad_files_say_what_is_wrong(tmp_path: Path) -> None:
    cases = {
        "a.txt": (b"oi", "unknown"),
        "b.ctb": (struct.pack("<I", 0x12FD0107) + bytes(200), "encrypted"),
        "c.ctb": (b"nada disso aqui", "unknown"),
        "d.cxdlp": (_cxdlp()[:-3000], "broken"),
        "e.stl": (b"", "broken"),
        "f.sl1": (b"PK", "broken"),
        "g.goo": (b"\0" * 4 + b"\x07\x00\x00\x00DLP\x00" + bytes(40), "broken"),
        "h.ctb": (b"", "broken"),
    }
    for name, (data, code) in cases.items():
        (tmp_path / name).write_bytes(data)
        with pytest.raises(PrintFileError) as problem:
            read_print_file(tmp_path / name)
        assert problem.value.code == code, name


# ----- what is kept -------------------------------------------------------------------------------------


def test_a_job_walks_the_board_and_wears_the_machine_once(shop: Workshop) -> None:
    resin = shop.save_resin(Resin(name="Cinza", stock_ml=500))
    job = shop.add_job(PrintJob(0, "  Dragão  ", client="João", resin_id=resin.id, ml=50, minutes=300, layers=900))
    assert (job.title, job.stage) == ("Dragão", "todo") and shop.printer().id == 0  # still the example
    assert not shop.move(job.id, "doing")
    started = shop.job(job.id)
    assert started is not None and started.started_at is not None and started.ends_at is not None
    assert started.progress(started.started_at + timedelta(minutes=150)) == pytest.approx(0.5)
    assert shop.move(job.id, "paint")
    printer = shop.printer()
    assert (printer.display_hours, printer.total_hours, printer.film_layers) == (5, 5, 900)
    assert shop.resins()[0].stock_ml == 450
    shop.move(job.id, "doing")
    assert not shop.move(job.id, "finish")  # dragged back by mistake: not counted twice
    assert shop.printer().display_hours == 5
    shop.print_again(job.id)  # it failed: this one does count again
    assert shop.move(job.id, "delivered") and shop.printer().display_hours == 10
    assert shop.jobs() == [] and [j.title for j in shop.delivered()] == ["Dragão"]
    assert shop.changed_part("display").display_hours == 0 and shop.printer().film_layers == 1800


def test_a_failed_print_still_on_the_printer_is_counted(shop: Workshop) -> None:
    job = shop.add_job(PrintJob(0, "Busto", ml=10, minutes=60))
    shop.move(job.id, "doing")
    shop.print_again(job.id)
    assert shop.printer().total_hours == 1
    again = shop.job(job.id)
    assert again is not None and again.stage == "doing" and not again.counted
    assert shop.move(job.id, "paint") and shop.printer().total_hours == 2


def test_order_dates_and_the_end_of_a_print(shop: Workshop) -> None:
    now = datetime.now(UTC)
    a, b, c = (shop.add_job(PrintJob(0, t, minutes=60)) for t in ("a", "b", "c"))
    assert [j.title for j in shop.jobs()] == ["c", "b", "a"]
    shop.move(a.id, "todo", before=c.id)
    assert [j.title for j in shop.jobs()] == ["a", "c", "b"]
    shop.update_job(b.id, due_at=now - timedelta(days=1), title="   ")
    assert [j.title for j in shop.due_today()] == ["b"]
    shop.move(c.id, "doing")
    assert shop.just_finished(now) == []
    later = now + timedelta(hours=2)
    assert [j.title for j in shop.just_finished(later)] == ["c"] and shop.just_finished(later) == []
    assert shop.delete_job(c.id) and not shop.delete_job(c.id)
    with pytest.raises(ValueError):
        shop.add_job(PrintJob(0, "  "))


def test_prices_survive_a_restart(tmp_path: Path) -> None:
    from core.orchestrator import BardoOrchestrator

    store = SettingsStore(path=tmp_path / "s.json")
    orch = BardoOrchestrator(settings_store=store, db_path=tmp_path / "b.db")
    orch.update_settings(workshop=WorkshopRules(margin_percent=80, reviewed=True))
    assert store.load().workshop.margin_percent == 80
    quoted = orch.tool_registry.execute_tool("print_quote", {"ml": 45, "hours": 6.5})
    assert quoted.success and quoted.data["charge_brl"] > quoted.data["cost_brl"] * 1.79
    added = orch.tool_registry.execute_tool("print_job_add", {"title": "Dragão", "deliver_when": "sexta"})
    job = orch.workshop.job(added.data["id"])
    assert job is not None and job.due_at is not None
    assert orch.tool_registry.execute_tool("print_job_move", {"id": job.id, "step": "doing"}).success
    assert orch.tool_registry.execute_tool("print_jobs", {}).data["jobs"][0]["step"] == "doing"
    assert not orch.tool_registry.execute_tool("print_job_move", {"id": 99, "step": "doing"}).success


# ----- on the screen ------------------------------------------------------------------------------------


@pytest.fixture
def window(tmp_path: Path):
    pytest.importorskip("PySide6")
    from tests.layout_audit import demo_window
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    w = demo_window(tmp_path)
    w._switch_page(w.PAGE_PRINT)
    yield w
    w.close()


def _wait(done, rounds: int = 60) -> None:
    from tests.layout_audit import pump

    for _ in range(rounds):
        if done():
            return
        pump(5)
    raise AssertionError("it never happened")


def _hung(window) -> None:
    """The order is on its rail (the scene that takes it there is over)."""
    if window._flight is not None:
        window._flight.finish()


def test_from_a_sliced_file_to_the_board(window, tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication

    from interface.components.client_bill import ClientBillDialog

    page, shop = window._print_page, window._orchestrator.workshop
    assert not page._to_board.isEnabled()  # nothing to charge for yet
    path = tmp_path / "Dragão.cxdlp"
    path.write_bytes(_cxdlp(layers=1000, lit=(10, 1009)))
    page.open_file(path)
    _wait(lambda: page.form.number("ml") > 0)
    # 50 000 pixels, 1000 layers: 6.25 ml; the minutes are those of the file
    assert page.form.number("ml") == pytest.approx(6.2, abs=0.11) and page.form.values()["title"] == "Dragão"
    assert page.inputs().layers == 1000 and "1000" in page._file_note.text()
    page.form.set_values({"time": page.form.number("time") + 1, "client": "João", "pieces": 2})
    assert page.inputs().layers == 0  # changed by hand: worked out from the time again
    ClientBillDialog(page._i18n, page.client_quote(), lambda _text: None, page).copy_words()
    copied = QApplication.clipboard().text()
    assert "Dragão" in copied and page.price.text() in copied and "Custo" not in copied
    page.send_to_board()
    _hung(window)
    assert window._stack.currentIndex() == window.PAGE_NOTEBOOK
    job = shop.jobs()[0]
    assert (job.title, job.client, job.pieces) == ("Dragão", "João", 2) and job.price > job.cost > 0
    cards = window._notebook_page.production.kanban.cards("todo")
    assert [card.title.full_text() for card in cards] == ["Dragão"]


def test_a_file_that_cannot_be_read_is_explained(window, tmp_path: Path) -> None:
    page = window._print_page
    (tmp_path / "x.ctb").write_bytes(struct.pack("<I", 0x12FD0107) + bytes(200))
    page.open_file(tmp_path / "x.ctb")
    _wait(lambda: "criptografado" in page._file_note.text())
    assert page._open.isEnabled() and page.form.number("ml") == 0


def test_the_users_prices_change_the_quote(window) -> None:
    page, shop = window._print_page, window._orchestrator.workshop
    page.form.set_values({"ml": 100, "time": 300})
    before = page._quote.price
    assert page._example.isVisibleTo(page)
    page.resin_form.set_values({"name": "Cara", "price": 900, "bottle_ml": 1000, "color": "purple", "stock_ml": 500})
    page.keep_resin()
    assert page.form.combo("resin").currentText() == "Cara" and page._quote.price > before
    page.printer_form.set_values({"price": 5000})
    page.keep_printer()
    assert shop.printer().price == 5000 and shop.printer().id
    page.prices_form.set_values({"margin_percent": 0, "round_to": 0})
    page.keep_prices()
    assert page._quote.profit == pytest.approx(0, abs=0.01) and not page._example.isVisibleTo(page)
    next(bottle for key, bottle in page._bottles.items() if key).click()
    page._delete_resin()
    assert page.form.combo("resin").currentText() == "Resina de exemplo"  # hidden at once, can be undone


def test_the_wear_shows_and_starts_over(window) -> None:
    page, shop = window._print_page, window._orchestrator.workshop
    shop.save_printer(replace(Printer(), display_hours=2850, film_layers=100))
    page.refresh()
    assert page.meters["display"]._value_label.text() == "95%"
    page._changed_part["display"].click()
    assert shop.printer().display_hours == 0 and shop.printer().film_layers == 100


def test_the_printer_shows_what_is_printing(window) -> None:
    page, shop = window._print_page, window._orchestrator.workshop
    job = shop.add_job(PrintJob(0, "Busto", ml=20, minutes=100))
    shop.move(job.id, "doing")
    shop.update_job(job.id, started_at=datetime.now(UTC) - timedelta(minutes=50))
    page.refresh()
    assert "50%" in page._status.text() and page.picture._printing
    shop.update_job(job.id, started_at=datetime.now(UTC) - timedelta(minutes=101))
    window._check_reminders()
    assert "Busto" in window._toast._text.text()
    page.picture.rehearse()
    page.picture.grab()


def test_dragging_a_card_to_another_column(window) -> None:
    from PySide6.QtCore import QPoint

    page, shop = window._notebook_page, window._orchestrator.workshop
    window.show_production()
    page.input.setText("Dragão para o João, entregar sexta")
    assert "Entrega" in page._understood_text.text()
    page.add_written()
    first = shop.jobs()[0]
    assert first.title.startswith("Dragão") and first.due_at is not None and first.due_at.astimezone().weekday() == 4
    goblin = shop.add_job(PrintJob(0, "Goblin", ml=5, minutes=30))
    shop.move(goblin.id, "paint")
    kanban = page.production.kanban
    _wait(lambda: len(kanban.cards()) == 2)
    card = kanban.cards("todo")[0]
    target = kanban._place(kanban._columns()["paint"], 0).topLeft()
    kanban.grab_card(card, QPoint(10, 10))
    page.refresh()  # the clock ticking meanwhile does not undo the drag
    kanban.drag_to(target + QPoint(10, 10))
    kanban.drop()
    assert [(j.title[:6], j.stage) for j in shop.jobs()] == [("Dragão", "paint"), ("Goblin", "paint")]
    card.next.click()
    assert shop.job(first.id).stage == "deliver"
    menu = page.production.menu_for(shop.job(first.id))
    assert "Falhou, imprimir de novo" in [action.text() for action in menu.actions()]
    page.production._delete(goblin.id)
    assert [c.job.id for c in kanban.cards()] == [first.id]


def test_editing_a_job_on_its_guest_check(window) -> None:
    from interface.components.guest_check import GuestCheck

    shop = window._orchestrator.workshop
    job = shop.add_job(PrintJob(0, "Busto", ml=20, minutes=270, layers=900, price=90, cost=50))
    check = GuestCheck(window._orchestrator.i18n, job, window)
    assert check.time.text() == "4h30" and check.has_date.text() == "sem data"
    check.client.setText("Ana")
    check.price.setValue(80)
    kept = shop.update_job(job.id, **check.changes())
    assert (kept.client, kept.price, kept.layers, kept.minutes, kept.due_at) == ("Ana", 80, 900, 270, None)
    check.time.lineEdit().setText("5h")
    check.has_date.setChecked(True)
    again = shop.update_job(job.id, **check.changes())
    assert again.minutes == 300 and again.layers == 0
    assert again.due_at is not None and again.due_at.astimezone().hour == 18
    morning = datetime.now().astimezone().replace(hour=9, minute=30, second=0, microsecond=0)
    timed = shop.update_job(job.id, due_at=morning)
    assert GuestCheck(window._orchestrator.i18n, timed, window).changes()["due_at"] == morning  # the hour is kept
    for typed, minutes in (("45", 45), ("1h05", 65), ("2h 30 min", 150), ("abc", 150)):
        check.time.lineEdit().setText(typed)
        check.time.interpretText()
        assert check.time.value() == minutes, typed


@pytest.mark.parametrize("scale", [1.0, 1.5])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_guest_check_fits_its_paper(tmp_path: Path, theme: str, scale: float) -> None:
    from interface.components.guest_check import GuestCheck
    from interface.styles.theme import apply_appearance
    from interface.styles.tokens import DARK_PALETTE, LIGHT_PALETTE, contrast
    from localization.i18n import TranslationManager
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    apply_appearance(theme, scale)
    try:
        for language in ("pt_BR", "en_US"):
            job = PrintJob(
                12, "Busto", "Ana", ml=19999.5, minutes=43200, price=999999.99, cost=10, due_at=datetime.now(UTC)
            )
            check = GuestCheck(TranslationManager(language), job)
            check.show()
            fields = [check.client, check.date, check.pieces, check.title, check.ml, check.time, check.price]
            for field in fields:
                assert check._paper.contains(field.geometry()), field.accessibleName()
            for number, one in enumerate(fields):
                assert not any(one.geometry().intersects(other.geometry()) for other in fields[number + 1 :])
            for box in (check.date, check.ml, check.time, check.price):
                needs = box.fontMetrics().horizontalAdvance(box.text())
                assert box.lineEdit().width() >= needs, box.text()
            assert check.save.geometry().bottom() < check.height() and not check.grab().isNull()
            check.close()
        colours = LIGHT_PALETTE if theme == "light" else DARK_PALETTE
        for ink in ("check_line", "check_ink", "check_red"):
            for paper in ("check_paper", "check_tint"):
                assert contrast(colours[ink], colours[paper]) >= 4.5, (ink, paper)
    finally:
        apply_appearance("dark", 1.0)


def test_quotes_and_steps_in_the_chat_and_deliveries_on_home(window) -> None:
    from interface.components.list_row import ElidedLabel

    chat, shop = window._chat_page, window._orchestrator.workshop
    job = shop.add_job(PrintJob(0, "Dragão", ml=20, minutes=60, due_at=datetime.now(UTC)))
    window._switch_page(window.PAGE_CHAT)
    assert chat.send_prompt("quanto cobrar por 45 ml e 6h30, com 2h de pintura?")
    said = chat._message_widgets[-1].content
    assert not chat.is_generating and "Cobre **R$" in said and "| Pintura | R$ 60,00 |" in said
    chat.send_prompt("terminei de imprimir o dragão")
    assert shop.job(job.id).stage == "finish" and "acabamento" in chat._message_widgets[-1].content
    window._switch_page(window.PAGE_HOME)
    rows = [label.full_text() for label in window._home_page._briefing.findChildren(ElidedLabel)]
    assert "Entregar: Dragão" in rows


def test_no_cuts_in_the_forms_and_the_board(window) -> None:
    from tests.layout_audit import find_cuts, pump

    shop = window._orchestrator.workshop
    for stage in BOARD_STAGES:
        job = shop.add_job(
            PrintJob(0, f"Peça com um nome bem comprido {stage}", "Cliente", ml=100, minutes=1000, price=1e4)
        )
        shop.move(job.id, stage)
    for width in (760, 1000, 1280):
        window.resize(width, 720)
        for tab in range(len(window._print_page.TABS)):
            window._switch_page(window.PAGE_PRINT)
            window._print_page._tabs.set_current(tab)
            pump(10)
            assert find_cuts(window) == [], (width, tab)
        window.show_production()
        pump(10)
        assert find_cuts(window) == [], width


# ----- the bench, the bill and the bottles ----------------------------------------------------------------


def test_the_bill_says_what_the_quote_says(window) -> None:
    page = window._print_page
    page.form.set_values({"title": "Dragão", "client": "João", "ml": 95, "time": 360, "paint": 120, "extras": 8})
    rows = page.bill.rows()
    assert [amount for _name, amount, _share in rows] == [money(value) for _name, value in page._quote.lines]
    assert sum(share for *_rest, share in rows) == pytest.approx(1)
    assert len(rows) <= page.bill.LINES and "Pintura" in page.bill.accessibleName()
    tall = page.bill.height()
    page.form.set_values({"paint": 0, "extras": 0})
    assert page.bill.height() == tall  # the paper does not jump while he types
    slip, where = page.bill.slip()
    assert not slip.isNull() and where.size() == page.bill._paper().size()


def _fill(page) -> None:
    page.form.set_values(
        {"title": "Dragão", "client": "Ana", "ml": 50, "time": 300, "work": 20, "paint": 60, "margin": 90, "extras": 5}
    )


def test_a_blank_sheet_after_sending(window) -> None:
    page, shop = window._print_page, window._orchestrator.workshop
    resin = shop.save_resin(Resin(name="Verde", price=100, color="green"))
    page.refresh()
    _fill(page)
    page._picture, page._layers = b"x", 900
    page.choose_resin(resin.id)
    page.send_to_board()
    kept = {"title": "", "client": "", "resin": resin.id, "ml": 0, "time": 0, "work": 0, "paint": 0}
    assert page.form.values() == {**kept, "margin": 50, "prints": 1, "pieces": 1, "extras": 0}
    assert page._picture == b"" and page._layers == 0 and page.bill.rows() == [] and not page._to_board.isEnabled()
    assert not page.more.isVisibleTo(page) and "arraste" in page._file_note.text()
    assert shop.jobs()[0].title == "Dragão" and shop.jobs()[0].price > 0  # the order kept everything
    page.form.set_values({"title": "Goblin", "ml": 10, "time": 60})
    page.send_to_board()
    assert [job.title for job in shop.jobs()] == ["Goblin", "Dragão"]


def test_the_bill_is_torn_off_then_the_page_changes_then_it_hangs(window, monkeypatch) -> None:
    from interface.components import ticket_flight as flight
    from tests.layout_audit import pump

    monkeypatch.setattr("interface.main_window.reduced_motion", lambda: False)
    page, shop, board = window._print_page, window._orchestrator.workshop, window._notebook_page.production
    shop.add_job(PrintJob(0, "Antigo"))
    _fill(page)
    page.send_to_board()
    scene = window._flight
    scene._timer.stop()  # by hand from here
    assert [job.title for job in shop.jobs()] == ["Dragão", "Antigo"]  # safe already, whatever happens

    def titles() -> list[str]:
        return [card.job.title for card in board.kanban.cards("todo")]

    def until(moment: float) -> None:
        while scene.seconds < moment:
            scene.advance(0.02)

    until(flight.SWITCH_AT - 0.05)
    assert window._stack.currentIndex() == window.PAGE_PRINT  # first the paper comes off
    assert page.form.values()["title"] == "" and scene._bits
    until(flight.SWITCH_AT + 0.05)
    assert window._stack.currentIndex() == window.PAGE_NOTEBOOK and titles() == ["Antigo"]  # still in the hand
    pump(5)
    until(flight.FLY_AT + 0.05)
    new = board.kanban.cards("todo")[0]
    assert titles() == ["Dragão", "Antigo"] and new.isHidden()  # there is room for it, and nothing in it
    board.refresh()  # the clock ticking meanwhile does not show it early
    assert new.isHidden() and not scene.grab().isNull()
    until(flight.TOTAL_S + 0.01)
    assert not new.isHidden() and window._flight is None
    assert window._notebook_page._tabs.button(5).text() == "Produção 2"
    assert "Dragão" in window._toast._text.text()


def test_a_click_or_a_resize_goes_to_the_end(window, monkeypatch) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    monkeypatch.setattr("interface.main_window.reduced_motion", lambda: False)
    page, board = window._print_page, window._notebook_page.production
    for skip in ("click", "resize"):
        window._switch_page(window.PAGE_PRINT)
        _fill(page)
        page.send_to_board()
        if skip == "click":
            QTest.mouseClick(window._flight, Qt.MouseButton.LeftButton)
        else:
            window.resize(window.width() + 40, window.height())
        assert window._flight is None and window._stack.currentIndex() == window.PAGE_NOTEBOOK
        assert not board.kanban.cards("todo")[0].isHidden()
    assert len(board.kanban.cards("todo")) == 2


def test_the_paper_never_jumps() -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QRect

    from interface.components.ticket_flight import HANG_AT, TOTAL_S, moment

    start, end = QRect(1200, 100, 590, 520), QRect(160, 285, 302, 153)
    before, step = moment(0.0, start, end), 0.004
    assert before.centre == pytest.approx((1495, 360)) and before.angle == 0
    for number in range(1, round(TOTAL_S / step)):
        now = moment(number * step, start, end)
        assert abs(now.centre[0] - before.centre[0]) < 22 and abs(now.centre[1] - before.centre[1]) < 14, number * step
        assert abs(now.size[0] - before.size[0]) < 6 and abs(now.lift - before.lift) < 0.08, number * step
        assert abs(now.angle - before.angle) < 1.1 and now.card >= before.card, number * step
        before = now
    last = moment(TOTAL_S, start, end)
    assert last.centre == pytest.approx((311, 361.5)) and last.size == (302, 153) and (last.angle, last.card) == (0, 1)
    assert moment(HANG_AT + 0.3, start, end).from_top


def test_a_bottle_from_the_shelf_goes_into_the_quote(window) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    page, shop = window._print_page, window._orchestrator.workshop
    shop.save_resin(Resin(name="A cinza", price=100, stock_ml=100, color="grey"))
    green = shop.save_resin(Resin(name="B verde", price=300, stock_ml=0, color="green"))
    window.resize(1500, 900)
    page.refresh()
    page.form.set_values({"ml": 100, "time": 60})
    cheap, scene = page._quote.price, page.picture
    assert [(b.name, b.level) for b in scene.bottles] == [("A cinza", pytest.approx(0.1)), ("B verde", None)]
    QTest.mouseClick(scene, Qt.MouseButton.LeftButton, pos=scene.bottle_rect(1).center())
    assert page.form.combo("resin").currentData() == green.id == scene.chosen and page._quote.price > cheap
    assert scene.bottle_at(QPoint(2, 2)) is None and not scene.bottle_rect(99).isValid()
    page._bottles[green.id].click()  # in the tab, it opens the resin to change it
    assert page.resin_form.values()["name"] == "B verde" and page._bottles[green.id].isChecked()
    assert not page._bottles[0].isChecked()


def test_he_does_what_the_printer_needs(window) -> None:
    scene = window._print_page.picture
    scene._rehearsal, scene._cheer_until = None, 0.0

    def busy_with() -> set[str]:
        found = set()
        for turn in range(12):
            scene._seconds = turn * 7.0 + 1
            found.add(scene.doing())
        return found

    scene.show_progress(None)
    scene.set_wear(0.1, 0.1)
    assert "executing" in busy_with() and "wrench" not in busy_with()
    scene.set_wear(0.1, 0.95)
    assert busy_with() == {"wrench", "worried"}
    scene.show_progress(0.5)
    assert "inspecting" in busy_with() and "wrench" not in busy_with()  # not while it prints
    for wear in (0.0, 0.5, 1.0, 1.7):
        scene.set_wear(wear, wear)
        scene.advance(0.2)
        assert not scene.grab().isNull()


def test_worn_parts_look_worn() -> None:
    from interface.components.resin_printer import paint_printer

    new = paint_printer(0.5, 0.1, True, "grey")
    assert paint_printer(0.5, 0.1, True, "grey", 0.0, 1.0, 0.0) != new
    assert paint_printer(0.5, 0.1, True, "grey", 0.0, 0.0, 1.0) != new
    assert paint_printer(0.5, 0.1, True, "grey", 0.0, 0.0, 0.0) == new


# ----- the photo, the three steps and the picture for the customer --------------------------------------------


def _drawing(side: int = 200):
    """A ball standing on a thicket of thin rods, as a slicer shows it."""
    import numpy as np

    y, x = np.mgrid[0:side, 0:side]
    ball = (x - 100) ** 2 + (y - 60) ** 2 < 45**2
    rods = (y > 95) & (y < 180) & (x > 60) & (x < 140) & ((x + y) % 6 < 2)
    grey = np.where(ball, 120 + (100 - x), np.where(rods, 200, 0)).clip(0, 255).astype(np.uint16)
    return grey, ball, rods


def _with_preview(kind: str = "ctb") -> bytes:
    grey, _ball, _rods = _drawing()
    words, flat = [], (grey >> 3).ravel().tolist()
    place = 0
    while place < len(flat):
        run = 1
        while place + run < len(flat) and flat[place + run] == flat[place] and run < 4000:
            run += 1
        color = flat[place] << 11 | flat[place] << 6 | flat[place]
        words += [color | 0x20, 0x3000 | (run - 1)] if run > 1 else [color]
        place += run
    data = struct.pack(f"<{len(words)}H", *words)
    ctb = bytearray(400)
    struct.pack_into("<II", ctb, 0, 0x12FD0086, 3)
    struct.pack_into("<f", ctb, 28, 42.5)
    struct.pack_into("<I", ctb, 60, 200)
    struct.pack_into("<I", ctb, 68, 850)
    struct.pack_into("<I", ctb, 76, 14400)
    struct.pack_into("<I", ctb, 84, 120)
    struct.pack_into("<f", ctb, 140, 38.5)
    struct.pack_into("<4I", ctb, 200, 200, 200, 400, len(data))
    return bytes(ctb) + data


@pytest.fixture
def photo(tmp_path: Path) -> bytes:
    (tmp_path / "bola.ctb").write_bytes(_with_preview())
    return read_print_file(tmp_path / "bola.ctb").picture


def test_the_piece_is_told_from_its_supports() -> None:
    import numpy as np

    from core.print_files import _body

    grey, ball, rods = _drawing()
    body = _body(grey.astype(np.float64), ball | rods)
    assert (body & ball).sum() > ball.sum() * 0.93 and (body & rods & ~ball).sum() < rods.sum() * 0.12
    thin = _body(grey.astype(np.float64), rods)  # nothing but rods: better all of it than nothing
    assert thin.sum() == rods.sum()


def test_the_photo_of_the_piece(photo: bytes, tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from interface.components.piece import piece_image, piece_rows

    assert photo.startswith(b"\x89PNG") and len(photo) < 60_000
    green, red = piece_image(photo, "green", 60), piece_image(photo, "red", 60)
    assert green is not None and red is not None and green != red and max(green.width(), green.height()) == 60
    near = piece_image(photo, "green", 60, close=True, rods=False)
    assert near is not None and abs(near.width() - near.height()) <= 4  # only the ball
    rows = piece_rows(photo)
    assert rows is not None and {len(row) for row in rows} == {18} and len(rows) <= 24
    assert piece_image(b"", "grey", 40) is None and piece_image(b"nada", "grey", 40) is None
    assert piece_rows(b"") is None
    # A broken picture never stops the quote.
    broken = bytearray(_with_preview())
    struct.pack_into("<4I", broken, 200, 90000, 90000, 400, 10)
    (tmp_path / "ruim.ctb").write_bytes(bytes(broken))
    found = read_print_file(tmp_path / "ruim.ctb")
    assert found.picture == b"" and found.ml == pytest.approx(38.5)


def test_an_older_board_gets_room_for_the_photo(tmp_path: Path, photo: bytes) -> None:
    import sqlite3

    path = tmp_path / "old.db"
    Workshop(DatabaseManager(db_path=path)).add_job(PrintJob(0, "Busto"))
    with sqlite3.connect(path) as old:
        old.execute("ALTER TABLE print_jobs DROP COLUMN picture")
        old.execute("PRAGMA user_version = 8")
    old.close()
    shop = Workshop(DatabaseManager(db_path=path))
    assert [(job.title, job.picture) for job in shop.jobs()] == [("Busto", b"")]
    assert shop.add_job(PrintJob(0, "Bola", picture=photo)).picture == photo


def test_the_photo_goes_with_the_order(window, tmp_path: Path) -> None:
    page, shop = window._print_page, window._orchestrator.workshop
    (tmp_path / "Bola.ctb").write_bytes(_with_preview())
    page.open_file(tmp_path / "Bola.ctb")
    _wait(lambda: page.form.number("ml") > 0)
    assert page.form.control("time").text() == "4h" and page.picture._piece != ()
    without = page.bill.grab().toImage()
    page.bill.set_photo(b"", "grey")
    assert page.bill.grab().toImage() != without
    page.recalculate()
    page.send_to_board()
    _hung(window)
    job = shop.jobs()[0]
    assert job.picture
    card = window._notebook_page.production.kanban.cards("todo")[0]
    assert card.title.geometry().right() < card.width() - card.PHOTO  # the words leave it room
    assert not card.grab().isNull()


def test_less_used_fields_wait_but_never_hide_what_counts(window) -> None:
    page = window._print_page
    assert not page.more.isVisibleTo(page) and page.steps["piece"].title.text() == "A peça"
    page._more.click()
    assert page.more.isVisibleTo(page) and page._more.text() == "Menos opções"
    page._more.click()
    page.form.set_values({"ml": 10, "time": 60, "pieces": 3})
    assert page.more.isVisibleTo(page)  # it changes the price: it is shown
    page._margin.setValue(120)
    assert page.form.number("margin") == 120 and page._quote.profit > page._quote.cost
    page.form.set_values({"margin": 500})
    assert page.form.number("margin") == 500 and page._margin.value() == 200  # the slider ends before


def test_times_can_be_typed_in_several_ways(window) -> None:
    box = window._print_page.form.control("time")
    for typed, minutes in (("6h25", 385), ("6:25", 385), ("6,5h", 390), ("90 min", 90), ("3h", 180)):
        box.lineEdit().setText(typed)
        box.interpretText()
        assert box.value() == minutes, typed


def test_the_customer_sees_the_price_and_never_the_costs(window, photo: bytes, tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication

    from interface.components.client_bill import ClientBillDialog, ClientQuote, client_text

    i18n = window._orchestrator.i18n
    due = datetime(2027, 1, 5, 15, tzinfo=UTC)
    quote = ClientQuote('Dragão: "azul"?', "Ana", 180.0, 2, due, photo, "blue", "Oficina X", payment="Pix", days=7)
    words = client_text(i18n, quote)
    assert "R$ 180,00" in words and "R$ 90,00" in words and "05/01/2027" in words and "Oficina X" in words
    assert "Pagamento: Pix" in words and "Válido até" in words
    assert not any(cost in words for cost in ("Custo", "Lucro", "Resina"))
    told: list[str] = []
    dialog = ClientBillDialog(i18n, quote, told.append, window)
    assert dialog.image.width() == 1080 and dialog.image.height() > 1200
    assert dialog.suggested_path().name == "Orçamento - Dragão   azul.png"
    dialog.save_to(tmp_path / "o.png")
    assert (tmp_path / "o.png").stat().st_size > 5000 and "o.png" in told[-1]
    dialog.save_to(tmp_path / "sem fim")
    assert (tmp_path / "sem fim.png").exists()
    dialog.save_to(tmp_path / "nenhuma" / "o.png")
    assert "Não consegui" in told[-1]
    dialog.copy_image()
    assert QApplication.clipboard().image().width() == 1080
    plain = ClientBillDialog(i18n, ClientQuote("Busto", "", 50.0), told.append, window)
    assert plain.image.height() < dialog.image.height() - 400  # no empty frame without a photo, nor empty lines


def test_the_last_words_of_a_quote_and_what_is_kept_of_them(window, photo: bytes, tmp_path: Path) -> None:
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    from interface.components.client_bill import ClientBillDialog

    orch, production = window._orchestrator, window._notebook_page.production
    job = orch.workshop.add_job(PrintJob(0, "CAPITA LUA_Plate 1", "Ana", price=50, pieces=2, picture=photo))
    orch.update_settings(workshop=WorkshopRules(shop_name="Oficina X", hour_price=33).model_dump())
    quote = production.client_quote(job)
    assert (quote.shop, quote.price, quote.number, quote.days) == ("Oficina X", 50, job.id, 7)
    assert "Orçamento para o cliente" in [action.text() for action in production.menu_for(job).actions()]
    told: list[str] = []
    dialog = ClientBillDialog(orch.i18n, quote, told.append, production, production.shop_told.emit)
    assert dialog.fields["title"].text() == "Capita Lua"
    before = dialog.image.copy()
    dialog.fields["contact"].setText("(00) 90000-0000")
    dialog.fields["payment"].setText("Pix")
    dialog.fields["delivery"].setText("em 5 dias úteis")
    dialog.days.setValue(0)
    dialog.copy_words()  # at once: what was just written is in it
    words = QApplication.clipboard().text()
    assert "Capita Lua" in words and "em 5 dias úteis" in words and "(00) 90000-0000" in words
    assert "Válido" not in words and dialog.image != before
    rules = orch.settings.workshop
    assert (rules.shop_contact, rules.quote_payment, rules.quote_days) == ("(00) 90000-0000", "Pix", 0)
    assert rules.shop_name == "Oficina X" and rules.hour_price == 33
    assert orch.workshop.job(job.id).title == "CAPITA LUA_Plate 1"  # the order itself is not changed
    page = window._print_page
    page.refresh()
    page.keep_prices()  # the prices form does not know the contact: it stays
    assert orch.settings.workshop.shop_contact == "(00) 90000-0000"

    mine = QImage(300, 500, QImage.Format.Format_RGB32)
    mine.fill(0xCC7744)
    mine.save(str(tmp_path / "foto.png"))
    dialog = ClientBillDialog(orch.i18n, production.client_quote(job), told.append, production)
    drawn = dialog.image.copy()
    dialog.use_picture("photo", str(tmp_path / "foto.png"))
    assert dialog.image.pixelColor(540, 640).name() == "#cc7744"
    dialog.use_picture("photo", "")
    assert dialog.image == drawn
    (tmp_path / "x.png").write_text("not a picture")
    dialog.use_picture("logo", str(tmp_path / "x.png"))
    assert "x.png" in told[-1] and dialog.image == drawn
    dialog.use_picture("logo", str(tmp_path / "foto.png"))
    assert dialog.image != drawn


@pytest.mark.parametrize(
    ("written", "name"),
    [
        ("CAPITA LUA_Plate 1", "Capita Lua"),
        ("DRAGAO DE GELO_supported_Plate 2", "Dragao de Gelo"),
        ("busto_do_mago.stl", "busto do mago"),
        ("Miniaturas de RPG (6)", "Miniaturas de RPG (6)"),
        ("MESA DE RPG", "Mesa de RPG"),
        ("Suporte de fone", "Suporte de fone"),
        ("Unsupported", "Unsupported"),
        ("Plate 1", "Plate 1"),
        ("", ""),
    ],
)
def test_the_name_of_a_file_becomes_the_name_of_a_piece(written: str, name: str) -> None:
    from core.workshop import piece_name

    assert piece_name(written) == name


def test_a_question_typed_on_the_board_is_not_an_order(window, monkeypatch) -> None:
    page, asked = window._notebook_page, []
    monkeypatch.setattr(window._chat_page, "send_prompt", lambda text: asked.append(text) or True)
    window.show_production()
    page.input.setText("quanto lucrei este mês?")
    assert page._add.text() == "Perguntar" and not page._understood.isVisibleTo(page)
    page.add_written()  # no room on the screen here: it goes to the chat
    assert asked == ["quanto lucrei este mês?"] and window._orchestrator.workshop.jobs() == []
    assert window._stack.currentIndex() == window.PAGE_CHAT and page.input.text() == "" and page._add.text() == "Colar"
