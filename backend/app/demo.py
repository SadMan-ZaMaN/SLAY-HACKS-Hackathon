"""The demo: a ready-made working day, so a visitor sees the app's value in seconds.

The public link runs in demo mode (LINESATHI_DEMO=1, its own database, backend/demo.db).
Opening it on a new day builds the demo for that day:

- 12 working days already counted, hour by hour, on a pretend line whose real speeds
  differ from the line file's, the way real ones do. So the speeds, the line's habits
  and the forecast have something to learn from. Some days had an accepted change,
  some overtime, one a power cut.
- Today: three people absent (the morning plan's sample), the morning plan saved, and
  two hours counted. One worker is having a slow day, so This hour has a change waiting.
- An order, PO 4471, due in two weeks of working days: on time only some of the time
  without overtime, which is when the forecast and its what-ifs matter.

Everything comes from app/data/demo.json, made by scripts/make_demo.py, where days are
counted in working days before today. Building the demo replays it into the store
through the same steps the screens use, with each day's promise worked out from the
speeds learned before it, so the demo is what the app would have saved.
"""

from __future__ import annotations

import threading
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from app.data_loader import load_line, load_style
from app.domain import LinePlan
from app.line_math import evaluate_plan
from app.sheet_layout import FIRST_HOUR, LUNCH_AFTER
from app.skill_learning import learn
from app.storage import StepCount, Store
from app.work_calendar import previous_working_day, working_days

DEMO_FILE = Path(__file__).parent / "data" / "demo.json"
FACTORY_TIME = timezone(timedelta(hours=6), "Asia/Dhaka")  # Bangladesh has no daylight saving


class DemoHour(BaseModel):
    pieces: list[int] = Field(description="Pieces each step made, in the style's step order.")
    read_as: dict[int, int] = Field(default_factory=dict, description="Steps the reader misread and the supervisor fixed: step id -> what it read.")
    unusual: bool = False


class DemoChange(BaseModel):
    from_hour: int
    plan: LinePlan


class DemoDay(BaseModel):
    working_days_ago: int = Field(ge=0, description="0 is today.")
    absent: list[str]
    plan: LinePlan = Field(description="The morning plan.")
    changes: list[DemoChange] = Field(default_factory=list, description="Accepted changes, each from an hour not yet counted.")
    hours: list[DemoHour]
    overtime_hours: int = 0
    overtime_finished: int = 0


class DemoOrder(BaseModel):
    reference: str
    quantity: int
    started_working_days_ago: int = Field(description="Its first day: finished shirts count from this working day on.")
    ships_in_working_days: int = Field(description="The ship date: this many working days after today.")


class Demo(BaseModel):
    made_on: date = Field(description="The 'today' scripts/make_demo.py made it for. It's rebuilt for any other day.")
    days: list[DemoDay] = Field(description="Oldest first; today last.")
    order: DemoOrder


def load_demo(path: Path = DEMO_FILE) -> Demo:
    return Demo.model_validate_json(path.read_text(encoding="utf-8"))


def working_days_before(today: date, count: int) -> dict[int, date]:
    """{0: today, 1: the working day before, 2: the one before that, ...}"""
    days, day = {0: today}, today
    for ago in range(1, count + 1):
        day = previous_working_day(day)
        days[ago] = day
    return days


def ship_date(today: date, working_days_after: int) -> date:
    """The `working_days_after`-th working day after today."""
    return working_days(today + timedelta(days=1), working_days_after)[-1]


def hour_ended(day: date, hour: int) -> datetime:
    """When an hour's numbers are saved: 5 minutes after it ends (hour 0, 8–9, is saved at 9:05)."""
    end = FIRST_HOUR + hour + 1 + (1 if hour >= LUNCH_AFTER else 0)  # lunch, 1 to 2, comes after the fifth hour
    return datetime.combine(day, time(end, 5), FACTORY_TIME)


_building = threading.Lock()  # one build at a time: a reset and an open can't interleave their writes
_opening = threading.Lock()


def build_demo(store: Store, today: date, demo: Demo | None = None) -> None:
    """Forgets everything saved for the line and builds the demo with `today` as today."""
    demo = demo or load_demo()
    style, line = load_style(), load_line()
    order_ids = [op.id for op in style.operations]
    dates = working_days_before(today, max(d.working_days_ago for d in demo.days) + demo.order.started_working_days_ago)

    with _building:
        store.clear_line(line.id)
        for d in demo.days:
            day = dates[d.working_days_ago]
            # The promise at the speeds learned before this day, the same speeds the screens plan with.
            speeds = learn(style, line, store.all_days(line.id), before=day).line
            store.start_day(
                line.id, day, sorted(d.absent), None, d.plan, evaluate_plan(style, speeds, d.plan),
                at=datetime.combine(day, time(7, 50), FACTORY_TIME),
            )  # fmt: skip
            changes = {c.from_hour: c.plan for c in d.changes}
            for hour, h in enumerate(d.hours):
                if hour in changes:
                    store.change_plan(
                        line.id, day, hour, changes[hour], evaluate_plan(style, speeds, changes[hour]),
                        at=hour_ended(day, hour - 1) + timedelta(minutes=3),
                    )  # fmt: skip
                counts = [
                    StepCount(operation_id=op, pieces=pieces, read_as=h.read_as.get(op, pieces))
                    for op, pieces in zip(order_ids, h.pieces, strict=True)
                ]
                store.save_hour(line.id, day, hour, "photo", counts, h.unusual, at=hour_ended(day, hour))
            if d.overtime_hours:
                store.save_overtime(line.id, day, d.overtime_hours, d.overtime_finished)

        o = demo.order
        store.set_order(line.id, o.reference, o.quantity, ship_date(today, o.ships_in_working_days), dates[o.started_working_days_ago])
        store.mark_demo(line.id, today)


def open_demo(store: Store, today: date) -> bool:
    """Builds the demo for `today` unless it already is. True if it was built now.

    Two phones opening it at once: the second waits for the first, then finds it built."""
    line_id = load_line().id
    if store.demo_day(line_id) == today:
        return False
    with _opening:
        if store.demo_day(line_id) == today:
            return False
        build_demo(store, today)
        return True
