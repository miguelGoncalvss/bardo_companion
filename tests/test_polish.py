"""Phase 5: command palette, day separators, hover actions, live theme, 150% text."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from tests.layout_audit import demo_window, pump
from tests.test_ui_smoke import _get_qapp


@pytest.fixture
def window(tmp_path: Path):
    _get_qapp()
    w = demo_window(tmp_path)
    yield w
    w.close()


def test_command_palette_runs_pages_actions_and_chats(window) -> None:
    from interface.styles import theme

    window.show_command_palette()
    palette = window._palette
    palette.input.setText("tema")
    assert palette.results()[0] == "Tema claro"
    try:
        palette.run_current()
        assert theme.CURRENT_THEME == "light"
    finally:
        theme.apply_appearance("dark", 1.0)
    window.show_command_palette()
    palette = window._palette
    palette.input.setText("sugest")
    assert palette.results()[0].endswith("Sugestões")
    palette.input.setText("decorators")  # the demo chat's title
    assert any("decorators" in title for title in palette.results())
    window._switch_page(window.PAGE_HOME)
    palette.input.setText("decorators")
    row = next(i for i, title in enumerate(palette.results()) if "decorators" in title)
    palette.list.setCurrentRow(row)
    palette.run_current()
    assert window._stack.currentIndex() == window.PAGE_CHAT
    palette.input.setText("xyzzy nada")
    assert palette.results() == [] and palette._empty.isVisibleTo(palette)


def test_day_separators_name_yesterday_and_today(window) -> None:
    from PySide6.QtWidgets import QLabel

    conv = window._orchestrator.context.active_conversation
    yesterday = datetime.now(UTC) - timedelta(days=1)
    for message in conv.messages:
        message.timestamp = yesterday
    chat = window._chat_page
    chat._render_active_conversation()
    labels = [w.text() for w in chat._messages_container.findChildren(QLabel) if w.objectName() == "DaySeparator"]
    assert labels == ["Ontem"]
    chat._maybe_day_separator(None)  # a new message today
    labels = [w.text() for w in chat._messages_container.findChildren(QLabel) if w.objectName() == "DaySeparator"]
    assert labels[-1] == "Hoje"


def test_message_actions_show_on_hover_and_stay_on_the_latest_reply(window) -> None:
    from PySide6.QtCore import QEvent

    window._switch_page(window.PAGE_CHAT)
    pump(10)
    bubbles = window._chat_page._message_widgets
    user, reply = bubbles[0], bubbles[-1]
    assert reply.actions_shown()  # the latest reply keeps copy/regenerate visible
    assert not user.actions_shown()
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QEnterEvent

    user.enterEvent(QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    assert user.actions_shown()
    user.leaveEvent(QEvent(QEvent.Type.Leave))
    assert not user.actions_shown()


def test_live_theme_recolours_icons(window) -> None:
    from PySide6.QtWidgets import QLabel

    from interface.styles import theme

    labels = [lbl for lbl in window.findChildren(QLabel) if lbl.property("bardoIcon")]
    assert labels
    before = labels[0].pixmap().toImage()
    try:
        window.apply_theme("light")
        assert theme.CURRENT_THEME == "light"
        assert labels[0].pixmap().toImage() != before
    finally:
        theme.apply_appearance("dark", 1.0)


def test_text_goes_up_to_150_percent() -> None:
    from interface.styles.theme import UI_SCALES

    assert max(UI_SCALES) == 1.5
