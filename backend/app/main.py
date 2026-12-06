"""The web API. Run from the backend folder:

    .venv\\Scripts\\uvicorn app.main:app --reload

Then open http://127.0.0.1:8000/docs to try every endpoint in the browser.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.data_loader import load_line, load_style
from app.domain import Line, LinePlan, Style
from app.line_math import Move, PlanMetrics, evaluate_plan, list_moves, without_workers
from app.optimizer import BalanceResult, BalanceSettings, NoFeasiblePlan, balance_line
from app.quick_fix import supervisor_quick_fix

app = FastAPI(title="LineSathi API", version="0.2.0")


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
