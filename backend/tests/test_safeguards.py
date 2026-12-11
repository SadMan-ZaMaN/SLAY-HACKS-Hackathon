"""Safeguards: the overtime the line worked, against the Labour Act's limits (see safeguards.py),
and the supervisor's override: keeping a person where they are."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.hour_analysis import analyse_day
from app.line_math import evaluate_plan, list_moves, validate_plan
from app.main import app
from app.optimizer import BalanceSettings, balance_line
from app.quick_fix import supervisor_quick_fix
from app.safeguards import WEEKLY_OVERTIME_LIMIT, YEARLY_OVERTIME_LIMIT, overtime_year
from app.storage import DayNotStarted
from test_hour_analysis import hour_of_work, planned_bottleneck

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


# --- The supervisor's override: keep a person where they are ---

ABSENT = {"W08", "W17", "W32"}  # the morning screen's sample: three people out


def test_a_kept_worker_keeps_their_usual_jobs_and_the_plan_works_around_them():
    style, line = load_style(), load_line()
    free = balance_line(style, line, ABSENT)
    first = free.moves[0].worker_id

    kept = balance_line(style, line, ABSENT, settings=BalanceSettings(keep=[first]))
    assert first not in {m.worker_id for m in kept.moves}
    assert set(kept.plan.allocations[first]) == set(line.standard_plan.allocations[first])
    assert validate_plan(style, line, kept.plan) == []
    assert kept.metrics.output_per_hour <= free.metrics.output_per_hour / 0.99 + 0.01  # never better than free, beyond the 1% tolerance


def test_keeping_everyone_who_could_cover_stops_the_line_and_the_plan_says_so():
    # On the sample morning, only the 7 people the plan moves can cover the absent people's jobs.
    style, line = load_style(), load_line()
    movers = [m.worker_id for m in balance_line(style, line, ABSENT).moves]
    kept = balance_line(style, line, ABSENT, settings=BalanceSettings(keep=movers))
    assert not set(movers) & {m.worker_id for m in kept.moves}
    assert kept.metrics.output_per_hour == 0  # the screen asks to let someone move; Start the day refuses it


def test_keeping_someone_absent_changes_nothing():
    style, line = load_style(), load_line()
    assert balance_line(style, line, ABSENT, settings=BalanceSettings(keep=["W08"])).plan.allocations.get("W08") is None


def test_the_quick_fix_never_picks_a_kept_worker():
    style, line = load_style(), load_line()
    movers = [m.worker_id for m in list_moves(line, line.standard_plan, supervisor_quick_fix(style, line, ABSENT), ABSENT)]
    again = supervisor_quick_fix(style, line, ABSENT, keep=frozenset(movers[:1]))
    assert movers[0] not in [m.worker_id for m in list_moves(line, line.standard_plan, again, ABSENT)]


def test_the_hourly_suggestion_never_moves_a_kept_worker(store):
    style, line = load_style(), load_line()
    usual = evaluate_plan(style, line, line.standard_plan)
    slow_hour = hour_of_work(slow={planned_bottleneck(): 0.7})

    store.start_day(line.id, date(2026, 12, 9), [], None, line.standard_plan, usual)
    free = analyse_day(style, line, store.save_hour(line.id, date(2026, 12, 9), 0, "typed", slow_hour)).suggestion
    assert free is not None
    mover = free.move.worker_id

    store.start_day(line.id, date(2026, 12, 10), [], None, line.standard_plan, usual, kept=[mover])
    kept = analyse_day(style, line, store.save_hour(line.id, date(2026, 12, 10), 0, "typed", slow_hour)).suggestion
    assert kept is None or kept.move.worker_id != mover


def test_api_plan_keeps_a_worker_and_says_what_it_costs():
    free = client.post("/api/plan", json={"absent": sorted(ABSENT)}).json()
    assert (free["kept"], free["if_nobody_kept"]) == ([], None)
    first = free["optimized"]["moves"][0]["worker_id"]

    kept = client.post("/api/plan", json={"absent": sorted(ABSENT), "keep": [first]}).json()
    assert kept["kept"] == [first]
    assert first not in [m["worker_id"] for m in kept["optimized"]["moves"]]
    cost = kept["if_nobody_kept"]
    assert cost["output_per_hour"] == pytest.approx(free["optimized"]["metrics"]["output_per_hour"], rel=0.02)
    assert cost["moves"] == len(free["optimized"]["moves"])


def test_api_a_started_day_records_who_was_kept():
    first = client.post("/api/plan", json={"absent": sorted(ABSENT)}).json()["optimized"]["moves"][0]["worker_id"]
    plan = client.post("/api/plan", json={"absent": sorted(ABSENT), "keep": [first]}).json()["optimized"]["plan"]
    started = client.put("/api/days/2026-12-14", json={"absent": sorted(ABSENT), "kept": [first], "plan": plan})
    assert started.status_code == 200
    assert started.json()["kept"] == [first]
    assert client.get("/api/days/2026-12-14/plan").json()["kept"] == [first]


def test_api_refuses_a_plan_that_moves_a_kept_worker():
    free = client.post("/api/plan", json={"absent": sorted(ABSENT)}).json()["optimized"]
    first = free["moves"][0]["worker_id"]
    response = client.put("/api/days/2026-12-14", json={"absent": sorted(ABSENT), "kept": [first], "plan": free["plan"]})
    assert response.status_code == 422
    assert "kept in place" in response.json()["detail"]


def test_api_refuses_someone_both_absent_and_kept():
    plan = load_line().standard_plan.model_dump(mode="json")
    plan["allocations"].pop("W08")
    response = client.put("/api/days/2026-12-14", json={"absent": ["W08"], "kept": ["W08"], "plan": plan})
    assert response.status_code == 422
    assert "absent and kept" in response.json()["detail"]


def test_api_a_change_during_the_day_cant_move_a_kept_worker():
    line = load_line()
    client.put("/api/days/2026-12-14", json={"absent": [], "kept": ["W01"], "plan": plan_json()})
    plan = plan_json()
    usual = set(line.standard_plan.allocations["W01"])
    other = next(op for w, jobs in line.standard_plan.allocations.items() for op in jobs if op not in usual)
    plan["allocations"]["W01"] = {str(other): 1.0}
    response = client.put("/api/days/2026-12-14/plans/1", json={"plan": plan})
    assert response.status_code == 422
    assert "kept in place" in response.json()["detail"]
