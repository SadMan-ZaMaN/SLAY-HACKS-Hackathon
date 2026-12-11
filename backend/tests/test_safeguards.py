"""Safeguards: the overtime the line worked, against the Labour Act's limits (see safeguards.py)."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.line_math import evaluate_plan
from app.main import app
from app.safeguards import WEEKLY_OVERTIME_LIMIT, YEARLY_OVERTIME_LIMIT, overtime_year
from app.storage import DayNotStarted

client = TestClient(app)
TODAY = date(2026, 12, 14)  # a Monday


def started(store, day: date, overtime: int = 0, finished: int = 0):
    """A started day on the usual seating, with this much overtime saved."""
    style, line = load_style(), load_line()
    store.start_day(line.id, day, [], None, line.standard_plan, evaluate_plan(style, line, line.standard_plan))
    if overtime:
        store.save_overtime(line.id, day, overtime, finished)
    return store.get_day(line.id, day)


# --- Adding it up ---


def test_the_limits_come_from_the_labour_act():
    assert WEEKLY_OVERTIME_LIMIT == 12  # 60 hours a week at most, 48 of them regular
    assert YEARLY_OVERTIME_LIMIT == 416  # 56 a week on average over 52 weeks: 8 of overtime a week


def test_the_year_is_the_52_weeks_up_to_today(store):
    days = [
        started(store, TODAY - timedelta(weeks=52), overtime=2, finished=200),  # exactly 52 weeks ago: outside
        started(store, TODAY - timedelta(weeks=52) + timedelta(days=1), overtime=2, finished=200),  # the first day inside
        started(store, TODAY - timedelta(days=7), overtime=2, finished=200),  # last Monday: this year, not this week
        started(store, TODAY - timedelta(days=1), overtime=1, finished=100),
        started(store, TODAY, overtime=2, finished=200),
        started(store, TODAY + timedelta(days=1), overtime=2, finished=200),  # tomorrow hasn't happened
    ]
    year = overtime_year(days, TODAY)
    assert (year.used_this_year, year.left_this_year, year.used_this_week) == (7, 416 - 7, 3)
    assert year.days_over_daily_limit == []


def test_overtime_past_the_limits_is_counted_and_listed_not_hidden(store):
    days = [started(store, TODAY - timedelta(days=d), overtime=4, finished=300) for d in (1, 2, 3, 5)]
    year = overtime_year(days, TODAY)
    assert year.used_this_week == 16 > year.weekly_limit
    assert year.days_over_daily_limit == sorted(TODAY - timedelta(days=d) for d in (1, 2, 3, 5))


def test_the_hours_left_never_go_below_zero(store):
    day = started(store, TODAY, overtime=2)
    year = overtime_year([day.model_copy(update={"day": TODAY - timedelta(days=i)}) for i in range(220)], TODAY)
    assert year.used_this_year == 440 > YEARLY_OVERTIME_LIMIT
    assert year.left_this_year == 0


# --- Saving it ---


def test_saving_overtime_again_replaces_it(store):
    started(store, TODAY)
    store.save_overtime("line-a", TODAY, 2, 250)
    day = store.save_overtime("line-a", TODAY, 1, 120)
    assert (day.overtime_hours, day.overtime_finished) == (1, 120)


def test_overtime_needs_a_started_day(store):
    with pytest.raises(DayNotStarted):
        store.save_overtime("line-a", TODAY, 2, 250)


def test_a_day_with_no_overtime_saved_has_none(store):
    day = started(store, TODAY)
    assert (day.overtime_hours, day.overtime_finished) == (0, 0)


# --- Through the API ---


def plan_json():
    return load_line().standard_plan.model_dump(mode="json")


def test_api_save_overtime_then_read_the_year():
    client.put("/api/days/2026-12-14", json={"absent": [], "plan": plan_json()})
    saved = client.put("/api/days/2026-12-14/overtime", json={"hours": 2, "finished": 260})
    assert saved.status_code == 200
    assert (saved.json()["overtime_hours"], saved.json()["overtime_finished"]) == (2, 260)

    year = client.get("/api/overtime", params={"day": "2026-12-14"}).json()
    assert (year["used_this_year"], year["left_this_year"], year["used_this_week"]) == (2, 414, 2)
    assert (year["yearly_limit"], year["weekly_limit"], year["daily_limit"]) == (416, 12, 2)


def test_api_saves_overtime_past_the_daily_limit_and_shows_it():
    """A record says what happened. Refusing an illegal day would only hide it."""
    client.put("/api/days/2026-12-14", json={"absent": [], "plan": plan_json()})
    assert client.put("/api/days/2026-12-14/overtime", json={"hours": 3, "finished": 390}).status_code == 200
    year = client.get("/api/overtime", params={"day": "2026-12-14"}).json()
    assert year["days_over_daily_limit"] == ["2026-12-14"]


@pytest.mark.parametrize(
    "body",
    [
        {"hours": 7, "finished": 900},  # more than a 14-hour day: a typing mistake
        {"hours": -1, "finished": 0},
        {"hours": 2, "finished": -5},
        {"hours": 0, "finished": 120},  # shirts in overtime that wasn't worked
        {"hours": 2},
    ],
)
def test_api_refuses_overtime_that_cant_be_right(body):
    client.put("/api/days/2026-12-14", json={"absent": [], "plan": plan_json()})
    assert client.put("/api/days/2026-12-14/overtime", json=body).status_code == 422


def test_api_overtime_before_the_day_is_started_is_a_conflict():
    assert client.put("/api/days/2026-12-14/overtime", json={"hours": 2, "finished": 260}).status_code == 409
