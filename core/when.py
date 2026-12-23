"""Understands when something is: "dentista amanhã às 15h", "remédio todo dia às 8", "in 20 minutes".

Pure text rules, in Portuguese and English: the same words always give the same time, and
small models only have to repeat what the user said instead of working out a date.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta

REPEATS = ("", "daily", "weekdays", "weekly")
MORNING, AFTERNOON, EVENING = 9, 15, 19

_WEEKDAYS = {
    "segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6,
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
}  # fmt: skip
_PT = "segunda|terca|quarta|quinta|sexta|sabado|domingo"
_EN = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_PART = r"(?:\s*(?:da|de|in the)\s+(?P<part>manha|madrugada|tarde|noite|morning|afternoon|evening))?"
_HOUR = (
    r"(?P<hour>[01]?\d|2[0-3])(?:\s*[:h]\s*(?P<minute>[0-5]\d))?"
    r"\s*(?P<unit>horas?|hrs?|hs?|o'?clock)?\s*(?P<half>am|pm)?"
)


def _rule(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){pattern}(?!\w)")


_REPEAT_RULES = [
    ("weekdays", _rule(r"(?:(?:em |nos )?dias uteis|de segunda a sexta|on weekdays|every weekday|weekdays)")),
    ("daily", _rule(r"(?:tod[oa]s? (?:os )?dias?|diariamente|every ?day|daily)")),
    (
        "weekly",
        _rule(rf"(?:(?:todo|toda|todas as|todos os) (?P<day>{_PT})s?(?:-?\s?feiras?)?|every (?P<day_en>{_EN}))"),
    ),
    ("weekly", _rule(r"(?:toda semana|semanalmente|every week|weekly)")),
]
_RELATIVE = _rule(
    r"(?:daqui a|daqui|dentro de|em|in) (?P<count>\d{1,3}|um|uma|a|an|meia|half an) ?"
    r"(?P<what>min(?:uto|ute)?s?|h(?:ora|our)?s?|dias?|days?|semanas?|weeks?)"
)
_DAY_RULES = [
    _rule(r"(?P<after>depois de amanha|(?:the )?day after tomorrow)"),
    _rule(r"(?P<tomorrow>amanha|tomorrow)"),
    _rule(r"(?P<today>hoje|today|tonight)"),
    _rule(r"(?:(?:no|on|ate|by) )?(?:dia )?(?P<dd>[0-3]?\d)/(?P<mm>[01]?\d)(?:/(?P<yy>\d{4}|\d{2}))?"),
    _rule(r"(?:no |ate o )?dia (?P<only>[0-3]?\d)"),
    # "segunda" alone may mean "second": it needs a word that makes it a day.
    _rule(rf"(?:(?:na|no|ate|nesta|neste|proxima|proximo) )(?:proxima |proximo )?(?P<week>{_PT})(?:-?\s?feira)?"),
    _rule(rf"(?P<week2>{_PT})-?\s?feira"),
    _rule(rf"(?P<week3>{_PT})(?= (?:as|a) \d)"),
    _rule(rf"(?<!a )(?P<week5>{_PT})\s*[.!]*$"),  # "entregar o dragão sexta", but not "limpar a segunda"
    _rule(rf"(?:(?:on|by|next|this) )?(?P<week4>{_EN})"),
]
_TIME_RULES = [
    _rule(r"(?:ao |a |at )?(?P<noon>meio-?\s?dia|noon)"),
    _rule(r"(?:a |at )?(?P<midnight>meia-?\s?noite|midnight)"),
    _rule(rf"(?:as|a|at|@|by|ate as) {_HOUR}{_PART}"),
    _rule(r"(?P<hour>[01]?\d|2[0-3])[:h](?P<minute>[0-5]\d)"),
    _rule(rf"(?P<hour>[01]?\d|2[0-3])\s?(?P<unit>h|hs|horas|am|pm){_PART}"),
    _rule(r"(?:de|pela|a|in the) (?P<alone>manha|tarde|noite|morning|afternoon|evening)"),
]
_LEAD = re.compile(
    r"^(?:(?:bardo,?\s+)?(?:me\s+lembr[ae]r?|lembr[ae]r?-?\s?me|lembrar|lembrete|remind me|reminder)"
    r"(?:\s+(?:de|do|da|que|para|pra|to|of|about))?:?\s+)",
    re.IGNORECASE,
)
_DANGLING = re.compile(r"(?:\s+(?:para|pra|de|em|no|na|as|às|a|at|on|for|by|até))+$", re.IGNORECASE)


@dataclass(frozen=True)
class When:
    due: datetime  # local, aware
    repeat: str  # one of REPEATS
    rest: str  # the text without the words about time


def plain_text(text: str) -> str:
    """Lower case without accents, one character for each of the original's."""
    return "".join(unicodedata.normalize("NFD", ch)[0].lower()[:1] or " " for ch in text)


def next_time(due: datetime, repeat: str, now: datetime) -> datetime:
    """The next occurrence of something that repeats, after ``now`` (same clock time)."""
    local = due.astimezone(now.tzinfo)
    step = 7 if repeat == "weekly" else 1
    while local <= now or (repeat == "weekdays" and local.weekday() > 4):
        local += timedelta(days=step)
    return local


def parse_when(text: str, now: datetime | None = None) -> When | None:
    """Find a moment in ``text``; None when it names none."""
    now = (now or datetime.now()).astimezone()
    plain = plain_text(text)
    taken: list[tuple[int, int]] = []

    def find(rules: list[re.Pattern[str]]) -> re.Match[str] | None:
        for rule in rules:
            for match in rule.finditer(plain):
                if all(match.end() <= a or match.start() >= b for a, b in taken):
                    taken.append(match.span())
                    return match
        return None

    relative = find([_RELATIVE])
    if relative is not None:
        return When(now + _amount(relative), "", _without(text, taken))

    repeat, day = "", None
    for name, rule in _REPEAT_RULES:
        match = find([rule])
        if match is not None:
            repeat = name
            named = next((v for v in match.groupdict().values() if v), None)
            day = _next_weekday(now, _WEEKDAYS[named], today_counts=True) if named else None
            break
    day_match = find(_DAY_RULES) if day is None else None
    if day_match is not None:
        day = _day(day_match, now)
        if day is None:  # e.g. 31/02
            return None
    time_match = find(_TIME_RULES)
    clock = _clock(time_match) if time_match is not None else None
    if day is None and clock is None and not repeat:
        return None

    tonight = day_match is not None and "tonight" in day_match.group()
    hour, minute = clock or ((EVENING if tonight else MORNING), 0)
    due = (day or now).replace(hour=hour, minute=minute, second=0, microsecond=0)
    if repeat:
        due = next_time(due, repeat, now)
    elif due <= now:
        if day is None:
            due += timedelta(days=1)  # "às 9" said at 10: tomorrow
        elif clock is None:  # "hoje", later than nine: this evening, or in an hour
            due = max(now.replace(hour=18, minute=0, second=0, microsecond=0), now + timedelta(hours=1))
            due = due.replace(second=0, microsecond=0)
    return When(due, repeat, _without(text, taken))


def _amount(match: re.Match[str]) -> timedelta:
    count, what = match["count"], match["what"]
    number = 0.5 if count in ("meia", "half an") else 1 if not count.isdigit() else int(count)
    if what.startswith("m"):
        return timedelta(minutes=number)
    if what.startswith("h"):
        return timedelta(hours=number)
    return timedelta(weeks=number) if what[0] in "sw" else timedelta(days=number)


def _next_weekday(now: datetime, weekday: int, today_counts: bool = False) -> datetime:
    ahead = (weekday - now.weekday()) % 7
    return now + timedelta(days=ahead if ahead or today_counts else 7)


def _day(match: re.Match[str], now: datetime) -> datetime | None:
    found = {name: value for name, value in match.groupdict().items() if value}
    if "after" in found:
        return now + timedelta(days=2)
    if "tomorrow" in found:
        return now + timedelta(days=1)
    if "today" in found:
        return now
    if "dd" in found:
        year = int(found.get("yy", now.year))
        year += 2000 if year < 100 else 0
        try:
            day = now.replace(year=year, month=int(found["mm"]), day=int(found["dd"]))
            return day.replace(year=year + 1) if "yy" not in found and day.date() < now.date() else day
        except ValueError:
            return None
    if "only" in found:
        day = now
        for _ in range(62):  # the next month that has such a day
            if day.day == int(found["only"]):
                return day
            day += timedelta(days=1)
        return None
    return _next_weekday(now, _WEEKDAYS[next(v for k, v in found.items() if k.startswith("week"))])


def _clock(match: re.Match[str]) -> tuple[int, int]:
    found = {name: value for name, value in match.groupdict().items() if value}
    if "noon" in found:
        return 12, 0
    if "midnight" in found:
        return 0, 0
    if "alone" in found:
        word = found["alone"]
        early, middle = ("manha", "morning"), ("tarde", "afternoon")
        return (MORNING if word in early else AFTERNOON if word in middle else EVENING), 0
    hour, minute = int(found["hour"]), int(found.get("minute", 0))
    half = found.get("half") or (found.get("unit") if found.get("unit") in ("am", "pm") else None)
    part = found.get("part")
    if half == "am" or part in ("manha", "madrugada", "morning"):
        return hour % 12 if half == "am" else hour, minute
    if half == "pm" or part in ("tarde", "noite", "afternoon", "evening"):
        return (hour + 12 if hour < 12 else hour), minute
    if 1 <= hour <= 5 and "minute" not in found:
        hour += 12  # "às 3": in the afternoon, unless they say otherwise
    return hour, minute


def _without(text: str, taken: list[tuple[int, int]]) -> str:
    kept = list(text)
    for start, end in taken:
        kept[start:end] = " " * (end - start)
    rest = " ".join("".join(kept).split())
    rest = _DANGLING.sub("", rest.strip(" ,;-–:")).strip(" ,;-–:")
    return without_lead(rest)


def without_lead(text: str) -> str:
    """ "me lembra do dentista" -> "Dentista"."""
    rest = _LEAD.sub("", text.strip()).strip(" ,;-–:") or text.strip()
    rest = re.sub(r"^(?:de|que|to|that)\s+(?!do\b)", "", rest, flags=re.IGNORECASE)  # "amanhã de levar…"
    return rest[:1].upper() + rest[1:]
