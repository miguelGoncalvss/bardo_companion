"""Five pages, Memória and Configurações tabs, settings search and autosave."""

from __future__ import annotations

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


def test_sidebar_has_five_pages_and_old_pages_live_on_as_tabs(window) -> None:
    from interface.components.sidebar import Sidebar
    from interface.pages.memory_hub import MemoryHubPage
    from interface.pages.settings_page import SettingsPage

    assert [key for _icon, key in Sidebar.NAV_ITEMS] == [
        "nav.home",
        "nav.chat",
        "nav.memory",
        "nav.knowledge",
        "nav.settings",
    ]
    assert window._stack.count() == 5
    window.show_memory_tab(MemoryHubPage.TAB_SUGGESTIONS)
    assert window._stack.currentIndex() == window.PAGE_MEMORY
    assert window._memory_hub.current_tab() == MemoryHubPage.TAB_SUGGESTIONS
    window.show_settings_tab(SettingsPage.TAB_TOOLS)
    assert window._settings_page._stack.currentWidget() is window._tools_page


def test_unanswered_memory_offer_waits_in_suggestions(window) -> None:
    orch = window._orchestrator
    chat = window._chat_page
    chat._offer_suggestion(("Gosto de café sem açúcar", "preference"))
    chat._hide_suggestion()  # e.g. the user sent another message instead of answering
    assert orch.memory_suggestions() == [("Gosto de café sem açúcar", "preference")]
    hub = window._memory_hub
    window.show_memory_tab(hub.TAB_SUGGESTIONS)
    pump(10)
    assert hub._tabs.button(hub.TAB_SUGGESTIONS).text().endswith("2")  # 1 offer + 1 conflict (SP × Campinas)
    hub.suggestions._accept("Gosto de café sem açúcar", "preference")
    assert orch.memory_suggestions() == []
    assert any(m.content == "Gosto de café sem açúcar" for m in orch.long_term.list_memories())


def test_settings_search_finds_sections_across_tabs(window) -> None:
    page = window._settings_page
    window.show_settings_tab(page.TAB_BASIC)
    visible = lambda: [title.text() for _tab, box, title in page._sections if box.isVisibleTo(page) and title.text()]  # noqa: E731
    assert "Conexão com o Ollama" not in visible()
    page._search.setText("temperatura")  # lives in Avançado
    pump(5)
    assert visible() == ["Modelo e memória"]
    page._search.setText("tema")  # Aparência, not "sistema" in the tools tab
    pump(5)
    assert visible() == ["Aparência"] and not page._tools_result.isVisibleTo(page)
    page._search.setText("pastas liberadas")
    pump(5)
    assert page._tools_result.isVisibleTo(page)


def test_settings_save_themselves(window) -> None:
    page = window._settings_page
    orch = window._orchestrator
    assert orch.settings.notify_on_reply is True
    page._notify_check.setChecked(False)
    page._save_timer.timeout.emit()  # the debounce timer firing
    assert orch.settings.notify_on_reply is False
    assert page._saved_label.isVisibleTo(page)


def test_tools_have_human_names(window) -> None:
    names = {label.property("toolName"): label.text() for label in window._tools_page._tool_names}
    assert names["get_system_info"] == "Informações do sistema"
    assert names["web_search"] == "Pesquisar na internet"
    assert all("_" not in text for text in names.values())


def test_new_chat_and_theme_are_one_click_away(window) -> None:
    from interface.styles import theme

    window._switch_page(window.PAGE_SETTINGS)
    old_id = window._orchestrator.context.active_conversation.id
    window._sidebar._new_chat_btn.click()
    assert window._stack.currentIndex() == window.PAGE_CHAT
    assert window._orchestrator.context.active_conversation.id != old_id
    try:
        window._sidebar._theme_btn.click()
        assert theme.CURRENT_THEME == "light" and window._orchestrator.settings.theme == "light"
        assert window._settings_page._theme_combo.currentData() == "light"
    finally:
        theme.apply_appearance("dark", 1.0)


def test_three_width_bands(window) -> None:
    from interface.components.layout import ResponsiveGrid, band

    assert [band(w) for w in (760, 899, 900, 1279, 1280, 1600)] == [
        "compact",
        "compact",
        "medium",
        "medium",
        "wide",
        "wide",
    ]
    chat = window._chat_page
    window._switch_page(window.PAGE_CHAT)
    window.resize(1440, 720)
    pump(20)
    assert not window._sidebar.compact and chat._history_panel.isVisible() and not chat._drawer
    window.resize(1100, 720)
    pump(20)
    assert window._sidebar.compact and not chat._history_panel.isVisible()
    chat._toggle_history()  # medium: opens beside the chat
    assert chat._history_panel.isVisible() and not chat._drawer
    window.resize(820, 720)
    pump(20)
    assert chat._drawer and not chat._history_panel.isVisible()
    chat._toggle_history()  # compact: a drawer over the chat, closed by the scrim
    assert chat._history_panel.isVisible() and chat._scrim.isVisible()
    chat._scrim.click()  # the drawer slides out
    pump(40)
    assert not chat._history_panel.isVisible()
    grid = ResponsiveGrid(min_column_width=200)
    for _ in range(4):
        from PySide6.QtWidgets import QWidget

        grid.add_widget(QWidget())
    assert grid.columns_for(700) == 2  # 2 × 2, not 3 + 1
    assert grid.columns_for(900) == 4


def test_main_sidebar_collapses_and_expands_on_demand(tmp_path) -> None:
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    app = _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "n.db")
    window = MainWindow(orch)
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    assert not window._sidebar.compact  # wide window: full sidebar
    window._sidebar._collapse_btn.click()
    assert window._sidebar.compact and orch.settings.sidebar_mode == "collapsed"
    window.resize(1500, 900)
    app.processEvents()
    assert window._sidebar.compact  # the choice survives a resize
    window._sidebar._collapse_btn.click()
    assert not window._sidebar.compact and orch.settings.sidebar_mode == "expanded"
    window.close()


def test_a_narrow_window_opens_the_chat_with_the_history_closed(tmp_path: Path) -> None:
    from tests.layout_audit import demo_window, pump

    _get_qapp()
    window = demo_window(tmp_path, "dark", 1.0)
    window._switch_page(window.PAGE_HOME)
    for width in (820, 1100):  # compact (drawer) and medium (docked)
        window.resize(width, 720)
        pump(30)
        window._switch_page(window.PAGE_CHAT)
        pump(300)
        assert window._chat_page._history_panel.isHidden(), width
        window._switch_page(window.PAGE_HOME)
        pump(300)
    window.close()
