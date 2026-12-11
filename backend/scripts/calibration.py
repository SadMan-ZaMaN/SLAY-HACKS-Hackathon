r"""Is "80%" honest? A calibration check of the order forecast on pretend lines. From the backend folder:

    .venv\Scripts\python scripts\calibration.py          (about 4 minutes; or from the root: npm run forecast:calibrate)

A full run (the default arguments) saves its results to app/data/calibration.json,
which the safeguards screen shows.

To know whether "80% chance to ship on time" deserves belief, we'd need hundreds of
real orders and their outcomes. Until there are some, pretend lines:

1. Each pretend line gets true habits (absence rate, share of the plan made and how
   much it varies from day to day, lost hours), drawn from TRUE_HABITS. The forecast
   never sees them.
2. The line works `history` days, played out from those habits and saved as the app
   saves them: who was absent, the plan's promise, each hour's finished shirts, the
   unusual hours marked.
3. The forecast learns from those days, exactly as in the app (learn_assumptions).
4. The line gets one order and the forecast gives its chance; then ONE true future is
   played out from the true habits. Did it ship on time?

Then the reliability table (app/calibration.py): of the orders forecast at about 80%,
how many really shipped on time?

The order sizes are picked from the forecast's own view so its chances spread from 0
to 1. That doesn't bias the check: the choice never looks at what really happens.

Two worlds:
  steady   each day's luck is new, as the forecast assumes
  streaky  good and bad days come in runs (a late fabric delivery, a cold going round
           the line): each day's luck is CORRELATION times the day before's, plus new
           luck. The forecast doesn't model this.
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from dataclasses import dataclass, replace
from functools import cache
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # so `app` can be imported when run as a script

from app.calibration import CALIBRATION_FILE, CalibrationReport, CalibrationRun, ReliabilityBin, brier_score, reliability, skill_score  # noqa: E402
from app.data_loader import load_line, load_style  # noqa: E402
from app.forecast import Assumptions, Today, absence_curve, forecast, full_line_per_hour, learn_assumptions, simulate  # noqa: E402
from app.line_math import evaluate_plan  # noqa: E402
from app.sheet_layout import MAX_HOURS, hour_labels  # noqa: E402
from app.storage import DayRecord, HourRecord, OrderRecord, PlanRecord, StepCount  # noqa: E402
from app.work_calendar import earliest_ship_date, previous_working_day, working_days  # noqa: E402

TODAY = date(2027, 1, 4)  # a Monday, with no holiday for weeks
WORLDS = ("steady", "streaky")
HISTORIES = (0, 5, 20)  # saved days the forecast can learn from
LINES = 1000  # pretend lines for each world and history: one order each
ORDERS_PER_LINE = 1  # more orders per line wouldn't be independent: a slow line makes all of its orders late together
DAYS_TO_SEW = (5, 25)  # working days from today to the sew-by day
SEED = 7
CORRELATION = 0.6  # the streaky world: how much of yesterday's luck carries into today
HOUR_NOISE = 0.03  # hour-to-hour wobble within a day
MAX_FUTURE_DAYS = 300

# Each pretend line's true habits, drawn evenly from these ranges: centred on the forecast's
# starting guesses, as wide as we think real lines differ from each other.
TRUE_HABITS = {
    "absence_rate": (0.04, 0.09),  # factory studies in Bangladesh report about 4-9%
    "plan_made": (0.73, 0.97),
    "plan_made_spread": (0.04, 0.12),
    "lost_hour_rate": (0.01, 0.05),
    "lost_hour_output": (0.3, 0.7),
}


@dataclass(frozen=True)
class Habits:
    absence_rate: float
    plan_made: float
    plan_made_spread: float
    lost_hour_rate: float
    lost_hour_output: float


@dataclass
class TrueLine:
    """A pretend line's true days, one after another. In the streaky world a day's luck carries into the next."""

    habits: Habits
    correlation: float
    kept: list[list[float]]
    full: float
    workers: int
    rng: np.random.Generator
    luck: float = 0.0

    def next_day(self) -> tuple[int, float, list[tuple[int, bool]]]:
        """(people absent, the plan's promise an hour, each hour's (finished shirts, lost?))."""
        h, rng = self.habits, self.rng
        absent = int(rng.binomial(self.workers, h.absence_rate))
        row = self.kept[min(absent, len(self.kept) - 1)]
        promise = self.full * row[int(rng.integers(len(row)))]
        # Today's luck: some of yesterday's, plus new. The new part is scaled so the spread stays plan_made_spread.
        self.luck = self.correlation * self.luck + math.sqrt(1 - self.correlation**2) * rng.normal(0, h.plan_made_spread)
        share = min(1.3, max(0.2, h.plan_made + self.luck))
        hours = []
        for _ in range(MAX_HOURS):
            lost = bool(rng.random() < h.lost_hour_rate)
            made = promise * share * (h.lost_hour_output if lost else 1.0) * (1 + rng.normal(0, HOUR_NOISE))
            hours.append((min(999, max(0, round(made))), lost))
        return absent, promise, hours

    def fork(self, rng: np.random.Generator) -> TrueLine:
        """Another possible future from today: the same habits and today's luck, new random days."""
        return replace(self, rng=rng)


def draw_habits(rng: np.random.Generator) -> Habits:
    return Habits(**{name: float(rng.uniform(low, high)) for name, (low, high) in TRUE_HABITS.items()})


@cache
def _saved_day_parts():
    """What every saved day shares: the usual seating's metrics, the last step, the hour labels, the workers."""
    style, line = load_style(), load_line()
    return line, evaluate_plan(style, line, line.standard_plan), style.operations[-1].id, hour_labels(MAX_HOURS), [w.id for w in line.workers]


def history_days(true_line: TrueLine, count: int, rng: np.random.Generator) -> list[DayRecord]:
    """`count` working days before TODAY, saved as the app saves them."""
    line, metrics, last_step, labels, worker_ids = _saved_day_parts()
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)

    days, day = [], TODAY
    for _ in range(count):
        day = previous_working_day(day)
        days.append(day)
    records = []
    for day in sorted(days):
        absent, promise, hours = true_line.next_day()
        plan = PlanRecord(
            from_hour=0, reason="morning", plan=line.standard_plan, created_at=now,
            metrics=metrics.model_copy(update={"output_per_hour": promise}),  # the morning plan already knows who's absent
        )  # fmt: skip
        records.append(
            DayRecord(
                day=day, line_id=line.id, max_moves=None, started_at=now, plans=[plan],
                absent=sorted(rng.choice(worker_ids, size=absent, replace=False).tolist()),
                hours=[
                    HourRecord(
                        hour=h, label=labels[h], source="typed", unusual=lost, confirmed_at=now,
                        counts=[StepCount(operation_id=last_step, pieces=made)],
                    )  # fmt: skip
                    for h, (made, lost) in enumerate(hours)
                ],
            )  # fmt: skip
        )
    return records


def pick_quantity(a: Assumptions, days_to_sew: int, rng: np.random.Generator) -> int:
    """An order the forecast gives some chance between 0 and 1: a random point in its own spread of outcomes."""
    probe = simulate(a, Today(hours_left=MAX_HOURS, per_hour=None), days_to_sew, runs=2000, seed=int(rng.integers(2**31)))
    totals = probe.made(0).sum(axis=0)
    return max(1, int(np.quantile(totals, 1 - rng.uniform(0.02, 0.98))))


def sewn_in_time(future: TrueLine, quantity: int, days_to_sew: int) -> bool:
    """Play out one true future: is the order sewn within its working days?"""
    total = 0
    for day in range(1, MAX_FUTURE_DAYS + 1):
        total += sum(made for made, _ in future.next_day()[2])
        if total >= quantity:
            return day <= days_to_sew
    return False


def run(world: str, history: int, lines: int, rng: np.random.Generator) -> tuple[list[float], list[bool]]:
    style, line = load_style(), load_line()
    kept, measured = absence_curve(line)
    if not measured:
        raise RuntimeError("The absence curve doesn't match the line file: run npm run forecast:curve first.")
    full = full_line_per_hour(style, line)
    correlation = CORRELATION if world == "streaky" else 0.0

    chances, outcomes = [], []
    for n in range(lines):
        habits = draw_habits(rng)
        true_line = TrueLine(habits, correlation, kept, full, len(line.workers), rng, luck=float(rng.normal(0, habits.plan_made_spread)))
        records = history_days(true_line, history, rng)
        a = learn_assumptions(style, records, TODAY, full, line)
        for o in range(ORDERS_PER_LINE):
            days_to_sew = int(rng.integers(DAYS_TO_SEW[0], DAYS_TO_SEW[1] + 1))
            sew_by_day = working_days(TODAY, days_to_sew)[-1]
            quantity = pick_quantity(a, days_to_sew, rng)
            order = OrderRecord(
                id=n * ORDERS_PER_LINE + o, line_id=line.id, reference="pretend", quantity=quantity,
                ship_date=earliest_ship_date(sew_by_day), started_on=TODAY, made_before=0, created_at=datetime.now(timezone.utc),
            )  # fmt: skip
            chances.append(forecast(style, order, records, TODAY, a).chance_on_time)
            outcomes.append(sewn_in_time(true_line.fork(np.random.default_rng(int(rng.integers(2**31)))), quantity, days_to_sew))
    return chances, outcomes


def show(title: str, table: list[ReliabilityBin], chances: list[float], outcomes: list[bool]) -> None:
    print(f"\n{title}: {len(chances)} orders, Brier {brier_score(chances, outcomes):.3f}, skill {skill_score(chances, outcomes):.2f}")
    print("  chance    orders  said  came true  95% interval   ")
    for b in table:
        if b.orders == 0 or b.forecast is None or b.came_true is None or b.interval is None:
            continue
        verdict = "ok" if b.honest else ("said too high" if b.forecast > b.interval[1] else "said too low")
        print(
            f"  {b.low:>4.0%}-{b.high:<4.0%} {b.orders:>6}  {b.forecast:>4.0%}  {b.came_true:>8.0%}   "
            f"{b.interval[0]:>4.0%} to {b.interval[1]:<4.0%}  {verdict}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--worlds", nargs="+", default=list(WORLDS), choices=WORLDS)
    parser.add_argument("--histories", nargs="+", type=int, default=list(HISTORIES))
    parser.add_argument("--lines", type=int, default=LINES, help="pretend lines for each world and history")
    args = parser.parse_args()

    started = time.perf_counter()
    runs = []
    for world in args.worlds:
        for history in args.histories:
            rng = np.random.default_rng([SEED, history, WORLDS.index(world)])
            chances, outcomes = run(world, history, args.lines, rng)
            table = reliability(chances, outcomes)
            show(f"{world} world, {history} saved days", table, chances, outcomes)
            runs.append(
                CalibrationRun(
                    world=world, saved_days=history, orders=len(chances), bins=table,
                    brier=round(brier_score(chances, outcomes), 4), skill=round(skill_score(chances, outcomes), 4),
                )  # fmt: skip
            )
    print(f"\n{time.perf_counter() - started:.0f} s")

    if (args.worlds, args.histories, args.lines) == (list(WORLDS), list(HISTORIES), LINES):
        report = CalibrationReport(checked_on=date.today(), lines=LINES, runs=runs)
        CALIBRATION_FILE.write_text(report.model_dump_json(indent=1) + "\n", encoding="utf-8")
        print(f"Saved to {CALIBRATION_FILE}")
    else:
        print("Not saved: only a full run (the default arguments) is saved for the safeguards screen.")


if __name__ == "__main__":
    main()
