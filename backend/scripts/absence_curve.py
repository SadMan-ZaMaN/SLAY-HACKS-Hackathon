r"""Measure how much output the line keeps when people are absent. From the backend folder:

    .venv\Scripts\python scripts\absence_curve.py          (about 25 minutes; or from the root: npm run forecast:curve)

For each number of people absent (0 to MAX_ABSENT), picks SETS random groups of
absent workers and asks the optimizer for the best plan without them. Saves each
result as a share of the full line's output to app/data/absence_curve.json.

The forecast reads that file: on a simulated day with 5 people absent, it picks one
of the measured outcomes for 5 at random. That keeps what a simple rule would lose:
a few absences usually cost almost nothing (the line has spare people), but losing
the only people who can do a job stops the line.

The solver has a time limit, so a measurement could be the solver running out of
time rather than the line. Each group is solved for the highest output only (no
search for fewer moves), with TIME_LIMITS, longer each try, until that output is
proven the best; a group the solver can't settle in time is left
out (and counted), never recorded as "the line stops". Run it on its own, not next
to other heavy work: a busy computer means less solving per second.

Run it again whenever the line file (app/data/line_a.json) changes: a test fails
until you do, because the file remembers a fingerprint of the line it measured.
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # so `app` can be imported when run as a script

from app.data_loader import load_line, load_style  # noqa: E402
from app.domain import Line, Style  # noqa: E402
from app.forecast import ABSENCE_CURVE_FILE, line_fingerprint  # noqa: E402
from app.optimizer import BalanceSettings, NoFeasiblePlan, SolverTimedOut, balance_line  # noqa: E402

MAX_ABSENT = 15  # at 6% absence, 15 or more of 43 people out on one day happens far less than once in a million days
SETS = 20  # random groups measured for each number absent
TIME_LIMITS = (2.0, 10.0)  # seconds per solver round: the first try, then a longer one if needed
SEED = 1


def best_output(style: Style, line: Line, absent: set[str]) -> tuple[float | None, bool]:
    """(output, proven best). Output is 0 if the line truly can't run, None if the solver never settled it."""
    output, proven = None, False
    for limit in TIME_LIMITS:
        try:
            result = balance_line(style, line, absent, settings=BalanceSettings(time_limit_seconds=limit, best_output_only=True))
        except SolverTimedOut:
            continue
        except NoFeasiblePlan:
            return 0.0, True  # nobody present is trained for some step, or the rules can't be met: the line stops
        output, proven = result.metrics.output_per_hour, result.status == "optimal"
        if proven:
            break
    return output, proven


def main() -> None:
    style, line = load_style(), load_line()
    rng = random.Random(SEED)
    ids = [w.id for w in line.workers]
    full, _ = best_output(style, line, set())
    assert full, "the full line must have a plan"
    started = time.perf_counter()
    unproven = unsettled = 0

    kept: dict[str, list[float]] = {"0": [1.0]}
    for absent in range(1, MAX_ABSENT + 1):
        shares = []
        for _ in range(SETS):
            output, proven = best_output(style, line, set(rng.sample(ids, absent)))
            if output is None:
                unsettled += 1
                continue
            unproven += not proven
            shares.append(round(min(1.0, output / full), 3))
        if not shares:
            raise RuntimeError(f"No group with {absent} absent was settled. Run it again on a quieter computer, or raise TIME_LIMITS.")
        kept[str(absent)] = sorted(shares)
        average = sum(shares) / len(shares)
        print(f"{absent:>2} absent: average {average:.2f}, worst {min(shares):.2f}, line stopped {shares.count(0.0)} of {len(shares)}", flush=True)

    ABSENCE_CURVE_FILE.write_text(
        json.dumps(
            {
                "note": f"Share of the full line's output the optimizer keeps with N people absent, for {SETS} random groups each. Made by scripts/absence_curve.py.",
                "line_fingerprint": line_fingerprint(line),
                "full_line_per_hour": full,
                "kept": kept,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"\nSaved {ABSENCE_CURVE_FILE.name} in {time.perf_counter() - started:.0f} s.")
    print(f"Not proven the best after {TIME_LIMITS[-1]:.0f} s (kept anyway, may be a little low): {unproven}. Never settled (left out): {unsettled}.")


if __name__ == "__main__":
    main()
