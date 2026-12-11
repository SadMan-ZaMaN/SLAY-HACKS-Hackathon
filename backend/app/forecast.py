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

Overtime: up to MAX_OVERTIME_HOURS a day after the 8 regular hours (the Labour Act's
limit, see work_calendar.py). Tired people make less, and the second overtime hour less
than the first: OVERTIME_OUTPUT comes from Pencavel's output-hours curve (below). A choice
that needs more overtime than each worker has left this year is marked outside the law's
yearly limit (safeguards.py), from the overtime the supervisor saved each day.

The random numbers come from a fixed seed, so the same question always gets the same
answer. Every random thing has its own stream of random numbers, so the what-ifs
(no overtime, 1 hour, 2 hours) and a new order queued after this one meet the very
same random days: any difference comes from the change, not from luck. These are
called common random numbers.

Promises: finish_late is the day 9 in 10 futures (PROMISE_PERCENT) have finished by.
The safe ship date to promise is that day plus the packing days, and the safe
quantity for the buyer's date is what 9 in 10 futures have sewn by then.

Targets: needed_per_day is what the order needs each working day. most_per_day is the
most a day can make: everyone in, no hour lost, the best plan's output every hour, and
the most overtime the law allows for the order. A need above that isn't a target, since
the line would have to beat its own plan every day, so the screens don't show it as one:
they say what to promise instead.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from app.domain import Line, Style
from app.hour_review import plan_in_force
from app.optimizer import BalanceSettings, NoFeasiblePlan, SolverTimedOut, balance_line
from app.safeguards import OvertimeYear, overtime_year
from app.sheet_layout import MAX_HOURS
from app.storage import DayRecord, HourRecord, OrderRecord
from app.work_calendar import MAX_OVERTIME_HOURS, PACKING_DAYS, earliest_ship_date, is_working_day, sew_by, working_days

ABSENCE_CURVE_FILE = Path(__file__).parent / "data" / "absence_curve.json"

RUNS = 5000  # possible futures played out
SEED = 2026
MAX_WORKING_DAYS = 300  # about a year ahead: later than that shows as "not finished"
OVERTIME_CHOICES = range(MAX_OVERTIME_HOURS + 1)  # 0, 1 or 2 hours a day
# What each overtime hour makes, as a share of a normal hour: the first and the second hour of the day.
# From J. Pencavel, "The Productivity of Working Hours" (IZA DP 8129, 2014), Table 4 column (ii):
# weekly output rises in step with hours up to 49, then by 126.089(H-49) - 4.533(H-49)^2, most at 63.
# 48 -> 54 hours a week (1 hour a day for 6 days) adds 5.10 hours' worth: 0.85 an hour;
# 54 -> 60 hours (the second hour) adds 2.55 more: 0.42 an hour. Measured over a year of weekly records
# (1916) in a British munitions factory, on weeks of long hours, so for a few days of overtime it's
# likely on the low side: a safe side to err on for a promise.
OVERTIME_OUTPUT = (0.85, 0.42)
PROMISE_PERCENT = 90  # promise what 9 in 10 futures manage

# Starting guesses, each worth a few days (or hours) of the line's own data.
ABSENCE_GUESS, ABSENCE_GUESS_DAYS = 0.06, 10.0  # factory studies in Bangladesh report about 4-9% absent
# The plan-made guess is worth 1.5 days, so with no saved days the forecast is as unsure of a line's
# average as lines really differ: 0.08 / sqrt(1.5) = 0.065, against about 0.07 for lines spread evenly
# over 0.73-0.97. At 3 days it claimed 0.046, and the calibration check (npm run forecast:calibrate)
# found its chances too sure: of the orders it called 95%, 84% shipped on time.
PLAN_MADE_GUESS, PLAN_MADE_GUESS_DAYS = 0.85, 1.5
# The day-to-day spread is worth more: lines differ less in it (about 0.04-0.12), and learned from a
# few days it's noisy. At 1.5 days, 5 calm-looking days made the forecast too sure.
PLAN_MADE_SPREAD_GUESS, PLAN_MADE_SPREAD_GUESS_DAYS = 0.08, 10.0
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
    lost_hour_output: Estimate = Field(description="What a lost hour still makes, as a share of a normal hour.")
    overtime_output: list[float] = Field(
        default_factory=lambda: list(OVERTIME_OUTPUT),
        min_length=MAX_OVERTIME_HOURS,
        max_length=MAX_OVERTIME_HOURS,
        description="What each overtime hour of the day makes, as a share of a normal hour: the first, then the second (from Pencavel's output-hours curve).",
    )


class Today(BaseModel):
    """What's already known about today, the first simulated day."""

    hours_left: int = Field(description="Hours not saved yet.")
    per_hour: float | None = Field(description="The plan in force's target, if the day is started: it already knows who came in.")


class FinishDay(BaseModel):
    day: date
    runs: int = Field(description="Simulated futures that finished sewing on this day.")


class Outlook(BaseModel):
    """How an order plays out with one choice of overtime."""

    overtime_hours: int = Field(description="Overtime every working day from today until the order is sewn, after the 8 regular hours.")
    chance_on_time: float = Field(description="Share of the simulated futures that finish sewing by sew_by, 0 to 1.")
    finish_typical: date | None = Field(description="Half the futures finish sewing by this day. null if already done, or later than a year.")
    finish_late: date | None = Field(description="9 in 10 futures finish sewing by this day: a bad but possible case.")
    promise_quantity: int = Field(description="Shirts of the order sewn by sew_by in 9 of 10 futures: the most it's safe to promise for the ship date.")
    promise_ship_date: date | None = Field(
        description="The earliest ship date it's safe to promise for the whole order: finish_late plus the packing days. null if already sewn, or later than a year."
    )
    overtime_per_worker: int | None = Field(description="Overtime hours each worker works until finish_typical. null if that's later than a year.")
    within_yearly_limit: bool = Field(
        description="False if overtime_per_worker is more than the overtime left this year (overtime_year.left_this_year): the app won't offer it."
    )


class Forecast(Outlook):
    """The current order, with the overtime asked for. what_ifs shows every overtime choice on the same futures."""

    order: OrderRecord
    made: int = Field(description="Shirts finished so far: made_before plus every saved hour and overtime since the order started.")
    remaining: int
    sew_by: date = Field(description="Sewing must finish by this day to leave the packing days before the ship date.")
    packing_days: int
    working_days_left: float = Field(description="Working days from now to sew_by. Today counts for the hours not saved yet.")
    needed_per_day: float | None = Field(description="Shirts a working day needed to finish by sew_by. null if no time is left.")
    expected_per_day: float = Field(description="What a full working day makes on average with this overtime, by the assumptions.")
    most_overtime: int = Field(description="The most overtime a day the law allows for this order: what_ifs within the yearly limit.")
    most_per_day: float = Field(
        description=(
            "The most a working day can make with most_overtime: everyone in, no hour lost, the best plan's output every hour. "
            "If needed_per_day is more, no daily target can get the order sewn in time, and the screens don't show one."
        )
    )
    finish_days: list[FinishDay] = Field(description="How many futures finish on each day, from the first such day to the last.")
    not_finished: int = Field(description="Futures that don't finish within MAX_WORKING_DAYS working days.")
    what_ifs: list[Outlook] = Field(description="The same futures with 0, 1 and 2 hours of overtime a day.")
    overtime_year: OvertimeYear = Field(description="The overtime already worked this year, which the what-ifs are checked against.")
    runs: int
    assumptions: Assumptions


class OrderCheck(Outlook):
    """Can the line take a new order? In each future it's sewn after what's left of the current order."""

    quantity: int
    ship_date: date
    sew_by: date
    packing_days: int
    queued_behind: int = Field(description="Shirts of the current order still to sew before this one starts. 0 if nothing is ahead of it.")
    starts_typical: date | None = Field(description="Half the futures finish the current order, and start this one, by this day. null if nothing is ahead of it.")
    working_days_left: float = Field(description="Working days from now to sew_by. Today counts for the hours not saved yet.")
    needed_per_day: float | None = Field(description="Shirts a working day needed to sew the current order's rest and this one by sew_by. null if no time is left.")
    expected_per_day: float = Field(description="What a full working day makes on average with this overtime, by the assumptions.")
    most_overtime: int = Field(description="The most overtime a day the law allows for this order: what_ifs within the yearly limit.")
    most_per_day: float = Field(description="The most a working day can make with most_overtime (see Forecast.most_per_day).")
    finish_days: list[FinishDay]
    not_finished: int
    what_ifs: list[Outlook] = Field(description="The same futures with 0, 1 and 2 hours of overtime a day.")
    overtime_year: OvertimeYear = Field(description="The overtime already worked this year, which the what-ifs are checked against.")
    runs: int
    assumptions: Assumptions


# --- What the line has done ---


def finished_in(style: Style, hour: HourRecord) -> int | None:
    """Shirts finished in an hour: the last step's count."""
    last = style.operations[-1].id
    return next((c.pieces for c in hour.counts if c.operation_id == last), None)


def made_so_far(style: Style, order: OrderRecord, days: list[DayRecord], today: date) -> int:
    """Shirts finished for the order: made before the app, every saved hour since, and every overtime."""
    counted = [d for d in days if order.started_on <= d.day <= today]
    in_hours = sum(finished_in(style, h) or 0 for d in counted for h in d.hours)
    return order.made_before + in_hours + sum(d.overtime_finished for d in counted)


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
    variance = blend(PLAN_MADE_SPREAD_GUESS**2, PLAN_MADE_SPREAD_GUESS_DAYS, [(s - plan_made) ** 2 for s in made_shares], day_weights)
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
            # A lost hour's share of its plan, divided by the share a normal hour makes: what it makes
            # compared with a normal hour, which is how simulate() uses it. Without the division, a line
            # that makes 80% of its plan would have that 80% counted twice in every lost hour.
            value=blend(LOST_HOUR_OUTPUT_GUESS, LOST_HOUR_OUTPUT_GUESS_HOURS, [s / plan_made for s in lost_shares], ones(lost_shares)),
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


def expected_per_day(a: Assumptions, overtime: int = 0) -> float:
    """The average full working day with `overtime` hours of overtime, by the assumptions."""
    kept_of_an_hour = 1 - a.lost_hour_rate.value * (1 - a.lost_hour_output.value)  # a lost hour still makes a little
    hours = (MAX_HOURS + sum(a.overtime_output[:overtime])) * kept_of_an_hour
    return a.full_line_per_hour * expected_kept(a) * a.plan_made.value * hours


def most_per_day(a: Assumptions, overtime: int) -> float:
    """The most a working day can make: everyone in, no hour lost, and every hour exactly what the best plan
    says the line can make. A daily target above this asks the line to beat its own plan every day."""
    return a.full_line_per_hour * (MAX_HOURS + sum(a.overtime_output[:overtime]))


def most_legal_overtime(what_ifs: list[Outlook]) -> int:
    """The most overtime a day the law still allows for this order: 2 hours, or less if the year can't take it."""
    return max(o.overtime_hours for o in what_ifs if o.within_yearly_limit)  # no overtime is always within


# --- Playing out the futures ---


@dataclass(frozen=True)
class Futures:
    """The simulated working days: shirts made in the regular hours (days x runs), and what each
    overtime hour would add on top (days x MAX_OVERTIME_HOURS x runs)."""

    regular: np.ndarray
    overtime: np.ndarray

    def made(self, overtime_hours: int) -> np.ndarray:
        """Shirts made each day with this much overtime: days x runs."""
        return self.regular + self.overtime[:, :overtime_hours].sum(axis=1)


def simulate(a: Assumptions, today: Today | None, days: int, runs: int = RUNS, seed: int = SEED) -> Futures:
    """Every random thing draws from its own stream, day by day: day i of run j comes out the same
    whether the simulation looks 10 days ahead or 100."""
    absences, picks, averages, daily, lost_regular, lost_extra = (
        np.random.default_rng(stream) for stream in np.random.SeedSequence(seed).spawn(6)
    )
    hours = np.full((days, 1), MAX_HOURS)
    if today is not None:
        hours[0] = today.hours_left

    absent = absences.binomial(a.workers, a.absence_rate.value, size=(days, runs))
    # For each day, one of the measured outcomes for that many people absent.
    widest = max(len(row) for row in a.kept_when_absent)
    table = np.array([[row[i % len(row)] for i in range(widest)] for row in a.kept_when_absent])
    pick = picks.integers(0, widest, size=(days, runs))
    per_hour = a.full_line_per_hour * table[np.minimum(absent, len(table) - 1), pick]
    if today is not None and today.per_hour is not None:
        per_hour[0] = today.per_hour  # today's plan already knows who came in

    average = a.plan_made.value + averages.normal(0, a.plan_made_uncertainty, size=(1, runs))  # one per future
    plan_made = np.clip(average + daily.normal(0, a.plan_made_spread, size=(days, runs)), *PLAN_MADE_LIMITS)
    an_hour = per_hour * plan_made  # shirts in a normal hour

    lost = lost_regular.binomial(np.broadcast_to(hours, (days, runs)), a.lost_hour_rate.value)
    regular = an_hour * (hours - lost + a.lost_hour_output.value * lost)

    # Each overtime hour gets its own roll of the dice, the same in every what-if: 2 hours of
    # overtime are the 1-hour future plus one more hour, never a luckier or unluckier future.
    extra_lost = lost_extra.random(size=(days, MAX_OVERTIME_HOURS, runs)) < a.lost_hour_rate.value
    each_hour = np.array(a.overtime_output)[None, :, None]  # the first overtime hour, the second
    overtime = each_hour * an_hour[:, None, :] * np.where(extra_lost, a.lost_hour_output.value, 1.0)
    return Futures(regular, overtime)


def days_to(deadline: date, calendar: list[date]) -> int:
    """How many of the calendar's working days are on or before the deadline."""
    return sum(day <= deadline for day in calendar)


def timeline(a: Assumptions, records: list[DayRecord], today: date, shirts: int, deadline: date) -> tuple[Today | None, list[date]]:
    """What's known about today, and the working days to simulate: far enough ahead for nearly every
    future to sew `shirts` (twice the average days needed, plus a margin), and at least to the deadline."""
    known = today_known(next((d for d in records if d.day == today), None), today)
    calendar = [today, *working_days(today + timedelta(days=1), MAX_WORKING_DAYS - 1)] if known else working_days(today, MAX_WORKING_DAYS)
    per_day = expected_per_day(a)
    needed = MAX_WORKING_DAYS if per_day <= 0 else math.ceil(2 * shirts / per_day) + 10
    return known, calendar[: max(needed, days_to(deadline, calendar))]


def days_left(deadline: date, calendar: list[date], known: Today | None) -> float:
    """Working days from now to the deadline. Today counts for the hours not saved yet."""
    count = days_to(deadline, calendar)
    if count and known:
        return count - 1 + known.hours_left / MAX_HOURS
    return float(count)


def finish_index(total: np.ndarray, shirts: float) -> np.ndarray:
    """For each future, the index of the day its running total first reaches `shirts`; len(total) if it never does."""
    done = total >= shirts
    return np.where(done.any(axis=0), done.argmax(axis=0), len(total))


def day_index(finish: np.ndarray, percent: float) -> int:
    """The day index by which `percent`% of the futures have finished (rounding up, so at least that share)."""
    return int(np.percentile(finish, percent, method="higher"))


def outlook(
    total: np.ndarray,
    ahead: int,
    need: int,
    already: int,
    quantity: int,
    calendar: list[date],
    deadline: date,
    overtime: int,
    overtime_left: int,
) -> tuple[Outlook, np.ndarray]:
    """How an order plays out in these futures, and each future's finishing day index.

    `total` is each future's running total of shirts from today (days x runs). The first `ahead` of
    them go to the order before this one; the next `need` finish this one. `already` were made before today.
    `overtime_left` is each worker's overtime left this year: a choice that needs more isn't within the law."""
    finish = finish_index(total, ahead + need)
    on_time = days_to(deadline, calendar)
    by_deadline = total[on_time - 1] - ahead if on_time else np.zeros(total.shape[1])
    sure = float(np.percentile(by_deadline, 100 - PROMISE_PERCENT, method="lower"))  # 9 in 10 futures sew at least this
    typical, late = day_index(finish, 50), day_index(finish, PROMISE_PERCENT)
    within = len(calendar)
    per_worker = overtime * (typical + 1) if typical < within else None  # overtime on every day up to the finish
    result = Outlook(
        overtime_hours=overtime,
        chance_on_time=float(np.mean(finish < on_time)),
        finish_typical=calendar[typical] if typical < within else None,
        finish_late=calendar[late] if late < within else None,
        promise_quantity=min(quantity, already + max(0, math.floor(round(sure, 6)))),
        promise_ship_date=earliest_ship_date(calendar[late]) if late < within else None,
        overtime_per_worker=per_worker,
        within_yearly_limit=overtime == 0 or (per_worker is not None and per_worker <= overtime_left),
    )
    return result, finish


def finish_counts(finish: np.ndarray, calendar: list[date]) -> tuple[list[FinishDay], int]:
    """How many futures finish on each day, from the first such day to the last; and how many never do."""
    finished = finish < len(calendar)
    counts = np.bincount(finish[finished], minlength=len(calendar))
    nonzero = np.flatnonzero(counts)
    shown = range(nonzero[0], nonzero[-1] + 1) if len(nonzero) else range(0)
    return [FinishDay(day=calendar[i], runs=int(counts[i])) for i in shown], int((~finished).sum())


def forecast(
    style: Style, order: OrderRecord, records: list[DayRecord], today: date, a: Assumptions, overtime: int = 0, runs: int = RUNS
) -> Forecast:
    """The current order's chance to ship on time with `overtime` hours a day, and every other overtime choice."""
    made = made_so_far(style, order, records, today)
    remaining = max(0, order.quantity - made)
    deadline = sew_by(order.ship_date)
    known, calendar = timeline(a, records, today, remaining, deadline)
    left = days_left(deadline, calendar, known)
    year = overtime_year(records, today)
    common = {
        "order": order,
        "made": made,
        "remaining": remaining,
        "sew_by": deadline,
        "packing_days": PACKING_DAYS,
        "working_days_left": round(left, 2),
        "needed_per_day": round(remaining / left, 1) if left > 0 else None,
        "expected_per_day": round(expected_per_day(a, overtime), 1),
        "overtime_year": year,
        "runs": runs,
        "assumptions": a,
    }
    if remaining == 0:
        sewn = [
            Outlook(
                overtime_hours=o, chance_on_time=1.0, finish_typical=None, finish_late=None,
                promise_quantity=order.quantity, promise_ship_date=None, overtime_per_worker=0, within_yearly_limit=True,
            )  # fmt: skip
            for o in OVERTIME_CHOICES
        ]
        return Forecast(**common, **sewn[overtime].model_dump(), **most(a, sewn), finish_days=[], not_finished=0, what_ifs=sewn)

    futures = simulate(a, known, len(calendar), runs)
    results = [
        outlook(futures.made(o).cumsum(axis=0), 0, remaining, made, order.quantity, calendar, deadline, o, year.left_this_year)
        for o in OVERTIME_CHOICES
    ]
    chosen, finish = results[overtime]
    finish_days, not_finished = finish_counts(finish, calendar)
    what_ifs = [o for o, _ in results]
    return Forecast(**common, **chosen.model_dump(), **most(a, what_ifs), finish_days=finish_days, not_finished=not_finished, what_ifs=what_ifs)


def most(a: Assumptions, what_ifs: list[Outlook]) -> dict[str, float | int]:
    """most_overtime and most_per_day, for a Forecast or an OrderCheck."""
    hours = most_legal_overtime(what_ifs)
    return {"most_overtime": hours, "most_per_day": round(most_per_day(a, hours), 1)}


def check_order(
    style: Style,
    current: OrderRecord | None,
    records: list[DayRecord],
    today: date,
    a: Assumptions,
    quantity: int,
    ship_date: date,
    overtime: int = 0,
    runs: int = RUNS,
) -> OrderCheck:
    """Can the line take a new order? In every future it's sewn after what's left of the current one,
    on the same futures as the current order's forecast."""
    ahead = 0 if current is None else max(0, current.quantity - made_so_far(style, current, records, today))
    deadline = sew_by(ship_date)
    known, calendar = timeline(a, records, today, ahead + quantity, deadline)
    left = days_left(deadline, calendar, known)
    year = overtime_year(records, today)

    futures = simulate(a, known, len(calendar), runs)
    totals = [futures.made(o).cumsum(axis=0) for o in OVERTIME_CHOICES]
    results = [
        outlook(total, ahead, quantity, 0, quantity, calendar, deadline, o, year.left_this_year)
        for o, total in zip(OVERTIME_CHOICES, totals, strict=True)
    ]
    chosen, finish = results[overtime]
    starts = day_index(finish_index(totals[overtime], ahead), 50) if ahead else len(calendar)
    finish_days, not_finished = finish_counts(finish, calendar)
    what_ifs = [o for o, _ in results]
    return OrderCheck(
        **chosen.model_dump(),
        **most(a, what_ifs),
        quantity=quantity,
        ship_date=ship_date,
        sew_by=deadline,
        packing_days=PACKING_DAYS,
        queued_behind=ahead,
        starts_typical=calendar[starts] if starts < len(calendar) else None,
        working_days_left=round(left, 2),
        needed_per_day=round((ahead + quantity) / left, 1) if left > 0 else None,
        expected_per_day=round(expected_per_day(a, overtime), 1),
        finish_days=finish_days,
        not_finished=not_finished,
        what_ifs=what_ifs,
        overtime_year=year,
        runs=runs,
        assumptions=a,
    )
