"""The room behind the production board and what Bardo does in it."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from core.workshop import BOARD_STAGES, PrintJob
from interface.components.bard_pose import ANIMATIONS, WRENCH_BOLT, pose_at
from interface.components.workshop_room import SLOT, Routine, WorkshopRoom
from tests.test_ui_smoke import _get_qapp


def test_the_round_visits_every_bench_and_looks_after_the_printer() -> None:
    routine = Routine()
    acts = [routine.next() for _ in range(len(routine.tour()))]
    assert [act.stage for act in acts[:5]] == list(BOARD_STAGES)
    assert {"shaking", "wrench", "painting", "sanding", "packing", "sweeping"} <= {act.animation for act in acts}
    assert all(act.animation in ANIMATIONS for act in acts)
    assert routine.next() == acts[0]  # and over again
    routine.counts["paint"], routine.printing = 3, True
    tour = {act.animation: act for act in routine.tour()}
    assert tour["painting"].seconds > tour["sanding"].seconds  # longer where there is work
    assert "inspecting" in tour and "wrench" in tour  # watches the print, still does the upkeep


def test_he_goes_where_something_arrived() -> None:
    routine = Routine()
    routine.next()
    routine.visit("finish")
    assert routine.next().stage == "finish" and routine.next().stage == "paint"
    assert routine.next().stage == "deliver"
    routine.visit("delivered")  # not a bench
    assert routine.next().animation == "sweeping"


def test_the_wrench_stays_on_its_bolt() -> None:
    import math

    for step in range(40):
        pose = pose_at("wrench", step * 0.05)
        a = math.radians(pose.item_angle)
        tip = (pose.hand_r[0] + 9 * math.cos(a), pose.hand_r[1] + 9 * math.sin(a))
        assert tip == pytest.approx(WRENCH_BOLT)


@pytest.fixture
def room(monkeypatch):
    _get_qapp()
    monkeypatch.setattr("interface.components.workshop_room.reduced_motion", lambda: False)
    widget = WorkshopRoom()
    widget.resize(1130, 540)
    widget.show()
    widget._timer.stop()
    yield widget
    widget.close()


def test_he_really_walks_the_whole_round(room: WorkshopRoom) -> None:
    room.set_orders({"finish": 1}, 0.4, "purple")
    seen, lute = set(), False
    for _ in range(1500):  # two and a half minutes
        room.advance(0.1)
        seen.add(room.performer.animation)
        lute = lute or room.performer.lute
        assert -1 <= room.performer.x * 2 <= room.width() / room.scale
    assert {"shaking", "inspecting", "painting", "sanding", "carry_box", "packing", "wrench", "executing"} <= seen
    assert lute
    assert not room.grab().isNull()


def test_moving_an_order_calls_him_and_delivering_makes_him_happy(room: WorkshopRoom) -> None:
    room.advance(0.1)
    room.visit("paint")
    assert room.act is not None and room.act.stage == "paint"
    assert room.performer.animation == "walk_no_lute"  # at once, not when he is done with the last thing
    for _ in range(120):
        room.advance(0.1)
        if room.performer.animation == "painting":
            break
    assert room.performer.x == pytest.approx(room.stand("paint"))
    room.cheer()
    assert room.performer.animation == "celebrate"
    room.resize(1690, 760)  # a larger room: he is still beside the same bench
    assert room.scale == 4 and room.performer.x == pytest.approx(room.stand("paint"))


def test_the_room_gives_way_to_the_orders() -> None:
    for width in range(560, 2600, 40):
        for height in range(200, 1300, 50):
            scale = WorkshopRoom.scale_for(width, height)
            assert 76 * scale <= height * 0.47
            assert not scale or width / 5 >= SLOT * scale - 5
    assert WorkshopRoom.scale_for(1100, 250) == 0  # a short window: only the wall


def test_a_quiet_picture_without_motion(monkeypatch) -> None:
    _get_qapp()
    monkeypatch.setattr("interface.components.workshop_room.reduced_motion", lambda: True)
    widget = WorkshopRoom()
    widget.resize(1130, 540)
    widget.show()
    assert not widget._timer.isActive() and widget.act is not None
    assert widget.performer.animation == widget.act.animation and not widget.grab().isNull()
    widget.close()


def test_the_room_rests_when_nobody_sees_it(tmp_path: Path, monkeypatch) -> None:
    from tests.layout_audit import demo_window, pump

    _get_qapp()
    monkeypatch.setattr("interface.components.workshop_room.reduced_motion", lambda: False)
    window = demo_window(tmp_path)
    try:
        window.resize(1280, 800)
        window.show_production()
        pump(20)
        production = window._notebook_page.production
        room, shop = production.room, window._orchestrator.workshop
        assert room.scale and room._timer.isActive()
        # The orders end where the room begins.
        assert production._scroll.geometry().bottom() < room.geometry().bottom() - room.room_height() + 2
        job = shop.add_job(PrintJob(0, "Busto", ml=5, minutes=60, price=1234.5))
        pump(5)
        assert room.routine.counts["todo"] == 1 and room.act.stage == "todo"
        shop.move(job.id, "paint")  # as the chat does
        pump(5)
        assert room.act.stage == "paint"
        card = production.kanban.cards("paint")[0]
        assert card.price.text() == "R$ 1234" and "1.234,50" in card.price.toolTip()
        production.move_job(job.id, "delivered")
        assert room.performer.animation == "celebrate"
        window._notebook_page._tabs.set_current(0)
        assert not room._timer.isActive()
    finally:
        window.close()


def test_words_on_the_orders_can_be_read() -> None:
    from interface.styles.tokens import DARK_PALETTE, LIGHT_PALETTE, contrast

    for colours in (LIGHT_PALETTE, DARK_PALETTE):
        for band in ("note", "note_blue", "note_pink", "note_green"):
            assert contrast(colours["note_text"], colours[band]) >= 4.5, band
        for ink in ("check_ink", "check_line", "check_red"):
            assert contrast(colours[ink], colours["check_paper"]) >= 4.5, ink


# ----- the details ------------------------------------------------------------------------------


def test_curing_comes_before_painting() -> None:
    assert BOARD_STAGES == ("todo", "doing", "finish", "paint", "deliver")


def test_the_benches_follow_the_columns(room: WorkshopRoom) -> None:
    benches = [room.bench_x(stage) for stage in BOARD_STAGES]
    assert benches == sorted(benches) and room.bench_x("finish") < room.bench_x("paint")
    assert room.bench_x("finish") < room._clock_x() < room.bench_x("paint") < room._window_x()


def test_the_cat_sleeps_walks_and_comes_for_the_music() -> None:
    from interface.components.workshop_room import Cat

    cat, spots = Cat(seed=1), [100.0, 40.0, 220.0]
    seen = set()
    for _ in range(3000):
        cat.step(0.1, spots, None)
        seen.add(cat.doing)
        assert cat.x is not None and 40 <= cat.x <= 220
        rows = cat.rows()
        assert len({len(row) for row in rows}) == 1  # every row of the drawing is as wide
    assert seen == {"sleep", "sit", "walk"}
    cat.x = 220.0
    arrived = [step for step in range(140) if cat.step(0.1, spots, 60.0)]
    assert len(arrived) == 1 and arrived[0] * 0.1 < 8 and cat.x == 60.0 and cat.doing == "sit"
    cat.step(5.0, spots, 60.0)
    assert cat.doing == "sit"  # listens to the end


def test_petting_the_cat_and_bothering_bardo(room: WorkshopRoom) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    room.advance(0.1)
    room.effects.clear()
    QTest.mouseClick(room, Qt.MouseButton.LeftButton, pos=room._cat_rect().center())
    assert room.cat.doing == "sit" and {p.kind for p in room.effects.particles} == {"heart"}
    called = []
    room.clicked.connect(lambda: called.append(True))
    him = room._bard_rect().center() - QPoint(0, 20)
    QTest.mouseMove(room, him)
    assert room.pointed and room.cursor().shape() == Qt.CursorShape.PointingHandCursor
    QTest.mouseClick(room, Qt.MouseButton.LeftButton, pos=him)
    assert called == [True]
    room.start_talk()
    assert room.performer.animation == "wave"
    room.end_talk()
    assert room.performer.animation == "walk_no_lute"  # back to work


def test_delivered_orders_fill_the_shelf(room: WorkshopRoom) -> None:
    empty = room._still_picture().toImage()
    room.set_delivered([7])
    one = room._still_picture().toImage()
    assert one != empty
    room.set_delivered(list(range(40)))
    assert room.delivered == tuple(range(25, 40))  # the last ones; the shelf is not endless


def test_the_scenery_moves_slower_than_he_does(room: WorkshopRoom, monkeypatch) -> None:
    from interface.components import workshop_art as art

    painted = []
    real = art.picture
    monkeypatch.setattr(art, "picture", lambda *a: painted.append(1) or real(*a))
    for _ in range(30):  # one second
        room.advance(1 / 30)
        room.grab()
    assert 5 <= len(painted) <= 10


def test_every_piece_and_picture_can_be_drawn() -> None:
    from interface.components import bard_art
    from interface.components import workshop_art as art

    assert set(art.DAY) == set(art.NIGHT)
    for rows in art.MINIS:
        assert len({len(row) for row in rows}) == 1
        assert {mark for row in rows for mark in row} - {"."} <= set(bard_art.COLORS)
    for rows in (*art.CAT_WALK, art.CAT_SIT, art.CAT_BLINK, art.CAT_SLEEP, art.CAT_BREATH):
        assert {mark for row in rows for mark in row} - {"."} <= set(bard_art.COLORS)
    for night, colors in ((False, art.DAY), (True, art.NIGHT)):
        for second in range(0, 40):  # the bird, the falling star and the clouds included
            image = art.picture(
                60, art.ROOM_H, lambda ink, s=second, n=night, c=colors: art.paint_sky(ink, 10, s, n, c)
            )
            assert image.pixelColor(35, 25).alpha() == 0  # nothing flies out of the window
            assert image.pixelColor(5, 25).alpha() == 0


# ----- taking an order to the next rail -------------------------------------------------------------


@pytest.fixture
def board(tmp_path: Path, monkeypatch):
    from tests.layout_audit import demo_window, pump

    _get_qapp()
    for module in ("components.workshop_room", "pages.production"):
        monkeypatch.setattr(f"interface.{module}.reduced_motion", lambda: False)
    window = demo_window(tmp_path)
    window.resize(1500, 900)
    shop = window._orchestrator.workshop
    for title, stage in (("Dragão", "doing"), ("Busto", "finish"), ("Chaveiro", "deliver")):
        job = shop.add_job(PrintJob(0, title, "Ana", ml=10, minutes=60, price=50))
        shop.update_job(job.id, stage=stage)
    window.show_production()
    pump(15)
    production = window._notebook_page.production
    production.room._timer.stop()  # by hand from here
    yield production
    window.close()


def _titles(production, stage: str) -> list[str]:
    return [card.job.title for card in production.kanban.cards(stage) if not card.isHidden()]


def _until(production, phase: str, limit: float = 15.0) -> float:
    spent = 0.0
    while production.courier.phase != phase:
        production.room._timer.stop()
        production.room.advance(0.03)
        spent += 0.03
        assert spent < limit, phase
    return spent


def test_he_fetches_the_order_carries_it_and_hangs_it(board) -> None:
    shop, room = board._shop, board.room
    card = board.kanban.cards("doing")[0]
    card.next.click()
    job = shop.job(card.job.id)
    assert job.stage == "finish" and job.counted  # kept at once, whatever happens to the scene
    assert _titles(board, "doing") == ["Dragão"]  # it hangs there until he comes
    assert not board.kanban.cards("doing")[0].isEnabled()  # an impatient second click does nothing
    board.refresh()
    assert _titles(board, "doing") == ["Dragão"] and board.kanban.cards("doing")[0].job.stage == "doing"

    _until(board, "falling")
    assert room.performer.x == pytest.approx(room.stand("doing")) and room.performer.animation == "catch"
    assert _titles(board, "doing") == [] and _titles(board, "finish") == ["Busto"]
    assert not board.courier.grab().isNull()
    _until(board, "carrying")
    for _ in range(12):
        room.advance(0.03)
    assert room.performer.animation == "carry_ticket" and room.animator.pose.item == "ticket"
    room.visit("todo")  # something else arrives: he finishes this first
    assert room.performer.load == "carry_ticket"
    _until(board, "rising")
    assert room.performer.x == pytest.approx(room.stand("finish")) and room.performer.animation == "hang"
    assert len(board.kanban.cards("finish")) == 2 and _titles(board, "finish") == ["Busto"]  # its place is ready
    _until(board, "swinging")
    _until(board, "")
    assert _titles(board, "finish") == ["Busto", "Dragão"] and not board.courier.busy
    assert all(card.isEnabled() for card in board.kanban.cards())
    assert room.performer.load is None or room.performer.load == "carry_box"


def test_a_delivered_order_becomes_a_piece_on_the_shelf(board) -> None:
    room, before = board.room, board.room.delivered
    said: list[str] = []
    board.told.connect(said.append)
    card = board.kanban.cards("deliver")[0]
    card.next.click()
    assert board._shop.job(card.job.id).stage == "delivered" and _titles(board, "deliver") == ["Chaveiro"]
    _until(board, "rising")
    assert room.delivered == before and said == []  # not there yet
    goal = room.shelf_place()
    assert 0 < goal.x() < room.width() and goal.bottom() <= room.height() - room.room_height()
    _until(board, "")
    assert room.delivered == (*before, card.job.id) and "Chaveiro" in said[0]
    for _ in range(20):
        room.advance(0.03)
    assert room.performer.animation == "celebrate" and _titles(board, "deliver") == []


def test_a_second_order_does_not_wait_for_the_first(board) -> None:
    first, second = board.kanban.cards("doing")[0], board.kanban.cards("deliver")[0]
    first.next.click()
    _until(board, "carrying")
    second.next.click()
    assert _titles(board, "finish") == ["Busto", "Dragão"]  # the first one is where it belongs
    assert board.courier.errand.job_id == second.job.id
    board.courier.finish()
    assert board._shop.jobs() and [j.title for j in board._shop.delivered()] == ["Chaveiro"]


def test_leaving_resizing_or_dragging_never_loses_an_order(board) -> None:
    from tests.layout_audit import pump

    window = board.window()
    for stop in ("leave", "resize", "drag"):
        card = next(c for c in board.kanban.cards() if c.job.title == "Dragão")
        goal = card.job.next_stage
        board._advance(card.job.id)
        _until(board, "falling")
        if stop == "leave":
            window._notebook_page._tabs.set_current(0)
            window.show_production()
        elif stop == "resize":
            window.resize(window.width() + 60, window.height())
        else:
            board.move_job(board.kanban.cards("deliver")[0].job.id, "todo")
        pump(3)
        assert not board.courier.busy and "Dragão" in _titles(board, goal), stop
        board.room._timer.stop()


def test_without_motion_the_order_is_simply_there(board, monkeypatch) -> None:
    monkeypatch.setattr("interface.pages.production.reduced_motion", lambda: True)
    board.kanban.cards("doing")[0].next.click()
    assert not board.courier.busy and _titles(board, "finish") == ["Busto", "Dragão"]


def test_the_paper_in_the_air_never_jumps() -> None:
    from PySide6.QtCore import QRect

    from interface.components.courier import falling, rising

    rail, hands, small = QRect(400, 60, 300, 150), (560.0, 560.0), (52.0, 40.0)
    assert falling(0.0, rail, hands, small).centre == pytest.approx((550, 135))
    assert falling(1.0, rail, hands, small).centre == pytest.approx(hands)
    assert rising(0.0, hands, small, rail, 16).centre == pytest.approx(hands)
    assert rising(1.0, hands, small, rail, 16).centre == pytest.approx((550, 151))
    for move in (lambda k: falling(k, rail, hands, small), lambda k: rising(k, hands, small, rail, 16, 90.0)):
        steps = [move(n / 60) for n in range(61)]
        for one, two in pairwise(steps):
            assert abs(one.centre[0] - two.centre[0]) < 14 and abs(one.centre[1] - two.centre[1]) < 26
            assert abs(one.angle - two.angle) < 2.5
