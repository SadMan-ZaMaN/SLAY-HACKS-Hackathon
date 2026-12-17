r"""Benchmark: the usual seating vs the supervisor's quick fix vs LineSathi, over random mornings.
From the backend folder:

    .venv\Scripts\python scripts\benchmark.py        (or from the root: npm run benchmark; about 3 minutes)

Each morning, every one of the 43 workers is absent with a 6% chance, the rate the forecast assumes
(app/forecast.py, ABSENCE_GUESS: factory studies in Bangladesh report about 4-9%). Then, on the sample
polo line (app/data/line_a.json, speeds from the line file):
    usual       the standard seating with the absent people's seats simply empty
    quick fix   the supervisor's rule of thumb (app/quick_fix.py): each absent person's jobs go to
                someone already nearby who can be spared
    LineSathi   balance_line() with the app's own settings, as the Morning screen asks it

Writes results/benchmark.json (every morning) and results/benchmark.md (the summary for the README) at the
project root. The mornings are the same on every run (SEED); the optimizer searches on 8 threads with a
time limit, so a rerun on another computer can differ slightly where several plans tie.
"""

from __future__ import annotations

import json
import os
import random
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # so `app` can be imported when run as a script

from app.data_loader import load_line, load_style  # noqa: E402
from app.forecast import ABSENCE_GUESS  # noqa: E402
from app.line_math import evaluate_plan, list_moves, without_workers  # noqa: E402
from app.optimizer import NoFeasiblePlan, balance_line  # noqa: E402
from app.quick_fix import supervisor_quick_fix  # noqa: E402

MORNINGS = 50
SEED = 2026
OUT = BACKEND.parent / "results"


def morning(style, line, absent: set[str]) -> dict:
    usual = evaluate_plan(style, line, without_workers(line.standard_plan, absent)).output_per_hour
    quick_plan = supervisor_quick_fix(style, line, absent)
    quick = evaluate_plan(style, line, quick_plan).output_per_hour
    row = {
        "absent": sorted(absent),
        "usual": round(usual, 2),
        "quick_fix": round(quick, 2),
        "quick_fix_moves": len(list_moves(line, line.standard_plan, quick_plan, absent)),
    }
    started = time.perf_counter()
    try:
        result = balance_line(style, line, absent)
        row |= {
            "linesathi": round(result.metrics.output_per_hour, 2),
            "linesathi_moves": len(result.moves),
            "proven_best": result.status == "optimal",
        }
    except NoFeasiblePlan as error:  # nobody present can do some step: no plan can run the line
        row |= {"linesathi": 0.0, "linesathi_moves": 0, "proven_best": True, "no_plan": str(error)}
    row["seconds"] = round(time.perf_counter() - started, 2)
    return row


def summary(rows: list[dict], full_line: float) -> str:
    def column(key):
        return [r[key] for r in rows]

    def stops(key):
        return sum(1 for r in rows if r[key] == 0)

    usual, quick, ours = column("usual"), column("quick_fix"), column("linesathi")
    gains = [o - q for o, q in zip(ours, quick)]
    absent_counts = [len(r["absent"]) for r in rows]
    lines = [
        f"*{len(rows)} random mornings on the sample 43-person polo line; each worker absent with a {ABSENCE_GUESS:.0%} chance "
        f"({min(absent_counts)}–{max(absent_counts)} absent, median {statistics.median(absent_counts):g}). "
        f"Made by `npm run benchmark` on {date.today().isoformat()}.*",
        "",
        "| Shirts an hour | Usual seating | Supervisor's quick fix | LineSathi |",
        "|---|---|---|---|",
        f"| Median | {statistics.median(usual):.1f} | {statistics.median(quick):.1f} | **{statistics.median(ours):.1f}** |",
        f"| Mean | {statistics.mean(usual):.1f} | {statistics.mean(quick):.1f} | **{statistics.mean(ours):.1f}** |",
        f"| Worst morning | {min(usual):.1f} | {min(quick):.1f} | **{min(ours):.1f}** |",
        f"| Mornings the line stops (0 an hour) | {stops('usual')} of {len(rows)} | {stops('quick_fix')} of {len(rows)} | **{stops('linesathi')} of {len(rows)}** |",
        f"| Median people moved | 0 | {statistics.median(column('quick_fix_moves')):g} | {statistics.median(column('linesathi_moves')):g} |",
        "",
        f"- LineSathi made more than the quick fix on {sum(1 for g in gains if g > 0.005)} of {len(rows)} mornings, "
        f"the same on {sum(1 for g in gains if abs(g) <= 0.005)}, and less on {sum(1 for g in gains if g < -0.005)}; "
        f"median gain {statistics.median(gains):+.1f} shirts an hour.",
        f"- For comparison, the full line with everyone present and the usual seating makes {full_line:.1f} an hour.",
        f"- The solver settled all three of its rounds (the most shirts, then the fewest moves, then the most shirts with those moves) "
        f"within its time limit on {sum(1 for r in rows if r['proven_best'])} of {len(rows)} mornings; on the rest it gives the best plan it found in time. "
        f"It took a median {statistics.median(column('seconds')):.1f} s (longest {max(column('seconds')):.1f} s) on {os.cpu_count()} processor threads.",
    ]
    for n, r in enumerate(rows, start=1):
        if "no_plan" in r:
            lines.append(f"- Morning {n} ({len(r['absent'])} absent) can't run with any seating: {r['no_plan'].lower().replace('nobody present is trained for: ', 'nobody present is trained for ')}.")
    return "\n".join(lines) + "\n"


def main(mornings: int = MORNINGS, out: Path = OUT) -> list[dict]:
    style, line = load_style(), load_line()
    rng = random.Random(SEED)
    rows = []
    for n in range(mornings):
        absent = {w.id for w in line.workers if rng.random() < ABSENCE_GUESS}
        rows.append(morning(style, line, absent))
        r = rows[-1]
        print(f"{n + 1:3}  {len(absent)} absent  usual {r['usual']:6.1f}  quick fix {r['quick_fix']:6.1f}  LineSathi {r['linesathi']:6.1f}  ({r['seconds']} s)", flush=True)
    full_line = evaluate_plan(style, line, line.standard_plan).output_per_hour
    out.mkdir(exist_ok=True)
    meta = {"made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mornings": mornings, "seed": SEED, "absence_rate": ABSENCE_GUESS}
    (out / "benchmark.json").write_text(json.dumps({"about": meta, "mornings": rows}, indent=1) + "\n", encoding="utf-8")
    text = summary(rows, full_line)
    (out / "benchmark.md").write_text("# Benchmark\n\n" + text, encoding="utf-8")
    print("\n" + text)
    return rows


if __name__ == "__main__":
    main()
