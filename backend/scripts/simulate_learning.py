r"""Do plans get better as the app learns real speeds? From the backend folder:

    .venv\Scripts\python scripts\simulate_learning.py               (10 days; or from the root: npm run learning:simulate)
    .venv\Scripts\python scripts\simulate_learning.py --days 15 --seed 7

A pretend line where the line file is wrong the way real ones are:
- everyone's real speed is the file's, give or take up to 15% (the file is a guess);
- a few people are clearly slower than the file says on their usual job, one is faster.
Every hour each step makes what its people really can (with up to 4% wobble from hour
to hour), or what reaches it from the step before, whichever is less.

Each morning, for the people who came in, two plans are made: one from the line
file's speeds and one from the speeds learned on the days before. Both are worked
on the pretend line with the same wobble. The learned plan's hours are saved, as a
supervisor would save them, and the table shows what each plan promised and what
it really made.

Nothing touches backend/linesathi.db: the days go in a temporary database.
"""

from __future__ import annotations

import argparse
import random
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # so `app` can be imported when run as a script

from app.data_loader import load_line, load_style  # noqa: E402
from app.domain import Line, LinePlan, Style  # noqa: E402
from app.line_math import operation_capacities  # noqa: E402
from app.optimizer import NoFeasiblePlan, balance_line  # noqa: E402
from app.sheet_layout import MAX_HOURS  # noqa: E402
from app.skill_learning import learn  # noqa: E402
from app.storage import StepCount, Store  # noqa: E402

FIRST_DAY = date(2026, 12, 1)
FILE_IS_OFF_BY = 0.15  # everyone's real speed: the file's x 0.85 to 1.15
WOBBLE = 0.04  # a step's speed changes by up to 4% from hour to hour
SURPRISES = {  # (worker, job): real speed as a share of the file's
    ("W04", 4): 0.70,  # placket rolling
    ("W24", 19): 0.75,  # cuff joining
    ("W32", 24): 0.60,  # bottom hem
    ("W34", 26): 1.25,  # side split rolling: faster than the file says
}


def pretend_line(line: Line, rng: random.Random) -> Line:
    """The line as it really is: the file's speeds, a little off everywhere and a lot off in places."""
    workers = []
    for w in line.workers:
        skills = {op: s * rng.uniform(1 - FILE_IS_OFF_BY, 1 + FILE_IS_OFF_BY) for op, s in w.skills.items()}
        for (worker_id, op), factor in SURPRISES.items():
            if worker_id == w.id:
                skills[op] = w.skills[op] * factor
        workers.append(w.model_copy(update={"skills": skills}))
    return line.model_copy(update={"workers": workers})


def work_hour(style: Style, real: Line, plan: LinePlan, wobble: dict[int, float]) -> list[StepCount]:
    """Each step makes what its people really can, or what reaches it, whichever is less."""
    flow, counts = float("inf"), []
    for c in operation_capacities(style, real, plan):
        flow = min(flow, c.capacity * wobble[c.operation_id])
        counts.append(StepCount(operation_id=c.operation_id, pieces=min(999, int(flow))))
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=10)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    style, line = load_style(), load_line()
    real = pretend_line(line, rng)
    store = Store(Path(tempfile.mkdtemp()) / "simulation.db")

    print(f"{'day':<5}{'absent':<17}{'learned from':>13}   {'file plan: promised -> made':>28}   {'learned plan: promised -> made':>31}")
    rows = []
    for n in range(args.days):
        day = FIRST_DAY + timedelta(days=n)
        while True:
            absent = set(rng.sample([w.id for w in line.workers], rng.randint(0, 3)))
            learning = learn(style, line, store.all_days(line.id), before=day)
            try:
                file_plan = balance_line(style, line, absent)
                learned_plan = balance_line(style, learning.line, absent)
                break
            except NoFeasiblePlan:
                continue  # these absences stop the line whatever the plan: pick another day's absences

        hours = [{op.id: rng.uniform(1 - WOBBLE, 1 + WOBBLE) for op in style.operations} for _ in range(MAX_HOURS)]
        file_made = [work_hour(style, real, file_plan.plan, w)[-1].pieces for w in hours]
        learned_hours = [work_hour(style, real, learned_plan.plan, w) for w in hours]

        store.start_day(line.id, day, sorted(absent), None, learned_plan.plan, learned_plan.metrics)
        for hour, counts in enumerate(learned_hours):
            store.save_hour(line.id, day, hour, "typed", counts)

        row = (
            file_plan.metrics.output_per_hour,
            sum(file_made) / MAX_HOURS,
            learned_plan.metrics.output_per_hour,
            sum(h[-1].pieces for h in learned_hours) / MAX_HOURS,
        )
        rows.append(row)
        absent_text = ", ".join(sorted(absent)) or "nobody"
        print(
            f"{n + 1:<5}{absent_text:<17}{learning.summary.hours_used:>9} hrs"
            f"   {row[0]:>14.1f} -> {row[1]:>5.1f} an hour"
            f"   {row[2]:>17.1f} -> {row[3]:>5.1f} an hour"
        )

    last = rows[len(rows) // 2 :]
    file_promised, file_made, learned_promised, learned_made = (sum(r[i] for r in last) / len(last) for i in range(4))
    print(f"\nSecond half ({len(last)} days), shirts an hour:")
    print(f"  file plan     promised {file_promised:6.1f}, really made {file_made:6.1f}   (promise off by {file_promised - file_made:+.1f})")
    print(f"  learned plan  promised {learned_promised:6.1f}, really made {learned_made:6.1f}   (promise off by {learned_promised - learned_made:+.1f})")
    print(f"  learning made {learned_made - file_made:+.1f} more shirts an hour ({(learned_made / file_made - 1) * 100:+.0f}%)")
    summary = learn(style, line, store.all_days(line.id)).summary
    print(f"  after {summary.hours_used} hours: {summary.slower} worker-job speeds learned slower, {summary.faster} faster")


if __name__ == "__main__":
    main()
