"""What to check when a resin print goes wrong: short, common advice for the model to answer from.

General practice for monochrome LCD printers. Times and temperatures are usual ranges, not the
settings of one resin: the label of the bottle always comes first, and the text says so.
"""

from __future__ import annotations

import re

from core.when import plain_text

_GUIDE: tuple[tuple[str, str, str], ...] = (
    (
        r"\b(?:grud\w+|desgrud\w+|descol\w+|cai\w*|soltou|soltando|ader\w+|stick\w*|fell|adhesion)\b",
        "PEÇA NÃO GRUDA OU CAI DA PLATAFORMA, em ordem do que verificar: 1) nivelar a plataforma de novo; 2) limpar a "
        "plataforma com álcool e lixar de leve se estiver lisa; 3) aumentar a exposição das camadas de base (costuma ficar "
        "entre 25 e 40 s, de 4 a 8 camadas); 4) ambiente frio atrapalha: resina entre 20 e 30 °C; 5) agitar a garrafa antes. "
        "Se a peça ficou presa na película, esvaziar e filtrar a cuba antes de imprimir de novo.",
        "PRINT DOES NOT STICK OR FALLS FROM THE PLATE, in order: 1) level the plate again; 2) clean it with alcohol and sand "
        "it lightly if smooth; 3) raise the exposure of the bottom layers (usually 25 to 40 s, 4 to 8 layers); 4) cold hurts: "
        "keep the resin between 20 and 30 °C; 5) shake the bottle first. If the piece stuck to the film, empty and filter "
        "the vat before printing again.",
    ),
    (
        r"\b(?:suportes?|supports?)\b",
        "SUPORTES: se quebram ou soltam, usar pontas um pouco mais grossas, mais suportes nas partes que começam no ar "
        "(ilhas) e subir mais devagar. Inclinar a peça uns 30 a 45 graus reduz a força em cada camada. Se marcam demais, "
        "ponta mais fina e retirar antes da cura final, com água morna.",
        "SUPPORTS: if they break or let go, use slightly thicker tips, more of them where parts start in the air (islands) "
        "and lift more slowly. Tilting the piece 30 to 45 degrees lowers the pull of each layer. If they leave marks, use "
        "thinner tips and remove them before the final cure, in warm water.",
    ),
    (
        r"\b(?:camadas? (?:separ\w+|abr\w+|rach\w+)|delamin\w+|rach\w+|trinc\w+|layer separation|crack\w*)\b",
        "CAMADAS SEPARANDO OU PEÇA RACHANDO: aumentar um pouco a exposição normal (de 0,2 em 0,2 s), subir mais devagar e "
        "conferir se a película não está frouxa ou furada. Rachou dias depois: costuma ser resina líquida presa dentro de "
        "peça oca; fazer furos de drenagem e lavar por dentro antes de curar.",
        "LAYERS SEPARATING OR CRACKS: raise the normal exposure a little (0.2 s at a time), lift more slowly and check that "
        "the film is not loose or pierced. Cracks days later usually mean liquid resin trapped in a hollow piece: add "
        "drain holes and wash the inside before curing.",
    ),
    (
        r"\b(?:lav(?:ar|agem|o)|alcool|isoprop\w+|ipa|pegajos\w+|grudent\w+|melad\w+|wash\w*|sticky|tacky)\b",
        "LAVAGEM E PEÇA PEGAJOSA: lavar em álcool isopropílico de 3 a 5 minutos no total (muito tempo enfraquece a peça), "
        "de preferência em dois banhos, o segundo com álcool limpo. Secar por completo antes da cura: peça molhada fica "
        "esbranquiçada e pegajosa. Resina lavável em água usa água, mas essa água também é resíduo.",
        "WASHING AND STICKY PIECES: wash in isopropyl alcohol for 3 to 5 minutes in all (too long weakens it), ideally in two "
        "baths, the second one clean. Dry completely before curing: a wet piece turns white and sticky. Water-washable "
        "resin uses water, but that water is waste too.",
    ),
    (
        r"\b(?:cura (?:uv|final)|tempo de cura|curar (?:a|as|uma|por)|quanto tempo (?:de|na) cura|amarel\w+|cure time|curing time|yellow\w*)\b",
        "CURA FINAL: depende da resina e da luz; costuma levar de 2 a 6 minutos numa estação de cura, girando a peça. Curar "
        "demais deixa quebradiça e amarelada. Começar com pouco e repetir se ainda estiver mole ou pegajosa.",
        "FINAL CURE: depends on the resin and the light; usually 2 to 6 minutes in a curing station, turning the piece. Too "
        "much makes it brittle and yellow. Start short and repeat if it is still soft or sticky.",
    ),
    (
        r"\b(?:exposicao|exposure|calibr\w+|detalhes? (?:sum\w+|perd\w+)|validation)\b",
        "EXPOSIÇÃO: pouca luz deixa a peça mole, com partes faltando e suportes soltos; luz demais engorda a peça e apaga os "
        "detalhes. Imprimir uma peça de calibração e mudar de 0,2 em 0,2 s. Trocar de resina ou de cor pede calibrar de novo.",
        "EXPOSURE: too little leaves the piece soft, with missing parts and loose supports; too much makes it fat and erases "
        "detail. Print a calibration piece and change 0.2 s at a time. A new resin or colour needs calibrating again.",
    ),
    (
        r"\b(?:segur\w+|toxic\w+|luvas?|mascara|cheiro|descart\w+|jogar fora|safety|gloves?|fumes|dispose)\b",
        "SEGURANÇA: luvas de nitrila, local ventilado e óculos ao mexer com resina líquida. Não jogar resina nem o álcool sujo "
        "no ralo: deixar no sol ou na luz UV até endurecer e descartar como sólido. Caiu na pele: lavar com água e sabão, não "
        "com álcool.",
        "SAFETY: nitrile gloves, a ventilated place and glasses when handling liquid resin. Never pour resin or dirty alcohol "
        "down the drain: leave it under the sun or UV light until hard and throw it away as a solid. On the skin: soap and "
        "water, not alcohol.",
    ),
    (
        r"\b(?:guardar|armazen\w+|valid\w+|vencid\w+|filtr\w+|agitar|store|storage|expired?|filter|shake)\b",
        "CUIDAR DA RESINA: guardar fechada, longe do sol e do calor; agitar bem antes de usar; filtrar ao devolver da cuba "
        "para a garrafa. Costuma valer cerca de um ano fechada; se estiver com grumos que não se desfazem, não usar.",
        "CARING FOR RESIN: keep it closed, away from sun and heat; shake well before use; filter it when it goes back from "
        "the vat to the bottle. It usually lasts about a year closed; if it has lumps that do not dissolve, do not use it.",
    ),
)
_PROBLEM = re.compile(
    r"\b(?:por ?que|como (?:faco|evito|evitar|resolvo|resolver|limpo|limpar|lavo|lavar|tiro|tirar|guardo|calibro|arrumo)|"
    r"o que faco|problema|dica|posso|pode|devo|quanto tempo|qual (?:o )?tempo|why|how (?:do|can|long|should)|tips?)\b"
)


def advice(question: str, language: str = "pt_BR") -> str:
    """What is known about the problem asked about ("" when it is not one)."""
    plain = plain_text(question)
    if not _PROBLEM.search(plain):
        return ""
    found = [pt if language == "pt_BR" else en for pattern, pt, en in _GUIDE if re.search(pattern, plain)]
    return "\n".join(found[:2])
