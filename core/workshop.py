"""The 3D printing workshop: what a print costs, what to charge and the steps of a job.

Pure arithmetic over a printer, a resin and the user's own prices, so the same numbers
come out on the page, in the chat and in the tests.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from config.settings import WorkshopRules
from core.when import plain_text

# The columns of the board, in order ("finish" is washing, curing and sanding: it comes before
# the paint); "delivered" leaves it.
BOARD_STAGES = ("todo", "doing", "finish", "paint", "deliver")
STAGES = (*BOARD_STAGES, "delivered")

RESIN_COLORS = ("grey", "white", "black", "green", "blue", "purple", "red", "orange", "skin", "clear")


@dataclass(frozen=True)
class Printer:
    """Defaults are those of a Creality Halot R6 (``id`` 0 = not saved by the user yet).

    The lives are Creality's own figures for its resin printers (display ~3000 h, release
    film ~30 000 layers); the prices are examples to be replaced.
    """

    id: int = 0
    name: str = "Creality Halot R6"
    price: float = 1300.0
    life_hours: float = 6000.0  # hours until it has paid for itself
    watts: float = 42.0
    display_price: float = 400.0
    display_life: float = 3000.0  # hours
    display_hours: float = 0.0  # since the display was last changed
    film_price: float = 60.0
    film_life: float = 30000.0  # layers: each one pulls the film once
    film_layers: float = 0.0
    total_hours: float = 0.0
    layer_mm: float = 0.05
    layer_seconds: float = 10.0  # 5 s of light, 4 mm up and down, 1 s of rest

    @property
    def display_wear(self) -> float:
        """0.0 (new) to 1.0 (at the end of its life) and beyond."""
        return self.display_hours / self.display_life if self.display_life > 0 else 0.0

    @property
    def film_wear(self) -> float:
        return self.film_layers / self.film_life if self.film_life > 0 else 0.0


@dataclass(frozen=True)
class Resin:
    id: int = 0
    name: str = ""
    color: str = "grey"
    price: float = 130.0
    bottle_ml: float = 1000.0
    stock_ml: float = 0.0

    @property
    def per_ml(self) -> float:
        return self.price / self.bottle_ml if self.bottle_ml > 0 else 0.0


@dataclass(frozen=True)
class PrintInputs:
    """One plate as the slicer reports it, and the work around it."""

    ml: float = 0.0
    minutes: float = 0.0
    layers: int = 0  # 0 = worked out from the time
    prints: int = 1  # times this plate is printed
    pieces: int = 1  # pieces the customer gets, over all the plates
    work_minutes: float = 0.0  # supports, washing, curing, sanding
    paint_minutes: float = 0.0
    extras: float = 0.0  # packaging, delivery, magnets...
    margin: float | None = None  # % over the cost (None = the usual one)

    @property
    def total_ml(self) -> float:
        return self.ml * max(1, self.prints)

    @property
    def total_minutes(self) -> float:
        return self.minutes * max(1, self.prints)

    def total_layers(self, printer: Printer) -> float:
        if self.layers > 0:
            return self.layers * max(1, self.prints)
        return self.total_minutes * 60 / printer.layer_seconds if printer.layer_seconds > 0 else 0.0


LINES = ("resin", "energy", "machine", "display", "film", "supplies", "failure", "work", "paint", "extras")


@dataclass(frozen=True)
class Quote:
    lines: tuple[tuple[str, float], ...]  # (what, money), in the order of LINES, zeros left out
    cost: float
    fee: float
    price: float
    pieces: int
    own_hours: float  # hours of the user's own work

    @property
    def profit(self) -> float:
        return self.price - self.fee - self.cost

    @property
    def per_piece(self) -> float:
        return self.price / max(1, self.pieces)

    def line(self, name: str) -> float:
        return dict(self.lines).get(name, 0.0)


def _round_up(value: float, step: float) -> float:
    if step <= 0:
        return round(value, 2)
    return round(math.ceil(value / step - 1e-9) * step, 2)


def _each(price: float, life: float) -> float:
    return price / life if life > 0 else 0.0


def make_quote(inputs: PrintInputs, printer: Printer, resin: Resin, rules: WorkshopRules) -> Quote:
    prints = max(1, inputs.prints)
    hours = inputs.total_minutes / 60
    amounts = {
        "resin": inputs.total_ml * (1 + rules.waste_percent / 100) * resin.per_ml,
        "energy": printer.watts / 1000 * hours * rules.kwh_price,
        "machine": _each(printer.price, printer.life_hours) * hours,
        "display": _each(printer.display_price, printer.display_life) * hours,
        "film": _each(printer.film_price, printer.film_life) * inputs.total_layers(printer),
        "supplies": rules.supplies_per_print * prints if inputs.ml or inputs.minutes else 0.0,
    }
    # Some prints fail: each good one carries its share of the lost ones.
    amounts["failure"] = sum(amounts.values()) * rules.failure_percent / 100
    amounts["work"] = inputs.work_minutes / 60 * rules.hour_price
    amounts["paint"] = inputs.paint_minutes / 60 * rules.paint_hour_price
    amounts["extras"] = inputs.extras
    cost = sum(amounts.values())
    margin = rules.margin_percent if inputs.margin is None else inputs.margin
    wanted = cost * (1 + margin / 100) / (1 - rules.fee_percent / 100)
    price = _round_up(wanted, rules.round_to)
    return Quote(
        lines=tuple((name, amounts[name]) for name in LINES if amounts[name] > 0),
        cost=cost,
        fee=price * rules.fee_percent / 100,
        price=price,
        pieces=max(1, inputs.pieces),
        own_hours=(inputs.work_minutes + inputs.paint_minutes) / 60,
    )


@dataclass(frozen=True)
class PrintJob:
    id: int
    title: str
    client: str = ""
    stage: str = "todo"
    due_at: datetime | None = None  # aware, UTC
    printer_id: int = 0
    resin_id: int = 0
    ml: float = 0.0  # all the plates together
    minutes: float = 0.0
    layers: float = 0.0
    pieces: int = 1
    price: float = 0.0
    cost: float = 0.0
    started_at: datetime | None = None
    counted: bool = False  # its resin and hours were already taken into account
    picture: bytes = b""  # the piece, from its sliced file (a small PNG)
    delivered_at: datetime | None = None
    failures: int = 0  # times it had to be printed again

    @property
    def ends_at(self) -> datetime | None:
        if self.stage != "doing" or self.started_at is None or self.minutes <= 0:
            return None
        return self.started_at + timedelta(minutes=self.minutes)

    def progress(self, now: datetime) -> float | None:
        """0.0 to 1.0 by the clock (None when nothing is known about the time)."""
        if self.ends_at is None or self.started_at is None:
            return None
        return min(1.0, max(0.0, (now - self.started_at).total_seconds() / (self.minutes * 60)))

    @property
    def next_stage(self) -> str | None:
        place = STAGES.index(self.stage)
        return STAGES[place + 1] if place + 1 < len(STAGES) else None


# ----- words and numbers for people ------------------------------------------------------------

_FILE_TAIL = re.compile(
    r"(?:[\s_\-.]+(?:(?:plate|placa)[\s_\-]*\d+|(?:pre[\s_\-]?)?supported|com suportes?|sliced|fatiado)|"
    r"\.(?:stl|obj|3mf|lys|chitubox|cxdlpv?4?|ctb|goo))$",
    re.IGNORECASE,
)
_LITTLE = frozenset(["de", "da", "do", "das", "dos", "e", "com", "para", "of", "the", "and", "with", "for"])


def piece_name(text: str) -> str:
    """A file's name as a person would write it: "CAPITA LUA_Plate 1" is "Capita Lua"."""
    name = text.strip()
    while (shorter := _FILE_TAIL.sub("", name)) != name and re.search(r"\w", shorter):
        name = shorter
    name = " ".join(name.replace("_", " ").split())
    if name.isupper() and any(len(word) > 3 for word in name.split()):  # it was shouting

        def calm(place: int, word: str) -> str:
            if place and word.lower() in _LITTLE:
                return word.lower()
            spoken = re.search(r"[AEIOUÀ-ÚY]", word) is not None and not re.search(r"\d", word)
            return word.capitalize() if spoken else word  # RPG, D20

        name = " ".join(calm(place, word) for place, word in enumerate(name.split()))
    return name or text.strip()


def money(value: float, language: str = "pt_BR") -> str:
    text = f"{value:,.2f}"
    if language == "pt_BR":
        text = text.replace(",", "·").replace(".", ",").replace("·", ".")
    return f"R$ {text}"


def duration(minutes: float) -> str:
    """ "6h30", "45 min"."""
    total = round(minutes)
    hours, rest = divmod(total, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours}h{rest:02d}" if rest else f"{hours}h"


# ----- asked in the chat ------------------------------------------------------------------------

_ASKS = re.compile(r"\b(?:orcamento|orcar|cobrar|cobro|preco|precificar|custa|custo|valor|quote|charge|price|cost)\b")
_NUMBER = r"(\d+(?:[.,]\d+)?)"
_ML = re.compile(rf"{_NUMBER}\s*ml\b")
_CLOCK = re.compile(r"(\d+)\s*(?:h|horas?|hours?)\s*(?:e\s*)?(\d{1,2})?\s*(?:min\w*|m)?\b")
_DECIMAL_HOURS = re.compile(r"(\d+[.,]\d+)\s*(?:h|horas?|hours?)\b")
_MINUTES = re.compile(rf"{_NUMBER}\s*(?:min|minutos?|minutes?)\b")
_PIECES = re.compile(r"(\d+)\s*(?:pecas?|miniaturas?|unidades?|bonecos?|pieces?|minis?)\b")
_PAINT = re.compile(r"\b(?:de\s+)?(?:pint\w+|paint\w*)\b")


def _minutes_in(text: str) -> float:
    decimal = _DECIMAL_HOURS.search(text)
    if decimal:
        return float(decimal[1].replace(",", ".")) * 60
    clock = _CLOCK.search(text)
    if clock:
        return int(clock[1]) * 60 + int(clock[2] or 0)
    only = _MINUTES.search(text)
    return float(only[1].replace(",", ".")) if only else 0.0


def parse_quote(text: str) -> PrintInputs | None:
    """ "quanto cobrar por 45 ml e 6h30, com 2h de pintura?" (None when it is not that clear)."""
    plain = plain_text(text)
    ml = _ML.search(plain)
    if ml is None or len(text) > 300 or not _ASKS.search(plain):
        return None
    paint = 0.0
    for part in re.split(r"[,;+]|\be mais\b|\bcom\b|\bmais\b|\bplus\b|\bwith\b", plain):
        if _PAINT.search(part) and _minutes_in(part):
            paint = _minutes_in(part)
            plain = plain.replace(part, " ", 1)
            break
    minutes = _minutes_in(plain)
    if minutes <= 0:
        return None  # without the time, the wear is unknown: let him ask
    pieces = _PIECES.search(plain)
    return PrintInputs(
        ml=float(ml[1].replace(",", ".")),
        minutes=minutes,
        pieces=max(1, int(pieces[1])) if pieces else 1,
        paint_minutes=paint,
    )


_STEPS: tuple[tuple[str, str], ...] = (
    (r"(?:comecei a|comecando a|estou|to|started) (?:imprimir|imprimindo|printing)", "doing"),
    (r"(?:terminei de|acabei de|ja|finished) (?:imprimir|imprimi|printing)", "finish"),
    (
        r"(?:terminei de|acabei de|ja|finished) (?:lixar|lixei|curar|curei|lavar|lavei|dar acabamento em|"
        r"dar acabamento n[ao]|curing|sanding|washing)",
        "paint",
    ),
    (
        r"(?:terminei de|acabei de|ja|finished) (?:pintar|pintei|painting|finalizar|finalizei|envernizar|envernizei)",
        "deliver",
    ),
    (r"(?:ja )?(?:entreguei|delivered)", "delivered"),
)
# "passa o goblin para a pintura", "move o busto pra entrega"
_MOVE = re.compile(
    r"^(?:bardo )?(?:pode )?"
    r"(?:pass(?:a|e|ar)|mov(?:a|e|er)|mand(?:a|e|ar)|coloc(?:a|ar)|coloque|bot(?:a|e|ar)|move|put|send) "
    r"(?P<what>.+) (?:para|pra|pro|em|na|no|to|in) (?:a |o |etapa (?:de |da )?|the )*(?P<where>[a-z ]+)$"
)
_PLACES = (
    (r"^(?:entregue|entregues|delivered)$", "delivered"),
    (r"^(?:fila|a fazer|fazer|to do|todo|queue)$", "todo"),
    (r"^(?:impress\w+|imprimir|imprimindo|fazendo|printing|printer)$", "doing"),
    (r"^(?:cura|curar|acabamento|lixar|lixa|cura e acabamento|curing|finishing)$", "finish"),
    (r"^(?:pintura|pintar|pintura e finalizacao|painting|paint)$", "paint"),
    (r"^(?:entrega|entregar|pront[oa]s?(?: para entrega\w*)?|delivery|deliver)$", "deliver"),
)


def _only_one(said: str, jobs: list[PrintJob]) -> int:
    """The one job these words can mean (0 when none or several)."""
    words = {word for word in re.findall(r"\w+", said) if word not in _SMALL}
    found = [
        job.id for job in jobs if words and words <= set(re.findall(r"\w+", plain_text(f"{job.title} {job.client}")))
    ]
    return found[0] if len(found) == 1 else 0


_SMALL = frozenset(["pedido", "order", "o", "a", "os", "as", "do", "da", "de", "the", "pro", "pra", "para", "ao", "to"])


def parse_step(text: str, jobs: list[PrintJob]) -> tuple[int, str] | None:
    """ "terminei de pintar o dragão" -> (its id, "deliver"), when only one job can be meant."""
    if "?" in text or len(text) > 160:
        return None
    plain = re.sub(r"[.!,]+", " ", plain_text(text)).strip()
    for pattern, stage in _STEPS:
        said = re.match(rf"(?:bardo )?(?:eu )?{pattern}\s+(.+)$", plain)
        if said is None:
            continue
        found = _only_one(said[1], jobs)
        return (found, stage) if found else None
    asked = re.sub(r"\b(?:por favor|please|bardo querido|bardo|obrigad[oa]|valeu)\b", " ", plain)
    moved = _MOVE.match(re.sub(r"\s+", " ", asked).strip())
    if moved is not None:
        for pattern, stage in _PLACES:
            if re.match(pattern, moved["where"].strip()):
                found = _only_one(moved["what"], jobs)
                return (found, stage) if found else None
    return None
