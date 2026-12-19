r"""Record the solver's answers to the public demo's questions, for a server too small to solve them quickly.
From the backend folder:

    .venv\Scripts\python scripts\make_plan_cache.py        (or from the root: npm run plans:cache)

Writes app/data/plan_cache.json (the answers) and app/data/plan_cache.meta.json (when, how many, and the
fingerprint of the solver's code they were made with). Run it again after changing optimizer.py,
line_math.py, domain.py, the line file, the style or demo.json: tests/test_small_server.py fails until you do.

It goes through the demo the way a visitor would, through the real API, in a temporary database:
  - Morning plan: the demo's absences, then each other worker absent too, each absent one back,
    and every value of the moves slider. With the demo's absences, and with everyone in: each person
    the plan moves kept in place, with the slider's values too when everyone is in;
  - Order and Safeguards: the forecast with 0, 1 and 2 hours of overtime;
  - This hour: every remaining hour from the sample photo's numbers, three ways: never taking the
    suggested change, always taking it, and taking only the first.
Every time balance_line solves, the answer is saved. A few minutes on a laptop.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # so `app` can be imported when run as a script

TODAY = date.today()


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        recorded = Path(folder) / "plans.json"
        os.environ["LINESATHI_DEMO"] = "1"
        os.environ["LINESATHI_DB"] = str(Path(folder) / "demo.db")
        os.environ["LINESATHI_PLAN_CACHE_RECORD"] = str(recorded)
        os.environ.pop("LINESATHI_PLAN_CACHE", None)  # solve everything: nothing may come from an old cache

        from fastapi.testclient import TestClient

        from app import plan_cache
        from app.data_loader import load_line, load_style
        from app.demo import load_demo, next_hour, sample_hour
        from app.main import app
        from app.sheet_layout import layout_for
        from app.storage import default_store

        client = TestClient(app)
        store = default_store()
        style, line = load_style(), load_line()
        demo = load_demo()
        hours_a_day = len(layout_for(style, line).hours)
        day = TODAY.isoformat()
        started = time.perf_counter()

        def ok(response):
            if response.status_code >= 400:
                raise SystemExit(f"{response.request.method} {response.request.url}: {response.status_code} {response.text[:300]}")
            return response.json() if response.headers.get("content-type", "").startswith("application/json") else None

        def reset():
            ok(client.post(f"/api/demo/reset?day={day}"))
            ok(client.post(f"/api/demo/open?day={day}"))

        def asked(what: str):
            count = len(json.loads(recorded.read_text(encoding="utf-8"))) if recorded.is_file() else 0
            print(f"{time.perf_counter() - started:6.0f} s  {count:4} answers  {what}", flush=True)

        # --- Morning plan ---------------------------------------------------------------------------
        reset()
        today = ok(client.get(f"/api/days/{day}"))
        base_absent, saved_moves = sorted(today["absent"]), today["max_moves"]
        ok(client.get(f"/api/days/{day}/plan"))

        def plan(absent, max_moves, keep=()):
            response = client.post("/api/plan", json={"absent": sorted(absent), "keep": sorted(keep), "max_moves": max_moves, "day": day})
            if response.status_code not in (200, 409):  # 409: no plan for these absences, which the screen says
                ok(response)
            return response.json() if response.status_code == 200 else None

        unlimited = plan(base_absent, None)
        for moves in range(0, len(unlimited["optimized"]["moves"]) + 1):  # every value of the moves slider
            plan(base_absent, moves)
        asked("morning: the demo's absences and the moves slider")
        everyone = [w.id for w in line.workers]
        for absent in [set(base_absent) | {w} for w in everyone if w not in base_absent] + [set(base_absent) - {a} for a in base_absent]:
            for max_moves in {saved_moves, None}:
                plan(absent, max_moves)
        asked("morning: one more absent, or one back")

        everyone_in = plan([], None)
        for moves in range(0, len(everyone_in["optimized"]["moves"]) + 1):
            plan([], moves)
        for absent, shown in ((base_absent, unlimited), (base_absent, ok(client.get(f"/api/days/{day}/plan"))), ([], everyone_in)):
            for move in shown["optimized"]["moves"]:
                plan(absent, None, keep=[move["worker_id"]])
        asked("morning: everyone in, and one person kept in place")

        # --- Order and Safeguards -------------------------------------------------------------------
        for overtime in (0, 1, 2):
            ok(client.get(f"/api/order/forecast?day={day}&overtime={overtime}"))
        ok(client.get(f"/api/safeguards?day={day}"))
        ok(client.get(f"/api/overtime?day={day}"))
        asked("order and safeguards")

        # --- This hour ------------------------------------------------------------------------------
        def work_the_day(take_suggestion) -> None:
            reset()
            taken = 0
            while True:
                analysis = ok(client.get(f"/api/days/{day}/analysis"))
                suggestion = analysis["suggestion"]
                if suggestion and take_suggestion(taken):
                    ok(client.put(f"/api/days/{day}/plans/{suggestion['from_hour']}", json={"plan": suggestion["plan"]}))
                    ok(client.get(f"/api/days/{day}/plan"))
                    taken += 1
                record = store.get_day(line.id, TODAY)
                hour = next_hour(record, hours_a_day)
                if hour is None:
                    break
                counts = sample_hour(style, line, demo, record, hour)
                ok(client.put(f"/api/days/{day}/hours/{hour}", json={"source": "photo", "counts": [c.model_dump(mode="json") for c in counts]}))

        work_the_day(lambda taken: False)
        asked("this hour: never taking the suggestion")
        work_the_day(lambda taken: True)
        asked("this hour: always taking it")
        work_the_day(lambda taken: taken == 0)
        asked("this hour: taking only the first")

        answers = json.loads(recorded.read_text(encoding="utf-8"))
        plan_cache.code_fingerprint.cache_clear()
        out = plan_cache.CACHE_FILE
        out.write_text(json.dumps(answers, sort_keys=True, separators=(",", ":")), encoding="utf-8")
        meta = {
            "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "answers": len(answers),
            "code": plan_cache.code_fingerprint().hex(),
            "seconds": round(time.perf_counter() - started),
        }
        out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        print(f"\n{len(answers)} answers, {out.stat().st_size / 1e6:.1f} MB, in {meta['seconds']} s -> {out}")


if __name__ == "__main__":
    main()
