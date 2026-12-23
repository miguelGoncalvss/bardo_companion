"""Colours of the mascot and his topic accessories, as pixel-art rows.

Pure data (no Qt). The body itself is painted from poses (``bard_pose``/``bard_art``);
accessories are layers on an 18 x 20 grid over his head, doubled when painted.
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
    "D": "#1E2230",  # sunglasses lens
    "W": "#F7F7FA",  # chef hat
    "V": "#D5D9E3",  # chef hat shade
    "K": "#E5566B",  # headphone cups
    "M": "#262A36",  # mortarboard
}

WIDTH = 18
HEIGHT = 20

# "_" keeps what is underneath, "." is empty, "o" marks an edge (the painter outlines).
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
        assert len(_row) == WIDTH, _row
