"""Guess the conversation's topic from recent user messages (for the mascot's accessory)."""

from __future__ import annotations

import re

# topic → (accessory, keywords). Checked in order; the first topic with hits wins.
_TOPICS: list[tuple[str, re.Pattern[str]]] = [
    (
        "chef_hat",
        re.compile(
            r"\b(receita|cozinh|culin|ingrediente|forno|panela|assar|fritar|bolo|brigadeiro|jantar|almo[cç]o|"
            r"tempero|massa|molho|sobremesa|recipe|cook|bake|oven|dinner|lunch|dessert)\w*",
            re.IGNORECASE,
        ),
    ),
    (
        "sunglasses",
        re.compile(
            r"\b(viag|viaj|f[eé]rias|praia|passagem|hotel|hospedagem|roteiro|turis|aeroporto|voo|mala|"
            r"trip|travel|vacation|beach|flight|airport|itinerar)\w*",
            re.IGNORECASE,
        ),
    ),
    (
        "headphones",
        re.compile(
            r"\b(m[uú]sica|musica|can[cç][aã]o|playlist|[aá]lbum|banda|cantor|spotify|violão|guitarra|"
            r"music|song|album|band|singer|guitar)\w*",
            re.IGNORECASE,
        ),
    ),
    (
        "grad_cap",
        re.compile(
            r"\b(estud|prova|vestibular|enem|faculdade|universidade|aula|li[cç][aã]o|exerc[ií]cio|mat[eé]ria|"
            r"tcc|disserta|study|exam|college|university|homework|lesson)\w*",
            re.IGNORECASE,
        ),
    ),
]


def detect_topic(messages: list[str]) -> str | None:
    """Accessory for the topic of the latest user messages (newest weigh the most)."""
    scores: dict[str, float] = {}
    for age, text in enumerate(reversed(messages[-3:])):
        weight = 1.0 / (age + 1)
        for accessory, pattern in _TOPICS:
            hits = len(pattern.findall(text))
            if hits:
                scores[accessory] = scores.get(accessory, 0.0) + hits * weight
    if not scores:
        return None
    return max(scores, key=lambda name: (scores[name], -[t for t, _ in _TOPICS].index(name)))
