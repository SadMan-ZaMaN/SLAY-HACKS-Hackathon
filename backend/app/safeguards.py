"""Safeguards: limits the app keeps to, whatever an order needs.

Overtime, from the Bangladesh Labour Act, 2006:

    a day    at most 2 hours on top of the 8 regular hours        (s.100, s.108)
    a week   at most 60 hours in all: 12 hours of overtime         (s.102)
    a year   56 hours a week on average: 8 of overtime a week,     (s.102)
             416 hours in 52 weeks

The forecast never plans more than 2 hours a day (work_calendar.MAX_OVERTIME_HOURS),
and with Friday off that keeps every week within 12. The yearly limit doesn't follow:
2 hours every working day for a year would be over 600. So the supervisor saves the
overtime actually worked each day, and this module adds it up.

Two cautious choices:
- "In any year" is counted as the 52 weeks up to today, not the calendar year, so a
  busy December and a busy January can't hide in two different years.
- Overtime is saved for the whole line. Each worker is counted as having worked all of
  it, though someone absent that day didn't: the count can only be too high, never too low.

The safeguards screen (GET /api/safeguards) shows every limit with its state today:
overtime against the law, today's target against what today's plan can make, the plans
a person approved, a check that no answer from the API carries anyone's speed, and how
honest the forecast's chances were on pretend lines (app/calibration.py).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain import Line, Style
from app.hour_review import plan_in_force
from app.line_math import evaluate_plan
from app.sheet_layout import MAX_HOURS
from app.storage import DayRecord
from app.work_calendar import MAX_OVERTIME_HOURS, YEARLY_AVERAGE_WEEK_HOURS

REGULAR_WEEK_HOURS = 48  # 8 hours on each of 6 days (Labour Act s.100, s.102)
MAX_WEEK_HOURS = 60  # regular plus overtime (s.102)
WEEKLY_OVERTIME_LIMIT = MAX_WEEK_HOURS - REGULAR_WEEK_HOURS  # 12
YEAR_WEEKS = 52
YEARLY_OVERTIME_LIMIT = (YEARLY_AVERAGE_WEEK_HOURS - REGULAR_WEEK_HOURS) * YEAR_WEEKS  # 416
MAX_RECORDED_OVERTIME = 6  # more than a 14-hour day is a typing mistake


class OvertimeYear(BaseModel):
    """The overtime each worker on the line has worked, against the law's limits."""

    day: date = Field(description="Counted up to and including this day.")
    used_this_year: int = Field(description="Overtime hours each worker worked in the 52 weeks up to `day`.")
    left_this_year: int = Field(description="Hours left before the yearly limit. 0 if it's used up or passed.")
    used_this_week: int = Field(description="Overtime hours each worker worked in the 7 days up to `day`.")
    yearly_limit: int = YEARLY_OVERTIME_LIMIT
    weekly_limit: int = WEEKLY_OVERTIME_LIMIT
    daily_limit: int = MAX_OVERTIME_HOURS
    days_over_daily_limit: list[date] = Field(description="Days in the 52 weeks with more overtime than the daily limit, oldest first.")


def overtime_year(days: list[DayRecord], day: date) -> OvertimeYear:
    """Adds up the overtime saved for the 52 weeks and the 7 days up to `day`."""
    year = [d for d in days if day - timedelta(weeks=YEAR_WEEKS) < d.day <= day]
    used = sum(d.overtime_hours for d in year)
    return OvertimeYear(
        day=day,
        used_this_year=used,
        left_this_year=max(0, YEARLY_OVERTIME_LIMIT - used),
        used_this_week=sum(d.overtime_hours for d in year if day - timedelta(weeks=1) < d.day),
        days_over_daily_limit=sorted(d.day for d in year if d.overtime_hours > MAX_OVERTIME_HOURS),
    )


# --- Today's target, and who approved the plans ---


class ApprovedPlan(BaseModel):
    """A plan the supervisor put in force: Start the day in the morning, or Accept for a change during the day."""

    from_hour: int
    reason: Literal["morning", "change"]
    approved_at: datetime
    output_per_hour: float = Field(description="What the plan promised when it was approved.")


class TodayCheck(BaseModel):
    started: bool = Field(description="False until the supervisor presses Start the day: no plan is in force before that.")
    workers: int
    present: int | None = Field(description="People in today. null if the day isn't started.")
    target_per_hour: float | None = Field(description="Today's target: what the plan in force promised for the next hour not counted yet.")
    can_make_per_hour: float | None = Field(
        description="What that plan can make, worked out again now from its seating and today's speeds. The target should never be more."
    )
    plans: list[ApprovedPlan] = Field(description="Every plan in force today, each one approved by the supervisor.")
    kept: list[str] = Field(description="Workers the supervisor kept in place today.")


def today_check(style: Style, line: Line, record: DayRecord | None) -> TodayCheck:
    """Today's target against what today's plan can make, and the plans the supervisor approved.
    `line` has the speeds today's plans were made with (learned from the days before)."""
    if record is None:
        return TodayCheck(started=False, workers=len(line.workers), present=None, target_per_hour=None, can_make_per_hour=None, plans=[], kept=[])
    saved = {h.hour for h in record.hours}
    next_hour = next((h for h in range(MAX_HOURS) if h not in saved), MAX_HOURS - 1)
    in_force = plan_in_force(record, next_hour)
    return TodayCheck(
        started=True,
        workers=len(line.workers),
        present=len(line.workers) - len(record.absent),
        target_per_hour=round(in_force.metrics.output_per_hour, 1),
        can_make_per_hour=round(evaluate_plan(style, line, in_force.plan).output_per_hour, 1),
        plans=[
            ApprovedPlan(from_hour=p.from_hour, reason=p.reason, approved_at=p.created_at, output_per_hour=round(p.metrics.output_per_hour, 1))
            for p in record.plans
        ],
        kept=record.kept,
    )


# --- The current order's need against the most a day ---


class OrderReach(BaseModel):
    reference: str
    needed_per_day: float | None = Field(description="Shirts a working day the order needs. null if no working time is left.")
    most_per_day: float = Field(description="The most a working day can make (see Forecast.most_per_day).")
    most_overtime: int


# --- Nobody ranked: what leaves the server ---

SPEED_FIELDS = frozenset({"skills", "estimates", "seen"})  # a person's speed: the line file's, or learned


class ApiCheck(BaseModel):
    fields: int = Field(description="Different field names in all the API's answers, all checked.")
    speed_fields: list[str] = Field(description="Fields that would carry a person's speed. Should be empty.")


def answer_fields(spec: dict[str, Any]) -> set[str]:
    """Every field name in every answer the API can send, from its OpenAPI description (following each $ref once)."""
    components = spec.get("components", {}).get("schemas", {})
    visited: set[str] = set()

    def walk(schema: dict[str, Any]) -> set[str]:
        if "$ref" in schema:
            name = schema["$ref"].rsplit("/", 1)[-1]
            if name in visited:
                return set()
            visited.add(name)
            return walk(components[name])
        found: set[str] = set()
        for key, sub in schema.get("properties", {}).items():
            found |= {key} | walk(sub)
        for key in ("items", "additionalProperties"):
            if isinstance(schema.get(key), dict):
                found |= walk(schema[key])
        for key in ("anyOf", "allOf", "oneOf", "prefixItems"):
            for sub in schema.get(key, []):
                found |= walk(sub)
        return found

    fields: set[str] = set()
    for operations in spec.get("paths", {}).values():
        for operation in operations.values():
            for response in operation.get("responses", {}).values():
                for content in response.get("content", {}).values():
                    fields |= walk(content.get("schema", {}))
    return fields


def api_check(spec: dict[str, Any]) -> ApiCheck:
    fields = answer_fields(spec)
    return ApiCheck(fields=len(fields), speed_fields=sorted(fields & SPEED_FIELDS))
