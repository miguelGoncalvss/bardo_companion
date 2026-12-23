"""Everything about the 3D printing workshop, worked out and in words, for the model to answer from.

Small models read well and add badly: every total, count, comparison and deadline is computed
here, so that answering is only a matter of finding the right line.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from config.settings import WorkshopRules
from core.when import plain_text
from core.workshop import BOARD_STAGES, Printer, PrintJob, Resin, duration, money

_MONTHS = {
    "pt_BR": [
        "janeiro",
        "fevereiro",
        "março",
        "abril",
        "maio",
        "junho",
        "julho",
        "agosto",
        "setembro",
        "outubro",
        "novembro",
        "dezembro",
    ],
    "en_US": [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ],
}
_DAYS = {
    "pt_BR": ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"],
    "en_US": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
_STAGES = {
    "pt_BR": ["A fazer (ainda não impresso)", "Imprimindo", "Cura e acabamento", "Pintura", "Pronto para entregar"],
    "en_US": ["To do (not printed yet)", "Printing", "Curing and finishing", "Painting", "Ready to deliver"],
}
MOST_OPEN, MOST_DELIVERED, MOST_CLIENTS = 30, 25, 12


@dataclass(frozen=True)
class Shop:
    """What is known at this moment."""

    open: list[PrintJob]
    delivered: list[PrintJob]  # the latest first
    printer: Printer
    resins: list[Resin]
    rules: WorkshopRules
    now: datetime
    language: str = "pt_BR"


@dataclass
class _Sum:
    orders: int = 0
    income: float = 0.0
    cost: float = 0.0
    known: float = 0.0  # income of the orders whose cost is known
    without_cost: int = 0
    ml: float = 0.0
    minutes: float = 0.0

    @classmethod
    def of(cls, jobs: Iterable[PrintJob]) -> _Sum:
        total = cls()
        for job in jobs:
            total.orders += 1
            total.income += job.price
            total.ml += job.ml
            total.minutes += job.minutes
            if job.cost > 0:
                total.cost += job.cost
                total.known += job.price
            else:
                total.without_cost += 1
        return total

    @property
    def profit(self) -> float:
        return self.known - self.cost


class Facts:
    def __init__(self, shop: Shop) -> None:
        self.shop = shop
        self.now = shop.now.astimezone()
        self.today = self.now.date()
        self.pt = shop.language == "pt_BR"
        self._lang = "pt_BR" if self.pt else "en_US"
        self._resins = {resin.id: resin.name for resin in shop.resins}

    # ----- words -------------------------------------------------------------------------------

    def t(self, pt: str, en: str) -> str:
        return pt if self.pt else en

    def cash(self, value: float) -> str:
        return money(value, self._lang)

    def day(self, moment: datetime | date) -> str:
        """ "24/12 (amanhã)"."""
        when = moment.astimezone().date() if isinstance(moment, datetime) else moment
        ahead = (when - self.today).days
        names = {0: ("hoje", "today"), 1: ("amanhã", "tomorrow"), -1: ("ontem", "yesterday")}
        if ahead in names:
            said = self.t(*names[ahead])
        elif 1 < ahead < 7:
            said = _DAYS[self._lang][when.weekday()]
        elif ahead > 0:
            said = self.t(f"daqui a {ahead} dias", f"in {ahead} days")
        else:
            said = self.t(f"há {-ahead} dias", f"{-ahead} days ago")
        written = f"{when:%d/%m}" if when.year == self.today.year else f"{when:%d/%m/%Y}"
        return f"{written} ({said})"

    def stage(self, job: PrintJob) -> str:
        if job.stage not in BOARD_STAGES:
            return self.t("Entregue", "Delivered")
        return _STAGES[self._lang][BOARD_STAGES.index(job.stage)]

    def titles(self, jobs: list[PrintJob]) -> str:
        return ", ".join(f"{job.title} ({job.client})" if job.client else job.title for job in jobs)

    def money_of(self, total: _Sum) -> str:
        t = self.t
        text = t(
            f"{total.orders} pedido(s), faturamento {self.cash(total.income)}",
            f"{total.orders} order(s), income {self.cash(total.income)}",
        )
        if total.known > 0:
            text += t(
                f", custo {self.cash(total.cost)}, LUCRO {self.cash(total.profit)}",
                f", cost {self.cash(total.cost)}, PROFIT {self.cash(total.profit)}",
            )
        if total.without_cost and total.orders:
            text += t(
                f" ({total.without_cost} sem custo registrado, fora do lucro)",
                f" ({total.without_cost} without a recorded cost, not in the profit)",
            )
        return text

    # ----- the parts ------------------------------------------------------------------------------

    def order(self, job: PrintJob) -> str:
        """One order on one line, every figure with its name."""
        t = self.t
        parts = [f"#{job.id} {job.title}"]
        parts.append(
            t(f"cliente {job.client}", f"client {job.client}") if job.client else t("sem cliente", "no client")
        )
        parts.append(t(f"etapa {self.stage(job)}", f"step {self.stage(job)}"))
        if job.stage == "deliver":
            parts.append(t("ESTÁ PRONTO, já pode ser entregue", "READY, can be delivered now"))
        elif job.stage in BOARD_STAGES:
            parts.append(t("AINDA NÃO ESTÁ PRONTO", "NOT READY YET"))
        if job.delivered_at is not None:
            parts.append(t(f"entregue em {self.day(job.delivered_at)}", f"delivered on {self.day(job.delivered_at)}"))
        elif job.due_at is not None:
            late = job.due_at.astimezone().date() < self.today
            word = t("ATRASADO, era para", "LATE, was due") if late else t("entregar até", "deliver by")
            parts.append(f"{word} {self.day(job.due_at)}")
        else:
            parts.append(t("sem prazo", "no deadline"))
        parts.append(t(f"preço {self.cash(job.price)}", f"price {self.cash(job.price)}"))
        if job.cost > 0:
            gain = self.cash(job.price - job.cost)
            parts.append(t(f"custo {self.cash(job.cost)}, lucro {gain}", f"cost {self.cash(job.cost)}, profit {gain}"))
        if job.minutes:
            parts.append(t(f"impressão {duration(job.minutes)}", f"printing {duration(job.minutes)}"))
        if job.ml:
            name = self._resins.get(job.resin_id)
            parts.append(f"{job.ml:.0f} ml" + (t(f" da resina {name}", f" of {name} resin") if name else ""))
        if job.pieces > 1:
            parts.append(t(f"{job.pieces} peças", f"{job.pieces} pieces"))
        if job.failures:
            parts.append(t(f"falhou {job.failures}x", f"failed {job.failures}x"))
        return "- " + " | ".join(parts)

    def named(self, jobs: list[PrintJob], step: bool = False) -> str:
        """Titles with their clients (and where each one is), or "none"."""
        if not jobs:
            return self.t("nenhum", "none")
        said = []
        for job in jobs:
            inside = [job.client] if job.client else []
            if step:
                inside.append(self.t(f"etapa {self.stage(job)}", f"step {self.stage(job)}"))
            said.append(f"{job.title} ({', '.join(inside)})" if inside else job.title)
        return "; ".join(said)

    def details(self, job: PrintJob, plain: str) -> list[str]:
        """An order asked about by name: only what was asked of it (or all of it), a line each."""
        t = self.t
        unknown = t("não registrado", "not recorded")
        due = unknown
        if job.delivered_at is not None:
            due = t(
                f"já foi entregue em {self.day(job.delivered_at)}", f"already delivered on {self.day(job.delivered_at)}"
            )
        elif job.due_at is not None:
            late = job.due_at.astimezone().date() < self.today
            due = (t("ATRASADO, o prazo era ", "LATE, it was due ") if late else "") + self.day(job.due_at)
        ready = job.stage in ("deliver", "delivered")
        still = t("ESTÁ PRONTO, já pode ser entregue", "READY, can be delivered now")
        if job.stage == "delivered":
            still = t("já entregue", "already delivered")
        elif not ready:
            still = t("AINDA NÃO ESTÁ PRONTO, está em: ", "NOT READY YET, it is in: ") + self.stage(job)
        resin = self._resins.get(job.resin_id, "")
        lines = {
            "client": (t("cliente", "client"), job.client or unknown),
            "price": (t("preço cobrado do cliente", "price charged"), self.cash(job.price) if job.price else unknown),
            "cost": (
                t("quanto custou para fazer", "what it cost to make"),
                self.cash(job.cost) if job.cost else unknown,
            ),
            "profit": (t("lucro", "profit"), self.cash(job.price - job.cost) if job.cost else unknown),
            "pieces": (t("quantidade de peças", "number of pieces"), str(job.pieces)),
            "resin": (t("resina", "resin"), f"{job.ml:.0f} ml {resin}".strip() if job.ml else unknown),
            "time": (t("tempo de impressão", "printing time"), duration(job.minutes) if job.minutes else unknown),
            "due": (t("prazo de entrega", "deadline"), due),
            "step": (t("situação", "state"), still),
            "failed": (t("vezes que a impressão falhou", "times the print failed"), str(job.failures)),
        }
        asked = [key for key, pattern in _OF_AN_ORDER if re.search(pattern, plain)]
        who = t(f"cliente {job.client}", f"client {job.client}") if job.client else t("sem cliente", "no client")
        head = f"{job.title} ({who}):"
        return [head, *(f"- {lines[key][0]}: {lines[key][1]}" for key in asked or lines)]

    def board(self) -> list[str]:
        t, jobs = self.t, self.shop.open
        if not jobs:
            return [t("PEDIDOS ABERTOS: nenhum.", "OPEN ORDERS: none.")]
        total = _Sum.of(jobs)
        lines = [
            t("PEDIDOS ABERTOS (ainda não entregues):", "OPEN ORDERS (not delivered yet):"),
            t(f"- quantidade de pedidos abertos: {len(jobs)}", f"- number of open orders: {len(jobs)}"),
            t(
                f"- valor a receber quando entregar todos eles: {self.cash(total.income)}"
                + (f", com lucro de {self.cash(total.profit)}" if total.known else ""),
                f"- to be received once they are all delivered: {self.cash(total.income)}"
                + (f", with a profit of {self.cash(total.profit)}" if total.known else ""),
            ),
        ]
        names = (
            t("falta imprimir", "still to be printed"),
            t("imprimindo agora", "printing now"),
            t("falta curar e lixar", "still to be cured and sanded"),
            t("falta pintar", "still to be painted"),
            t("prontos, falta só entregar", "ready, only to be delivered"),
        )
        for name, stage in zip(names, BOARD_STAGES, strict=True):
            here = [job for job in jobs if job.stage == stage]
            lines.append(f"- {name} ({len(here)}): {self.named(here)}")
        return lines

    def deadlines(self, only: set[str] | None = None) -> list[str]:
        """``only``: some of "late", "today", "tomorrow", "week"."""
        t = self.t
        dated = sorted((j for j in self.shop.open if j.due_at is not None), key=lambda j: j.due_at or self.now)
        ahead = {job.id: (job.due_at.astimezone().date() - self.today).days for job in dated if job.due_at is not None}
        groups = (
            (t("ATRASADOS", "LATE"), [j for j in dated if ahead[j.id] < 0]),
            (t("entregar HOJE", "due TODAY"), [j for j in dated if ahead[j.id] == 0]),
            (t("entregar AMANHÃ", "due TOMORROW"), [j for j in dated if ahead[j.id] == 1]),
            (t("entregar nos próximos 7 dias", "due in the next 7 days"), [j for j in dated if 2 <= ahead[j.id] <= 7]),
            (t("entregar mais para a frente", "due later"), [j for j in dated if ahead[j.id] > 7]),
            (t("sem prazo marcado", "without a deadline"), [j for j in self.shop.open if j.due_at is None]),
        )
        lines = [t("PRAZOS DE ENTREGA:", "DEADLINES:")]
        keys = ("late", "today", "tomorrow", "week", "later", "never")
        for key, (name, jobs) in zip(keys, groups, strict=True):
            if only and key not in only:
                continue
            days = {job.id: self.day(job.due_at) for job in jobs if job.due_at is not None}
            said = "; ".join(
                f"{self.named([job], step=True)}" + (f" {days[job.id]}" if job.id in days else "") for job in jobs
            )
            lines.append(f"- {name} ({len(jobs)}): {said or t('nenhum', 'none')}")
        if dated and not only:
            lines.append(
                t("- o mais urgente: ", "- the most urgent: ")
                + f"{dated[0].title}, {self.day(dated[0].due_at or self.now)}"
            )
        return lines

    def printing(self) -> list[str]:
        t, lines = self.t, []
        running = [job for job in self.shop.open if job.stage == "doing"]
        lines.append(t("IMPRESSORA AGORA:", "THE PRINTER NOW:"))
        for job in running:
            done, ends = job.progress(self.now), job.ends_at
            if done is None or ends is None:
                lines.append(t(f"- imprimindo {job.title}", f"- printing {job.title}"))
            elif done >= 1:
                lines.append(t(f"- {job.title}: já deve ter terminado", f"- {job.title}: it should be finished"))
            else:
                left = duration((ends - self.now).total_seconds() / 60)
                at = f"{ends.astimezone():%H:%M}"
                lines.append(
                    t(
                        f"- imprimindo {job.title}: {done * 100:.0f}% pronto, faltam {left}, termina {self.day(ends)}"
                        f" às {at}",
                        f"- printing {job.title}: {done * 100:.0f}% done, {left} left, ends {self.day(ends)} at {at}",
                    )
                )
        if not running:
            lines.append(t("- livre, nada imprimindo", "- free, nothing printing"))
        queue = _Sum.of(job for job in self.shop.open if job.stage == "todo")
        if queue.orders:
            lines.append(
                t(
                    f"- fila para imprimir: {queue.orders} pedido(s), {duration(queue.minutes)} de máquina e "
                    f"{queue.ml:.0f} ml de resina no total",
                    f"- waiting to be printed: {queue.orders} order(s), {duration(queue.minutes)} of machine time and "
                    f"{queue.ml:.0f} ml of resin in all",
                )
            )
        return lines

    def _between(self, start: date, end: date) -> list[PrintJob]:
        """Delivered from ``start`` up to (and without) ``end``."""
        return [
            job
            for job in self.shop.delivered
            if job.delivered_at is not None and start <= job.delivered_at.astimezone().date() < end
        ]

    def periods(self) -> list[tuple[str, str, date, date]]:
        """(key, name, first day, the day after the last)."""
        t, today = self.t, self.today
        month = today.replace(day=1)
        after = (month + timedelta(days=32)).replace(day=1)
        monday = today - timedelta(days=today.weekday())
        tomorrow, names = today + timedelta(days=1), _MONTHS[self._lang]
        found = [
            ("today", t("HOJE", "TODAY"), today, tomorrow),
            ("yesterday", t("ONTEM", "YESTERDAY"), today - timedelta(days=1), today),
            ("week", t("ESTA SEMANA", "THIS WEEK"), monday, monday + timedelta(days=7)),
            ("last week", t("SEMANA PASSADA", "LAST WEEK"), monday - timedelta(days=7), monday),
            (
                "month",
                t(f"ESTE MÊS ({names[month.month - 1]})", f"THIS MONTH ({names[month.month - 1]})"),
                month,
                after,
            ),
        ]
        start = month
        for back in range(1, 12):
            end, start = start, (start - timedelta(days=1)).replace(day=1)
            name = f"{names[start.month - 1]} {t('de', 'of')} {start.year}"
            if back == 1:
                found.append(("last month", t(f"MÊS PASSADO ({name})", f"LAST MONTH ({name})"), start, end))
            else:
                found.append((plain_text(names[start.month - 1]), name.upper(), start, end))
        found.append(
            (
                "year",
                t(f"ESTE ANO ({today.year})", f"THIS YEAR ({today.year})"),
                today.replace(month=1, day=1),
                tomorrow,
            )
        )
        found.append(
            ("all", t("DESDE O COMEÇO (total geral)", "SINCE THE BEGINNING (grand total)"), date(2000, 1, 1), tomorrow)
        )
        return found

    def income(self, asked: list[str] | None = None) -> list[str]:
        """Of every period with something in it, or only of those asked for."""
        t = self.t
        lines = [t("DINHEIRO DOS PEDIDOS JÁ ENTREGUES:", "MONEY OF THE DELIVERED ORDERS:")]
        always = ("today", "week", "month", "last month", "all")
        for key, name, begin, end in self.periods():
            jobs = self._between(begin, end)
            if asked is not None and key not in asked:
                continue
            if jobs or asked is not None or key in always:
                nothing = t("nada entregue, R$ 0,00", "nothing delivered, R$ 0.00")
                many = t(f"{len(jobs)} pedido(s) ENTREGUE(S)", f"{len(jobs)} order(s) DELIVERED")
                line = f"- {name}: " + (many + self.money_of(_Sum.of(jobs)).split(")", 1)[1] if jobs else nothing)
                if asked is not None and 0 < len(jobs) <= 12:
                    line += f" [{self.named(jobs)}]"
                lines.append(line)
        return lines

    def averages(self) -> list[str]:
        t, everything = self.t, _Sum.of(self.shop.delivered)
        if not everything.orders:
            return []
        lines = [t("MÉDIAS:", "AVERAGES:")]
        average = self.cash(everything.income / everything.orders)
        lines.append(t(f"- preço médio por pedido: {average}", f"- average price per order: {average}"))
        if everything.known:
            each = self.cash(everything.profit / max(1, everything.orders - everything.without_cost))
            lines.append(t(f"- lucro médio por pedido: {each}", f"- average profit per order: {each}"))
        if everything.minutes and everything.known:
            hour = self.cash(everything.profit / (everything.minutes / 60))
            lines.append(t(f"- lucro por hora de máquina: {hour}", f"- profit per machine hour: {hour}"))
        return lines

    def clients(self, only: set[str] | None = None) -> list[str]:
        t = self.t
        people: dict[str, tuple[str, list[PrintJob], list[PrintJob]]] = {}
        for jobs, place in ((self.shop.delivered, 1), (self.shop.open, 2)):
            for job in jobs:
                if job.client:
                    entry = people.setdefault(plain_text(job.client).strip(), (job.client, [], []))
                    entry[place].append(job)  # type: ignore[union-attr]
        if not people:
            return []
        ranked = sorted(people.values(), key=lambda p: -sum(job.price for job in (*p[1], *p[2])))
        lines = [t("CLIENTES (quem mais compra primeiro):", "CLIENTS (biggest buyer first):")]
        if only is not None:
            lines = [t("SOBRE O CLIENTE:", "ABOUT THE CLIENT:")]
        if only is None:
            most = self.cash(sum(job.price for job in (*ranked[0][1], *ranked[0][2])))
            lines.append(t(f"- quantidade de clientes: {len(people)}", f"- number of clients: {len(people)}"))
            lines.append(
                t(
                    f"- MELHOR CLIENTE, quem mais compra: {ranked[0][0]}, {most} em pedidos",
                    f"- BEST CLIENT, who buys the most: {ranked[0][0]}, {most} in orders",
                )
            )
        for name, past, now in ranked[: MOST_CLIENTS if only is None else None]:
            if only is not None and plain_text(name).strip() not in only:
                continue
            whole = _Sum.of([*past, *now])
            line = t(
                f"- {name} já gastou com você {self.cash(whole.income)} em {whole.orders} pedido(s)",
                f"- {name} has spent {self.cash(whole.income)} with you on {whole.orders} order(s)",
            )
            if past:
                paid = self.cash(sum(job.price for job in past))
                names = self.titles_only(past)
                line += t(f"; {len(past)} entregue(s) ({names}): {paid}", f"; {len(past)} delivered ({names}): {paid}")
            if now:
                paid = self.cash(sum(job.price for job in now))
                names = self.titles_only(now)
                line += t(f"; {len(now)} aberto(s) ({names}): {paid}", f"; {len(now)} open ({names}): {paid}")
            if whole.known:
                line += t(
                    f"; seu lucro com esse cliente: {self.cash(whole.profit)}",
                    f"; your profit from this client: {self.cash(whole.profit)}",
                )
            lines.append(line)
        return lines

    @staticmethod
    def titles_only(jobs: list[PrintJob]) -> str:
        return ", ".join(dict.fromkeys(job.title for job in jobs[:8]))

    def records(self) -> list[str]:
        """What people ask with "most", "best" and "longest"."""
        t, jobs = self.t, [*self.shop.open, *self.shop.delivered]
        if len(jobs) < 2:
            return []
        lines = [t("DESTAQUES (todos os pedidos):", "RECORDS (all orders):")]

        def best(name: str, found: list[PrintJob], value, shown) -> None:
            if found:
                job = max(found, key=value)
                lines.append(f"- {name}: {job.title}" + (f" ({job.client})" if job.client else "") + f", {shown(job)}")

        known = [job for job in jobs if job.cost > 0 and job.price > 0]
        best(
            t("maior preço", "highest price"),
            [j for j in jobs if j.price],
            lambda j: j.price,
            lambda j: self.cash(j.price),
        )
        best(t("mais lucro", "most profit"), known, lambda j: j.price - j.cost, lambda j: self.cash(j.price - j.cost))
        best(t("menos lucro", "least profit"), known, lambda j: j.cost - j.price, lambda j: self.cash(j.price - j.cost))
        best(
            t("impressão mais longa", "longest print"),
            [j for j in jobs if j.minutes],
            lambda j: j.minutes,
            lambda j: duration(j.minutes),
        )
        best(t("mais resina", "most resin"), [j for j in jobs if j.ml], lambda j: j.ml, lambda j: f"{j.ml:.0f} ml")
        failures = sum(job.failures for job in jobs)
        failed = [job.title for job in jobs if job.failures]
        said = f"{failures}" + (f" ({', '.join(failed)})" if failed else "")
        lines.append(t(f"- impressões que falharam: {said}", f"- failed prints: {said}"))
        return lines

    def materials(self, only: set[int] | None = None, brief: bool = False) -> list[str]:
        t, shop = self.t, self.shop
        jobs = [job for job in (*shop.open, *shop.delivered) if job.ml]
        usual = sum(job.ml for job in jobs) / len(jobs) if jobs else 0.0
        used: dict[int, float] = defaultdict(float)
        for job in jobs:
            if job.counted:
                used[job.resin_id] += job.ml
        lines = [t("RESINAS:", "RESINS:")]
        short = []
        for resin in shop.resins:
            needs = sum(job.ml for job in shop.open if job.stage in ("todo", "doing") and job.resin_id == resin.id)
            if needs and 0 < resin.stock_ml < needs:
                lack = f"{needs - resin.stock_ml:.0f} ml"
                short.append(t(f"faltam {lack} da {resin.name}", f"{lack} of {resin.name} missing"))
        if not only and shop.resins:
            if short:
                said = "; ".join(short)
                lines.append(
                    t(
                        f"- A RESINA NÃO É SUFICIENTE PARA A FILA: {said}; precisa comprar",
                        f"- THERE IS NOT ENOUGH RESIN FOR THE QUEUE: {said}; buy more",
                    )
                )
            else:
                lines.append(
                    t("- a resina é suficiente para toda a fila", "- there is enough resin for the whole queue")
                )
        for resin in shop.resins:
            if only and resin.id not in only:
                continue
            if brief and not any(resin.name in line for line in short):
                continue
            litre = self.cash(resin.per_ml * 1000)
            line = f"- {resin.name}: "
            if resin.stock_ml > 0:
                share = resin.stock_ml / resin.bottle_ml * 100 if resin.bottle_ml else 0
                line += t(
                    f"restam {resin.stock_ml:.0f} ml ({share:.0f}% da garrafa)",
                    f"{resin.stock_ml:.0f} ml left ({share:.0f}% of the bottle)",
                )
                if usual:
                    many = int(resin.stock_ml // usual)
                    line += t(
                        f", dá para uns {many} pedidos do tamanho médio", f", enough for about {many} average orders"
                    )
                if share < 15:
                    line += t(", ESTÁ ACABANDO", ", RUNNING OUT")
            else:
                line += t("quantidade que resta não registrada", "how much is left was not recorded")
            waiting = sum(job.ml for job in shop.open if job.stage in ("todo", "doing") and job.resin_id == resin.id)
            if waiting:
                line += t(f"; a fila precisa de {waiting:.0f} ml dela", f"; the queue needs {waiting:.0f} ml of it")
                if resin.stock_ml > 0:
                    rest = resin.stock_ml - waiting
                    line += (
                        t(f": DÁ, e sobram {rest:.0f} ml", f": ENOUGH, {rest:.0f} ml to spare")
                        if rest >= 0
                        else t(
                            f": NÃO DÁ, faltam {-rest:.0f} ml, precisa comprar",
                            f": NOT ENOUGH, {-rest:.0f} ml short, buy more",
                        )
                    )
            line += t(f"; custa {litre} o litro", f"; costs {litre} a litre")
            if used[resin.id]:
                line += t(f"; já usou {used[resin.id]:.0f} ml", f"; used so far {used[resin.id]:.0f} ml")
            lines.append(line)
        if not shop.resins:
            lines.append(t("- nenhuma cadastrada", "- none recorded"))
        return lines

    def machine(self) -> list[str]:
        t, p = self.t, self.shop.printer
        timed = [job for job in (*self.shop.open, *self.shop.delivered) if job.minutes]
        hours = sum(job.minutes for job in timed) / 60 / len(timed) if timed else 0.0
        layers = hours * 3600 / p.layer_seconds if p.layer_seconds > 0 else 0.0

        def number(value: float) -> str:
            text = f"{value:,.0f}"
            return text.replace(",", ".") if self.pt else text

        def part(name: str, spent: float, life: float, unit: str, each: float) -> str:
            left = life - spent
            share = spent / life * 100 if life > 0 else 0
            used = t(
                f"já usou {number(spent)} de {number(life)}, {share:.0f}% gasta",
                f"{number(spent)} of {number(life)} used, {share:.0f}% worn",
            )
            if left <= 0:
                return t(f"- {name}: PASSOU DA HORA DE TROCAR ({used})", f"- {name}: OVERDUE FOR A CHANGE ({used})")
            line = t(
                f"- {name}: ainda aguenta {number(left)} {unit}", f"- {name}: good for another {number(left)} {unit}"
            )
            if each > 0:
                line += t(f", uns {number(left // each)} pedido(s)", f", about {number(left // each)} order(s)")
            line += f" ({used})"
            return line + (t("; TROCAR EM BREVE", "; CHANGE IT SOON") if share >= 85 else "")

        return [
            t(
                f"IMPRESSORA: {p.name}, {number(p.total_hours)} horas de uso",
                f"PRINTER: {p.name}, {number(p.total_hours)} hours of use",
            ),
            part(t("tela LCD", "LCD display"), p.display_hours, p.display_life, t("horas", "hours"), hours),
            part(
                t("película (filme FEP)", "release film (FEP)"),
                p.film_layers,
                p.film_life,
                t("camadas", "layers"),
                layers,
            ),
        ]

    def prices(self) -> list[str]:
        t, rules = self.t, self.shop.rules
        return [
            t("PREÇOS QUE O USUÁRIO COBRA:", "WHAT THE USER CHARGES:"),
            t(
                f"- hora de pintura: {self.cash(rules.paint_hour_price)}",
                f"- painting hour: {self.cash(rules.paint_hour_price)}",
            ),
            t(
                f"- hora de acabamento: {self.cash(rules.hour_price)}",
                f"- finishing hour: {self.cash(rules.hour_price)}",
            ),
            t(
                f"- lucro sobre o custo: {rules.margin_percent:.0f}%",
                f"- profit over the cost: {rules.margin_percent:.0f}%",
            ),
            t(f"- energia, por kWh: {self.cash(rules.kwh_price)}", f"- energy, per kWh: {self.cash(rules.kwh_price)}"),
            t(
                f"- reserva para falhas: {rules.failure_percent:.0f}%",
                f"- reserve for failures: {rules.failure_percent:.0f}%",
            ),
        ]

    def orders(self) -> list[str]:
        t, lines = self.t, []
        if self.shop.open:
            lines.append(t("PEDIDOS ABERTOS, um por linha:", "OPEN ORDERS, one per line:"))
            lines += [self.order(job) for job in self.shop.open[:MOST_OPEN]]
        if self.shop.delivered:
            lines.append(t("PEDIDOS JÁ ENTREGUES, os últimos primeiro:", "DELIVERED ORDERS, the latest first:"))
            lines += [self.order(job) for job in self.shop.delivered[:MOST_DELIVERED]]
        return lines

    def clock(self) -> str:
        now = f"{_DAYS[self._lang][self.today.weekday()]}, {self.now:%d/%m/%Y %H:%M}"
        return self.t(f"AGORA: {now}", f"NOW: {now}")

    def text(self) -> str:
        """Everything."""
        parts = [self.board(), self.deadlines(), self.printing(), self.income(), self.averages(), self.clients()]
        parts += [self.records(), self.materials(), self.machine(), self.prices(), self.orders()]
        return "\n".join([self.clock(), *(line for part in parts for line in part)])

    # ----- only what was asked ----------------------------------------------------------------------

    def asked_periods(self, plain: str) -> list[str]:
        found = []
        for key, pattern in _PERIODS:
            if re.search(pattern, plain):
                found.append(key)
        known = {key for key, *_rest in self.periods()}
        for number, name in enumerate(_MONTHS[self._lang]):
            if re.search(rf"\b{plain_text(name)}\b", plain):
                if number + 1 == self.today.month:
                    found.append("month")
                elif number + 1 == (self.today.replace(day=1) - timedelta(days=1)).month:
                    found.append("last month")
                elif plain_text(name) in known:
                    found.append(plain_text(name))
        if "last month" in found and "month" in found and not re.search(r"\b(?:este|esse|deste|this)\b", plain):
            found.remove("month")
        if "last week" in found and "week" in found and not re.search(r"\b(?:esta|essa|this)\b", plain):
            found.remove("week")
        return found

    def about(self, question: str, previous: str = "", said_before: tuple[str, ...] = ()) -> str:
        """The few lines that answer ``question`` (everything, when it is not clear which).

        ``previous`` is the question before it and ``said_before`` the last messages (the latest
        first), for the ones that lean on them ("and last month?", "how long did it take?").
        """
        asked = question
        plain = plain_text(question)
        alone = any(re.search(pattern, plain) for pattern in _TOPICS.values())
        if previous and not alone and len(plain.split()) <= 9:
            before = plain_text(previous)
            if self.asked_periods(plain):  # another period of the same thing
                for _key, pattern in _PERIODS:
                    before = re.sub(pattern, " ", before)
                before = re.sub(r"\b(?:este|esse|deste|esta|essa|this)\b", " ", before)
                before = re.sub("|".join(rf"\b{plain_text(m)}\b" for m in _MONTHS[self._lang]), " ", before)
            question, plain = f"{question} {before}", f"{plain} {before}"
        jobs = [*self.shop.open, *self.shop.delivered]
        clients = {plain_text(j.client).strip() for j in jobs if j.client and _names(j.client) & _names(question)}
        by_title = [job for job in jobs if _names(job.title) & _names(asked)]
        if (
            said_before
            and not by_title
            and not clients
            and _LEANS.search(plain_text(asked))
            and not self.asked_periods(plain)
        ):
            for message in said_before:  # "it" is what they were just talking about
                by_title = [job for job in jobs if _names(job.title) and _names(job.title) <= _names(message)][:4]
                if by_title:
                    break
        resins = {resin.id for resin in self.shop.resins if _all_words(resin.name) & set(re.findall(r"\w+", plain))}
        periods = self.asked_periods(plain)

        def said(topic: str) -> bool:
            return bool(re.search(_TOPICS[topic], plain))

        parts: list[list[str]] = []
        if by_title or clients:
            # "the order of João" is his; "the Batman of Carla" is that one.
            both = [job for job in by_title if plain_text(job.client).strip() in clients]
            chosen = both or by_title or [job for job in jobs if plain_text(job.client).strip() in clients]
            if len(chosen) <= 3:
                parts += [self.details(job, plain) for job in chosen]
            else:
                parts.append(
                    [self.t("PEDIDOS DE QUE ELE FALA:", "THE ORDERS ASKED ABOUT:"), *map(self.order, chosen[:10])]
                )
        aside = bool(by_title) or any(re.search(pattern, plain) for _key, pattern in _OF_AN_ORDER)
        if (clients and (not aside or said("clients"))) or (not clients and not by_title and said("clients")):
            parts.append(self.clients(clients or None))
        if said("overview"):
            parts += [self.board(), self.deadlines(), self.printing(), self.income(["month"]), self.alerts()]
        specific = bool(by_title or clients)
        if said("money") and not specific and not said("prices"):
            if said("open"):
                parts.append(self.board()[:3])
            else:
                parts.append(self.income(periods or None))
        if said("averages"):
            parts.append(self.averages())
        if said("prices"):
            parts.append(self.prices())
        days = {key for key, pattern in _DAYS_ASKED if re.search(pattern, plain)}
        if (
            (said("deadlines") or (days & {"today", "tomorrow"} and not said("printing")))
            and not said("money")
            and not specific
        ):
            parts.append(self.deadlines(days | {"late"} if days else None))
        if (said("board") or said("open")) and not specific and not said("money") and not (days and said("deadlines")):
            parts.append(self.board())
        if said("printing") and not resins:
            parts.append(self.printing())
        if said("records") and not specific:
            parts.append(self.records())
        if said("resins") or resins:
            enough = bool(re.search(r"\b(?:suficiente|comprar|chega|da (?:para|pra|pro)|acab\w+|enough|buy)\b", plain))
            parts.append(self.materials(resins or None, brief=enough and not resins))
        if said("machine"):
            parts.append(self.machine())
        if not parts:
            return self.text()
        unique = list(dict.fromkeys(line for part in parts for line in part))
        return "\n".join([self.clock(), *unique])

    def alerts(self) -> list[str]:
        """What should not wait."""
        urgent = [
            line
            for line in (*self.materials(), *self.machine())
            if re.search(r"ACABANDO|NÃO DÁ|TROCAR|RUNNING OUT|NOT ENOUGH|CHANGE", line)
        ]
        return [self.t("ATENÇÃO:", "MIND:"), *urgent] if urgent else []


_PERIODS = (
    ("today", r"\b(?:hoje|today)\b"),
    ("yesterday", r"\b(?:ontem|yesterday)\b"),
    ("last week", r"\b(?:semana passada|ultima semana|last week)\b"),
    ("week", r"\b(?:semana|week)\b"),
    ("last month", r"\b(?:mes passado|ultimo mes|last month)\b"),
    ("month", r"\b(?:mes|month)\b"),
    ("year", r"\b(?:ano|year)\b"),
    ("all", r"\b(?:total|tudo|todo|sempre|comeco|inicio|ate (?:hoje|agora)|ever|all|so far)\b"),
)
_DAYS_ASKED = (
    ("late", r"\b(?:atras\w+|venc\w+|late|overdue)\b"),
    ("today", r"\b(?:hoje|today)\b"),
    ("tomorrow", r"\b(?:amanha|tomorrow)\b"),
    ("week", r"\b(?:semana|proximos dias|week)\b"),
)
_LEANS = re.compile(
    r"\b(?:dele|dela|deles|delas|nele|nela|esse|essa|esses|essas|isso|de quem|quem (?:pediu|comprou|encomendou)|demorou|custou|levou|falhou|foi entregue|"
    r"it|its|them|that one|whose|did it)\b"
)
_OF_AN_ORDER = (
    ("price", r"\b(?:cobrei|cobrado|preco|valor|paguei|pagou|charged?|price)\b"),
    ("cost", r"\b(?:custou|custo|custa|gastei|cost)\b"),
    ("profit", r"\b(?:lucr\w+|ganh\w+|profit|earn\w*)\b"),
    ("pieces", r"\b(?:quant[ao]s (?:pecas|unidades|itens)|pecas tem|how many (?:pieces|items))\b"),
    ("resin", r"\b(?:resina|ml|cor|resin|colou?r)\b"),
    ("time", r"\b(?:tempo|demor\w+|horas|long|hours)\b"),
    ("client", r"\b(?:de quem|quem|cliente|whose|who)\b"),
    ("due", r"\b(?:prazo|urgente\w*|quando|atras\w+|entrega|entregar|data|due|when|late)\b"),
    (
        "step",
        r"\b(?:etapa|pront[oa]|pintad[oa]|curad[oa]|lixad[oa]|impress[oa]|onde|como esta|falta|andamento|step|ready|status)\b",
    ),
    ("failed", r"\b(?:falh\w+|problema|errado|fail\w*|wrong)\b"),
)
_TOPICS = {
    "money": r"\b(?:lucr\w+|fatur\w+|ganh\w+|receb\w+|vend\w+|dinheiro|rend\w+|grana|entrou|entrada|caixa|entreguei|"
    r"entregamos|profit|income|earn\w*|made|sold|revenue|did i deliver)\b",
    "prices": r"\b(?:cobro|hora de (?:pintura|acabamento)|minha hora|margem|kwh|meus precos|i charge|my prices)\b",
    "open": r"\b(?:abert\w+|a receber|vou receber|falta receber|pendente\w*|em andamento|open|pending|going to receive)\b",
    "averages": r"\b(?:medi[ao]s?|ticket|por hora de (?:maquina|impressao)|average|per machine hour)\b",
    "deadlines": r"\b(?:entreg\w+|prazos?|atras\w+|urgente\w*|venc\w+|priori\w+|deliver\w*|due|late|deadlines?|urgent)\b",
    "board": r"\b(?:etapas?|pint\w+|cur(?:a|ar)|lix\w+|falta\w*|fazer|producao|quadro|quantos pedidos|quais pedidos|"
    r"pedidos|paint\w*|cure|sand\w*|orders|board|left)\b",
    "printing": r"\b(?:imprimindo|imprimir|impressora|termin\w+|fila|quanto tempo|acaba|printing|printer|queue|finish\w*)\b",
    "clients": r"\b(?:clientes?|quem|compr(?:a|ou|am)|gast(?:ou|a)|pag(?:ou|a)|clients?|customers?|who|buy\w*)\b",
    "records": r"\b(?:mai[os]r?|men[oa]r|menos|melhor|pior|falh\w+|recorde|most|least|best|worst|longest|fail\w*)\b",
    "resins": r"\b(?:resinas?|garrafas?|litros?|ml|comprar|resins?|bottles?|litre|liter)\b",
    "machine": r"\b(?:pelicula|filme|fep|tela|lcd|desgast\w+|troc\w+|manutencao|camadas?|vida util|horas de uso|trabalhou|"
    r"film|display|wear|worn|replace|maintenance|layers?)\b",
    "overview": r"\b(?:resum\w+|como (?:esta|anda|vai)|visao geral|situacao|relatorio|o que (?:devo|preciso) fazer|"
    r"o que (?:eu )?(?:devo|preciso|tenho que) (?:fazer|priorizar)|por onde comec\w+|fazer primeiro|summary|overview|report|how is)\b",
}


def _names(text: str) -> set[str]:
    """People have short names: Ana, Lia, Bia."""
    short = frozenset(
        [
            "que",
            "por",
            "nao",
            "sim",
            "com",
            "uma",
            "uns",
            "dos",
            "das",
            "ele",
            "ela",
            "meu",
            "foi",
            "vai",
            "tem",
            "ver",
            "bem",
            "dia",
            "mes",
            "ano",
            "the",
            "and",
            "for",
            "you",
        ]
    )
    return {word for word in re.findall(r"[a-z]{3,}", plain_text(text)) if word not in short | _COMMON}


def _all_words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{4,}", plain_text(text)))


# ----- is this about the workshop? ----------------------------------------------------------------------

_SURE = re.compile(
    r"\boficina\b|\bfila de impressao\b|"
    r"\b(?:impress(?:ao|oes|ora|oras) (?:3d|em resina)|3d|resinas?|halot|miniaturas?|encomendas?|comandas?|pelicula|fep|"
    r"fatur\w+|lucr\w+|orcamentos?|precific\w+|clientes?|pedidos?|entreg(?:ar|as?|uei|ue|ou)|producao|fatiad\w+|"
    r"curar|lixar|lixei|cura uv|cxdlp\w*|ctb|suportes?|"
    r"3d print\w*|resins?|orders?|clients?|customers?|income|profit|deliver\w*|sliced?)\b"
)
_MAYBE = re.compile(
    r"\b(?:imprim\w+|impress\w+|pint(?:ar|ei|ura|ando)|pecas?|fila|vend\w+|ganh\w+|cobr\w+|custo\w*|preco\w*|atrasad\w+|"
    r"prazos?|tela|camadas?|dinheiro|grana|entrou|grud\w+|descol\w+|rach\w+|alcool|exposicao|mesa|plataforma|garrafas?|print\w*|paint\w*|queue|late|sold|earn\w*)\b"
)
_CODE = re.compile(
    r"```|\b(?:python|java|javascript|codigo|console|system\.out|printf?\(|funcao|classe|string|terminal|script|"
    r"programa|code|function|impressao de tela|print screen)\b"
)


def about_workshop(text: str, shop: Shop, before: bool = False) -> bool:
    """``before``: the message before this one was (a short follow-up still is)."""
    plain = plain_text(text)
    names = {word for job in (*shop.open, *shop.delivered[:60]) for word in _names(job.title) | _names(job.client)}
    names |= {word for resin in shop.resins for word in _words(resin.name)}
    named = bool(names & (_words(text) | _names(text)))
    if _CODE.search(plain):
        return bool(re.search(r"\b(?:resina|halot|pedidos?|clientes?)\b", plain)) and not re.search(
            r"java|python", plain
        )
    if _SURE.search(plain):
        return True
    if (
        shop.open
        and re.search(_TOPICS["overview"], plain)
        and re.search(r"\b(?:primeiro|agora|priorizar|comec\w+)\b", plain)
    ):
        return True
    if _MAYBE.search(plain) and (named or before or "?" in text):
        return True
    asks = "?" in text or bool(re.match(r"(?:e |quem|qual|quant|quando|como|onde|cade|and |who|what|how|when)", plain))
    if named and wants_action(text):
        return True
    return asks and (named or (before and len(plain.split()) <= 9))


_COMMON = frozenset(
    [
        "para",
        "como",
        "quando",
        "qual",
        "quais",
        "quem",
        "onde",
        "esse",
        "essa",
        "isso",
        "este",
        "esta",
        "pela",
        "pelo",
        "com",
        "sem",
        "uma",
        "uns",
        "dos",
        "das",
        "azul",
        "verde",
        "roxa",
        "roxo",
        "cinza",
        "preta",
        "preto",
        "branca",
        "branco",
        "vermelha",
        "vermelho",
        "peca",
        "pecas",
        "teste",
        "novo",
        "nova",
        "with",
        "from",
        "this",
        "that",
        "what",
        "green",
        "blue",
        "grey",
        "gray",
        "white",
        "black",
    ]
)


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z]{4,}", plain_text(text)) if word not in _COMMON}


_ACTION = re.compile(
    r"\b(?:adicion\w+|cri(?:a|e|ar)|coloc\w+|registr\w+|cadastr\w+|mov(?:a|e|er)|pass(?:a|e|ar)|mud(?:a|e|ar)|"
    r"marc(?:a|ar|que)|"
    r"orcamento|cobrar|calcul\w+|add|create|move|mark|quote|charge)\b"
)


def wants_action(text: str) -> bool:
    """To change something or price a print, he needs his tools; to answer, only the facts."""
    return bool(_ACTION.search(plain_text(text)))


def briefing(facts: str, language: str = "pt_BR") -> str:
    """The facts, and how to answer from them."""
    if language == "pt_BR":
        return (
            "DADOS DA OFICINA DE IMPRESSÃO 3D DO USUÁRIO (verdadeiros, lidos agora do computador dele):\n"
            f"{facts}\n\n"
            "COMO RESPONDER: responda só o que foi perguntado, em uma ou duas frases, em português, copiando os números "
            "exatamente como estão acima. As contas já estão feitas: não some, não subtraia e não comente o que não foi "
            "perguntado. Se a resposta não estiver nos dados, diga que isso não está registrado. Se a pergunta for de "
            "técnica de impressão, responda com o que você sabe."
        )
    return (
        "FACTS OF THE USER'S 3D PRINTING WORKSHOP (true, read just now from their computer):\n"
        f"{facts}\n\n"
        "HOW TO ANSWER: only what was asked, in one or two sentences, copying the numbers exactly as they are above. The "
        "sums are done: do not add, subtract or comment on what was not asked. If the answer is not in the facts, say it "
        "is not recorded. For questions of printing technique, use what you know."
    )
