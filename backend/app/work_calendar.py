"""Which days and hours the line works, and by when sewing must finish for an order to ship.

The line works every day except Friday (the weekly day off in Bangladesh's garment
factories) and the public holidays in data/holidays.json.

Sewing isn't the last job: finished shirts are checked, ironed, folded and packed
before they ship. So sewing must finish PACKING_DAYS working days before the ship
date:

    ship Thursday 24 Dec  ->  packing Tue 22 and Wed 23  ->  sewing done by Monday 21 Dec

Overtime follows the Bangladesh Labour Act, 2006: 8 working hours a day, up to 10
with overtime (sections 100 and 108); 48 hours a week, at most 60 with overtime,
and no more than 56 a week on average over a year (section 102). With one day off a
week, 2 hours of overtime every working day is exactly 60 hours. The government can
suspend these limits for a sector for up to six months at a time (it was reported
for export garment factories in 2026); the app always keeps to the normal limits.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

WEEKLY_DAY_OFF = 4  # Friday (Monday is 0)
PACKING_DAYS = 2  # working days to finish and pack after the last shirt is sewn
MAX_OVERTIME_HOURS = 2  # a day, on top of the 8 regular hours (Labour Act s.100, s.108)
YEARLY_AVERAGE_WEEK_HOURS = 56  # over a year, regular plus overtime (Labour Act s.102)
HOLIDAYS_FILE = Path(__file__).parent / "data" / "holidays.json"


@lru_cache
def holidays() -> dict[date, str]:
    """Public holidays the line doesn't work: date -> name."""
    data = json.loads(HOLIDAYS_FILE.read_text(encoding="utf-8"))
    return {date.fromisoformat(h["date"]): h["name"] for h in data["holidays"]}


def is_working_day(day: date) -> bool:
    return day.weekday() != WEEKLY_DAY_OFF and day not in holidays()


def working_days(start: date, count: int) -> list[date]:
    """The next `count` working days, starting with `start` if it is one."""
    days: list[date] = []
    day = start
    while len(days) < count:
        if is_working_day(day):
            days.append(day)
        day += timedelta(days=1)
    return days


def next_working_day(day: date) -> date:
    day += timedelta(days=1)
    while not is_working_day(day):
        day += timedelta(days=1)
    return day


def previous_working_day(day: date) -> date:
    day -= timedelta(days=1)
    while not is_working_day(day):
        day -= timedelta(days=1)
    return day


def sew_by(ship_date: date) -> date:
    """The last day sewing can finish and still leave PACKING_DAYS working days to pack before shipping."""
    day = ship_date
    for _ in range(PACKING_DAYS + 1):
        day = previous_working_day(day)
    return day


def earliest_ship_date(sewing_done: date) -> date:
    """The first day an order can ship if sewing finishes on `sewing_done`: the reverse of sew_by()."""
    day = sewing_done
    for _ in range(PACKING_DAYS + 1):
        day = next_working_day(day)
    return day
