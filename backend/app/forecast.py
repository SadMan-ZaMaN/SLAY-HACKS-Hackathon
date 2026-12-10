"""Will the order ship on time? A Monte Carlo forecast.

Nobody knows how many shirts the line will make next Tuesday: someone may be absent,
the line may make less than the plan promised, the power may go. So instead of one
guess, the forecast plays out RUNS possible futures, day by day, and counts how
many of them finish sewing in time.

One simulated working day:

    shirts = full line per hour         the optimizer's output with everyone in, at the
                                        speeds learned so far
           x share kept when absent     measured with the optimizer for this line
                                        (scripts/absence_curve.py): a few absences cost
                                        little, losing the only person for a job a lot
           x share of the plan made     how much of its promise the line really makes
           x hours                      lost hours (power cut, breakdown) make less

Three things are random, every day of every run:
    absences    each worker is absent with probability absence_rate
    plan made   drawn from a bell curve (normal distribution): mean and spread
    lost hours  each hour is lost with probability lost_hour_rate
and one thing is random once per run: the line's true average share of the plan.
A few saved days can't pin that down, so each future gets its own, spread by the
standard error: spread / sqrt(days of evidence). Without it, good and bad days
cancel out over a long order and the forecast looks far more certain than it is.

Every one of those numbers comes from the line's own saved days, blended with a
starting guess while there are few of them (the same shrinkage as skill learning).

The random numbers come from a fixed seed, so the same question always gets the same
answer, and what-ifs (step 2) meet the very same random days: any difference comes
from the change, not from luck.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from app.domain import Line, Style
from app.hour_review import plan_in_force
from app.optimizer import BalanceSettings, NoFeasiblePlan, SolverTimedOut, balance_line
from app.sheet_layout import MAX_HOURS
from app.storage import DayRecord, HourRecord, OrderRecord
from app.work_calendar import PACKING_DAYS, is_working_day, sew_by, working_days

ABSENCE_CURVE_FILE = Path(__file__).parent / "data" / "absence_curve.json"

RUNS = 5000  # possible futures played out
SEED = 2026
MAX_WORKING_DAYS = 300  # about a year ahead: later than that shows as "not finished"

# Starting guesses, each worth a few days (or hours) of the line's own data.
ABSENCE_GUESS, ABSENCE_GUESS_DAYS = 0.06, 10.0  # factory studies in Bangladesh report about 4-9% absent
PLAN_MADE_GUESS, PLAN_MADE_SPREAD_GUESS, PLAN_MADE_GUESS_DAYS = 0.85, 0.08, 3.0
LOST_HOUR_GUESS, LOST_HOUR_GUESS_HOURS = 0.03, 40.0
LOST_HOUR_OUTPUT_GUESS, LOST_HOUR_OUTPUT_GUESS_HOURS = 0.5, 4.0
PLAN_MADE_LIMITS = (0.2, 1.3)  # no simulated day makes less than 20% or more than 130% of its plan


class Estimate(BaseModel):
    value: float
    starting_guess: float
    evidence: float = Field(description="How much of the line's own data is behind it, in `unit`.")
    unit: Literal["days", "hours"]


class Assumptions(BaseModel):
    """Everything the forecast assumes about the line, so a person can check it."""

    full_line_per_hour: float = Field(description="Shirts an hour with everyone in, from the optimizer at the speeds learned so far.")
    workers: int
    absence_rate: Estimate = Field(description="Chance that any one worker is absent on a given day.")
    kept_when_absent: list[list[float]] = Field(
        description="kept_when_absent[n]: shares of the full line's output the optimizer kept, in measured cases with n people absent."
    )
    absence_measured: bool = Field(description="False if there's no up-to-date measured curve and each absence is counted as 1/workers of output.")
    plan_made: Estimate = Field(description="Share of the plan's promise the line really makes in a normal hour.")
    plan_made_spread: float = Field(description="How much that share varies from day to day (standard deviation).")
    plan_made_uncertainty: float = Field(description="How unsure the average share is: the standard error, spread / sqrt(days of evidence).")
    lost_hour_rate: Estimate = Field(description="Share of hours lost to power cuts, breakdowns...: the hours marked unusual.")
    lost_hour_output: Estimate = Field(description="What a lost hour still makes, as a share of its plan.")


class Today(BaseModel):
    """What's already known about today, the first simulated day."""

    hours_left: int = Field(description="Hours not saved yet.")
    per_hour: float | None = Field(description="The plan in force's target, if the day is started: it already knows who came in.")


class FinishDay(BaseModel):
    day: date
    runs: int = Field(description="Simulated futures that finished sewing on this day.")


class Forecast(BaseModel):
    order: OrderRecord
    made: int = Field(description="Shirts finished so far: made_before plus every saved hour since the order started.")
    remaining: int
    sew_by: date = Field(description="Sewing must finish by this day to leave the packing days before the ship date.")
    packing_days: int
    working_days_left: float = Field(description="Working days from now to sew_by. Today counts for the hours not saved yet.")
    needed_per_day: float | None = Field(description="Shirts a working day needed to finish by sew_by. null if no time is left.")
    expected_per_day: float = Field(description="What a normal full working day makes on average, by the assumptions.")
    chance_on_time: float = Field(description="Share of the simulated futures that finish sewing by sew_by, 0 to 1.")
    finish_typical: date | None = Field(description="Half the futures finish sewing by this day. null if already done, or later than a year.")
    finish_late: date | None = Field(description="9 in 10 futures finish sewing by this day: a bad but possible case.")
    finish_days: list[FinishDay] = Field(description="How many futures finish on each day, from the first such day to the last.")
    not_finished: int = Field(description="Futures that don't finish within MAX_WORKING_DAYS working days.")
    runs: int
    assumptions: Assumptions


# --- What the line has done ---


def finished_in(style: Style, hour: HourRecord) -> int | None:
    """Shirts finished in an hour: the last step's count."""
    last = style.operations[-1].id
    return next((c.pieces for c in hour.counts if c.operation_id == last), None)


def made_so_far(style: Style, order: OrderRecord, days: list[DayRecord], today: date) -> int:
    counted = [d for d in days if order.started_on <= d.day <= today]
    return order.made_before + sum(finished_in(style, h) or 0 for d in counted for h in d.hours)


def blend(guess: float, guess_weight: float, values: list[float], weights: list[float]) -> float:
    """The starting guess and the data, averaged: the guess counts as `guess_weight` of evidence."""
    return (guess_weight * guess + sum(w * v for v, w in zip(values, weights, strict=True))) / (guess_weight + sum(weights))


def line_fingerprint(line: Line) -> str:
    """Changes whenever the line file changes (people, skills, machines, seating)."""
    return hashlib.sha1(line.model_dump_json().encode()).hexdigest()[:16]


def absence_curve(line: Line) -> tuple[list[list[float]], bool]:
    """The measured shares of output kept with n people absent, and True; or the 1/workers rule and False
    if the measured curve is missing or was measured on a different line file."""
    if ABSENCE_CURVE_FILE.exists():
        data = json.loads(ABSENCE_CURVE_FILE.read_text(encoding="utf-8"))
        if data["line_fingerprint"] == line_fingerprint(line):
            return [data["kept"][str(n)] for n in range(len(data["kept"]))], True
    workers = len(line.workers)
    return [[(workers - n) / workers] for n in range(workers + 1)], False


def learn_assumptions(
    style: Style, days: list[DayRecord], before: date, full_line_per_hour: float, file_line: Line
) -> Assumptions:
    """The line's habits, learned from the days saved before `before`."""
    history = [d for d in days if d.day < before]
    workers = len(file_line.workers)
    kept, measured = absence_curve(file_line)

    absent = [len(d.absent) / workers for d in history]

    made_shares, day_weights = [], []  # one per day: shirts finished / shirts promised, in normal hours
    lost_flags, lost_shares = [], []  # one per counted hour; one per unusual hour
    for day in history:
        made = promised = 0.0
        normal_hours = 0
        for hour in day.hours:
            finished = finished_in(style, hour)
            target = plan_in_force(day, hour.hour).metrics.output_per_hour
            if finished is None or target <= 0:
                continue
            lost_flags.append(1.0 if hour.unusual else 0.0)
            if hour.unusual:
                lost_shares.append(finished / target)
            else:
                made, promised, normal_hours = made + finished, promised + target, normal_hours + 1
        if normal_hours:
            made_shares.append(made / promised)
            day_weights.append(normal_hours / MAX_HOURS)

    plan_made = blend(PLAN_MADE_GUESS, PLAN_MADE_GUESS_DAYS, made_shares, day_weights)
    # The spread blends the same way, as an average of squared distances from the mean (a variance).
    variance = blend(PLAN_MADE_SPREAD_GUESS**2, PLAN_MADE_GUESS_DAYS, [(s - plan_made) ** 2 for s in made_shares], day_weights)
    ones = lambda values: [1.0] * len(values)  # noqa: E731 - each day or hour counts once

    return Assumptions(
        full_line_per_hour=round(full_line_per_hour, 2),
        workers=workers,
        absence_rate=Estimate(
            value=blend(ABSENCE_GUESS, ABSENCE_GUESS_DAYS, absent, ones(absent)),
            starting_guess=ABSENCE_GUESS,
            evidence=len(absent),
            unit="days",
        ),
        kept_when_absent=kept,
        absence_measured=measured,
        plan_made=Estimate(value=plan_made, starting_guess=PLAN_MADE_GUESS, evidence=round(sum(day_weights), 2), unit="days"),
        plan_made_spread=math.sqrt(variance),
        plan_made_uncertainty=math.sqrt(variance / (PLAN_MADE_GUESS_DAYS + sum(day_weights))),
        lost_hour_rate=Estimate(
            value=blend(LOST_HOUR_GUESS, LOST_HOUR_GUESS_HOURS, lost_flags, ones(lost_flags)),
            starting_guess=LOST_HOUR_GUESS,
            evidence=len(lost_flags),
            unit="hours",
        ),
        lost_hour_output=Estimate(
            value=blend(LOST_HOUR_OUTPUT_GUESS, LOST_HOUR_OUTPUT_GUESS_HOURS, lost_shares, ones(lost_shares)),
            starting_guess=LOST_HOUR_OUTPUT_GUESS,
            evidence=len(lost_shares),
            unit="hours",
        ),
    )


_FULL_LINE: dict[str, float] = {}


def full_line_per_hour(style: Style, line: Line) -> float:
    """The optimizer's best output with everyone in. Takes about a second, so it's remembered per set of speeds."""
    key = hashlib.sha1(line.model_dump_json().encode()).hexdigest()
    if key not in _FULL_LINE:
        try:
            try:
                rate = balance_line(style, line, set()).metrics.output_per_hour
            except SolverTimedOut:  # a busy computer: try once more with longer
                rate = balance_line(style, line, set(), settings=BalanceSettings(time_limit_seconds=10.0)).metrics.output_per_hour
        except SolverTimedOut:
            raise  # don't remember a guess of 0 just because the computer was busy
        except NoFeasiblePlan:
            rate = 0.0  # nobody is trained for some step even with everyone in
        if len(_FULL_LINE) >= 32:
            _FULL_LINE.clear()
        _FULL_LINE[key] = rate
    return _FULL_LINE[key]


def today_known(record: DayRecord | None, today: date) -> Today | None:
    """Today as the first simulated day, or None if the line doesn't work today."""
    if record is None:
        return Today(hours_left=MAX_HOURS, per_hour=None) if is_working_day(today) else None
    saved = {h.hour for h in record.hours}
    next_hour = next((h for h in range(MAX_HOURS) if h not in saved), MAX_HOURS - 1)
    return Today(hours_left=MAX_HOURS - len(saved), per_hour=plan_in_force(record, next_hour).metrics.output_per_hour)


def expected_kept(a: Assumptions) -> float:
    """The average share of output kept, over how many people are absent on a typical day."""
    p, n = a.absence_rate.value, a.workers
    table = a.kept_when_absent
    return sum(
        math.comb(n, k) * p**k * (1 - p) ** (n - k) * (sum(table[min(k, len(table) - 1)]) / len(table[min(k, len(table) - 1)]))
        for k in range(n + 1)
    )


def expected_per_day(a: Assumptions) -> float:
    """The average full working day, by the assumptions."""
    lost = MAX_HOURS * a.lost_hour_rate.value * (1 - a.lost_hour_output.value)
    return a.full_line_per_hour * expected_kept(a) * a.plan_made.value * (MAX_HOURS - lost)


# --- Playing out the futures ---


def simulate(a: Assumptions, today: Today | None, days: int, runs: int = RUNS, seed: int = SEED) -> np.ndarray:
    """Shirts made on each simulated working day: an array of days x runs."""
    rng = np.random.default_rng(seed)
    hours = np.full((days, 1), MAX_HOURS)
    if today is not None:
        hours[0] = today.hours_left

    absent = rng.binomial(a.workers, a.absence_rate.value, size=(days, runs))
    # For each day, one of the measured outcomes for that many people absent.
    widest = max(len(row) for row in a.kept_when_absent)
    table = np.array([[row[i % len(row)] for i in range(widest)] for row in a.kept_when_absent])
    pick = rng.integers(0, widest, size=(days, runs))
    per_hour = a.full_line_per_hour * table[np.minimum(absent, len(table) - 1), pick]
    if today is not None and today.per_hour is not None:
        per_hour[0] = today.per_hour  # today's plan already knows who came in

    average = a.plan_made.value + rng.normal(0, a.plan_made_uncertainty, size=(1, runs))  # one per future
    plan_made = np.clip(average + rng.normal(0, a.plan_made_spread, size=(days, runs)), *PLAN_MADE_LIMITS)
    lost = rng.binomial(np.broadcast_to(hours, (days, runs)), a.lost_hour_rate.value)
    return per_hour * plan_made * (hours - lost + a.lost_hour_output.value * lost)


def forecast(style: Style, order: OrderRecord, days: list[DayRecord], today: date, a: Assumptions, runs: int = RUNS) -> Forecast:
    made = made_so_far(style, order, days, today)
    remaining = max(0, order.quantity - made)
    deadline = sew_by(order.ship_date)

    known = today_known(next((d for d in days if d.day == today), None), today)
    per_day = expected_per_day(a)
    # Simulate far enough ahead for nearly every run to finish: twice the average days needed, plus a margin.
    horizon = MAX_WORKING_DAYS if per_day <= 0 else min(MAX_WORKING_DAYS, math.ceil(2 * remaining / per_day) + 10)
    calendar = [today, *working_days(today + timedelta(days=1), horizon - 1)] if known else working_days(today, horizon)

    day_shares = [known.hours_left / MAX_HOURS if known and i == 0 else 1.0 for i in range(len(calendar))]
    days_left = sum(share for share, d in zip(day_shares, calendar, strict=True) if d <= deadline)
    common = {
        "order": order,
        "made": made,
        "remaining": remaining,
        "sew_by": deadline,
        "packing_days": PACKING_DAYS,
        "working_days_left": round(days_left, 2),
        "needed_per_day": round(remaining / days_left, 1) if days_left > 0 else None,
        "expected_per_day": round(per_day, 1),
        "runs": runs,
        "assumptions": a,
    }
    if remaining == 0:
        return Forecast(**common, chance_on_time=1.0, finish_typical=None, finish_late=None, finish_days=[], not_finished=0)

    total = simulate(a, known, len(calendar), runs).cumsum(axis=0)
    done = total >= remaining
    finished = done.any(axis=0)
    finish = np.where(finished, done.argmax(axis=0), len(calendar))  # index of the finishing day; past the end if never

    def date_at(percent: int) -> date | None:
        i = int(np.percentile(finish, percent, method="higher"))
        return calendar[i] if i < len(calendar) else None

    counts = np.bincount(finish[finished], minlength=len(calendar))
    nonzero = np.flatnonzero(counts)
    shown = range(nonzero[0], nonzero[-1] + 1) if len(nonzero) else range(0)
    last_on_time = sum(d <= deadline for d in calendar) - 1
    return Forecast(
        **common,
        chance_on_time=float(np.mean(finish <= last_on_time)),
        finish_typical=date_at(50),
        finish_late=date_at(90),
        finish_days=[FinishDay(day=calendar[i], runs=int(counts[i])) for i in shown],
        not_finished=int((~finished).sum()),
    )
