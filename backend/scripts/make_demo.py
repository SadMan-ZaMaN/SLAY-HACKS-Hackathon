r"""Make the demo's ready-made days, app/data/demo.json. From the backend folder:

    .venv\Scripts\python scripts\make_demo.py        (or from the root: npm run demo:make)

About a minute: every day is planned by the optimizer, today's slow worker is chosen by
trying each one, and the order's size by running the forecast. Run it again after changing
the line file or the style, and read the summary it prints.

The days happen on the pretend line from simulate_learning.py: the line file's speeds,
a little off everywhere and a lot off in places. Each morning the plan is made from the
speeds learned on the days before, as the app would; each hour, each step makes what its
people really can, or what reaches it. On about half the days the supervisor acts on the
analysis, accepting the first change it suggests.

Nothing touches backend/linesathi.db: the days are made in a temporary database.

A new run can tell a different story (another slow worker, another suggestion), equally
real: each morning's plan comes from a search on 8 threads with a time limit, and when
two plans tie, which one wins depends on timing. The pretend line's speeds don't change
(they're the seed's first draw), so a committed demo.json can be kept and extended.
"""

from __future__ import annotations

import random
import statistics
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # so `app` can be imported when run as a script

from simulate_learning import pretend_line  # noqa: E402

from app.data_loader import load_line, load_style  # noqa: E402
from app.demo import WOBBLE, DEMO_FILE, Demo, DemoChange, DemoDay, DemoHour, DemoOrder, ship_date, work_hour, working_days_before  # noqa: E402
from app.domain import Line, Style  # noqa: E402
from app.forecast import forecast, full_line_per_hour, learn_assumptions  # noqa: E402
from app.hour_analysis import analyse_day  # noqa: E402
from app.line_math import evaluate_plan  # noqa: E402
from app.optimizer import NoFeasiblePlan, balance_line  # noqa: E402
from app.sheet_layout import MAX_HOURS  # noqa: E402
from app.skill_learning import learn  # noqa: E402
from app.storage import OrderRecord, StepCount, Store  # noqa: E402

TODAY = date(2026, 12, 14)  # a Monday; the demo moves to whatever day it's opened on
HISTORY_DAYS = 12
SEED = 4471
TODAY_ABSENT = ["W08", "W17", "W32"]  # the morning plan's sample absence (frontend/src/pages/MorningPlan.tsx)
ABSENT_COUNTS = [0, 1, 1, 2, 2, 2, 3, 3, 4]  # picked from at random: about 5% of 43 people on an average day
POWER_CUT = (5, 3, 0.45)  # 5 working days ago, the 4th hour (11–12) made only 45% of a normal hour
ACCEPT_CHANCE = 0.5  # the share of days the supervisor acts on the analysis (accepting its first change)
OVERTIME_CHANCE = 0.35  # how often a day ends with overtime
MISREAD_CHANCE = 0.12  # how often an hour's photo has one number the reader got wrong
SLOW_TODAY = 0.70  # today one person works at 70% of their usual speed (a machine waiting for the mechanic)
TODAY_COUNTED = 2  # hours counted today: 8–9 and 9–10
ORDER = ("PO 4471, navy polo", 8, 10)  # reference, started this many working days ago, ships this many working days after today
TARGET_CHANCE = 0.70  # without overtime: likely, not certain, so the what-ifs matter

MISREAD = {"0": "8", "1": "7", "2": "7", "3": "8", "4": "9", "5": "6", "6": "5", "7": "1", "8": "3", "9": "4"}


def pieces_in_order(style: Style, counts: list[StepCount]) -> list[int]:
    made = {c.operation_id: c.pieces for c in counts}
    return [made[op.id] for op in style.operations]


def misread(rng: random.Random, counts: list[StepCount]) -> dict[int, int]:
    """Now and then the reader gets one digit wrong and the supervisor fixes it: {step: what it read}."""
    if rng.random() >= MISREAD_CHANCE:
        return {}
    c = rng.choice(counts)
    text = str(c.pieces)
    return {c.operation_id: int(text[:-1] + MISREAD[text[-1]])}


def slower(line: Line, worker_id: str, factor: float) -> Line:
    workers = [w.model_copy(update={"skills": {op: s * factor for op, s in w.skills.items()}}) if w.id == worker_id else w for w in line.workers]
    return line.model_copy(update={"workers": workers})


def save_hour(store: Store, line: Line, day: date, hour: int, counts: list[StepCount], read_as: dict[int, int], unusual: bool) -> None:
    store.save_hour(
        line.id, day, hour, "photo", [c.model_copy(update={"read_as": read_as.get(c.operation_id, c.pieces)}) for c in counts], unusual
    )


def history_day(store: Store, style: Style, line: Line, real: Line, day: date, ago: int, rng: random.Random) -> DemoDay:
    speeds = learn(style, line, store.all_days(line.id), before=day).line
    while True:
        absent = set(rng.sample([w.id for w in line.workers], rng.choice(ABSENT_COUNTS)))
        try:
            plan = balance_line(style, speeds, absent).plan
            break
        except NoFeasiblePlan:
            continue  # these absences stop the line whatever the plan: pick another day's
    morning = plan
    store.start_day(line.id, day, sorted(absent), None, plan, evaluate_plan(style, speeds, plan))

    hours: list[DemoHour] = []
    changes: list[DemoChange] = []
    follows = rng.random() < ACCEPT_CHANCE  # one decision a day, not one an hour
    for hour in range(MAX_HOURS):
        wobble = {op.id: rng.uniform(1 - WOBBLE, 1 + WOBBLE) for op in style.operations}
        unusual = (ago, hour) == POWER_CUT[:2]
        if unusual:
            wobble = {op: w * POWER_CUT[2] for op, w in wobble.items()}
        counts = work_hour(style, real, plan, wobble)
        read_as = {} if unusual else misread(rng, counts)
        save_hour(store, line, day, hour, counts, read_as, unusual)
        hours.append(DemoHour(pieces=pieces_in_order(style, counts), read_as=read_as, unusual=unusual))

        if follows and hour < MAX_HOURS - 1 and not changes:
            suggestion = analyse_day(style, speeds, store.get_day(line.id, day)).suggestion
            if suggestion is not None:
                plan = suggestion.plan
                store.change_plan(line.id, day, suggestion.from_hour, plan, evaluate_plan(style, speeds, plan))
                changes.append(DemoChange(from_hour=suggestion.from_hour, plan=plan))

    overtime = finished = 0
    if rng.random() < OVERTIME_CHANCE:
        overtime = rng.choice([1, 2, 2])
        last_hours = [h.pieces[-1] for h in hours[-3:]]
        finished = round(statistics.mean(last_hours) * overtime * 0.92)  # tired at the end of a long day
        store.save_overtime(line.id, day, overtime, finished)
    return DemoDay(
        working_days_ago=ago, absent=sorted(absent), plan=morning, changes=changes, hours=hours, overtime_hours=overtime, overtime_finished=finished
    )


def today_with_slow_worker(store: Store, style: Style, line: Line, real: Line, today: date, rng: random.Random) -> tuple[DemoDay, str]:
    """Today: the sample absence, the morning plan, two hours counted, and the one slow worker whose slow day
    gives This hour the biggest change to suggest."""
    speeds = learn(style, line, store.all_days(line.id), before=today).line
    absent = set(TODAY_ABSENT)
    plan = balance_line(style, speeds, absent).plan
    wobbles = [{op.id: rng.uniform(1 - WOBBLE, 1 + WOBBLE) for op in style.operations} for _ in range(TODAY_COUNTED)]

    def try_slow(worker_id: str) -> tuple[float, list[list[StepCount]]]:
        real_today = slower(real, worker_id, SLOW_TODAY)
        hours = [work_hour(style, real_today, plan, w) for w in wobbles]
        store.delete_day(line.id, today)
        store.start_day(line.id, today, sorted(absent), None, plan, evaluate_plan(style, speeds, plan))
        for hour, counts in enumerate(hours):
            save_hour(store, line, today, hour, counts, {}, False)
        s = analyse_day(style, speeds, store.get_day(line.id, today)).suggestion
        return (s.expected_after - s.expected_now if s else 0.0), hours

    tried = {w: try_slow(w) for w in sorted(plan.allocations)}
    ranked = sorted(tried, key=lambda w: tried[w][0], reverse=True)
    print("Today's slow worker, by the change it leads to (shirts an hour):")
    for w in ranked[:5]:
        print(f"  {w} {line.worker(w).name:<10} +{tried[w][0]:.1f}")
    chosen = ranked[0]
    _, hours = try_slow(chosen)  # leave the store holding the chosen day
    day = DemoDay(
        working_days_ago=0,
        absent=sorted(absent),
        plan=plan,
        hours=[DemoHour(pieces=pieces_in_order(style, counts)) for counts in hours],
    )
    return day, chosen


def order_size(store: Store, style: Style, line: Line, today: date, started_on: date, ships: date) -> tuple[int, list[float]]:
    """The quantity whose chance without overtime is closest to TARGET_CHANCE, in steps of 100."""
    days = store.all_days(line.id)
    speeds = learn(style, line, days, before=today).line
    assumptions = learn_assumptions(style, days, today, full_line_per_hour(style, speeds), line)

    def chances(quantity: int) -> list[float]:
        order = OrderRecord(
            id=0, line_id=line.id, reference=ORDER[0], quantity=quantity, ship_date=ships, started_on=started_on,
            made_before=0, created_at=datetime.now(timezone.utc),
        )  # fmt: skip
        return [w.chance_on_time for w in forecast(style, order, days, today, assumptions).what_ifs]

    low, high = 1_000, 40_000  # the chance falls as the quantity grows: halve the gap until it's 100
    while high - low > 100:
        middle = (low + high) // 2 // 100 * 100
        if chances(middle)[0] > TARGET_CHANCE:
            low = middle
        else:
            high = middle
    best = min((low, high), key=lambda q: abs(chances(q)[0] - TARGET_CHANCE))
    return best, chances(best)


def main() -> None:
    rng = random.Random(SEED)
    style, line = load_style(), load_line()
    real = pretend_line(line, rng)
    store = Store(Path(tempfile.mkdtemp()) / "demo.db")
    dates = working_days_before(TODAY, max(HISTORY_DAYS, ORDER[1]))

    days = [history_day(store, style, line, real, dates[ago], ago, rng) for ago in range(HISTORY_DAYS, 0, -1)]
    today, slow = today_with_slow_worker(store, style, line, real, TODAY, rng)
    days.append(today)

    ships = ship_date(TODAY, ORDER[2])
    quantity, chances = order_size(store, style, line, TODAY, dates[ORDER[1]], ships)
    real_today = slower(real, slow, SLOW_TODAY)  # for the sample photo's next hours
    demo = Demo(
        made_on=TODAY,
        days=days,
        order=DemoOrder(reference=ORDER[0], quantity=quantity, started_working_days_ago=ORDER[1], ships_in_working_days=ORDER[2]),
        real_today={w.id: {op: round(s, 4) for op, s in w.skills.items()} for w in real_today.workers},
    )
    DEMO_FILE.write_text(demo.model_dump_json(indent=1) + "\n", encoding="utf-8")

    print(f"\n{'day':<12}{'absent':>7}{'change':>8}{'overtime':>10}   finished an hour")
    for d in days:
        finished = [h.pieces[-1] for h in d.hours]
        change = f"{d.changes[0].from_hour}" if d.changes else ""
        print(f"{dates[d.working_days_ago].isoformat():<12}{len(d.absent):>7}{change:>8}{d.overtime_hours or '':>10}   {round(statistics.mean(finished))}")
    analysis = analyse_day(style, learn(style, line, store.all_days(line.id), before=TODAY).line, store.get_day(line.id, TODAY))
    s = analysis.suggestion
    print(f"\nToday: {line.worker(slow).name} works at {SLOW_TODAY:.0%}.", end=" ")
    if s:
        print(f"Suggestion from hour {s.from_hour}: {s.move.worker_name}, {s.expected_now:.1f} -> {s.expected_after:.1f} an hour.")
    else:
        print(f"No suggestion ({analysis.no_suggestion_reason}).")
    print(f"Order: {quantity:,} shirts, ships {ships} (made on {TODAY}); on time {', '.join(f'{c:.0%}' for c in chances)} with 0/1/2 h overtime.")
    print(f"Saved to {DEMO_FILE.relative_to(BACKEND)}")


if __name__ == "__main__":
    main()
