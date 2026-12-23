"""3D printing: open a sliced file, see what it costs, what to charge and how worn the printer is."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from config.settings import WorkshopRules
from core.orchestrator import BardoOrchestrator
from core.print_files import SUFFIXES, PrintFile, PrintFileError, read_print_file
from core.workshop import RESIN_COLORS, PrintInputs, PrintJob, Quote, Resin, duration, make_quote, money, piece_name
from interface.components.bill_check import BillCheck
from interface.components.client_bill import ClientBillDialog, ClientQuote
from interface.components.field_grid import Field, FieldForm, FieldGrid
from interface.components.layout import DESK_MARGIN, ResponsiveGrid, clear_layout, scroll_area
from interface.components.meter_row import MeterRow
from interface.components.pane import Pane
from interface.components.piece import piece_rows
from interface.components.printer_scene import Bottle, PrinterScene
from interface.components.resin_shelf import ResinBottle, ResinShelf
from interface.components.steps import StepCard
from interface.components.tabs import SegmentedTabs
from interface.styles.theme import px, set_tone
from interface.undo import pending_deletes

BRL = "R$ "
PIECE_FIELDS = [
    Field("title", "text"),
    Field("client", "text"),
    Field("resin", "choice"),
    Field("ml", suffix=" ml", decimals=1, top=20000, step=5),
    Field("time", "duration", top=43200, step=15),
]
WORK_FIELDS = [Field("work", "duration", top=6000, step=10), Field("paint", "duration", top=60000, step=30)]
PROFIT_FIELDS = [Field("margin", suffix=" %", top=1000, step=5)]
MORE_FIELDS = [
    Field("prints", bottom=1, top=1000),
    Field("pieces", bottom=1, top=10000),
    Field("extras", prefix=BRL, decimals=2, top=100000),
]
QUOTE_FIELDS = [*PIECE_FIELDS, *WORK_FIELDS, *PROFIT_FIELDS, *MORE_FIELDS]
RESIN_FIELDS = [
    Field("name", "text"),
    Field("color", "choice"),
    Field("price", prefix=BRL, decimals=2, step=5),
    Field("bottle_ml", suffix=" ml", bottom=1, top=100000, step=100),
    Field("stock_ml", suffix=" ml", top=100000, step=50),
]
PRINTER_FIELDS = [
    Field("name", "text"),
    Field("price", prefix=BRL, decimals=2, step=50),
    Field("life_hours", suffix=" h", bottom=1, step=500),
    Field("watts", suffix=" W", top=5000, step=5),
    Field("display_price", prefix=BRL, decimals=2, step=10),
    Field("display_life", suffix=" h", bottom=1, step=100),
    Field("display_hours", suffix=" h", decimals=1, step=10),
    Field("film_price", prefix=BRL, decimals=2, step=5),
    Field("film_life", bottom=1, step=1000),
    Field("film_layers", step=1000),
    Field("layer_mm", suffix=" mm", decimals=3, bottom=0.005, top=1, step=0.01),
    Field("layer_seconds", suffix=" s", decimals=1, bottom=0.1, top=600),
]
PRICE_FIELDS = [
    Field("margin_percent", suffix=" %", top=1000, step=5),
    Field("hour_price", prefix=BRL, decimals=2, top=10000, step=5),
    Field("paint_hour_price", prefix=BRL, decimals=2, top=10000, step=5),
    Field("kwh_price", prefix=BRL, decimals=3, top=100, step=0.05),
    Field("waste_percent", suffix=" %", top=200),
    Field("failure_percent", suffix=" %", top=200),
    Field("supplies_per_print", prefix=BRL, decimals=2, top=10000),
    Field("fee_percent", suffix=" %", decimals=1, top=90),
    Field("round_to", prefix=BRL, decimals=2, top=100),
    Field("shop_name", "text"),
]


def _level(resin: Resin) -> float | None:
    return min(1.0, resin.stock_ml / resin.bottle_ml) if resin.stock_ml > 0 and resin.bottle_ml > 0 else None


class Slider(QSlider):
    def wheelEvent(self, event) -> None:
        event.ignore()  # the wheel scrolls the page


class _Reading(QObject):
    done = Signal(object, object)  # path, PrintFile | error code


class _ReadFile(QRunnable):
    """A big plate takes a few seconds to measure: not on the screen's thread."""

    def __init__(self, path: Path, layer_mm: float, layer_seconds: float) -> None:
        super().__init__()
        self.signals = _Reading()
        self._job = (path, layer_mm, layer_seconds)

    def run(self) -> None:
        try:
            result: PrintFile | str = read_print_file(*self._job)
        except PrintFileError as exc:
            result = exc.code
        except OSError:
            result = "broken"
        self.signals.done.emit(self._job[0], result)


class PrintPage(QWidget):
    told = Signal(str)
    sent = Signal(int, object, QRect)  # the new order, the paper of its bill and where that was on the screen

    TABS = ("quote", "resins", "printer", "prices")
    SIDE_BY_SIDE = 900

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n
        self._shop = orchestrator.workshop
        self._layers = 0  # of the file opened; 0 = worked out from the time
        self._file_time: tuple[float, float] | None = None  # (ml, minutes) the layers belong to
        self._reading: _ReadFile | None = None
        self._editing = 0  # resin being changed (0 = a new one)
        self._quote: Quote | None = None
        self._picture = b""  # of the piece in the file opened
        self.setAcceptDrops(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(DESK_MARGIN, DESK_MARGIN, 0, 0)
        scroll = scroll_area(self)
        content = QWidget()
        self._across = QBoxLayout(QBoxLayout.Direction.LeftToRight, content)
        self._across.setContentsMargins(0, 0, DESK_MARGIN, DESK_MARGIN)
        self._across.setSpacing(DESK_MARGIN)
        work = QWidget(content)
        self._work = QVBoxLayout(work)
        self._work.setContentsMargins(0, 0, 0, 0)
        self._work.setSpacing(DESK_MARGIN)
        self._pane = Pane(parent=work)
        self._work.addWidget(self._pane)
        self._across.addWidget(work, stretch=5)
        side = QWidget(content)
        self._side = QVBoxLayout(side)
        self._side.setContentsMargins(0, 0, 0, 0)
        self._side.setSpacing(DESK_MARGIN)
        self._across.addWidget(side, stretch=3)
        scroll.setWidget(content)
        outer.addWidget(scroll)

        self._build_forms()
        self._build_bill()
        self._build_printer()
        self._work.addStretch(1)
        self._side.addStretch(1)

        self._clock = QTimer(self)
        self._clock.setInterval(20_000)
        self._clock.timeout.connect(self._show_printer)
        self.retranslate()
        self._load()
        pending_deletes().changed.connect(self._show_resins)

    # ----- building -------------------------------------------------------------------------------

    def _build_forms(self) -> None:
        inside = QVBoxLayout()
        inside.setContentsMargins(16, 16, 16, 16)
        inside.setSpacing(16)
        self._pane.body.addLayout(inside)
        self._tabs = SegmentedTabs(self._pane)
        self._tabs.changed.connect(self._show_tab)
        inside.addWidget(self._tabs)
        self._sheets: list[QWidget] = []
        for _tab in self.TABS:
            sheet = QWidget(self._pane)
            column = QVBoxLayout(sheet)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(16)
            inside.addWidget(sheet)
            self._sheets.append(sheet)
        quote, resins, printer, prices = (sheet.layout() for sheet in self._sheets)

        row = QHBoxLayout()
        row.setSpacing(12)
        self._open = self._button("SecondaryButton", self.choose_file)
        row.addWidget(self._open)
        self._file_note = QLabel(self._pane)
        self._file_note.setObjectName("Feedback")
        self._file_note.setWordWrap(True)
        row.addWidget(self._file_note, stretch=1)
        assert isinstance(quote, QVBoxLayout) and isinstance(resins, QVBoxLayout)
        assert isinstance(printer, QVBoxLayout) and isinstance(prices, QVBoxLayout)
        quote.addLayout(row)
        self._build_steps(quote)

        shelf = ResinShelf(self._pane)
        self._shelf = shelf.row
        resins.addWidget(shelf)
        self._resin_title = QLabel(self._pane)
        self._resin_title.setObjectName("SectionTitle")
        resins.addWidget(self._resin_title)
        self.resin_form = FieldGrid(RESIN_FIELDS, parent=self._pane)
        resins.addWidget(self.resin_form)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self._save_resin = self._button("PrimaryButton", self.keep_resin)
        self._new_resin = self._button("SecondaryButton", lambda: self._edit_resin(Resin()))
        self._drop_resin = self._button("GhostButton", self._delete_resin)
        for button in (self._save_resin, self._new_resin, self._drop_resin):
            buttons.addWidget(button)
        buttons.addStretch(1)
        resins.addLayout(buttons)

        self._printer_hint, self.printer_form, self._save_printer = self._sheet(
            printer, PRINTER_FIELDS, self.keep_printer
        )
        self._prices_hint, self.prices_form, self._save_prices = self._sheet(prices, PRICE_FIELDS, self.keep_prices)
        self._show_tab(0)

    def _build_steps(self, column: QVBoxLayout) -> None:
        """The piece, the work and the price; the rest waits under "more options"."""
        self.steps = {kind: StepCard(n + 1, kind, self._pane) for n, kind in enumerate(("piece", "work", "price"))}
        column.addWidget(self.steps["piece"])
        pair = ResponsiveGrid(min_column_width=px(300), max_columns=2, spacing=16, parent=self._pane)
        pair.add_widget(self.steps["work"])
        pair.add_widget(self.steps["price"])
        column.addWidget(pair)
        grids = {
            "piece": FieldGrid(PIECE_FIELDS, width=150, parent=self.steps["piece"]),
            "work": FieldGrid(WORK_FIELDS, width=100, parent=self.steps["work"]),
            "price": FieldGrid(PROFIT_FIELDS, width=100, parent=self.steps["price"]),
        }
        for kind, grid in grids.items():
            self.steps[kind].body.addWidget(grid)
        self._margin = Slider(Qt.Orientation.Horizontal, self._pane)
        self._margin.setRange(0, 200)
        self._margin.setSingleStep(5)
        self._margin.setPageStep(25)
        self._margin.valueChanged.connect(self._on_margin)
        self.steps["price"].body.addWidget(self._margin)
        self.more = FieldGrid(MORE_FIELDS, parent=self._pane)
        self._more = self._button("TextAction", lambda: self._show_more(not self.more.isVisibleTo(self._pane)))
        column.addWidget(self._more, alignment=Qt.AlignmentFlag.AlignLeft)
        self.more.setVisible(False)
        column.addWidget(self.more)
        self.form = FieldForm([*grids.values(), self.more], self)
        self.form.changed.connect(self.recalculate)

    def _on_margin(self, value: int) -> None:
        """The slider was dragged (it also follows the number: then there is nothing to do)."""
        if value != min(200, round(self.form.number("margin"))):
            self.form.set_values({"margin": value})

    def _show_more(self, shown: bool) -> None:
        self.more.setVisible(shown)
        self._more.setText(self._i18n.t("workshop.less" if shown else "workshop.more"))

    def _button(self, name: str, run) -> QPushButton:
        button = QPushButton(self._pane)
        button.setObjectName(name)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False: run())
        return button

    def _sheet(self, column: QVBoxLayout, fields: list[Field], save) -> tuple[QLabel, FieldGrid, QPushButton]:
        hint = QLabel(self._pane)
        hint.setObjectName("CardDetail")
        hint.setWordWrap(True)
        column.addWidget(hint)
        form = FieldGrid(fields, parent=self._pane)
        column.addWidget(form)
        button = self._button("PrimaryButton", save)
        column.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        return hint, form, button

    def _build_bill(self) -> None:
        self.bill = BillCheck(self._i18n, self)
        self.price = self.bill.price
        self._example = self.bill.example
        self._example.clicked.connect(lambda: self._tabs.set_current(self.TABS.index("prices")))
        self._to_board, self._copy = self.bill.to_board, self.bill.copy
        self._to_board.clicked.connect(lambda: self.send_to_board())
        self._copy.clicked.connect(lambda: self.show_client_bill())
        self._side.addWidget(self.bill)

    def _build_printer(self) -> None:
        self._machine = Pane(parent=self)
        self.picture = PrinterScene(self._machine)
        self.picture.resin_chosen.connect(self.choose_resin)
        framed = QHBoxLayout()
        framed.setContentsMargins(0, 0, 0, 0)
        framed.addWidget(self.picture)
        self._machine.body.addLayout(framed)
        below = QVBoxLayout()
        below.setContentsMargins(16, 12, 16, 12)
        below.setSpacing(8)
        self._machine.body.addLayout(below)
        self._status = QLabel(self._machine)
        self._status.setObjectName("SettingTitle")
        self._status.setWordWrap(True)
        below.addWidget(self._status)
        parts = ResponsiveGrid(min_column_width=px(240), max_columns=2, spacing=24, parent=self._machine)
        below.addWidget(parts)
        self.meters: dict[str, MeterRow] = {}
        self._changed_part: dict[str, QPushButton] = {}
        for part in ("display", "film"):
            cell = QWidget(self._machine)
            column = QVBoxLayout(cell)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(4)
            meter = MeterRow(parent=cell)
            column.addWidget(meter)
            button = self._button("TextAction", lambda p=part: self._part_changed(p))
            column.addWidget(button, alignment=Qt.AlignmentFlag.AlignRight)
            parts.add_widget(cell)
            self.meters[part], self._changed_part[part] = meter, button
        self._work.addWidget(self._machine)

    def choose_resin(self, resin_id: int) -> None:
        """A bottle of the scene was taken from its shelf."""
        combo = self.form.combo("resin")
        combo.setCurrentIndex(max(0, combo.findData(resin_id)))

    # ----- files -----------------------------------------------------------------------------------

    def choose_file(self) -> None:
        patterns = " ".join(f"*{suffix}" for suffix in sorted(SUFFIXES))
        path, _kind = QFileDialog.getOpenFileName(
            self, self._i18n.t("workshop.open"), "", f"{self._i18n.t('workshop.files')} ({patterns})"
        )
        if path:
            self.open_file(Path(path))

    def open_file(self, path: Path) -> None:
        printer = self._shop.printer()
        self._note(self._i18n.t("workshop.reading", name=path.name), "info")
        self._open.setEnabled(False)
        self._reading = _ReadFile(path, printer.layer_mm, printer.layer_seconds)
        self._reading.setAutoDelete(False)
        self._reading.signals.done.connect(self._on_read)
        QThreadPool.globalInstance().start(self._reading)

    def _on_read(self, path: Path, result: PrintFile | str) -> None:
        self._open.setEnabled(True)
        t = self._i18n.t
        if isinstance(result, str):
            self._note(t(f"workshop.file.{result}", name=path.name), "warning")
            return
        minutes = round(result.minutes)
        self._layers = result.layers
        values: dict[str, object] = {"title": piece_name(result.name), "ml": result.ml}
        self._tabs.set_current(0)
        self._picture = result.picture
        self.form.set_values({**values, "time": minutes})
        self._file_time = (self.form.number("ml"), float(minutes))
        self.recalculate()
        facts = [path.name, t("workshop.layers", count=result.layers), f"{result.height_mm:.1f} mm"]
        if not result.sliced:
            facts.append(t("workshop.file.model"))
        self._note(" · ".join(facts), "success" if result.sliced else "warning")
        self.picture.rehearse()

    def _note(self, text: str, tone: str) -> None:
        self._file_note.setText(text)
        set_tone(self._file_note, tone)

    @staticmethod
    def _dropped(event) -> Path | None:
        for url in event.mimeData().urls() if event.mimeData().hasUrls() else []:
            path = Path(url.toLocalFile())
            if url.isLocalFile() and path.suffix.lower() in SUFFIXES:
                return path
        return None

    def dragEnterEvent(self, event) -> None:
        if self._dropped(event) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        path = self._dropped(event)
        if path is not None:
            event.acceptProposedAction()
            self.open_file(path)

    # ----- the quote --------------------------------------------------------------------------------

    def _resin(self) -> Resin:
        chosen = self.form.combo("resin").currentData()
        return next((r for r in self._shop.resins() if r.id == chosen), Resin())

    def inputs(self) -> PrintInputs:
        n = self.form.number
        minutes = n("time")
        # The layers of the file are only right while its numbers were not changed.
        same = self._file_time is not None and self._file_time == (n("ml"), minutes)
        return PrintInputs(
            ml=n("ml"),
            minutes=minutes,
            layers=self._layers if same else 0,
            prints=int(n("prints")),
            pieces=int(n("pieces")),
            work_minutes=n("work"),
            paint_minutes=n("paint"),
            extras=n("extras"),
            margin=n("margin"),
        )

    def recalculate(self) -> None:
        t, inputs, resin = self._i18n.t, self.inputs(), self._resin()
        rules = self._orchestrator.settings.workshop
        quote = self._quote = make_quote(inputs, self._shop.printer(), resin, rules)
        cash = self._cash
        chosen = resin.name or t("workshop.example_resin")
        self.bill.set_bill(
            (str(self.form.values()["title"]), str(self.form.values()["client"]), chosen),
            [(t(f"workshop.line.{name}"), cash(v), v / quote.cost if quote.cost else 0) for name, v in quote.lines],
            t("workshop.cost", value=cash(quote.cost)) if quote.cost > 0 else "",
        )
        self.bill.set_photo(self._picture, resin.color)
        self.steps["piece"].picture.show_piece(self._picture, resin.color)
        self._margin.setValue(min(200, round(self.form.number("margin"))))
        if inputs.prints > 1 or inputs.pieces > 1 or inputs.extras > 0:
            self._show_more(True)  # what counts in the price must be in sight
        self.price.setText(cash(quote.price))
        details = []
        if quote.pieces > 1:
            details.append(t("workshop.each", value=cash(quote.per_piece)))
        details.append(t("workshop.profit", value=cash(quote.profit)))
        if quote.fee > 0:
            details.append(t("workshop.fee", value=cash(quote.fee)))
        if inputs.prints > 1:
            details.append(t("workshop.all_time", value=duration(inputs.total_minutes)))
        self.bill.details.setText(" · ".join(details))
        ready = inputs.ml > 0 or inputs.minutes > 0
        if not ready:
            self.bill.details.setText("")  # nothing written on it yet
        self._to_board.setEnabled(ready)
        self._copy.setEnabled(ready)
        self._example.setVisible(not rules.reviewed or not self._shop.printer().id or not resin.id)
        self._show_printer()

    def _cash(self, value: float) -> str:
        return money(value, self._i18n.language)

    def _title(self) -> str:
        return str(self.form.values()["title"]) or self._i18n.t("workshop.no_name")

    def send_to_board(self) -> None:
        quote, inputs = self._quote, self.inputs()
        if quote is None:
            return
        slip, where = self.bill.slip()  # before the sheet under it shows
        job = self._shop.add_job(
            PrintJob(
                0,
                self._title(),
                client=str(self.form.values()["client"]),
                resin_id=self._resin().id,
                ml=inputs.total_ml,
                minutes=inputs.total_minutes,
                layers=inputs.total_layers(self._shop.printer()),
                pieces=inputs.pieces,
                price=quote.price,
                cost=quote.cost,
                picture=self._picture,
            )
        )
        self.start_over()
        self.sent.emit(job.id, slip, where)

    def start_over(self) -> None:
        """A blank sheet for the next quote (the resin stays: it is probably still in the vat)."""
        self._picture, self._layers, self._file_time, self._reading = b"", 0, None, None
        blank: dict[str, object] = {"title": "", "client": "", "prints": 1, "pieces": 1}
        blank |= dict.fromkeys(("ml", "time", "work", "paint", "extras"), 0)
        self.form.set_values({**blank, "margin": self._orchestrator.settings.workshop.margin_percent})
        self._show_more(False)
        self._note(self._i18n.t("workshop.drop_here"), "")

    def client_quote(self) -> ClientQuote:
        """Only what the customer should see: never the costs."""
        quote = self._quote
        return ClientQuote(
            self._title(),
            str(self.form.values()["client"]),
            quote.price if quote is not None else 0.0,
            pieces=quote.pieces if quote is not None else 1,
            picture=self._picture,
            resin=self._resin().color,
        ).signed(self._orchestrator.settings.workshop)

    def show_client_bill(self) -> None:
        ClientBillDialog(self._i18n, self.client_quote(), self.told.emit, self, self.keep_shop).exec()

    def keep_shop(self, details: dict[str, object]) -> None:
        """What the quotes say about the shop."""
        rules = self._orchestrator.settings.workshop
        self._orchestrator.update_settings(workshop={**rules.model_dump(), **details})
        self.prices_form.set_values({"shop_name": self._orchestrator.settings.workshop.shop_name})

    # ----- resins, printer and prices ------------------------------------------------------------------

    def _edit_resin(self, resin: Resin) -> None:
        self._editing = resin.id
        t = self._i18n.t
        self._resin_title.setText(resin.name if resin.id else t("workshop.new_resin"))
        self._drop_resin.setVisible(bool(resin.id))
        self._new_resin.setVisible(bool(resin.id))
        keys = [field.key for field in RESIN_FIELDS]
        self.resin_form.set_values({key: getattr(resin, key) for key in keys})

        self._mark_bottle()

    def _mark_bottle(self) -> None:
        for resin_id, bottle in getattr(self, "_bottles", {}).items():
            bottle.setChecked(resin_id == self._editing)

    def keep_resin(self) -> None:
        values = self.resin_form.values()
        if not values["name"]:
            self.resin_form.control("name").setFocus()
            self.told.emit(self._i18n.t("workshop.name_it"))
            return
        saved = self._shop.save_resin(Resin(id=self._editing, **values))  # type: ignore[arg-type]
        self._edit_resin(Resin())
        self._show_resins()
        combo = self.form.combo("resin")
        combo.setCurrentIndex(max(0, combo.findData(saved.id)))
        self.recalculate()
        self.told.emit(self._i18n.t("workshop.saved"))

    def _delete_resin(self) -> None:
        resin_id = self._editing

        def commit() -> None:
            self._shop.delete_resin(resin_id)

        self._edit_resin(Resin())
        pending_deletes().schedule(f"resin:{resin_id}", self._i18n.t("workshop.resin_deleted"), commit)

    def _show_resins(self) -> None:
        t = self._i18n.t
        hidden = pending_deletes().pending_with_prefix("resin:")
        resins = [r for r in self._shop.resins() if str(r.id) not in hidden]
        clear_layout(self._shelf)
        self._bottles: dict[int, ResinBottle] = {}
        for resin in resins:
            litre = t("workshop.per_litre", value=self._cash(resin.per_ml * 1000))
            left = t("workshop.left", ml=f"{resin.stock_ml:.0f}") if resin.stock_ml > 0 else ""
            bottle = ResinBottle(resin.name, resin.color, _level(resin), [litre, left], self._pane)
            bottle.clicked.connect(lambda _checked=False, r=resin: self._edit_resin(r))
            self._shelf.addWidget(bottle)
            self._bottles[resin.id] = bottle
        new = ResinBottle(t("workshop.new_resin"), "", None, [], self._pane)
        new.clicked.connect(lambda _checked=False: self._edit_resin(Resin()))
        self._shelf.addWidget(new)
        self._bottles[0] = new
        self._mark_bottle()
        example: list[tuple[str, object]] = [(t("workshop.example_resin"), 0)]
        self.form.set_choices("resin", [(r.name, r.id) for r in resins] or example)

    def keep_printer(self) -> None:
        values = self.printer_form.values()
        self._shop.save_printer(replace(self._shop.printer(), **values))  # type: ignore[arg-type]
        self._saved()

    def keep_prices(self) -> None:
        known = self._orchestrator.settings.workshop.model_dump()  # not all of it is on this form
        rules = WorkshopRules.model_validate({**known, **self.prices_form.values(), "reviewed": True})
        self._orchestrator.update_settings(workshop=rules.model_dump())
        self.form.set_values({"margin": rules.margin_percent})
        self._saved()

    def _saved(self) -> None:
        self.recalculate()
        self.told.emit(self._i18n.t("workshop.saved"))

    def _part_changed(self, part: str) -> None:
        before = self._shop.printer()
        self._shop.changed_part(part)

        def undo() -> None:
            now = self._shop.printer()
            field = "display_hours" if part == "display" else "film_layers"
            self._shop.save_printer(replace(now, **{field: getattr(before, field) + getattr(now, field)}))

        pending_deletes().offer_undo(self._i18n.t(f"workshop.changed.{part}"), undo)

    # ----- view --------------------------------------------------------------------------------------------

    def _show_tab(self, index: int) -> None:
        for number, sheet in enumerate(self._sheets):
            sheet.setVisible(number == index)

    def _show_printer(self) -> None:
        t, printer = self._i18n.t, self._shop.printer()
        self._machine.set_title(printer.name or t("workshop.printer"))
        now = datetime.now(UTC)
        running = next((j for j in self._shop.jobs() if j.stage == "doing" and j.progress(now) is not None), None)
        progress = running.progress(now) if running is not None else None
        self.picture.show_progress(progress)
        self.picture.set_wear(printer.display_wear, printer.film_wear)
        hidden = pending_deletes().pending_with_prefix("resin:")
        mine = [r for r in self._shop.resins() if str(r.id) not in hidden]
        self.picture.set_piece(piece_rows(running.picture if running is not None else self._picture))
        self.picture.set_bottles([Bottle(r.id, r.name, r.color, _level(r)) for r in mine], self._resin().id)
        on_plate = self._shop.resin(running.resin_id) if running is not None else self._resin()
        self.picture.set_resin((on_plate or self._resin()).color)
        if running is None or progress is None or running.ends_at is None:
            self._status.setText(t("workshop.free"))
        elif progress >= 1:
            self._status.setText(t("workshop.status_ready", title=running.title))
        else:
            ends = running.ends_at.astimezone()
            text = t("workshop.status", title=running.title, percent=round(progress * 100), when=f"{ends:%H:%M}")
            self._status.setText(text)
        used = {
            "display": (printer.display_wear, printer.display_hours, printer.display_life),
            "film": (printer.film_wear, printer.film_layers, printer.film_life),
        }
        for part, (wear, spent, life) in used.items():
            self.meters[part].set_value(f"{wear * 100:.0f}%", wear * 100)
            numbers = {"used": self._count(spent), "life": self._count(life)}
            self.meters[part].set_detail(t(f"workshop.used.{part}", **numbers))
            self._changed_part[part].setVisible(spent > 0)

    def _count(self, value: float) -> str:
        text = f"{value:,.0f}"
        return text.replace(",", ".") if self._i18n.language == "pt_BR" else text

    def _load(self) -> None:
        """The saved numbers into the forms."""
        printer, rules = self._shop.printer(), self._orchestrator.settings.workshop
        self.printer_form.set_values({f.key: getattr(printer, f.key) for f in PRINTER_FIELDS})
        self.prices_form.set_values({f.key: getattr(rules, f.key) for f in PRICE_FIELDS})
        self.form.set_values({"margin": rules.margin_percent})
        self._edit_resin(Resin())
        self.refresh()

    def refresh(self) -> None:
        """The workshop changed (a print ended, the chat moved a job, a resin was saved)."""
        printer = self._shop.printer()
        focused = self.printer_form.isAncestorOf(QApplication.focusWidget() or self)
        if not focused:  # never under the fingers of who is typing
            self.printer_form.set_values({"display_hours": printer.display_hours, "film_layers": printer.film_layers})
        self._show_resins()
        self.recalculate()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._clock.start()
        self.refresh()

    def hideEvent(self, event) -> None:
        self._clock.stop()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        wide = self.width() >= px(self.SIDE_BY_SIDE)
        way = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        if self._across.direction() != way:
            self._across.setDirection(way)

    def retranslate(self) -> None:
        t = self._i18n.t
        self._pane.set_title(t("nav.print"))
        self._tabs.set_labels([t(f"workshop.tab.{tab}") for tab in self.TABS])
        self._open.setText(t("workshop.open"))
        if not self._file_note.text() or self._reading is None:
            self._note(t("workshop.drop_here"), "")
        for kind, step in self.steps.items():
            step.title.setText(t(f"workshop.step_title.{kind}"))
        self._margin.setAccessibleName(t("workshop.field.margin"))
        self._show_more(self.more.isVisibleTo(self._pane))
        groups = (
            (self.form, QUOTE_FIELDS, "field"),
            (self.resin_form, RESIN_FIELDS, "resin"),
            (self.printer_form, PRINTER_FIELDS, "machine"),
            (self.prices_form, PRICE_FIELDS, "price"),
        )
        for form, fields, group in groups:
            for field in fields:
                form.set_name(field.key, t(f"workshop.{group}.{field.key}"))
        self.resin_form.set_choices("color", [(t(f"workshop.color.{c}"), c) for c in RESIN_COLORS])
        self._printer_hint.setText(t("workshop.printer_hint"))
        self._prices_hint.setText(t("workshop.prices_hint"))
        for button in (self._save_resin, self._save_printer, self._save_prices):
            button.setText(t("memory.save"))
        self._new_resin.setText(t("workshop.new_resin"))
        self._drop_resin.setText(t("memory.erase"))
        self._example.setText(t("workshop.example"))
        self.bill.place_link()
        self._to_board.setText(t("workshop.to_board"))
        self._copy.setText(t("workshop.copy"))
        for part, meter in self.meters.items():
            meter.set_title(t(f"workshop.part.{part}"))
            self._changed_part[part].setText(t(f"workshop.change.{part}"))
        self.refresh()
