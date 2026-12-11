"""Safeguards: limits the app keeps to, whatever an order needs.

Overtime, from the Bangladesh Labour Act, 2006:

    a day    at most 2 hours on top of the 8 regular hours        (s.100, s.108)
    a week   at most 60 hours in all: 12 hours of overtime         (s.102)
    a year   56 hours a week on average: 8 of overtime a week,     (s.102)
             416 hours in 52 weeks

The forecast never plans more than 2 hours a day (work_calendar.MAX_OVERTIME_HOURS),
and with Friday off that keeps every week within 12. The yearly limit doesn't follow:
2 hours every working day for a year would be over 600. So the supervisor saves the
overtime actually worked each day, and this module adds it up.

Two cautious choices:
- "In any year" is counted as the 52 weeks up to today, not the calendar year, so a
  busy December and a busy January can't hide in two different years.
- Overtime is saved for the whole line. Each worker is counted as having worked all of
  it, though someone absent that day didn't: the count can only be too high, never too low.
"""

from __future__ import annotations

from datetime import date, timedelta

from pydantic import BaseModel, Field

from app.storage import DayRecord
from app.work_calendar import MAX_OVERTIME_HOURS, YEARLY_AVERAGE_WEEK_HOURS

REGULAR_WEEK_HOURS = 48  # 8 hours on each of 6 days (Labour Act s.100, s.102)
MAX_WEEK_HOURS = 60  # regular plus overtime (s.102)
WEEKLY_OVERTIME_LIMIT = MAX_WEEK_HOURS - REGULAR_WEEK_HOURS  # 12
YEAR_WEEKS = 52
YEARLY_OVERTIME_LIMIT = (YEARLY_AVERAGE_WEEK_HOURS - REGULAR_WEEK_HOURS) * YEAR_WEEKS  # 416
MAX_RECORDED_OVERTIME = 6  # more than a 14-hour day is a typing mistake


class OvertimeYear(BaseModel):
    """The overtime each worker on the line has worked, against the law's limits."""

    day: date = Field(description="Counted up to and including this day.")
    used_this_year: int = Field(description="Overtime hours each worker worked in the 52 weeks up to `day`.")
    left_this_year: int = Field(description="Hours left before the yearly limit. 0 if it's used up or passed.")
    used_this_week: int = Field(description="Overtime hours each worker worked in the 7 days up to `day`.")
    yearly_limit: int = YEARLY_OVERTIME_LIMIT
    weekly_limit: int = WEEKLY_OVERTIME_LIMIT
    daily_limit: int = MAX_OVERTIME_HOURS
    days_over_daily_limit: list[date] = Field(description="Days in the 52 weeks with more overtime than the daily limit, oldest first.")


def overtime_year(days: list[DayRecord], day: date) -> OvertimeYear:
    """Adds up the overtime saved for the 52 weeks and the 7 days up to `day`."""
    year = [d for d in days if day - timedelta(weeks=YEAR_WEEKS) < d.day <= day]
    used = sum(d.overtime_hours for d in year)
    return OvertimeYear(
        day=day,
        used_this_year=used,
        left_this_year=max(0, YEARLY_OVERTIME_LIMIT - used),
        used_this_week=sum(d.overtime_hours for d in year if day - timedelta(weeks=1) < d.day),
        days_over_daily_limit=sorted(d.day for d in year if d.overtime_hours > MAX_OVERTIME_HOURS),
    )
