r"""Make answer keys for testing the sheet reader on real handwriting. From the backend folder:

    .venv\Scripts\python scripts\make_test_sheets.py      (or, from the root: npm run sheets:keys)

Writes to sheet-photos/keys/ at the project root:
    blank.pdf          the hourly sheet to write on (print one per key)
    A.pdf ... D.pdf    answer keys: the numbers to copy, already in their boxes
    A.json ... D.json  the same numbers, for scripts/evaluate_photos.py

The numbers are random but realistic (mostly 100-199 pieces an hour, some two-digit,
a few single digits) and the same every time the script runs.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # so `app` can be imported when run as a script

from app.data_loader import load_line, load_style  # noqa: E402
from app.sheet_layout import layout_for
from app.sheet_pdf import build_answer_key_pdf, build_sheet_pdf

OUT = Path(__file__).resolve().parents[2] / "sheet-photos" / "keys"
KEYS = {"A": [0, 1, 2], "B": [3, 4, 5], "C": [5, 6, 7], "D": [0, 1, 2]}  # which hour columns each key fills


def counts(rows: int, hours: list[int], seed: int) -> dict[tuple[int, int], int]:
    rng = random.Random(seed)
    values = {}
    for r in range(rows):
        for h in hours:
            kind = rng.random()
            values[(r, h)] = rng.randint(100, 199) if kind < 0.65 else rng.randint(10, 99) if kind < 0.95 else rng.randint(0, 9)
    return values


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    style, line = load_style(), load_line()
    layout = layout_for(style, line)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "blank.pdf").write_bytes(build_sheet_pdf(style, line, line.standard_plan, date.today()))
    for seed, (name, hours) in enumerate(KEYS.items(), start=1):
        values = counts(len(layout.rows), hours, seed)
        (OUT / f"{name}.pdf").write_bytes(build_answer_key_pdf(style, line, line.standard_plan, name, values))
        key = {
            "key": name,
            "layout_version": layout.version,
            "style_id": style.id,
            "hours": hours,
            "cells": [
                {"operation_id": layout.rows[r].operation_id, "hour": h, "value": v} for (r, h), v in sorted(values.items())
            ],
        }
        (OUT / f"{name}.json").write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8")
        print(f"key {name}: {len(values)} numbers in {', '.join(layout.hours[h].label for h in hours)}")
    print(f"written to {OUT}")


if __name__ == "__main__":
    main()
