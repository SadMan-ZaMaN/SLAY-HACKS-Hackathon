"""The web API. Run from the backend folder:

    .venv\\Scripts\\uvicorn app.main:app --reload

Then open http://127.0.0.1:8000/docs to try every endpoint in the browser.
"""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

from app.data_loader import load_line, load_style
from app.domain import Line, Style
from app.line_math import PlanMetrics, evaluate_plan

app = FastAPI(title="LineSathi API", version="0.1.0")


class LineOverview(BaseModel):
    line: Line
    standard_plan_metrics: PlanMetrics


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
