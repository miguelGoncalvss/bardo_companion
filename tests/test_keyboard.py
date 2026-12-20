"""Keyboard navigation: Tab-only focus for buttons, F6 regions, arrows, F2/Delete, paging."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QPushButton

from ai.schemas import ChatMessage
from config.settings import SettingsStore
from core.orchestrator import BardoOrchestrator
from tests.test_ui_smoke import _get_qapp


def _key(widget, key) -> None:
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


def _window(tmp_path: Path):
    from interface.main_window import MainWindow

    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "k.db")
    orch.update_settings(first_run_done=True)
    window = MainWindow(orch)
    window.resize(1280, 800)
    window.show()
    return window, orch


def test_buttons_take_focus_from_tab_only_and_get_accessible_names(tmp_path: Path) -> None:
    app = _get_qapp()
    window, _ = _window(tmp_path)
    button = QPushButton(window)
    button.setToolTip("Enviar")
    button.show()
    app.processEvents()
    assert button.focusPolicy() == Qt.FocusPolicy.TabFocus
    assert button.accessibleName() == "Enviar"
    window.close()


def test_f6_cycles_regions_and_sidebar_arrows(tmp_path: Path) -> None:
    app = _get_qapp()
    window, _ = _window(tmp_path)
    window._switch_page(window.PAGE_CHAT)
    # The history panel appears once the chat page gets its first resize at 1280 px
    # (the "wide" band); on a busy machine that can take more than one event pass.
    app.processEvents()
    deadline = time.time() + 5
    while not window._chat_page._history_panel.list.isVisible() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    window._sidebar.focus_navigation()  # start from a known place
    visited = []
    for _ in range(4):
        window._step_region(True)
        app.processEvents()
        visited.append(QApplication.focusWidget())
    chat = window._chat_page
    assert visited[0] is chat._history_panel.list
    assert visited[1] is chat._scroll_area
    assert visited[2] is chat._input_edit
    assert visited[3] in window._sidebar._buttons  # wraps around

    window._sidebar.focus_navigation()
    start = next(i for i, b in enumerate(window._sidebar._buttons) if b.hasFocus())
    _key(window._sidebar, Qt.Key.Key_Down)
    assert window._sidebar._buttons[(start + 1) % len(window._sidebar._buttons)].hasFocus()
    _key(window._sidebar, Qt.Key.Key_Return)
    assert window._stack.currentIndex() == (start + 1) % len(window._sidebar._buttons)
    window.close()


def test_chat_list_keys_and_paging(tmp_path: Path) -> None:
    app = _get_qapp()
    window, orch = _window(tmp_path)
    chat = window._chat_page
    orch.context.append_message(ChatMessage(role="user", content="oi"))
    chat._refresh_history_list()
    seen: list[tuple[str, str]] = []
    chat._history_panel.rename_requested.disconnect()
    chat._history_panel.delete_one_requested.disconnect()
    chat._history_panel.rename_requested.connect(lambda cid: seen.append(("rename", cid)))
    chat._history_panel.delete_one_requested.connect(lambda cid: seen.append(("delete", cid)))
    _key(chat._history_panel.list, Qt.Key.Key_F2)
    _key(chat._history_panel.list, Qt.Key.Key_Delete)
    conv_id = orch.context.active_conversation.id
    assert seen == [("rename", conv_id), ("delete", conv_id)]

    pages: list[int] = []
    chat._input_edit.page_requested.connect(pages.append)
    _key(chat._input_edit, Qt.Key.Key_PageUp)
    _key(chat._input_edit, Qt.Key.Key_PageDown)
    assert pages == [-1, 1]
    app.processEvents()
    window.close()
