"""The web API, and the built app. Run from the backend folder:

    .venv\\Scripts\\uvicorn app.main:app --reload

Then open http://127.0.0.1:8000/docs to try every endpoint in the browser. After `npm run build`, the
same server also serves the app itself at http://127.0.0.1:8000/ (see serve_app at the end of this file).
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path as FilePath
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from app.data_loader import load_line, load_style
from app.digit_model import load_digit_model
from app.machine import limit_threads
from app.forecast import Assumptions, Forecast, OrderCheck, check_order, forecast, full_line_per_hour, learn_assumptions
from app.hour_analysis import DayAnalysis, analyse_day
from app.hour_review import PhotoReview, review_photo
from app.domain import Line, LinePlan, Role, Style
from app.line_math import Move, PlanMetrics, evaluate_plan, list_moves, validate_plan, without_workers
from app.optimizer import BalanceResult, BalanceSettings, NoFeasiblePlan, SolverTimedOut, balance_line
from app.quick_fix import supervisor_quick_fix
from app.calibration import CalibrationReport, load_calibration
from app.demo import SampleUnavailable, fill_demo, open_demo, sample_photo
from app.safeguards import MAX_RECORDED_OVERTIME, ApiCheck, OrderReach, OvertimeYear, TodayCheck, api_check, overtime_year, today_check
from app.sheet_layout import MAX_HOURS, hour_labels, layout_for
from app.sheet_pdf import build_sheet_pdf
from app.sheet_reader import SheetPhotoError, SheetReading, read_sheet_photo
from app.skill_learning import Learning, LearningSummary, learn
from app.storage import DayLocked, DayNotStarted, DayRecord, OrderRecord, Source, StepCount, Store, default_store, demo_mode
from app.visitors import VISITOR_ID, visitor_store
from app.work_calendar import MAX_OVERTIME_HOURS

limit_threads()
app = FastAPI(title="LineSathi API", version="0.15.0")

MAX_PHOTO_BYTES = 20 * 1024 * 1024  # a 50-megapixel phone photo is about 15 MB


class WorkerOnScreen(BaseModel):
    """A worker as the screens see them: a name and a role, never a speed."""

    id: str
    name: str
    role: Role


class LineOnScreen(Line):
    """The line without anyone's speed. Speeds stay on the server, inside the plans, so no screen can show,
    sort or compare people by them: the plan's numbers are per step, never per person."""

    workers: list[WorkerOnScreen]  # type: ignore[assignment]


class LineOverview(BaseModel):
    line: LineOnScreen
    standard_plan_metrics: PlanMetrics
    hour_labels: list[str] = Field(description='The working hours as printed on the sheet, e.g. "8–9". Index 0 is the first hour.')


class PlanRequest(BaseModel):
    absent: list[str] = Field(default_factory=list, description="Ids of workers who are absent today.")
    max_moves: int | None = Field(default=None, ge=0, description="Most workers the supervisor is willing to move.")
    keep: list[str] = Field(
        default_factory=list, description="Workers the supervisor won't move today: each keeps their usual jobs, and the plan works around them."
    )
    day: date | None = Field(
        default=None, description="The day being planned. Speeds are learned from the days saved before it; leave out to use every saved day."
    )


class PlanOption(BaseModel):
    plan: LinePlan
    metrics: PlanMetrics
    moves: list[Move]


class SheetRequest(BaseModel):
    plan: LinePlan = Field(description="The seating plan to print, usually today's optimized plan.")
    day: date = Field(description="The date printed on the sheet, in the factory's time zone.")


class StartDayRequest(BaseModel):
    absent: list[str] = Field(default_factory=list, description="Ids of workers who are absent today.")
    max_moves: int | None = Field(default=None, ge=0, description="The move limit the plan was made with, so the screen can show the same choice again.")
    kept: list[str] = Field(default_factory=list, description="Workers the supervisor kept in place. The plan must not move them.")
    plan: LinePlan = Field(description="The plan the supervisor chose for the morning.")


class ChangePlanRequest(BaseModel):
    plan: LinePlan = Field(description="The whole plan to work to from the given hour, usually the analysis's suggestion.")


class SaveHourRequest(BaseModel):
    source: Source = Field(description="photo if the numbers were read off the sheet, typed if entered by hand.")
    counts: list[StepCount] = Field(min_length=1, description="One entry per step that has a number for this hour.")
    unusual: bool = Field(
        default=False, description="Something unusual happened (power cut, breakdown): the numbers are kept, but no speeds are learned from them."
    )


class OvertimeRequest(BaseModel):
    hours: int = Field(
        ge=0,
        le=MAX_RECORDED_OVERTIME,
        description="Overtime the line worked after the 8 regular hours. More than the legal 2 is saved, and shown as over the limit.",
    )
    finished: int = Field(ge=0, le=99_999, description="Shirts finished in the overtime, counted at the end of the line.")

    @model_validator(mode="after")
    def no_shirts_without_overtime(self) -> OvertimeRequest:
        if self.hours == 0 and self.finished > 0:
            raise ValueError("With no overtime, no shirts can be finished in it. Enter the hours too.")
        return self


class OrderRequest(BaseModel):
    reference: str = Field(min_length=1, max_length=80, description='How the factory names the order, e.g. "PO 4471, navy polo".')
    quantity: int = Field(gt=0, le=1_000_000, description="Shirts ordered.")
    ship_date: date = Field(description="The day the goods leave the factory.")
    started_on: date = Field(description="The first day whose finished shirts count toward this order, usually today.")
    made_before: int = Field(default=0, ge=0, description="Shirts already finished before started_on, e.g. before the app was used.")

    @model_validator(mode="after")
    def ships_after_it_starts(self) -> OrderRequest:
        if self.ship_date <= self.started_on:
            raise ValueError("The ship date must be after the day the order starts.")
        return self


def get_store(
    x_demo_visitor: Annotated[str | None, Header(include_in_schema=False)] = None,
    x_demo_day: Annotated[date | None, Header(include_in_schema=False)] = None,
) -> Store:
    """The database, handed to each endpoint that needs it. Tests swap in a temporary one.
    On the demo, each visitor has their own (visitors.py); elsewhere the headers mean nothing."""
    if demo_mode() and x_demo_visitor and x_demo_day and VISITOR_ID.fullmatch(x_demo_visitor):
        return visitor_store(x_demo_visitor, x_demo_day)
    return default_store()


StoreDep = Annotated[Store, Depends(get_store)]


def learned(store: Store, style: Style, line: Line, day: date | None) -> Learning:
    """The line with the speeds learned from the days saved before `day` (all saved days if None)."""
    return learn(style, line, store.all_days(line.id), before=day)
HourIndex = Annotated[int, Path(ge=0, lt=MAX_HOURS, description="0 = the first working hour (8–9).")]
ChangeHour = Annotated[int, Path(ge=1, lt=MAX_HOURS, description="The first hour the new plan applies to. Hour 0 is the morning plan.")]


class WithoutKeeping(BaseModel):
    """The best plan with the same move limit if nobody were kept in place: what the supervisor's choice costs."""

    output_per_hour: float
    moves: int


class PlanResponse(BaseModel):
    usual_full_line: PlanMetrics = Field(description="Usual seating with everyone present.")
    usual_after_absence: PlanMetrics = Field(description="Usual seating with the absent workers gone and nobody moved.")
    quick_fix: PlanOption = Field(description="The supervisor's rule of thumb, for comparison.")
    optimized: BalanceResult
    learning: LearningSummary = Field(description="What the speeds behind these numbers were learned from.")
    kept: list[str] = Field(default_factory=list, description="Workers kept in place at the supervisor's request (present ones only).")
    if_nobody_kept: WithoutKeeping | None = Field(
        default=None,
        description="The best plan with the same move limit if nobody were kept: keeping people can cost output, moves or both. null if nobody is kept, or if the server had too little time to know.",
    )


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/style")
def get_style() -> Style:
    return load_style()


@app.get("/api/line")
def get_line() -> LineOverview:
    style, line = load_style(), load_line()
    return LineOverview(
        line=LineOnScreen.model_validate(line.model_dump()),  # the skills are dropped here
        standard_plan_metrics=evaluate_plan(style, line, line.standard_plan),
        hour_labels=hour_labels(MAX_HOURS),
    )


@app.post("/api/plan")
def make_plan(request: PlanRequest, store: StoreDep) -> PlanResponse:
    """Today's best seating plan for the workers who came in, at the speeds learned so far."""
    style, file_line = load_style(), load_line()
    learning = learned(store, style, file_line, request.day)
    line = learning.line
    absent = set(request.absent)

    unknown = (absent | set(request.keep)) - {w.id for w in line.workers}
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown worker ids: {', '.join(sorted(unknown))}")
    keep = set(request.keep) - absent  # someone marked absent isn't on the line to keep

    try:
        optimized = balance_line(style, line, absent, settings=BalanceSettings(max_moves=request.max_moves, keep=sorted(keep)))
    except SolverTimedOut as error:  # not the same as "can't be done", so it mustn't say so
        raise HTTPException(status_code=503, detail="The server ran out of time before it found a plan. Try again in a moment.") from error
    except NoFeasiblePlan as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return compare_plans(style, line, absent, optimized, learning.summary, keep, request.max_moves)


def compare_plans(
    style: Style,
    line: Line,
    absent: set[str],
    optimized: BalanceResult,
    learning: LearningSummary,
    keep: set[str],
    max_moves: int | None,
) -> PlanResponse:
    """The chosen plan next to the usual seating and the quick fix, for the same absences, speeds and people kept in place."""
    quick_plan = supervisor_quick_fix(style, line, absent, keep=frozenset(keep))
    if_nobody_kept = None
    if keep:  # what the supervisor's choice costs: the same question with nobody kept
        try:
            free = balance_line(style, line, absent, settings=BalanceSettings(max_moves=max_moves))
            # If either search was cut short, the gap between them is the server's doing, not the supervisor's.
            if not (optimized.rushed or free.rushed):
                if_nobody_kept = WithoutKeeping(output_per_hour=free.metrics.output_per_hour, moves=len(free.moves))
        except NoFeasiblePlan:
            pass  # the cost just isn't shown
    return PlanResponse(
        usual_full_line=evaluate_plan(style, line, line.standard_plan),
        usual_after_absence=evaluate_plan(style, line, without_workers(line.standard_plan, absent)),
        quick_fix=PlanOption(
            plan=quick_plan,
            metrics=evaluate_plan(style, line, quick_plan),
            moves=list_moves(line, line.standard_plan, quick_plan, absent),
        ),
        optimized=optimized,
        learning=learning,
        kept=sorted(keep),
        if_nobody_kept=if_nobody_kept,
    )


@app.post(
    "/api/sheet",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "A one-page A4 PDF to print."}},
)
def make_sheet(request: SheetRequest) -> Response:
    """The printable hourly production sheet for a plan: one row per step, one column per hour."""
    style, line = load_style(), load_line()

    unknown_workers = set(request.plan.allocations) - {w.id for w in line.workers}
    if unknown_workers:
        raise HTTPException(status_code=422, detail=f"Unknown worker ids: {', '.join(sorted(unknown_workers))}")
    operation_ids = {op.id for op in style.operations}
    unknown_operations = {op for jobs in request.plan.allocations.values() for op in jobs} - operation_ids
    if unknown_operations:
        raise HTTPException(status_code=422, detail=f"Unknown operation ids: {', '.join(map(str, sorted(unknown_operations)))}")

    pdf = build_sheet_pdf(style, line, request.plan, request.day)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="hourly-sheet-{request.day.isoformat()}.pdf"'},
    )


PHOTO_BODY = {
    "openapi_extra": {
        "requestBody": {
            "required": True,
            "description": "The photo itself as the request body (not a form), e.g. a JPEG straight from the phone camera.",
            "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}, "image/png": {"schema": {"type": "string", "format": "binary"}}},
        }
    }
}


async def photo_from(request: Request) -> bytes:
    photo = await request.body()
    if not photo:
        raise HTTPException(status_code=422, detail="Send a photo of the sheet.")
    if len(photo) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="That photo is too large. Send one under 20 MB.")
    return photo


@app.post("/api/sheet/photo", **PHOTO_BODY)
async def read_sheet_photo_endpoint(request: Request) -> SheetReading:
    """Read the numbers off a photo of a filled-in hourly sheet. Unsure ones are flagged."""
    photo = await photo_from(request)
    layout = layout_for(load_style(), load_line())
    try:
        # Reading takes most of a second of number crunching: run it in a worker thread
        # so the server can answer other requests meanwhile.
        return await run_in_threadpool(read_sheet_photo, photo, layout, load_digit_model())
    except SheetPhotoError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/days/{day}/photo", **PHOTO_BODY)
async def review_day_photo(day: date, request: Request, store: StoreDep) -> PhotoReview:
    """Read today's sheet and prepare its new hours for the supervisor to check. Saves nothing."""
    photo = await photo_from(request)
    style, line = load_style(), load_line()
    record = store.get_day(line.id, day)
    if record is None:
        raise HTTPException(status_code=409, detail="This day hasn't been started. Save the morning plan first.")
    try:
        return await run_in_threadpool(review_photo, photo, layout_for(style, line), load_digit_model(), record)
    except SheetPhotoError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/api/days/{day}")
def get_day(day: date, store: StoreDep) -> DayRecord | None:
    """A saved day: who was absent, its plan, and every confirmed hour so far. null if it hasn't been started."""
    return store.get_day(load_line().id, day)


@app.get("/api/days/{day}/plan", responses={404: {"description": "The day hasn't been started."}})
def get_day_plan(day: date, store: StoreDep) -> PlanResponse:
    """The plan saved for the day, shown like /api/plan's answer.

    Not solved again: the solver can find several equally good seatings, and
    people are already sitting in the saved one.
    """
    style, file_line = load_style(), load_line()
    record = store.get_day(file_line.id, day)
    if record is None:
        raise HTTPException(status_code=404, detail="This day hasn't been started yet.")
    learning = learned(store, style, file_line, day)
    line = learning.line
    current = record.plans[-1]
    absent = set(record.absent)
    saved = BalanceResult(
        plan=current.plan,
        metrics=current.metrics,
        moves=list_moves(line, line.standard_plan, current.plan, absent),
        status="saved",
        solve_seconds=0,
    )
    return compare_plans(style, line, absent, saved, learning.summary, set(record.kept), record.max_moves)


def checked_metrics(style: Style, line: Line, plan: LinePlan, absent: set[str], kept: set[str] = frozenset()) -> PlanMetrics:
    """What the plan promises, after refusing a plan that can't be worked to, or that moves someone the supervisor kept (422)."""
    unknown = (absent | kept) - {w.id for w in line.workers}
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown worker ids: {', '.join(sorted(unknown))}")
    names = lambda ids: ", ".join(line.worker(w).name for w in sorted(ids))  # noqa: E731
    working_while_absent = absent & set(plan.allocations)
    if working_while_absent:
        raise HTTPException(status_code=422, detail=f"Marked absent but given jobs in the plan: {names(working_while_absent)}")
    if absent & kept:
        raise HTTPException(status_code=422, detail=f"Marked absent and kept in place: {names(absent & kept)}")
    usual = line.standard_plan.allocations
    moved_anyway = {w for w in kept if set(plan.allocations.get(w, {})) != set(usual.get(w, {}))}
    if moved_anyway:
        raise HTTPException(status_code=422, detail=f"The plan moves {names(moved_anyway)}, kept in place by the supervisor.")
    problems = validate_plan(style, line, plan)
    if problems:
        raise HTTPException(status_code=422, detail=f"The plan breaks the line's rules: {'; '.join(problems[:3])}")

    metrics = evaluate_plan(style, line, plan)
    if metrics.output_per_hour <= 0:
        stopped = style.operation(metrics.bottleneck_operation_id).name
        raise HTTPException(status_code=422, detail=f"This plan stops the line: nobody is on {stopped}.")
    return metrics


@app.put("/api/days/{day}")
def start_day(day: date, request: StartDayRequest, store: StoreDep) -> DayRecord:
    """Start the day with the chosen plan. Allowed again, to change the plan, until the first hour is saved."""
    style, line = load_style(), load_line()
    absent = set(request.absent)
    # What the plan promises at the speeds learned before today, the same speeds /api/plan planned with.
    kept = set(request.kept)
    metrics = checked_metrics(style, learned(store, style, line, day).line, request.plan, absent, kept)
    try:
        return store.start_day(line.id, day, sorted(absent), request.max_moves, request.plan, metrics, sorted(kept))
    except DayLocked as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.put("/api/days/{day}/plans/{from_hour}")
def change_plan(day: date, from_hour: ChangeHour, request: ChangePlanRequest, store: StoreDep) -> DayRecord:
    """Work to a new plan from an hour not yet counted, e.g. after accepting the analysis's suggestion."""
    style, line = load_style(), load_line()
    record = store.get_day(line.id, day)
    if record is None:
        raise HTTPException(status_code=409, detail="This day hasn't been started. Save the morning plan first.")
    metrics = checked_metrics(style, learned(store, style, line, day).line, request.plan, set(record.absent), set(record.kept))
    try:
        return store.change_plan(line.id, day, from_hour, request.plan, metrics)
    except DayLocked as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.get("/api/days/{day}/analysis", responses={404: {"description": "The day hasn't been started."}})
def get_analysis(day: date, store: StoreDep) -> DayAnalysis:
    """Made vs planned for every saved hour, today's real bottleneck, and one suggested change for the next hour."""
    style, line = load_style(), load_line()
    record = store.get_day(line.id, day)
    if record is None:
        raise HTTPException(status_code=404, detail="This day hasn't been started yet.")
    return analyse_day(style, learned(store, style, line, day).line, record)


@app.put("/api/days/{day}/hours/{hour}")
def save_hour(day: date, hour: HourIndex, request: SaveHourRequest, store: StoreDep) -> DayRecord:
    """Save one hour's numbers after the supervisor has checked them. Saving the same hour again replaces it."""
    operation_ids = [c.operation_id for c in request.counts]
    unknown = set(operation_ids) - {op.id for op in load_style().operations}
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown operation ids: {', '.join(map(str, sorted(unknown)))}")
    repeated = sorted({op for op in operation_ids if operation_ids.count(op) > 1})
    if repeated:
        raise HTTPException(status_code=422, detail=f"Each step can appear once. Repeated: {', '.join(map(str, repeated))}")

    try:
        return store.save_hour(load_line().id, day, hour, request.source, request.counts, request.unusual)
    except DayNotStarted as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.put("/api/days/{day}/overtime")
def save_overtime(day: date, request: OvertimeRequest, store: StoreDep) -> DayRecord:
    """Save the overtime the line worked after the regular hours, and the shirts finished in it. Saving again replaces it."""
    try:
        return store.save_overtime(load_line().id, day, request.hours, request.finished)
    except DayNotStarted as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.get("/api/overtime")
def get_overtime(day: Annotated[date, Query(description="Today, in the factory's time zone.")], store: StoreDep) -> OvertimeYear:
    """The overtime each worker on the line has worked this year and this week, against the Labour Act's limits."""
    return overtime_year(store.all_days(load_line().id), day)


@app.delete("/api/days/{day}", status_code=204)
def delete_day(day: date, store: StoreDep) -> Response:
    """Forget a day and everything saved for it (used by the demo's reset)."""
    store.delete_day(load_line().id, day)
    return Response(status_code=204)


@app.get("/api/order")
def get_order(store: StoreDep) -> OrderRecord | None:
    """The order the line is sewing, or null if none has been set."""
    return store.current_order(load_line().id)


@app.put("/api/order")
def set_order(request: OrderRequest, store: StoreDep) -> OrderRecord:
    """Set the order the line is sewing. The previous order is kept as history."""
    return store.set_order(load_line().id, request.reference, request.quantity, request.ship_date, request.started_on, request.made_before)


TodayDate = Annotated[date, Query(description="Today, in the factory's time zone.")]
Overtime = Annotated[
    int, Query(ge=0, le=MAX_OVERTIME_HOURS, description="Overtime hours every working day, after the 8 regular hours. The Labour Act allows 2 at most.")
]
BUSY = {503: {"description": "The server was too busy to plan the full line. Try again."}}


def line_habits(store: Store, day: date) -> tuple[list[DayRecord], Assumptions]:
    """The saved days, and what the forecast assumes about the line, learned from the days before `day`."""
    style, file_line = load_style(), load_line()
    days = store.all_days(file_line.id)
    line = learn(style, file_line, days, before=day).line  # the same speeds as today's plans
    try:
        full = full_line_per_hour(style, line)
    except SolverTimedOut as error:
        raise HTTPException(status_code=503, detail="The server is busy. Try again in a moment.") from error
    return days, learn_assumptions(style, days, day, full, file_line)


@app.get("/api/order/forecast", responses={404: {"description": "No order has been set."}, **BUSY})
def get_forecast(store: StoreDep, day: TodayDate, overtime: Overtime = 0) -> Forecast:
    """The chance the order ships on time, from 5,000 simulated futures of the line, with 0, 1 and 2 hours of overtime."""
    order = store.current_order(load_line().id)
    if order is None:
        raise HTTPException(status_code=404, detail="Set the order first: quantity and ship date.")
    days, assumptions = line_habits(store, day)
    return forecast(load_style(), order, days, day, assumptions, overtime)


@app.get("/api/order/check", responses={422: {"description": "The ship date isn't after today."}, **BUSY})
def get_order_check(
    store: StoreDep,
    day: TodayDate,
    quantity: Annotated[int, Query(gt=0, le=1_000_000, description="Shirts the buyer wants.")],
    ship_date: Annotated[date, Query(description="The ship date the buyer asks for.")],
    overtime: Overtime = 0,
) -> OrderCheck:
    """Can we take this order? It's sewn after what's left of the current order, in the same 5,000 futures.

    Nothing is saved: set it with PUT /api/order once it's agreed."""
    if ship_date <= day:
        raise HTTPException(status_code=422, detail="The ship date must be after today.")
    current = store.current_order(load_line().id)
    days, assumptions = line_habits(store, day)
    return check_order(load_style(), current, days, day, assumptions, quantity, ship_date, overtime)


class SafeguardsReport(BaseModel):
    """Every limit the app keeps, with its state today: the safeguards screen."""

    day: date
    overtime: OvertimeYear
    today: TodayCheck
    order: OrderReach | None = Field(description="The current order's need against the most a day. null if no order is set.")
    api: ApiCheck = Field(description="Checked on every request: no answer from the API carries a person's speed.")
    calibration: CalibrationReport | None = Field(description="The last full check of the forecast on pretend lines. null if none was saved.")


@app.get("/api/safeguards", responses=BUSY)
def get_safeguards(store: StoreDep, day: TodayDate) -> SafeguardsReport:
    """Every limit the app keeps, why, and its state today."""
    style, file_line = load_style(), load_line()
    days = store.all_days(file_line.id)
    order = store.current_order(file_line.id)
    reach = None
    if order is not None:  # the same forecast as the order screen, so the numbers agree
        _, assumptions = line_habits(store, day)
        f = forecast(style, order, days, day, assumptions)
        reach = OrderReach(reference=order.reference, needed_per_day=f.needed_per_day, most_per_day=f.most_per_day, most_overtime=f.most_overtime)
    return SafeguardsReport(
        day=day,
        overtime=overtime_year(days, day),
        today=today_check(style, learned(store, style, file_line, day).line, next((d for d in days if d.day == day), None)),
        order=reach,
        api=api_check(app.openapi()),
        calibration=load_calibration(),
    )


class DemoState(BaseModel):
    """Whether this is the public demo, and the day it was built for."""

    enabled: bool = Field(description="True on the public demo (LINESATHI_DEMO=1): it opens on a ready-made day and can be reset.")
    day: date | None = Field(description="The day the demo is built for. null outside demo mode.")
    built: bool = Field(description="True if this request built it, so the screens should load again.")


@app.post("/api/demo/open")
def open_demo_day(store: StoreDep, day: TodayDate) -> DemoState:
    """In demo mode, make sure the demo is built for today: the first visit on a new day builds it, later ones find it.
    Outside demo mode, nothing happens. The screens call this before anything else."""
    if not demo_mode():
        return DemoState(enabled=False, day=None, built=False)
    built = open_demo(store, day)  # a first visit: get_store has just made the visitor's copy, so there's nothing left to do
    return DemoState(enabled=True, day=day, built=built)


@app.post("/api/demo/reset", responses={404: {"description": "Not in demo mode: there's no demo to reset."}})
def reset_demo(store: StoreDep, day: TodayDate) -> DemoState:
    """Build the demo again for today, forgetting everything saved since it was built. Only in demo mode."""
    if not demo_mode():
        raise HTTPException(status_code=404, detail="This isn't the demo, so there's nothing to reset.")
    fill_demo(store, day)
    return DemoState(enabled=True, day=day, built=True)


@app.get(
    "/api/demo/sample-photo",
    response_class=Response,
    responses={
        200: {"content": {"image/jpeg": {}}, "description": "The photo. Its X-Sample-Hour header is the hour it shows."},
        404: {"description": "Not in demo mode."},
        409: {"description": "No next hour to photograph: today isn't started, or every hour is saved."},
    },
)
async def demo_sample_photo(store: StoreDep, day: TodayDate) -> Response:
    """In demo mode, a phone photo of today's sheet after the next hour, drawn by the app, for trying the
    reader without a printed sheet. Send it to POST /api/days/{day}/photo like any photo.

    The next hour's numbers are what the demo's pretend line makes under the plan in force then; the
    handwriting is digits from MNIST's test set (Yann LeCun and Corinna Cortes, CC BY-SA 3.0)."""
    if not demo_mode():
        raise HTTPException(status_code=404, detail="This isn't the demo, so there's no sample photo.")
    try:
        photo, hour = await run_in_threadpool(sample_photo, store, day)
    except SampleUnavailable as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return Response(photo, media_type="image/jpeg", headers={"X-Sample-Hour": str(hour), "Cache-Control": "no-store"})


# ---------------------------------------------------------------------------------------------------------
# The built app. `npm run build` writes the React app to frontend/dist: one index.html, and files under
# assets/ whose names change with their content. Serving them from this server means one address and one
# port for everything, which is what a free host gives us. LINESATHI_FRONTEND points elsewhere (the Dockerfile).

FRONTEND_DIST = FilePath(os.environ.get("LINESATHI_FRONTEND", FilePath(__file__).resolve().parents[2] / "frontend" / "dist"))


@app.get("/{path:path}", include_in_schema=False)
def serve_app(path: str) -> FileResponse:
    """Any GET that no API route answered. A real file in the build (favicon.svg, assets/...) is sent as it is.
    Any other path is a page of the app, like /hour: the browser gets index.html, and the app's own router
    reads the path and shows that page. So a reload or a shared link to /hour works.

    Registered last, so every /api route is tried first. An /api path that isn't a route stays a 404,
    so a mistyped API call never gets a web page back."""
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not Found")
    dist = FRONTEND_DIST.resolve()
    index = dist / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=404, detail="The app isn't built. Run npm run build, then reload.")
    wanted = (dist / path).resolve()
    if path and wanted.is_file() and wanted.is_relative_to(dist):
        # Names under assets/ change whenever their content does, so the browser may keep them for a year.
        long_lived = wanted.parent == dist / "assets"
        return FileResponse(wanted, headers={"Cache-Control": "public, max-age=31536000, immutable" if long_lived else "no-cache"})
    # index.html names this build's assets, so the browser must ask again each time, or it keeps an old app.
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
