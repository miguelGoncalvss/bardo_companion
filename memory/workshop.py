"""What the 3D printing workshop keeps: printers, resins and the jobs on the board."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime

from sqlalchemy import func, select

from core.workshop import BOARD_STAGES, STAGES, Printer, PrintJob, Resin
from memory.database import DatabaseManager, PrinterRecord, PrintJobRecord, ResinRecord

logger = logging.getLogger(__name__)

MAX_TITLE = 200


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _printer(r: PrinterRecord) -> Printer:
    return Printer(**{name: getattr(r, name) for name in Printer.__dataclass_fields__})


def _resin(r: ResinRecord) -> Resin:
    return Resin(**{name: getattr(r, name) for name in Resin.__dataclass_fields__})


def _job(r: PrintJobRecord) -> PrintJob:
    values = {name: getattr(r, name) for name in PrintJob.__dataclass_fields__}
    values["picture"] = r.picture or b""
    return PrintJob(
        **{
            **values,
            "due_at": _aware(r.due_at),
            "started_at": _aware(r.started_at),
            "delivered_at": _aware(r.delivered_at),
        }
    )


class Workshop:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db
        # Told after every change, from whatever thread made it.
        self.listeners: list[Callable[[], None]] = []

    def _changed(self) -> None:
        for listener in list(self.listeners):
            try:
                listener()
            except Exception as exc:
                logger.warning("Workshop listener failed: %s", exc)

    # ----- the printer and the resins -------------------------------------------------------

    def printer(self) -> Printer:
        """The user's printer (one, for now), or the example until it is saved."""
        with self._db.session() as session:
            record = session.scalar(select(PrinterRecord).order_by(PrinterRecord.id).limit(1))
            return _printer(record) if record is not None else Printer()

    def save_printer(self, printer: Printer) -> Printer:
        values = {k: v for k, v in asdict(printer).items() if k != "id"}
        with self._db.session() as session:
            record = session.get(PrinterRecord, printer.id) if printer.id else None
            if record is None:
                record = PrinterRecord(**values)
                session.add(record)
            else:
                for name, value in values.items():
                    setattr(record, name, value)
            session.flush()
            saved = _printer(record)
        self._changed()
        return saved

    def changed_part(self, part: str) -> Printer:
        """A new "display" or "film" was put in: its wear starts again."""
        printer = self.printer()
        fresh = replace(printer, display_hours=0.0) if part == "display" else replace(printer, film_layers=0.0)
        return self.save_printer(fresh)

    def resins(self) -> list[Resin]:
        with self._db.session() as session:
            return [_resin(r) for r in session.scalars(select(ResinRecord).order_by(func.lower(ResinRecord.name)))]

    def resin(self, resin_id: int) -> Resin | None:
        return next((resin for resin in self.resins() if resin.id == resin_id), None)

    def save_resin(self, resin: Resin) -> Resin:
        values = {k: v for k, v in asdict(resin).items() if k != "id"}
        with self._db.session() as session:
            record = session.get(ResinRecord, resin.id) if resin.id else None
            if record is None:
                record = ResinRecord(**values)
                session.add(record)
            else:
                for name, value in values.items():
                    setattr(record, name, value)
            session.flush()
            saved = _resin(record)
        self._changed()
        return saved

    def delete_resin(self, resin_id: int) -> bool:
        with self._db.session() as session:
            record = session.get(ResinRecord, resin_id)
            if record is None:
                return False
            session.delete(record)
        self._changed()
        return True

    # ----- jobs -------------------------------------------------------------------------------

    def job(self, job_id: int) -> PrintJob | None:
        with self._db.session() as session:
            record = session.get(PrintJobRecord, job_id)
            return _job(record) if record is not None else None

    def jobs(self) -> list[PrintJob]:
        """Everything not delivered, in the order of the board."""
        with self._db.session() as session:
            query = select(PrintJobRecord).where(PrintJobRecord.stage.in_(BOARD_STAGES))
            found = [_job(r) for r in session.scalars(query.order_by(PrintJobRecord.position))]
        return sorted(found, key=lambda job: BOARD_STAGES.index(job.stage))

    def delivered(self, limit: int = 100) -> list[PrintJob]:
        with self._db.session() as session:
            query = select(PrintJobRecord).where(PrintJobRecord.stage == "delivered")
            latest = func.coalesce(PrintJobRecord.delivered_at, PrintJobRecord.updated_at).desc()
            return [_job(r) for r in session.scalars(query.order_by(latest, PrintJobRecord.id.desc()).limit(limit))]

    def due_today(self, now: datetime | None = None) -> list[PrintJob]:
        end = (now or datetime.now()).astimezone().replace(hour=23, minute=59, second=59)
        found = [job for job in self.jobs() if job.due_at is not None and job.due_at <= end]
        return sorted(found, key=lambda job: job.due_at or end)

    def add_job(self, job: PrintJob) -> PrintJob:
        """A new job goes to the top of "to do" (its id and stage are given here)."""
        title = " ".join(job.title.split())[:MAX_TITLE]
        if not title:
            raise ValueError("A job needs a name.")
        values = {
            k: v for k, v in asdict(job).items() if k not in ("id", "stage", "started_at", "counted", "delivered_at")
        }
        with self._db.session() as session:
            first = session.scalar(select(func.min(PrintJobRecord.position)))
            record = PrintJobRecord(
                **{**values, "title": title, "due_at": _aware(job.due_at)},
                stage="todo",
                position=(first if first is not None else 0.0) - 1.0,
            )
            session.add(record)
            session.flush()
            made = _job(record)
        self._changed()
        return made

    def update_job(self, job_id: int, **values: object) -> PrintJob | None:
        """Change its words, dates or numbers (steps go through ``move``)."""
        if "title" in values:
            values["title"] = " ".join(str(values["title"]).split())[:MAX_TITLE]
            if not values["title"]:
                del values["title"]
        with self._db.session() as session:
            record = session.get(PrintJobRecord, job_id)
            if record is None:
                return None
            for name, value in values.items():
                setattr(record, name, value)
            session.flush()
            made = _job(record)
        self._changed()
        return made

    def delete_job(self, job_id: int) -> bool:
        with self._db.session() as session:
            record = session.get(PrintJobRecord, job_id)
            if record is None:
                return False
            session.delete(record)
        self._changed()
        return True

    def move(self, job_id: int, stage: str, before: int | None = None) -> bool:
        """Put a job in ``stage``, before another one (None = at the end).

        Starting to print starts its clock. Leaving the printer for a later step counts its
        hours, layers and resin, once: True tells the caller that they were counted now.
        """
        job = self.job(job_id)
        if job is None or stage not in STAGES:
            return False
        order = [j.id for j in self.jobs() if j.stage == stage and j.id != job_id]
        order.insert(order.index(before) if before in order else len(order), job_id)
        printed = not job.counted and STAGES.index(stage) > STAGES.index("doing") >= STAGES.index(job.stage)
        with self._db.session() as session:
            record = session.get(PrintJobRecord, job_id)
            assert record is not None
            if stage == "doing" and job.stage != "doing":
                record.started_at, record.notified = datetime.now(UTC), False
            record.stage = stage
            if stage != job.stage:
                record.delivered_at = datetime.now(UTC) if stage == "delivered" else None
            record.counted = job.counted or printed
            for place, item in enumerate(order):
                other = session.get(PrintJobRecord, item)
                if other is not None:
                    other.position = float(place)
        used = printed and self._use(job)
        self._changed()
        return used

    def _use(self, job: PrintJob) -> bool:
        """The printer worked for this job: add its wear, take its resin from the bottle."""
        if job.ml <= 0 and job.minutes <= 0:
            return False
        printer = self.printer()
        hours = job.minutes / 60
        layers = job.layers or (job.minutes * 60 / printer.layer_seconds if printer.layer_seconds > 0 else 0.0)
        self.save_printer(
            replace(
                printer,
                total_hours=printer.total_hours + hours,
                display_hours=printer.display_hours + hours,
                film_layers=printer.film_layers + layers,
            )
        )
        resin = self.resin(job.resin_id)
        if resin is not None and resin.stock_ml > 0:
            self.save_resin(replace(resin, stock_ml=max(0.0, resin.stock_ml - job.ml)))
        return True

    def print_again(self, job_id: int) -> None:
        """The print failed: what it used is gone, and it starts over."""
        job = self.job(job_id)
        if job is None:
            return
        if not job.counted:
            self._use(job)
        self.update_job(job_id, counted=False, failures=job.failures + 1)
        if job.stage == "doing":
            self.update_job(job_id, started_at=datetime.now(UTC), notified=False)
        else:
            self.move(job_id, "doing")

    def just_finished(self, now: datetime | None = None) -> list[PrintJob]:
        """Prints whose time is over and that were not announced yet (announced from now on)."""
        moment = now or datetime.now(UTC)
        done = [job for job in self.jobs() if job.ends_at is not None and job.ends_at <= moment]
        found = []
        with self._db.session() as session:
            for job in done:
                record = session.get(PrintJobRecord, job.id)
                if record is not None and not record.notified:
                    record.notified = True
                    found.append(job)
        return found
