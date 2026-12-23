"""Daily briefing: what it says, and the mascot speaking once a day."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ai.schemas import ChatMessage
from core.briefing import build_briefing, unfinished_conversation, user_name
from core.context import Conversation
from localization.i18n import TranslationManager
from memory.long_term import MemoryItem
from memory.reminders import Reminder

T = TranslationManager("pt_BR").t
NOW = datetime(2026, 12, 20, 9, 30).astimezone()


def _conv(title: str, days_ago: int) -> Conversation:
    conv = Conversation(title=title)
    conv.add_message(ChatMessage(role="user", content=title))
    conv.updated_at = (NOW - timedelta(days=days_ago)).astimezone(UTC)
    return conv


def test_greeting_reminders_unfinished_alerts_and_conflicts() -> None:
    memories = [MemoryItem(id="a", content="Meu nome é miguel gonçalves", updated_at=NOW)]
    reminders = [
        Reminder(1, "reunião com o time", (NOW + timedelta(hours=5)).astimezone(UTC)),
        Reminder(2, "dentista", (NOW + timedelta(hours=1)).astimezone(UTC)),
        Reminder(3, "amanhã", (NOW + timedelta(days=1)).astimezone(UTC)),
    ]
    conversations = [_conv("Decorators em Python", 1), _conv("Viagem", 6)]
    briefing = build_briefing(NOW, T, memories, reminders, conversations, ["Disco quase cheio: 96% usado"], conflicts=2)
    assert briefing.greeting == "Bom dia, Miguel Gonçalves!"
    kinds = [item.kind for item in briefing.items]
    assert kinds == ["reminders", "unfinished", "system", "conflicts"]
    assert "2 lembrete(s)" in briefing.items[0].text and "10:30: dentista" in briefing.items[0].text
    assert 'Ontem paramos em "Decorators em Python"' in briefing.items[1].text
    assert briefing.items[1].action.startswith("open_chat:") and briefing.items[3].action == "profile"
    assert briefing.sentence.startswith("Bom dia, Miguel Gonçalves! Você tem 2 lembrete(s)")


def test_nothing_pending_and_today_chats_are_not_unfinished() -> None:
    assert unfinished_conversation([_conv("hoje", 0)], NOW) is None
    assert unfinished_conversation([_conv("antiga", 6)], NOW) is None
    assert user_name([]) == ""
    briefing = build_briefing(NOW, T, [], [], [], [], conflicts=0)
    assert [i.kind for i in briefing.items] == ["clear"] and briefing.greeting == "Bom dia!"


def test_mascot_tells_the_briefing_once_a_day(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "b.db")
    window = MainWindow(orch)
    window.show()
    window._show_daily_briefing()
    # On the home page he is already there: he waves instead of talking over it.
    assert window._home_page._briefing.isVisible() and not window._bubble.isVisible()
    assert window._home_page.stage.performer.busy_scene == "wave"
    orch.update_settings(last_briefing_date="")
    window._switch_page(window.PAGE_MEMORY)
    window._show_daily_briefing()
    assert window._bubble.isVisible()
    window._bubble.hide()
    window._show_daily_briefing()  # second time today: card refreshes, the mascot stays quiet
    assert not window._bubble.isVisible()
    assert orch.settings.last_briefing_date == datetime.now().date().isoformat()
    window.close()
