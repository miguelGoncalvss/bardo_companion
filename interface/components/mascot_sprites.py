"""Pixel-art frames for Bardo's mascot: a small bard with a beret, feather and lute.

Pure data (no Qt) so it can be tested and previewed on its own. Every frame is a list
of equal-length strings; each character is a palette key, "." is transparent.
"""

from __future__ import annotations

PALETTE: dict[str, str] = {
    "o": "#14161F",  # outline
    "H": "#6D8BFF",  # beret
    "h": "#4C63D2",  # beret shadow
    "F": "#F2C46B",  # feather
    "f": "#C8963F",  # feather shadow
    "S": "#F5D5B3",  # skin
    "s": "#DDB28C",  # skin shadow
    "e": "#14161F",  # eye
    "w": "#FFFFFF",  # eye sparkle
    "c": "#EF8E9E",  # cheek
    "m": "#9C4A4A",  # mouth
    "T": "#44B383",  # tunic
    "t": "#2F8761",  # tunic shadow
    "g": "#E0A43A",  # belt buckle
    "L": "#D08C4C",  # lute body
    "l": "#9A6030",  # lute shadow
    "n": "#6E4524",  # lute neck
    "r": "#F4E4C4",  # lute sound hole rim / strings
    "x": "#D64A60",  # error mark
    "q": "#AEBFFF",  # thought bubble / music note / sound waves / "z"
    "k": "#EF6F8A",  # heart
    "G": "#4C63D2",  # glasses frame (beret blue: contrasts with skin and eyes)
}

# 18 x 20 grid. Rows are annotated so edits stay readable.
_BASE: list[str] = [
    "...........FF.....",  # 0  feather plume
    "..........FFFf....",  # 1
    ".........FFFf.....",  # 2
    "......oooFFfoo....",  # 3  beret (tilted to the right)
    "....ooHHHHHHHHo...",  # 4
    "...oHHHHHHHHHHHHo.",  # 5
    "..oHHHHHHhhhhhHHo.",  # 6
    "..ooooooooooooooo.",  # 7  brim
    "...oSSSSSSSSSSo...",  # 8  face
    "...oSSSSSSSSSSo...",  # 9
    "...oSSewSSewSSo...",  # 10 eyes (with sparkle)
    "...oSSeeSSeeSSo...",  # 11
    "...oScSSSSSScSo...",  # 12 cheeks
    "...oSSSSmmSSSSo.n.",  # 13 mouth, lute neck tip
    "....osSSSSSSso.n..",  # 14 chin
    "....ooTTTTTToon...",  # 15 collar
    "...oTTTTTTTTLLL...",  # 16 tunic, lute body
    "..oTTTtggtTLLrLL..",  # 17 belt
    "..oTTTTTTTLLrrLL..",  # 18
    "...oooooooolLLLl..",  # 19
]

_ROW_LEN = len(_BASE[0])
assert all(len(row) == _ROW_LEN for row in _BASE)


def _patch(base: list[str], changes: dict[int, str]) -> list[str]:
    rows = list(base)
    for index, row in changes.items():
        assert len(row) == _ROW_LEN, (index, row, len(row))
        rows[index] = row
    return rows


IDLE = _BASE
BLINK = _patch(
    _BASE,
    {
        10: "...oSSSSSSSSSSo...",
        11: "...oSSeeSSeeSSo...",
    },
)
# Glances up with a little thought bubble beside the beret.
THINK_A = _patch(
    _BASE,
    {
        1: ".q........FFFf....",
        2: "qqq......FFFf.....",
        3: ".q....oooFFfoo....",
        10: "...oSSweSSweSSo...",
        13: "...oSSSSSmSSSSo.n.",
    },
)
THINK_B = _patch(
    THINK_A,
    {
        0: ".qq........FF.....",
        1: "qqqq......FFFf....",
        2: ".qq......FFFf.....",
        3: "......oooFFfoo....",
    },
)
# Strumming: mouth opens to sing and a note floats off the lute.
PLAY_A = _patch(
    _BASE,
    {
        13: "...oSSSmmmSSSSo.n.",
        15: "....ooTTTTTToon.q.",
    },
)
PLAY_B = _patch(
    _BASE,
    {
        12: "...oScSSSSSScSo.q.",
        13: "...oSSSmmSSSSSo.nq",
        17: "..oTTTtggtTLLLrL..",
        18: "..oTTTTTTTLLrLLL..",
    },
)
# Happy: "^ ^" eyes and a wide grin.
HAPPY = _patch(
    _BASE,
    {
        10: "...oSSeSSSSeSSo...",
        11: "...oSeSeSSeSeSo...",
        13: "...oSSSmmmmSSSo.n.",
    },
)
# Error: dizzy "x x" eyes and a wobbly mouth.
ERROR = _patch(
    _BASE,
    {
        10: "...oSxSxSSxSxSo...",
        11: "...oSSxSSSSxSSo...",
        12: "...oSxSxSSxSxSo...",
        13: "...oSSSmSmSmSSo.n.",
    },
)

# Nerd (writing code): big glasses, "< >" blinking by the beret, a glint on the lens.
NERD_A = _patch(
    _BASE,
    {
        0: ".q.q.......FF.....",
        1: "q...q.....FFFf....",
        2: ".q.q.....FFFf.....",
        9: "...oSGGGSSGGGSo...",
        10: "...oGSewGGewSGo...",
        11: "...oGSeeSSeeSGo...",
        12: "...oSGGGSSGGGSo...",
        13: "...oSSSSmmSSSSo.n.",
    },
)
NERD_B = _patch(
    NERD_A,
    {
        0: "...........FF.....",
        1: "..........FFFf....",
        2: ".........FFFf.....",
        9: "...oSGGqSSGGGSo...",
    },
)
# Writing an answer: talks (mouth opens and closes).
TALK_A = _patch(
    _BASE,
    {
        13: "...oSSSSmmSSSSo.n.",
    },
)
TALK_B = _patch(
    _BASE,
    {
        13: "...oSSSmmmmSSSo.n.",
        14: "....osSSmmSSso.n..",
    },
)
# Listening while the user types: raised brows, sound waves by the ear.
LISTEN_A = _patch(
    _BASE,
    {
        9: "...oSSooSSooSSo...",
        10: ".q.oSSewSSewSSo...",
        11: "q..oSSeeSSeeSSo...",
        12: ".q.oScSSSSSScSo...",
    },
)
LISTEN_B = _patch(
    LISTEN_A,
    {
        10: "...oSSewSSewSSo...",
        11: ".q.oSSeeSSeeSSo...",
        12: "...oScSSSSSScSo...",
    },
)
# Dozing after a long idle: eyes closed, "z" drifting up.
SLEEP_A = _patch(
    _BASE,
    {
        0: "qqqqq......FF.....",
        1: "...q......FFFf....",
        2: ".q.......FFFf.....",
        3: "qqqqq.oooFFfoo....",
        10: "...oSSSSSSSSSSo...",
        11: "...oSSeeSSeeSSo...",
        13: "...oSSSSSmSSSSo.n.",
    },
)
SLEEP_B = _patch(
    SLEEP_A,
    {
        0: "...........FF.....",
        1: "qqqq......FFFf....",
        2: "..q......FFFf.....",
        3: "qqqq..oooFFfoo....",
    },
)

# Waving hello: a little hand pops up beside the face.
WAVE_A = _patch(
    HAPPY,
    {
        9: ".S.oSSSSSSSSSSo...",
        10: "SSSoSSeSSSSeSSo...",
        11: ".SSoSeSeSSeSeSo...",
    },
)
WAVE_B = _patch(
    HAPPY,
    {
        8: "S..oSSSSSSSSSSo...",
        9: "SS.oSSSSSSSSSSo...",
        10: ".SSoSSeSSSSeSSo...",
    },
)
# Saved something to memory: big smile and a heart.
MEMORY_A = _patch(
    HAPPY,
    {
        0: ".k.k.......FF.....",
        1: "kkkkk.....FFFf....",
        2: ".kkk.....FFFf.....",
        3: "..k...oooFFfoo....",
    },
)
MEMORY_B = _patch(
    HAPPY,
    {
        0: "...........FF.....",
        1: ".k.k......FFFf....",
        2: "kkkkk....FFFf.....",
        3: ".kkk..oooFFfoo....",
    },
)
# Searching the knowledge base: eyes to the side, a magnifying glass.
SEARCH_A = _patch(
    _BASE,
    {
        0: ".GGG.......FF.....",
        1: "G.w.G.....FFFf....",
        2: "G...G....FFFf.....",
        3: ".GGG..oooFFfoo....",
        4: "G...ooHHHHHHHHo...",
        10: "...oSSweSSweSSo...",
        13: "...oSSSSSmSSSSo.n.",
    },
)
SEARCH_B = _patch(
    SEARCH_A,
    {
        0: "..GGG......FF.....",
        1: ".G.w.G....FFFf....",
        2: ".G...G...FFFf.....",
        3: "..GGG.oooFFfoo....",
        4: ".G..ooHHHHHHHHo...",
    },
)

FRAMES: dict[str, list[list[str]]] = {
    "idle": [IDLE, IDLE, IDLE, IDLE, IDLE, IDLE, BLINK],
    "thinking": [THINK_A, THINK_B],
    "executing": [PLAY_A, PLAY_B],
    "success": [HAPPY],
    "error": [ERROR],
    "coding": [NERD_A, NERD_A, NERD_B],
    "writing": [TALK_A, TALK_B],
    "listening": [LISTEN_A, LISTEN_B],
    "sleeping": [SLEEP_A, SLEEP_B],
    "wave": [WAVE_A, WAVE_B],
    "memory": [MEMORY_A, MEMORY_B],
    "searching": [SEARCH_A, SEARCH_B],
    "jump": [HAPPY],
}

WIDTH = _ROW_LEN
HEIGHT = len(_BASE)


# ----- topic accessories ---------------------------------------------------------------
# Layered over any frame: "_" keeps the pixel underneath, any other char replaces it
# ("." erases). Rows not listed are untouched.

PALETTE.update(
    {
        "D": "#1E2230",  # sunglasses lens
        "W": "#F7F7FA",  # chef hat
        "V": "#D5D9E3",  # chef hat shade
        "K": "#E5566B",  # headphone cups
        "M": "#262A36",  # mortarboard
    }
)

ACCESSORIES: dict[str, dict[int, str]] = {
    # Travel: dark sunglasses with a glint.
    "sunglasses": {
        9: "____DDDDDDDDDD____",
        10: "____DwDDDDwDDD____",
        11: "____DDDD__DDDD____",
    },
    # Cooking: a puffy chef's toque replaces the beret and feather.
    "chef_hat": {
        0: "......oooo........",
        1: "....ooWWWWoo......",
        2: "...oWWWWWWWWo.....",
        3: "...oWWWWWWWWWo....",
        4: "...oWWVWWWVWWo....",
        5: "....oWWWWWWWo.....",
        6: "...oVVVVVVVVVVo...",
        7: "...oooooooooooo...",
    },
    # Music: headphones over the ears.
    "headphones": {
        6: "__D_____________D_",
        7: "__D_____________D_",
        8: "__D_____________D_",
        9: "_KK____________KK_",
        10: "_KK____________KK_",
        11: "_KK____________KK_",
        12: "_KK____________KK_",
    },
    # Studying: a graduation cap with a golden tassel.
    "grad_cap": {
        0: "..................",
        1: "..................",
        2: "..oooooooooooooo..",
        3: ".oMMMMMMMMMMMMMMo.",
        4: "..ooooooooMoooooF.",
        5: "....oMMMMMMMMo..F.",
        6: "....oMMMMMMMMo..F.",
        7: "...oooooooooooo.f.",
    },
}
for _accessory in ACCESSORIES.values():
    for _row in _accessory.values():
        assert len(_row) == _ROW_LEN, _row


def with_accessory(rows: list[str], accessory: str | None) -> list[str]:
    """``rows`` with the accessory layered on top (unknown/None → unchanged)."""
    layer = ACCESSORIES.get(accessory or "")
    if not layer:
        return rows
    result = list(rows)
    for index, overlay in layer.items():
        base = result[index]
        result[index] = "".join(b if o == "_" else o for b, o in zip(base, overlay, strict=True))
    return result
