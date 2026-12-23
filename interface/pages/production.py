"""The production board of the notebook: 3D printing jobs from "to do" to "delivered"."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from functools import partial

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QVBoxLayout, QWidget

from core.orchestrator import BardoOrchestrator
from core.workshop import BOARD_STAGES, STAGES, PrintJob
from interface.components.client_bill import ClientBillDialog, ClientQuote
from interface.components.courier import Courier, Errand
from interface.components.guest_check import GuestCheck
from interface.components.kanban import JobCard, Kanban
from interface.components.layout import scroll_area
from interface.components.pane import SHADOW, shadow_colour
from interface.components.talk_balloon import RoomTalk
from interface.components.workshop_room import WorkshopRoom
from interface.motion import reduced_motion
from interface.styles.theme import PALETTE, px
from interface.undo import pending_deletes


class ProductionBoard(QWidget):
    told = Signal(str)  # something worth a line on the screen
    shop_told = Signal(object)  # what the quotes say about the shop was changed

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._i18n = orchestrator.i18n
        self._shop = orchestrator.workshop
        self._settings = lambda: orchestrator.settings
        self._cards: dict[int, JobCard] = {}
        self._expected: int | None = None  # an order still in the air
        self._waiting: dict[int, str] = {}  # orders already moved that still hang where they were
        self._stages: dict[int, str] | None = None  # where every job was, to see what moved
        self.room = WorkshopRoom(self)
        self._scroll = scroll_area(self)
        self._scroll.setObjectName("OverRoom")
        self._scroll.viewport().setAutoFillBackground(False)
        hanging = QWidget()
        column = QVBoxLayout(hanging)
        column.setContentsMargins(12, 12, 12, 8)
        self.kanban = Kanban(self._i18n, hanging)
        self.kanban.moved.connect(self.move_job)
        column.addWidget(self.kanban)
        column.addStretch(1)
        self._scroll.setWidget(hanging)
        hanging.setAutoFillBackground(False)

        self.courier = Courier(self.room, self)
        self.talk = RoomTalk(self.room, self._i18n, self)
        self.room.clicked.connect(self._on_bard_clicked)

    def _on_bard_clicked(self) -> None:
        self.courier.finish()
        self.talk.toggle()

    def hideEvent(self, event) -> None:
        self.talk.close()
        self.courier.finish()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:
        """The room fills the frame; the rails scroll over its wall, down to the shelf."""
        super().resizeEvent(event)
        self.courier.finish()  # its places are no longer true
        inside = self.rect().adjusted(1, 1, -1 - SHADOW, -1 - SHADOW)
        self.room.setGeometry(inside)
        self._scroll.setGeometry(inside.adjusted(0, 0, 0, -self.room.room_height()))
        self.talk.place()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        width, height = self.width() - SHADOW, self.height() - SHADOW
        painter.fillRect(SHADOW, SHADOW, width, height, QColor(*shadow_colour()))
        painter.fillRect(0, 0, width, height, QColor(PALETTE["border_strong"]))
        painter.end()

    # ----- an order on its way here ------------------------------------------------------------

    def expect(self, job_id: int) -> None:
        """It is being carried here: do not show it yet."""
        self._expected = job_id
        self.refresh()

    def make_room(self, job_id: int) -> tuple[QRect, QPixmap] | None:
        """The others move down; gives the empty place (on the screen) and the order as it will look."""
        self._expected = None
        self.refresh()
        card = self._cards.get(job_id)
        if card is None:
            return None
        self._scroll.ensureWidgetVisible(card, 0, 56)
        picture = card.grab()
        card.hide()
        return QRect(card.mapToGlobal(QPoint(0, 0)), card.size()), picture

    def arrived(self, job_id: int) -> None:
        self._expected = None
        self.refresh()
        card = self._cards.get(job_id)
        if card is not None:
            card.show()

    def count(self) -> int:
        return len(self._visible())

    def _visible(self) -> list[PrintJob]:
        hidden = pending_deletes().pending_with_prefix("printjob:")
        found = [job for job in self._shop.jobs() if str(job.id) not in hidden and job.id != self._expected]
        if not self._waiting:
            return found
        shown = [replace(job, stage=self._waiting[job.id]) if job.id in self._waiting else job for job in found]
        for job_id, stage in self._waiting.items():  # delivered, and still hanging
            job = self._shop.job(job_id)
            if job is not None and job.stage == "delivered":
                shown.append(replace(job, stage=stage))
        order = {card.job.id: n for n, card in enumerate(self.kanban.cards())}  # where each one hangs now
        return sorted(shown, key=lambda job: order.get(job.id, len(order)))

    def refresh(self) -> None:
        if self.kanban.dragging:
            return
        cards = []
        for job in self._visible():
            card = self._cards.get(job.id)
            if card is None:
                card = self._cards[job.id] = self._make(job)
            else:
                card.show_job(job)
            card.setEnabled(job.id not in self._waiting)  # on its way: one click is enough
            cards.append(card)
        self.kanban.set_cards(cards)
        self._tell_room([card.job for card in cards])
        for job_id in [i for i, card in self._cards.items() if card not in cards]:
            self._cards.pop(job_id).deleteLater()

    def _tell_room(self, jobs: list[PrintJob]) -> None:
        """Bardo works on what there is, and goes at once to what just arrived."""
        counts = {stage: sum(job.stage == stage for job in jobs) for stage in BOARD_STAGES}
        now = datetime.now(UTC)
        running = next((job for job in jobs if job.stage == "doing" and job.progress(now) is not None), None)
        resin = self._shop.resin(running.resin_id) if running is not None else None
        progress = running.progress(now) if running is not None else None
        delivered = [job.id for job in reversed(self._shop.delivered(WorkshopRoom.SHOWN))]
        on_its_way = {*self._waiting, self._expected}
        self.room.set_delivered([job_id for job_id in delivered if job_id not in on_its_way])
        self.room.set_orders(counts, progress, resin.color if resin is not None else "grey")
        stages = {job.id: job.stage for job in jobs}
        if self._stages is not None:
            arrived = [stage for job_id, stage in stages.items() if self._stages.get(job_id) != stage]
            if arrived:
                self.room.visit(arrived[-1])
        self._stages = stages

    def _resin_of(self, job: PrintJob) -> str:
        resin = self._shop.resin(job.resin_id) if job.resin_id else None
        return resin.color if resin is not None else "grey"

    def client_quote(self, job: PrintJob) -> ClientQuote:
        resin = self._resin_of(job)
        quote = ClientQuote(job.title, job.client, job.price, job.pieces, job.due_at, job.picture, resin, number=job.id)
        return quote.signed(self._settings().workshop)

    def _show_client_bill(self, job_id: int) -> None:
        job = self._shop.job(job_id)
        if job is not None:
            ClientBillDialog(self._i18n, self.client_quote(job), self.told.emit, self, self.shop_told.emit).exec()

    def _make(self, job: PrintJob) -> JobCard:
        card = JobCard(job, self._i18n, self.kanban, self._resin_of(job))
        card.advance_requested.connect(self._advance)
        card.menu_requested.connect(self._show_menu)
        card.open_requested.connect(self.edit)
        card.grabbed.connect(self.kanban.grab_card)
        card.dragged.connect(lambda point: self.kanban.drag_to(self.kanban.mapFromGlobal(point)))
        card.dropped.connect(self.kanban.drop)
        return card

    def move_job(self, job_id: int, stage: str, before: int | None = None) -> None:
        """Moved by hand (dragged): it is already there."""
        self.courier.finish()
        job = self._shop.job(job_id)
        if job is None:
            return
        counted = self._shop.move(job_id, stage, before)
        self._say_moved(job, stage, counted)
        if stage == "delivered":
            self.room.cheer()
        self.refresh()

    def _say_moved(self, job: PrintJob, stage: str, counted: bool) -> None:
        if stage == "delivered":
            self.told.emit(self._i18n.t("workshop.delivered", title=job.title))
        elif counted:
            self.told.emit(self._i18n.t("workshop.counted", hours=f"{job.minutes / 60:.1f}", ml=f"{job.ml:.0f}"))

    def send_job(self, job_id: int, stage: str) -> None:
        """Asked for with a button: Bardo takes it there."""
        self.courier.finish()  # one at a time: the one before is there already
        job = self._shop.job(job_id)
        if job is None or job.stage == stage:
            return
        still = reduced_motion() or self.talk.open  # he does not leave in the middle of a talk
        if still or not self.room.isVisible() or not self.room.scale or job.stage == "delivered":
            self.move_job(job_id, stage)
            return
        origin = job.stage
        self._waiting[job_id] = origin
        counted = self._shop.move(job_id, stage)  # safe already; what follows is only seen

        def take() -> tuple[QRect, QPixmap] | None:
            card = self._cards.get(job_id)
            if card is None:
                return None
            card.setEnabled(True)  # not in the pale colours of what cannot be clicked
            found = QRect(card.mapToGlobal(QPoint(0, 0)), card.size()), card.grab()
            self._waiting.pop(job_id, None)
            self.expect(job_id)
            return found

        def place() -> tuple[QRect, QPixmap] | None:
            if stage != "delivered":
                return self.make_room(job_id)
            spot = self.room.shelf_place()
            card = JobCard(job, self._i18n, self.kanban, self._resin_of(job))
            card.resize(px(280), px(JobCard.HEIGHT))
            picture = card.grab()
            card.deleteLater()
            return QRect(self.room.mapToGlobal(spot.topLeft()), spot.size()), picture

        def done() -> None:
            self._waiting.pop(job_id, None)
            self.arrived(job_id)
            self._say_moved(job, stage, counted)

        self.refresh()
        self.courier.send(Errand(job_id, origin, stage, take, place, done))

    def _advance(self, job_id: int) -> None:
        job = self._shop.job(job_id)
        if job is not None and job.next_stage is not None:
            self.send_job(job_id, job.next_stage)

    def edit(self, job_id: int) -> None:
        job = self._shop.job(job_id)
        if job is None:
            return
        check = GuestCheck(self._i18n, job, self, self._resin_of(job))
        if check.exec():
            self._shop.update_job(job_id, **check.changes())

    def _delete(self, job_id: int) -> None:
        def commit() -> None:
            self._shop.delete_job(job_id)

        pending_deletes().schedule(f"printjob:{job_id}", self._i18n.t("workshop.deleted"), commit)

    def _show_menu(self, job_id: int, point: QPoint) -> None:
        job = self._shop.job(job_id)
        if job is not None:
            self.menu_for(job).popup(point)

    def menu_for(self, job: PrintJob) -> QMenu:
        t = self._i18n.t
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction(t("workshop.edit"), partial(self.edit, job.id))
        if job.price > 0:
            menu.addAction(t("workshop.copy"), partial(self._show_client_bill, job.id))
        move = menu.addMenu(t("workshop.move_to"))
        for stage in STAGES:
            if stage != job.stage:
                move.addAction(t(f"workshop.stage.{stage}"), partial(self.send_job, job.id, stage))
        if job.stage != "todo":
            menu.addAction(t("workshop.print_again"), partial(self._print_again, job.id))
        menu.addSeparator()
        menu.addAction(t("memory.erase"), partial(self._delete, job.id))
        return menu

    def _print_again(self, job_id: int) -> None:
        self._shop.print_again(job_id)
        self.told.emit(self._i18n.t("workshop.printing_again"))
