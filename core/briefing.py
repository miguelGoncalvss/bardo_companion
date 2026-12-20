"""Daily briefing: a few facts Bardo tells you when you open it (no model call, instant)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from core.context import Conversation
from memory.long_term import MemoryItem
from memory.organizer import slot_text
from memory.reminders import Reminder

Translate = Callable[..., str]


@dataclass(frozen=True)
class BriefingItem:
    kind: str  # "reminders" | "unfinished" | "system" | "conflicts"
    text: str
    action: str = ""  # "open_chat:<id>" | "profile" | ""


@dataclass
class Briefing:
    greeting: str
    items: list[BriefingItem] = field(default_factory=list)

    @property
    def sentence(self) -> str:
        """What the mascot says: greeting plus the first two items."""
        parts = [self.greeting, *[item.text for item in self.items[:2]]]
        return " ".join(parts)


def user_name(memories: list[MemoryItem]) -> str:
    for memory in sorted(memories, key=lambda m: m.updated_at, reverse=True):
        name = slot_text(memory, "name")
        if name:
            return " ".join(word[:1].upper() + word[1:] for word in name.split()[:2])
    return ""


def _greeting(now: datetime, name: str, t: Translate) -> str:
    key = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
    return t(f"briefing.greeting_{key}_name", name=name) if name else t(f"briefing.greeting_{key}")


def unfinished_conversation(conversations: list[Conversation], now: datetime) -> Conversation | None:
    """The latest chat from the last 3 days that is not from today (where you stopped)."""
    today = now.date()
    for conv in sorted(conversations, key=lambda c: c.updated_at, reverse=True):
        when = conv.updated_at.astimezone()
        if when.date() == today:
            continue  # already talking today
        if now - when <= timedelta(days=3) and (conv.message_count or conv.messages) and conv.title:
            return conv
        break
    return None


def build_briefing(
    now: datetime,
    t: Translate,
    memories: list[MemoryItem],
    reminders: list[Reminder],
    conversations: list[Conversation],
    alerts: list[str],
    conflicts: int,
) -> Briefing:
    """``now`` is local and aware; ``alerts`` are already-translated system warnings."""
    briefing = Briefing(greeting=_greeting(now, user_name(memories), t))
    today = [r for r in reminders if r.due_at.astimezone().date() == now.date()]
    if today:
        first = sorted(today, key=lambda r: r.due_at)[0]
        briefing.items.append(
            BriefingItem(
                "reminders",
                t(
                    "briefing.reminders",
                    count=len(today),
                    first=first.message,
                    time=first.due_at.astimezone().strftime("%H:%M"),
                ),
            )
        )
    conv = unfinished_conversation(conversations, now)
    if conv is not None:
        day = (
            t("briefing.yesterday")
            if conv.updated_at.astimezone().date() == now.date() - timedelta(days=1)
            else t("briefing.recently")
        )
        briefing.items.append(
            BriefingItem("unfinished", t("briefing.unfinished", day=day, title=conv.title), f"open_chat:{conv.id}")
        )
    for alert in alerts[:1]:
        briefing.items.append(BriefingItem("system", alert))
    if conflicts:
        briefing.items.append(BriefingItem("conflicts", t("briefing.conflicts", count=conflicts), "profile"))
    if not briefing.items:
        briefing.items.append(BriefingItem("clear", t("briefing.all_clear")))
    return briefing
