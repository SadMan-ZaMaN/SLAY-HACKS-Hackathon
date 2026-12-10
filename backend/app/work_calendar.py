"""Which days the line works, and by when sewing must finish for an order to ship.

The line works every day except Friday (the weekly day off in Bangladesh's garment
factories) and the public holidays in data/holidays.json.

Sewing isn't the last job: finished shirts are checked, ironed, folded and packed
before they ship. So sewing must finish PACKING_DAYS working days before the ship
date:

    ship Thursday 24 Dec  ->  packing Tue 22 and Wed 23  ->  sewing done by Monday 21 Dec
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

WEEKLY_DAY_OFF = 4  # Friday (Monday is 0)
PACKING_DAYS = 2  # working days to finish and pack after the last shirt is sewn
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
