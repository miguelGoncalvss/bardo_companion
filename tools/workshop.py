"""Tools: 3D printing quotes and the production board, from the conversation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC
from typing import Literal

from pydantic import BaseModel, Field

from config.settings import WorkshopRules
from core.permissions import PermissionLevel, PermissionManager
from core.when import parse_when
from core.workshop import PrintInputs, PrintJob, Resin, duration, make_quote
from memory.workshop import Workshop
from tools.registry import BaseTool, ToolResult


class PrintQuoteArgs(BaseModel):
    ml: float = Field(..., gt=0, le=20000, description="Resin of one plate in ml, as the slicer says.")
    hours: float = Field(default=0, ge=0, le=720, description="Printing time in hours (6.5 = 6h30).")
    pieces: int = Field(default=1, ge=1, le=10000, description="How many pieces come out.")
    paint_hours: float = Field(default=0, ge=0, le=1000, description="Hours painting.")
    finishing_hours: float = Field(default=0, ge=0, le=1000, description="Hours removing supports, washing, sanding.")
    margin_percent: float | None = Field(default=None, ge=0, le=1000, description="Only if the user named one.")


class PrintQuoteTool(BaseTool):
    name = "print_quote"
    description = (
        "Works out what a resin 3D print costs and what to charge (resin, energy, wear of the machine, "
        "display and film, failures, work), with the user's own prices. Always use it instead of guessing."
    )
    args_schema = PrintQuoteArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, workshop: Workshop, rules: Callable[[], WorkshopRules]) -> None:
        self._workshop = workshop
        self._rules = rules

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, PrintQuoteArgs)
        inputs = PrintInputs(
            ml=args.ml,
            minutes=args.hours * 60,
            pieces=args.pieces,
            paint_minutes=args.paint_hours * 60,
            work_minutes=args.finishing_hours * 60,
            margin=args.margin_percent,
        )
        resins = self._workshop.resins()
        resin = resins[0] if resins else Resin()
        quote = make_quote(inputs, self._workshop.printer(), resin, self._rules())
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Cost R$ {quote.cost:.2f}, charge R$ {quote.price:.2f} (profit R$ {quote.profit:.2f}).",
            data={
                "costs_brl": {name: round(value, 2) for name, value in quote.lines},
                "cost_brl": round(quote.cost, 2),
                "charge_brl": round(quote.price, 2),
                "charge_per_piece_brl": round(quote.per_piece, 2),
                "profit_brl": round(quote.profit, 2),
                "resin": resin.name or "example price",
                "prices_reviewed_by_user": self._rules().reviewed,
                "print_time": duration(inputs.minutes),
            },
        )


class _NoArgs(BaseModel):
    pass


class PrintJobsTool(BaseTool):
    name = "print_jobs"
    description = (
        "Lists the 3D printing jobs in production: step, client, date. "
        "Steps in order: todo, doing (printing), finish (wash, cure, sand), paint, deliver."
    )
    args_schema = _NoArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, workshop: Workshop) -> None:
        self._workshop = workshop

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        jobs = self._workshop.jobs()
        rows = []
        for job in jobs:
            row: dict[str, object] = {"id": job.id, "title": job.title, "step": job.stage}
            if job.client:
                row["client"] = job.client
            if job.due_at is not None:
                row["deliver_by"] = job.due_at.astimezone().strftime("%Y-%m-%d")
            if job.price:
                row["price_brl"] = job.price
            rows.append(row)
        return ToolResult(tool_name=self.name, success=True, summary=f"{len(jobs)} in production.", data={"jobs": rows})


class PrintJobAddArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, description="What will be printed.")
    client: str = Field(default="", max_length=100)
    deliver_when: str | None = Field(default=None, description="In the user's words: 'sexta', 'dia 10'.")
    price: float = Field(default=0, ge=0, le=1_000_000)


class PrintJobAddTool(BaseTool):
    name = "print_job_add"
    description = "Adds a 3D printing job to the 'to do' column of the production board."
    args_schema = PrintJobAddArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, workshop: Workshop) -> None:
        self._workshop = workshop

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, PrintJobAddArgs)
        when = parse_when(args.deliver_when) if args.deliver_when else None
        due = when.due.astimezone(UTC) if when is not None else None
        job = self._workshop.add_job(PrintJob(0, args.title, client=args.client.strip(), due_at=due, price=args.price))
        return ToolResult(tool_name=self.name, success=True, summary=f"Added: {job.title}", data={"id": job.id})


class PrintJobMoveArgs(BaseModel):
    id: int = Field(..., ge=1, description="Id from print_jobs.")
    step: Literal["todo", "doing", "finish", "paint", "deliver", "delivered"]


class PrintJobMoveTool(BaseTool):
    name = "print_job_move"
    description = "Moves a 3D printing job to another step (get the id from print_jobs first)."
    args_schema = PrintJobMoveArgs
    permission_level = PermissionLevel.SAFE_READ
    requires_confirmation = False

    def __init__(self, workshop: Workshop) -> None:
        self._workshop = workshop

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, PrintJobMoveArgs)
        job = self._workshop.job(args.id)
        if job is None or job.stage == "delivered":
            msg = f"No job with id {args.id} in production. Use print_jobs to see the ids."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        if job.stage == args.step:  # nothing would change: he must not say that it did
            msg = f"{job.title} is already in '{job.stage}'. Nothing was moved."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)
        counted = self._workshop.move(args.id, args.step)
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"{job.title}: {args.step}",
            data={"id": job.id, "title": job.title, "step": args.step, "wear_counted": counted},
        )
