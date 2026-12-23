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


def test_seven_pages_and_a_panel_per_subject(window) -> None:
    from interface.components.sidebar import Sidebar

    keys = [key for _picture, key in Sidebar.NAV_ITEMS]
    assert keys == ["nav.home", "nav.chat", "nav.notebook", "nav.print", "nav.memory", "nav.knowledge", "nav.settings"]
    assert window._stack.count() == 7
    page = window._settings_page
    for key, _picture, name in page.PANELS:
        window.show_settings_panel(key)
        assert page.current_panel() == key
        assert page._panel_pane.strip.text() == window._orchestrator.i18n.t(name)
    window.show_settings_panel("permissions")
    assert page._stack.currentWidget() is window._tools_page


def _answers(page) -> list[str]:
    from PySide6.QtWidgets import QPushButton

    from interface.components.pane import Note

    return [b.text() for note in page.findChildren(Note) for b in note.findChildren(QPushButton)]


def test_unanswered_memory_offer_waits_as_a_question(window) -> None:
    orch = window._orchestrator
    chat = window._chat_page
    chat._offer_suggestion(("Gosto de café sem açúcar", "preference"))
    chat._hide_suggestion()  # e.g. the user sent another message instead of answering
    assert orch.memory_suggestions() == [("Gosto de café sem açúcar", "preference")]
    page = window._memory_page
    window._switch_page(window.PAGE_MEMORY)
    pump(10)
    assert page.pending_count() == 2  # 1 offer + 1 conflict (SP × Campinas)
    assert {"Moro em Campinas", "Moro em São Paulo", "Lembrar"} <= set(_answers(page))
    page._accept("Gosto de café sem açúcar", "preference")
    assert orch.memory_suggestions() == []
    assert any(m.content == "Gosto de café sem açúcar" for m in orch.long_term.list_memories())


def test_the_card_file_sorts_searches_and_edits(window) -> None:
    from interface.pages.memory_page import MemoryCard

    page = window._memory_page
    window._switch_page(window.PAGE_MEMORY)
    pump(10)

    def cards() -> list[str]:
        return [card.item.content for card in page.findChildren(MemoryCard) if not card.isHidden()]

    assert len(cards()) == 6
    page._tabs.set_current(page._groups.index("health"))
    pump(10)
    assert cards() == ["Sou alérgico a camarão"]
    page._tabs.set_current(0)
    page._search_input.setText("PYTHON desenv")
    page._typing.timeout.emit()
    pump(10)
    assert cards() == ["Trabalho como desenvolvedor Python"]
    item = next(m for m in window._orchestrator.long_term.list_memories() if "Python" in m.content)
    page.change(item.id, "Trabalho com Rust", 5, ["Trabalho"])
    changed = window._orchestrator.long_term.get_memory(item.id)
    assert (changed.content, changed.importance, changed.tags) == ("Trabalho com Rust", 5, ["trabalho"])
    # Saying what another memory already says leaves one of them.
    page.change(item.id, "Sou alérgico a camarão", 5, [])
    assert window._orchestrator.long_term.count_memories() == 5


def test_settings_search_finds_sections_across_panels(window) -> None:
    page = window._settings_page
    window.show_settings_panel("general")
    visible = lambda: [title.text() for _panel, box, title in page._sections if box.isVisibleTo(page) and title.text()]  # noqa: E731
    assert visible() == ["Geral"]
    page._search.setText("temperatura")  # lives in Desempenho
    pump(5)
    assert visible() == ["Modelo e memória"]
    page._search.setText("tema")  # Aparência, not "sistema" in the permissions
    pump(5)
    assert visible() == ["Aparência"] and not page._tools_result.isVisibleTo(page)
    page._search.setText("pastas liberadas")
    pump(5)
    assert page._tools_result.isVisibleTo(page)
    page._search.setText("")
    assert visible() == ["Geral"]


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


def test_the_menus_do_what_they_say(window) -> None:
    from interface.styles import theme

    actions = window._menu_bar.by_key
    window._switch_page(window.PAGE_SETTINGS)
    old_id = window._orchestrator.context.active_conversation.id
    actions["chat.new_conversation"].trigger()
    assert window._stack.currentIndex() == window.PAGE_CHAT
    assert window._orchestrator.context.active_conversation.id != old_id
    window._refresh_menus()
    assert not actions["chat.menu.export_md"].isEnabled()  # nothing to export in a new chat
    actions["nav.memory"].trigger()
    assert window._stack.currentIndex() == window.PAGE_MEMORY
    try:
        actions["theme.light"].trigger()
        assert theme.CURRENT_THEME == "light" and window._orchestrator.settings.theme == "light"
        combo = window._settings_page._theme_combo
        assert (combo.currentData(), combo.currentText()) == ("light", "Dia")
        actions["theme.auto"].trigger()
        assert window._orchestrator.settings.theme == "auto" and theme.system_theme() == theme.CURRENT_THEME
        assert combo.currentText() == "Igual ao Windows"
        window._refresh_menus()
        assert actions["theme.auto"].isChecked()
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
    assert not window._sidebar.compact and not chat._history_panel.isVisible()
    chat._toggle_history()  # medium: opens beside the chat
    assert chat._history_panel.isVisible() and not chat._drawer
    window.resize(820, 720)
    pump(20)
    assert window._sidebar.compact and chat._drawer and not chat._history_panel.isVisible()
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
    window._toggle_sidebar()
    assert window._sidebar.compact and orch.settings.sidebar_mode == "collapsed"
    window.resize(1500, 900)
    app.processEvents()
    assert window._sidebar.compact  # the choice survives a resize
    window._toggle_sidebar()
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
