"""Asking Bardo inside his workshop: the balloon, what he does meanwhile, and the chat left as it was."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest

from core.workshop import PrintJob
from interface.components.talk_balloon import TAIL, outline
from tests.layout_audit import demo_window, pump
from tests.test_ui_smoke import _get_qapp


@pytest.fixture
def window(tmp_path: Path):
    _get_qapp()
    w = demo_window(tmp_path)
    w.resize(1280, 800)
    w.show()
    w.show_production()
    pump(5)
    yield w
    w._chat_page.shutdown_worker()
    w.close()


def _talk(window):
    return window._notebook_page.production.talk


def _until(done, rounds: int = 80) -> None:
    for _ in range(rounds):
        if done():
            return
        pump(5)
    raise AssertionError("it never happened")


def _click_him(window) -> None:
    room = window._notebook_page.production.room
    QTest.mouseClick(room, Qt.MouseButton.LeftButton, pos=room._bard_rect().center())


def test_a_click_opens_the_balloon_over_his_head_and_another_closes_it(window) -> None:
    talk, board = _talk(window), window._notebook_page.production
    _click_him(window)
    balloon = talk.balloon
    assert talk.open and balloon.isVisible() and board.rect().contains(balloon.geometry())
    head = board.room.mapTo(board, board.room.head())
    assert abs(balloon.x() + balloon._tail_x - head.x()) <= 2 and balloon.geometry().bottom() <= head.y() + 4
    assert balloon.examples.isVisible() and not balloon.answer.isVisible()
    _click_him(window)
    assert not talk.open and not balloon.isVisible() and board.room._pose == ""
    _click_him(window)
    QTest.keyClick(balloon.input, Qt.Key.Key_Escape)
    assert not talk.open


def test_the_tail_ends_where_he_is() -> None:
    shape = outline(QRect(0, 0, 300, 100), 80)
    lowest = max(range(shape.count()), key=lambda i: shape.at(i).y())
    assert abs(shape.at(lowest).x() - 80) <= 16 and shape.at(lowest).y() == 99 + TAIL * 4
    assert shape.containsPoint(QPoint(150, 50), Qt.FillRule.OddEvenFill)
    assert not shape.containsPoint(QPoint(1, 1), Qt.FillRule.OddEvenFill)


def test_he_listens_thinks_and_explains(window, monkeypatch) -> None:
    talk, room = _talk(window), window._notebook_page.production.room
    monkeypatch.setattr(window._chat_page.aside, "ask", lambda _text: True)
    _click_him(window)
    assert room._pose == "listening"
    talk.ask("quanto lucrei?")
    assert room._pose == "thinking" and talk.balloon.waiting and not talk.balloon.ask_button.isEnabled()
    talk.ask("e ontem?")  # one at a time
    assert "quanto lucrei?" in talk.balloon.title.text()
    window._on_reply_progress("Você")
    assert room._pose == "writing" and talk.balloon.answer.toPlainText() == "Você"
    before = room.performer.x
    room.visit("deliver")  # an order moves meanwhile: he does not walk away
    room.advance(0.1)
    assert room.performer.x == before and room.performer.animation == "writing"
    window._on_reply_completed("Você lucrou **R$ 10**")
    assert room._pose == "idle" and "R$ 10" in talk.balloon.answer.toPlainText() and not talk.balloon.waiting
    talk.balloon.input.setText("e")
    assert room._pose == "listening"
    talk.ask("e agora?")
    window._on_reply_failed("sem conexão")
    assert room._pose == "worried" and "sem conexão" in talk.balloon.answer.toPlainText()


def test_a_long_answer_scrolls_and_a_short_one_does_not(window, monkeypatch) -> None:
    monkeypatch.setattr(window._chat_page.aside, "ask", lambda _text: True)
    talk, board = _talk(window), window._notebook_page.production
    talk.ask("quanto lucrei?")
    talk.answered("Uma linha.\n\nOutra linha que é bem mais comprida e por isso vai precisar quebrar em duas.")
    bar = talk.balloon.answer.verticalScrollBar()
    assert bar.maximum() == 0
    talk.answered("\n".join(f"- pedido {n}" for n in range(60)))
    pump(2)
    assert bar.maximum() > 0 and bar.value() == 0 and board.rect().contains(talk.balloon.geometry())


def test_the_chat_is_left_as_it_was(window) -> None:
    chat, talk = window._chat_page, _talk(window)
    context = window._orchestrator.context
    here = context.active_conversation.id
    chat.set_document_scope("manual.pdf")
    chat._input_edit.setPlainText("um rascunho")
    talk.ask("quanto lucrei este mês?")
    assert context.active_conversation.id != here and chat._composer.text() == "um rascunho"
    assert window._orchestrator.assistant.knowledge_scope is None
    _until(lambda: not talk.balloon.waiting)
    assert talk.balloon.answer.toPlainText().strip()
    room_talk = context.active_conversation.id
    _until(lambda: not chat.is_generating)
    talk.close()
    assert context.active_conversation.id == here and chat._composer.text() == "um rascunho"
    assert window._orchestrator.assistant.knowledge_scope == "manual.pdf"
    talk.ask("e no mês passado?")  # the same talk goes on
    assert context.active_conversation.id == room_talk
    _until(lambda: not chat.is_generating)
    talk.balloon.chat_button.click()
    assert window._stack.currentIndex() == window.PAGE_CHAT and context.active_conversation.id == room_talk
    assert not talk.open


def test_leaving_in_the_middle_waits_for_the_answer(window) -> None:
    chat, talk = window._chat_page, _talk(window)
    here = window._orchestrator.context.active_conversation.id
    talk.ask("quanto lucrei este mês?")
    talk.close()
    _until(lambda: not chat.is_generating and window._orchestrator.context.active_conversation.id == here)
    assert not window._room_waiting


def test_orders_move_by_talking_and_he_stays(window) -> None:
    shop, talk = window._orchestrator.workshop, _talk(window)
    job = shop.add_job(PrintJob(0, "Goblin", "Pedro"))
    talk.ask("passa o goblin para entrega")
    assert shop.job(job.id).stage == "deliver" and not talk.balloon.waiting
    assert "Goblin" in talk.balloon.answer.toPlainText() and not window._room_waiting
    window._notebook_page.production.send_job(job.id, "paint")  # with the button, in the middle of the talk
    assert shop.job(job.id).stage == "paint" and talk.open and not window._notebook_page.production.courier.busy


def test_busy_with_the_chat_he_says_so(window, monkeypatch) -> None:
    monkeypatch.setattr(type(window._chat_page), "is_generating", property(lambda _self: True))
    talk = _talk(window)
    talk.ask("quanto lucrei?")
    assert "ainda está respondendo" in talk.balloon.answer.toPlainText() and not window._room_waiting


def test_what_is_answered_at_once_reaches_the_quick_box(window) -> None:
    window._quick.show()
    window._on_quick_ask("anota comprar álcool")
    assert "álcool" in window._quick.answer.toPlainText() and not window._quick_waiting
    window._quick.hide()
