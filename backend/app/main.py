"""The web API. Run from the backend folder:

    .venv\\Scripts\\uvicorn app.main:app --reload

Then open http://127.0.0.1:8000/docs to try every endpoint in the browser.
"""

from __future__ import annotations

from datetime import date

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.data_loader import load_line, load_style
from app.digit_model import load_digit_model
from app.domain import Line, LinePlan, Style
from app.line_math import Move, PlanMetrics, evaluate_plan, list_moves, without_workers
from app.optimizer import BalanceResult, BalanceSettings, NoFeasiblePlan, balance_line
from app.quick_fix import supervisor_quick_fix
from app.sheet_layout import layout_for
from app.sheet_pdf import build_sheet_pdf
from app.sheet_reader import SheetPhotoError, SheetReading, read_sheet_photo

app = FastAPI(title="LineSathi API", version="0.3.0")

MAX_PHOTO_BYTES = 20 * 1024 * 1024  # a 50-megapixel phone photo is about 15 MB


class LineOverview(BaseModel):
    line: Line
    standard_plan_metrics: PlanMetrics


class PlanRequest(BaseModel):
    absent: list[str] = Field(default_factory=list, description="Ids of workers who are absent today.")
    max_moves: int | None = Field(default=None, ge=0, description="Most workers the supervisor is willing to move.")


class PlanOption(BaseModel):
    plan: LinePlan
    metrics: PlanMetrics
    moves: list[Move]


class SheetRequest(BaseModel):
    plan: LinePlan = Field(description="The seating plan to print, usually today's optimized plan.")
    day: date = Field(description="The date printed on the sheet, in the factory's time zone.")


class PlanResponse(BaseModel):
    usual_full_line: PlanMetrics = Field(description="Usual seating with everyone present.")
    usual_after_absence: PlanMetrics = Field(description="Usual seating with the absent workers gone and nobody moved.")
    quick_fix: PlanOption = Field(description="The supervisor's rule of thumb, for comparison.")
    optimized: BalanceResult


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
        line=line,
        standard_plan_metrics=evaluate_plan(style, line, line.standard_plan),
    )


@app.post("/api/plan")
def make_plan(request: PlanRequest) -> PlanResponse:
    """Today's best seating plan for the workers who came in."""
    style, line = load_style(), load_line()
    absent = set(request.absent)

    unknown = absent - {w.id for w in line.workers}
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown worker ids: {', '.join(sorted(unknown))}")

    try:
        optimized = balance_line(style, line, absent, settings=BalanceSettings(max_moves=request.max_moves))
    except NoFeasiblePlan as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    quick_plan = supervisor_quick_fix(style, line, absent)
    return PlanResponse(
        usual_full_line=evaluate_plan(style, line, line.standard_plan),
        usual_after_absence=evaluate_plan(style, line, without_workers(line.standard_plan, absent)),
        quick_fix=PlanOption(
            plan=quick_plan,
            metrics=evaluate_plan(style, line, quick_plan),
            moves=list_moves(line, line.standard_plan, quick_plan, absent),
        ),
        optimized=optimized,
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


@app.post(
    "/api/sheet/photo",
    openapi_extra={
        "requestBody": {
            "required": True,
            "description": "The photo itself as the request body (not a form), e.g. a JPEG straight from the phone camera.",
            "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}, "image/png": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def read_sheet_photo_endpoint(request: Request) -> SheetReading:
    """Read the numbers off a photo of a filled-in hourly sheet. Unsure ones are flagged."""
    photo = await request.body()
    if not photo:
        raise HTTPException(status_code=422, detail="Send a photo of the sheet.")
    if len(photo) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="That photo is too large. Send one under 20 MB.")

    layout = layout_for(load_style(), load_line())
    try:
        # Reading takes most of a second of number crunching: run it in a worker thread
        # so the server can answer other requests meanwhile.
        return await run_in_threadpool(read_sheet_photo, photo, layout, load_digit_model())
    except SheetPhotoError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
