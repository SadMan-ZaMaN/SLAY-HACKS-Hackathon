"""Safeguards: the overtime the line worked, against the Labour Act's limits (see safeguards.py);
the supervisor's override: keeping a person where they are; targets within what the line can
make; and nobody ranked."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.data_loader import load_line, load_style
from app.domain import Line, LinePlan
from app.calibration import load_calibration
from app.forecast import check_order, forecast, most_per_day
from app.hour_analysis import analyse_day
from app.line_math import evaluate_plan, list_moves, validate_plan
from app.main import app
from app.optimizer import BalanceSettings, balance_line
from app.quick_fix import supervisor_quick_fix
from app.safeguards import SPEED_FIELDS, WEEKLY_OVERTIME_LIMIT, YEARLY_OVERTIME_LIMIT, answer_fields, api_check, overtime_year
from app.storage import DayNotStarted
from test_forecast import certain_world, guesses_only, order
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


# --- Targets within what the line can make ---


def test_every_hourly_target_is_what_a_plan_can_make():
    """The screens send plans, never targets: the server works out what each plan makes, so a target
    can't be typed in or inflated. A number sent along with the plan is ignored."""
    style, line = load_style(), load_line()
    morning = client.post("/api/plan", json={"absent": sorted(ABSENT)}).json()["optimized"]["plan"]
    started = client.put("/api/days/2026-12-14", json={"absent": sorted(ABSENT), "plan": morning, "metrics": {"output_per_hour": 999}})
    assert started.status_code == 200
    counts = [c.model_dump() for c in hour_of_work()]
    for hour in (0, 1):
        client.put(f"/api/days/2026-12-14/hours/{hour}", json={"source": "typed", "counts": counts})
    later = supervisor_quick_fix(style, line, ABSENT).model_dump(mode="json")
    assert client.put("/api/days/2026-12-14/plans/2", json={"plan": later, "target": 999}).status_code == 200
    client.put("/api/days/2026-12-14/hours/2", json={"source": "typed", "counts": counts})

    analysis = client.get("/api/days/2026-12-14/analysis").json()
    can_make = [evaluate_plan(style, line, LinePlan.model_validate(p)).output_per_hour for p in (morning, morning, later)]
    assert [h["target"] for h in analysis["hours"]] == pytest.approx(can_make, abs=0.05)
    assert analysis["target_so_far"] == pytest.approx(sum(can_make), abs=0.2)


def test_the_most_a_day_is_the_best_plan_every_hour_with_the_legal_overtime():
    # 100 an hour: 8 regular hours, then 85 and 42 in the two overtime hours.
    f = forecast(load_style(), order(4000, date(2026, 12, 24)), [], TODAY, certain_world())
    assert (f.most_overtime, f.most_per_day) == (2, 927.0)


def test_the_most_a_day_only_counts_overtime_the_year_can_take(store):
    one_day = started(store, date(2026, 12, 12), overtime=2)
    year = [one_day.model_copy(update={"day": TODAY - timedelta(days=i)}) for i in range(1, 206)]  # 410 hours: 6 left
    f = forecast(load_style(), order(7000, date(2026, 12, 24)), year, TODAY, guesses_only())
    allowed = [w.overtime_hours for w in f.what_ifs if w.within_yearly_limit]
    assert f.most_overtime == max(allowed) < 2
    assert f.most_per_day == pytest.approx(most_per_day(f.assumptions, f.most_overtime), abs=0.1)


def test_needing_more_than_the_line_can_make_means_beating_the_plan_every_day():
    # Where the line makes exactly its plan, an order needing more than the most a day never makes it.
    certain = forecast(load_style(), order(7000, date(2026, 12, 24)), [], TODAY, certain_world(), overtime=2)
    assert certain.needed_per_day > certain.most_per_day
    assert certain.chance_on_time == 0.0

    # On the real line only futures that beat their own plan, day after day, make it: almost none.
    a = guesses_only()
    beyond = forecast(load_style(), order(9000, date(2026, 12, 24)), [], TODAY, a, overtime=2)
    assert beyond.needed_per_day > beyond.most_per_day
    assert beyond.chance_on_time < 0.01
    check = check_order(load_style(), None, [], TODAY, a, 9000, date(2026, 12, 24), overtime=2)
    assert check.needed_per_day > check.most_per_day and check.chance_on_time < 0.01

    within = forecast(load_style(), order(6000, date(2026, 12, 24)), [], TODAY, a)
    assert within.needed_per_day <= within.most_per_day


# --- Nobody ranked ---


def test_no_answer_from_the_api_carries_anyones_speed():
    """Speeds stay on the server, inside the plans. Every answer is per step or per plan, never a
    person's speed, so no screen can show, sort or compare people by one."""
    fields = answer_fields(app.openapi())
    assert {"workers", "capacities", "worker_ids"} <= fields  # the walk reached the answers
    assert not fields & SPEED_FIELDS
    workers = client.get("/api/line").json()["line"]["workers"]
    assert len(workers) == 43
    assert all(set(w) == {"id", "name", "role"} for w in workers)


def test_the_speed_check_catches_a_leak():
    """The check the safeguards screen runs finds a speed field when there is one: here, the old /api/line answer."""

    class OldLineOverview(BaseModel):
        line: Line

    schema = OldLineOverview.model_json_schema(ref_template="#/components/schemas/{model}")
    spec = {
        "paths": {"/api/line": {"get": {"responses": {"200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Old"}}}}}}}},
        "components": {"schemas": {**schema.pop("$defs"), "Old": schema}},
    }
    assert api_check(spec).speed_fields == ["skills"]


FRONTEND = Path(__file__).parents[2] / "frontend" / "src"
RANKING = re.compile(
    r"\b(rank(s|ed|ing)?|leaderboard|top performers?|best workers?|worst|(slow|fast)(est)? (worker|person|people)|lazy|underperform\w*)\b",
    re.IGNORECASE,
)


STATES_THE_RULE = {"pages/Safeguards.tsx"}  # the safeguards screen names the rule ("Nobody ranked"); it shows no people's numbers


def test_no_screen_ranks_people():
    """A tripwire for the wording rule: the screens talk about steps ("the slowest step"), never about
    people. Comments may discuss the rule, and so may the screen that states it; other text may not break it."""
    if not FRONTEND.exists():
        pytest.skip("the frontend isn't checked out here")
    screens = [path for path in FRONTEND.rglob("*.tsx") if path.relative_to(FRONTEND).as_posix() not in STATES_THE_RULE]
    assert len(screens) > 20  # the scan found the screens
    found = [
        f"{path.relative_to(FRONTEND)}:{number}: {text.strip()}"
        for path in screens
        for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if RANKING.search(text) and not text.strip().startswith(("//", "*", "/*", "{/*"))
    ]
    assert found == []


# --- The safeguards screen ---


def test_safeguards_before_anything_is_set_up():
    report = client.get("/api/safeguards", params={"day": "2026-12-14"}).json()
    assert report["overtime"]["used_this_year"] == 0
    assert (report["today"]["started"], report["today"]["plans"], report["order"]) == (False, [], None)
    assert report["api"]["fields"] > 100 and report["api"]["speed_fields"] == []


def test_safeguards_today_target_is_what_todays_plan_can_make():
    style, line = load_style(), load_line()
    first = client.post("/api/plan", json={"absent": sorted(ABSENT)}).json()["optimized"]["moves"][0]["worker_id"]
    morning = client.post("/api/plan", json={"absent": sorted(ABSENT), "keep": [first]}).json()["optimized"]["plan"]
    client.put("/api/days/2026-12-14", json={"absent": sorted(ABSENT), "kept": [first], "plan": morning})
    client.put("/api/days/2026-12-14/hours/0", json={"source": "typed", "counts": [c.model_dump() for c in hour_of_work()]})
    later = supervisor_quick_fix(style, line, ABSENT, keep=frozenset({first})).model_dump(mode="json")
    client.put("/api/days/2026-12-14/plans/1", json={"plan": later})

    today = client.get("/api/safeguards", params={"day": "2026-12-14"}).json()["today"]
    assert (today["started"], today["workers"], today["present"], today["kept"]) == (True, 43, 40, [first])
    assert [(p["from_hour"], p["reason"]) for p in today["plans"]] == [(0, "morning"), (1, "change")]
    can_make = evaluate_plan(style, line, LinePlan.model_validate(later)).output_per_hour
    assert today["target_per_hour"] == today["can_make_per_hour"] == pytest.approx(can_make, abs=0.05)


def test_a_suggestion_is_never_put_in_force_without_the_supervisor():
    """The analysis suggests; only Accept (PUT .../plans/{hour}) changes the plan in force."""
    client.put("/api/days/2026-12-14", json={"absent": [], "plan": plan_json()})
    counts = [c.model_dump() for c in hour_of_work(slow={planned_bottleneck(): 0.7})]
    client.put("/api/days/2026-12-14/hours/0", json={"source": "typed", "counts": counts})
    for _ in range(2):  # asking twice changes nothing either
        assert client.get("/api/days/2026-12-14/analysis").json()["suggestion"] is not None
    plans = client.get("/api/safeguards", params={"day": "2026-12-14"}).json()["today"]["plans"]
    assert [p["reason"] for p in plans] == ["morning"]


def test_safeguards_show_the_orders_need_against_the_most_a_day():
    client.put("/api/order", json={"reference": "PO 4471", "quantity": 12000, "ship_date": "2026-12-24", "started_on": "2026-12-14"})
    reach = client.get("/api/safeguards", params={"day": "2026-12-14"}).json()["order"]
    on_screen = client.get("/api/order/forecast", params={"day": "2026-12-14"}).json()
    assert reach["reference"] == "PO 4471"
    assert (reach["needed_per_day"], reach["most_per_day"], reach["most_overtime"]) == (
        on_screen["needed_per_day"], on_screen["most_per_day"], on_screen["most_overtime"],
    )  # fmt: skip
    assert reach["needed_per_day"] > reach["most_per_day"]


def test_the_saved_calibration_check_covers_both_worlds():
    report = load_calibration()
    if report is None:
        pytest.skip("no calibration saved: run scripts/calibration.py")
    assert sorted((r.world, r.saved_days) for r in report.runs) == sorted((w, d) for w in ("steady", "streaky") for d in (0, 5, 20))
    assert all(r.orders == report.lines and sum(b.orders for b in r.bins) == r.orders for r in report.runs)
    assert all(r.skill > 0 for r in report.runs)  # the chances know more than the average, in both worlds


def test_without_a_saved_calibration_the_screen_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr("app.calibration.CALIBRATION_FILE", tmp_path / "none.json")
    assert client.get("/api/safeguards", params={"day": "2026-12-14"}).json()["calibration"] is None
