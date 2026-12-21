"""Pixel art for Bardo's stage: extra poses of the bard and the props he plays with.

Same format as ``mascot_sprites`` (lists of equal-length strings, "." transparent, every
other character a palette key). Poses are 18 x 20 like the mascot; props have their
own sizes and are drawn standing on the stage floor.
"""

from __future__ import annotations

from interface.components import mascot_sprites as base
from interface.components.mascot_sprites import _patch

PALETTE = base.PALETTE
PALETTE.update(
    {
        "B": "#B5473A",  # book cover
        "b": "#7E2F27",  # book cover shadow
        "P": "#F7F1E1",  # paper
        "p": "#D9CFB6",  # paper shadow / page lines
        "Y": "#8A5A33",  # wood
        "y": "#5E3B20",  # wood shadow
        "Z": "#1C2433",  # screen
        "A": "#9AA3B5",  # metal
        "a": "#5A6273",  # metal shadow
        "I": "#CFE3FF",  # glass / screen glow
        "U": "#E8C77A",  # sand
        "E": "#3E8E6B",  # second book colour
        "R": "#5577D9",  # third book colour
    }
)

# ----- the bard without his lute (it was tossed or set down) ---------------------------
NO_LUTE = _patch(
    base._BASE,
    {
        13: "...oSSSSmmSSSSo...",
        14: "....osSSSSSSso....",
        15: "....ooTTTTTToo....",
        16: "...oTTTTTTTTTTo...",
        17: "..oTTTtggtTTTTTo..",
        18: "..oTTTTTTTTTTTTo..",
        19: "...oooooooooooo...",
    },
)
NO_LUTE_BLINK = _patch(NO_LUTE, {10: "...oSSSSSSSSSSo...", 11: "...oSSeeSSeeSSo..."})

# ----- walking: the feet alternate (the stage also bobs the sprite by a pixel) -----------
WALK_A = _patch(base._BASE, {19: "...ooo....olLLLl.."})
WALK_B = _patch(base._BASE, {19: ".....ooo..olLLLl.."})
WALK_NO_LUTE_A = _patch(NO_LUTE, {19: "...ooo.....ooo...."})
WALK_NO_LUTE_B = _patch(NO_LUTE, {19: ".....ooo.ooo......"})

# ----- coding: glasses on, hands on the keyboard in front of him (the laptop is a prop) --
_GLASSES = {
    9: "...oSGGGSSGGGSo...",
    10: "...oGSewGGewSGo...",
    11: "...oGSeeSSeeSGo...",
    12: "...oSGGGSSGGGSo...",
}
TYPE_A = _patch(NO_LUTE, {**_GLASSES, 16: "...oTTTTTTTTTTSS..", 17: "..oTTTtggtTTTTTSS."})
TYPE_B = _patch(
    NO_LUTE,
    {
        **_GLASSES,
        0: "...........FF..q..",
        1: "..........FFFfq.q.",
        16: "...oTTTTTTTTTTTSS.",
        17: "..oTTTtggtTTTTTTS.",
    },
)

# ----- reading: an open book in his hands, eyes down, a page turning -----------------------
_EYES_DOWN = {10: "...oSSSSSSSSSSo...", 11: "...oSSeeSSeeSSo..."}
READ_A = _patch(
    NO_LUTE,
    {
        **_EYES_DOWN,
        15: "....ooTTTTTToo....",
        16: "..SoPPPPPbPPPPPoS.",
        17: "..SBPpPpPbPpPpPBS.",
        18: "..oBPPPPPbPPPPPBo.",
        19: "...BBBBBBBBBBBBB..",
    },
)
READ_B = _patch(
    READ_A,
    {
        15: "....ooTTTTTToPP...",
        16: "..SoPPPPPbPPPPPPS.",
        17: "..SBPpPpPbPPPPPBS.",
    },
)
# Holding the book up, proud, after finding the answer.
PRESENT = _patch(
    NO_LUTE,
    {
        10: "...oSSeSSSSeSSo...",
        11: "...oSeSeSSeSeSo...",
        13: "...oSSSmmmmSSSo...",
        14: "....osSSSSSSsoBBB.",
        15: "....ooTTTTTTooBPB.",
        16: "...oTTTTTTTTTSBPB.",
        17: "..oTTTtggtTTTTBBB.",
    },
)
# Carrying the book back while walking.
CARRY_A = _patch(WALK_NO_LUTE_A, {16: "...oTTTTTTTTTTBB..", 17: "..oTTTtggtTTTSBPB.", 18: "..oTTTTTTTTTTTBB.."})
CARRY_B = _patch(WALK_NO_LUTE_B, {16: "...oTTTTTTTTTTBB..", 17: "..oTTTtggtTTTSBPB.", 18: "..oTTTTTTTTTTTBB.."})
# Reaching up to a shelf (or bending to pick the lute up).
REACH = _patch(
    NO_LUTE,
    {
        5: "...oHHHHHHHHHHHHoS",
        6: "..oHHHHHHhhhhhHHoS",
        7: "..ooooooooooooooS.",
        8: "...oSSSSSSSSSSoS..",
        10: "...oSSweSSweSSo...",
    },
)
# A deep bow (head lower, eyes closed) after a finished job.
BOW = _patch(
    base.HAPPY,
    {
        0: "..................",
        1: "...........FF.....",
        2: "..........FFFf....",
        3: ".........FFFf.....",
        4: "......oooFFfoo....",
        5: "....ooHHHHHHHHo...",
        6: "...oHHHHHHHHHHHHo.",
        7: "..ooooooooooooooo.",
        8: "...oSSSSSSSSSSo...",
        9: "...oSSeSSSSeSSo...",
        10: "...oSeSeSSeSeSo...",
        11: "...oScSSSSSScSo...",
        12: "...oSSSmmmmSSSo.n.",
    },
)

FRAMES: dict[str, list[list[str]]] = {
    "idle_no_lute": [NO_LUTE] * 6 + [NO_LUTE_BLINK],
    "walk": [WALK_A, WALK_B],
    "walk_no_lute": [WALK_NO_LUTE_A, WALK_NO_LUTE_B],
    "typing": [TYPE_A, TYPE_B, TYPE_A, TYPE_A],
    "reading": [READ_A, READ_A, READ_B],
    "present": [PRESENT],
    "carry": [CARRY_A, CARRY_B],
    "reach": [REACH],
    "bow": [BOW],
}
FRAME_MS = {
    "idle_no_lute": 420,
    "walk": 160,
    "walk_no_lute": 160,
    "carry": 160,
    "typing": 140,
    "reading": 520,
    "present": 600,
    "reach": 400,
    "bow": 600,
}
# Poses where he is not holding the lute (so the stage must not draw it twice).
WITHOUT_LUTE = {"idle_no_lute", "walk_no_lute", "typing", "reading", "present", "carry", "reach"}

# ----- props -----------------------------------------------------------------------------
SHELF = [
    "oooooooooooo",
    "oYYYYYYYYYYo",
    "oyBRBEPBRyyo",
    "oyBRBEPBRyyo",
    "oyBRBEPBRyyo",
    "oYYYYYYYYYYo",
    "oyEPRBBEyRyo",
    "oyEPRBBEyRyo",
    "oyEPRBBEyRyo",
    "oYYYYYYYYYYo",
    "oyRBByEPRBEo",
    "oyRBByEPRBEo",
    "oyRBByEPRBEo",
    "oYYYYYYYYYYo",
    "oyyyyyyyyyyo",
    "oYYYYYYYYYYo",
    "oo........oo",
]
LAPTOP_A = [
    ".oooooooooo",
    ".oZZZZZZZZo",
    ".oZIIZTTZZo",
    ".oZTTTZIZZo",
    ".oZIZTTTZZo",
    ".oZZZZZZZZo",
    ".oooooooooo",
    "oAAAAAAAAAAo",
    "oooooooooooo",
]
LAPTOP_B = [
    ".oooooooooo",
    ".oZZZZZZZZo",
    ".oZTTZIIZZo",
    ".oZIZTTTZZo",
    ".oZTTZZZZZo",
    ".oZZZZZZZZo",
    ".oooooooooo",
    "oAAAAAAAAAAo",
    "oooooooooooo",
]
LUTE_ON_FLOOR = [
    "....oooo....",
    "..ooLLLLoo..",
    ".oLLLrrLLLo.",
    "oLLLrllrLLLo",
    "oLLLrllrLLLonnnn",
    "oLLLLrrLLLLo....",
    ".olLLLLLLlo.....",
    "..oollllo.......",
]
TELESCOPE = [
    "......oooo",
    "....ooAIAo",
    "..ooAAAAo.",
    "ooAAAAoo..",
    "oaaoo.....",
    "..oyo.....",
    "..oyo.....",
    ".oy.yo....",
    "oy...yo...",
]
HOURGLASS_A = [
    "oyyyyyyo",
    ".oIIIIo.",
    ".oUUUUo.",
    "..oUUo..",
    "...oo...",
    "..oIIo..",
    ".oIIIIo.",
    ".oIUUIo.",
    "oyyyyyyo",
]
HOURGLASS_B = [
    "oyyyyyyo",
    ".oIIIIo.",
    ".oIUUIo.",
    "..oUUo..",
    "...oo...",
    "..oIUo..",
    ".oIUUIo.",
    ".oUUUUo.",
    "oyyyyyyo",
]
SCROLL = [
    ".........F",
    "........Ff",
    ".......Ff.",
    "oooooooo..",
    "oPPPPPPPo.",
    "oPppppPPo.",
    "oPPPPPPPo.",
    "oPpppPPPo.",
    "oooooooo..",
]
CAMERA = [
    "..ooo.......",
    ".oaaaoooooo.",
    "oaaaaaaaaaao",
    "oaaooooooaao",
    "oaaoIIIIoaao",
    "oaaoIwIIoaao",
    "oaaoooooaaao",
    "oaaaaaaaaaao",
    ".oooooooooo.",
]
FLASH = [
    "..q..",
    "q.q.q",
    ".qqq.",
    "qqwqq",
    ".qqq.",
    "q.q.q",
    "..q..",
]
FRAME = [
    "oooooooooo",
    "oggggggggo",
    "ogIIIIIIgo",
    "ogIIIqqIgo",
    "ogITTqTIgo",
    "ogTTTTTTgo",
    "oggggggggo",
    "oooooooooo",
    "...oyyo...",
]
CHEST = [
    ".oooooooooo.",
    "oYYYYYYYYYYo",
    "oyyyyyyyyyyo",
    "oooooggooooo",
    "oYYYYggYYYYo",
    "oYYYYYYYYYYo",
    "oyyyyyyyyyyo",
    "oooooooooooo",
]
HEART = [
    ".kk.kk.",
    "kkkkkkk",
    "kkkkkkk",
    ".kkkkk.",
    "..kkk..",
    "...k...",
]

PROPS: dict[str, list[list[str]]] = {
    "shelf": [SHELF],
    "laptop": [LAPTOP_A, LAPTOP_B],
    "lute": [LUTE_ON_FLOOR],
    "telescope": [TELESCOPE],
    "hourglass": [HOURGLASS_A, HOURGLASS_B],
    "scroll": [SCROLL],
    "camera": [CAMERA],
    "flash": [FLASH],
    "frame": [FRAME],
    "chest": [CHEST],
    "heart": [HEART],
}


def _pad(rows: list[str]) -> list[str]:
    width = max(len(row) for row in rows)
    return [row.ljust(width, ".") for row in rows]


for _name, _frames in PROPS.items():
    PROPS[_name] = [_pad(frame) for frame in _frames]
    for _frame in PROPS[_name]:
        assert all(len(row) == len(_frame[0]) for row in _frame), _name
        assert all(ch in PALETTE or ch == "." for row in _frame for ch in row), _name
for _name, _frames in FRAMES.items():
    for _frame in _frames:
        assert len(_frame) == base.HEIGHT and all(len(row) == base.WIDTH for row in _frame), _name
        assert all(ch in PALETTE or ch == "." for row in _frame for ch in row), _name


def all_frames() -> dict[str, list[list[str]]]:
    """Mascot poses (the original ones plus the stage ones), by animation name."""
    return {**base.FRAMES, **FRAMES}


def frame_ms(animation: str) -> int:
    from interface.components.mascot import _FRAME_MS

    return FRAME_MS.get(animation) or _FRAME_MS.get(animation, 380)


def mirrored(rows: list[str]) -> list[str]:
    """The frame facing the other way."""
    return [row[::-1] for row in rows]
