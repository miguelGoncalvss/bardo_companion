"""Keeps long-term memory tidy: merges near-duplicates, finds contradictions, groups a profile.

Pure functions over ``MemoryItem`` lists (no database access), so they are easy to test.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from knowledge.embedder import cosine
from memory.long_term import MemoryItem, _normalize_text, _tokenize

# ----- profile groups ------------------------------------------------------------------

PROFILE_GROUPS = ("personal", "work", "health", "preferences", "other")

_GROUP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "health",
        re.compile(
            r"\b(alergi|al[eé]rgic|rem[eé]dio|medica|sa[uú]de|m[eé]dic|doen[cç]|diabet|press[aã]o|dieta|"
            r"vegetarian|vegan|intoler|lactose|gl[uú]ten|asma|exerc[ií]c|academia|dorm|sono|"
            r"allerg|medicine|health|doctor|diet|sleep|gym)\w*",
            re.IGNORECASE,
        ),
    ),
    (
        "work",
        re.compile(
            r"\b(trabalh|empresa|emprego|cargo|profiss|projeto|program|desenvolv|c[oó]digo|cliente|"
            r"reuni[aã]o|chefe|equipe|freela|python|java|pyside|linux|servidor|"
            r"work|job|company|project|developer|programming|meeting|team)\w*",
            re.IGNORECASE,
        ),
    ),
    (
        "personal",
        re.compile(
            r"\b(nome|chamo|moro|cidade|nasci|anivers|idade|anos|fam[ií]lia|filh|esposa|marido|namorad|"
            r"m[aã]e|pai|irm[aã]|gato|cachorro|pet|casa|endere|"
            r"name|live|born|birthday|family|wife|husband|son|daughter|cat|dog)\w*",
            re.IGNORECASE,
        ),
    ),
    (
        "preferences",
        re.compile(
            r"\b(prefir|prefer|gosto|gosta|adoro|odeio|favorit|curto|n[aã]o gosto|like|love|hate|favou?rite)\w*",
            re.IGNORECASE,
        ),
    ),
]


def profile_group(memory: MemoryItem) -> str:
    """Which profile section a memory belongs to (first matching topic wins)."""
    for group, pattern in _GROUP_PATTERNS:
        if pattern.search(memory.content):
            return group
    return "preferences" if memory.category == "preference" else "other"


def group_profile(memories: list[MemoryItem]) -> dict[str, list[MemoryItem]]:
    groups: dict[str, list[MemoryItem]] = {name: [] for name in PROFILE_GROUPS}
    for memory in sorted(memories, key=lambda m: (-m.importance, -m.updated_at.timestamp())):
        groups[profile_group(memory)].append(memory)
    return groups


# ----- contradictions --------------------------------------------------------------------

_VALUE = r"(?P<value>[^.,;!?\n]{2,60})"
_SLOTS: list[tuple[str, re.Pattern[str]]] = [
    ("home", re.compile(r"\b(?:eu\s+)?moro\s+(?:em|no|na|nos|nas)\s+" + _VALUE, re.IGNORECASE)),
    ("home", re.compile(r"\bi\s+live\s+in\s+" + _VALUE, re.IGNORECASE)),
    ("name", re.compile(r"\b(?:meu\s+nome\s+[eé]|me\s+chamo|my\s+name\s+is)\s+" + _VALUE, re.IGNORECASE)),
    ("age", re.compile(r"\b(?:tenho|i\s+am|i'm)\s+(?P<value>\d{1,3})\s+(?:anos|years)", re.IGNORECASE)),
    # No "job" slot: people can be both "desenvolvedor" and "programador" at once.
    (
        "employer",
        re.compile(
            r"\b(?:trabalho\s+(?:na|no|em\s+uma|em)\s+empresa|trabalho\s+na|i\s+work\s+at)\s+" + _VALUE, re.IGNORECASE
        ),
    ),
    (
        "favorite",
        re.compile(
            r"\b(?:meu|minha)\s+(?P<what>\w+(?:\s\w+)?)\s+favorit[oa]\s+(?:[eé]|s[aã]o)\s+" + _VALUE, re.IGNORECASE
        ),
    ),
    ("favorite", re.compile(r"\bmy\s+favou?rite\s+(?P<what>\w+(?:\s\w+)?)\s+is\s+" + _VALUE, re.IGNORECASE)),
]


# Words that end the value of a fact ("moro em Campinas com minha esposa" → "campinas").
_VALUE_END = re.compile(
    r"\s+(?:com|e|desde|perto|faz|h[aá]|junto|mas|porque|pois|with|and|since|near|but|because)\s.*$"
)


def _clean_value(raw: str) -> str:
    value = _normalize_text(raw)
    value = _VALUE_END.sub("", value).strip(" .")
    return " ".join(value.split()[:4])


def memory_slots(memory: MemoryItem) -> dict[str, str]:
    """Single-valued facts stated by a memory, e.g. {"home": "campinas"}."""
    found: dict[str, str] = {}
    for slot, pattern in _SLOTS:
        match = pattern.search(memory.content)
        if match is None:
            continue
        key = f"{slot}:{_normalize_text(match.group('what'))}" if "what" in match.groupdict() else slot
        value = _clean_value(match.group("value"))
        if value:
            found.setdefault(key, value)
    return found


def slot_text(memory: MemoryItem, slot: str) -> str:
    """A fact's value as the user wrote it (accents kept), e.g. the name for a greeting."""
    for name, pattern in _SLOTS:
        if name != slot:
            continue
        match = pattern.search(memory.content)
        if match is not None:
            value = _VALUE_END.sub("", " ".join(match.group("value").split()), count=1)
            return value.strip(" .")
    return ""


@dataclass
class Conflict:
    slot: str  # e.g. "home" or "favorite:cor"
    memories: list[MemoryItem]  # newest first

    @property
    def key(self) -> str:
        return "|".join(sorted(m.id for m in self.memories))


def find_conflicts(memories: list[MemoryItem], dismissed: set[str] | None = None) -> list[Conflict]:
    """Memories that give different values for the same single-valued fact."""
    by_slot: dict[str, dict[str, MemoryItem]] = {}
    for memory in sorted(memories, key=lambda m: m.updated_at, reverse=True):
        for slot, value in memory_slots(memory).items():
            by_slot.setdefault(slot, {}).setdefault(value, memory)
    conflicts = []
    for slot, values in by_slot.items():
        if len(values) > 1:
            conflict = Conflict(slot, sorted(values.values(), key=lambda m: m.updated_at, reverse=True))
            if conflict.key not in (dismissed or set()):
                conflicts.append(conflict)
    return conflicts


# ----- duplicates ------------------------------------------------------------------------

TOKEN_DUPLICATE = 0.8
VECTOR_DUPLICATE = 0.92


@dataclass
class Merge:
    keep: MemoryItem  # the most recent wording
    remove: list[MemoryItem] = field(default_factory=list)


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def find_duplicates(memories: list[MemoryItem], embedding_model: str | None = None) -> list[Merge]:
    """Groups of memories saying the same thing (same words, or same meaning by embeddings).

    Memories in a contradiction are never merged, even when they look alike.
    """
    conflicting = {m.id for c in find_conflicts(memories) for m in c.memories}
    ordered = sorted(memories, key=lambda m: m.updated_at, reverse=True)
    tokens = {m.id: _tokenize(m.content) for m in ordered}
    used: set[str] = set()
    merges: list[Merge] = []
    for i, first in enumerate(ordered):
        if first.id in used or first.id in conflicting:
            continue
        group = Merge(keep=first)
        for second in ordered[i + 1 :]:
            if second.id in used or second.id in conflicting:
                continue
            same_words = _jaccard(tokens[first.id], tokens[second.id]) >= TOKEN_DUPLICATE
            same_meaning = (
                embedding_model is not None
                and first.embedding is not None
                and second.embedding is not None
                and first.embedding_model == second.embedding_model == embedding_model
                and cosine(first.embedding, second.embedding) >= VECTOR_DUPLICATE
            )
            if same_words or same_meaning:
                group.remove.append(second)
                used.add(second.id)
        if group.remove:
            used.add(first.id)
            merges.append(group)
    return merges
