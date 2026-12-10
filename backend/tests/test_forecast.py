"""The order forecast: working days, what the line has made, its habits, and the Monte Carlo (see forecast.py)."""

from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.forecast import (
    ABSENCE_GUESS,
    LOST_HOUR_GUESS,
    PLAN_MADE_GUESS,
    Assumptions,
    Estimate,
    absence_curve,
    blend,
    forecast,
    full_line_per_hour,
    learn_assumptions,
    made_so_far,
    today_known,
)
from app.line_math import evaluate_plan
from app.main import app
from app.optimizer import BalanceSettings, NoFeasiblePlan, balance_line
from app.storage import OrderRecord, StepCount
from app.work_calendar import is_working_day, sew_by, working_days

client = TestClient(app)
MONDAY = date(2026, 12, 14)
LAST_STEP = 33


def order(quantity: int, ship_date: date, started_on: date = date(2026, 12, 1), made_before: int = 0) -> OrderRecord:
    return OrderRecord(
        id=1, line_id="line-a", reference="PO 4471", quantity=quantity, ship_date=ship_date,
        started_on=started_on, made_before=made_before, created_at=datetime.now(timezone.utc),
    )  # fmt: skip


def certain_world(per_hour: float = 100.0) -> Assumptions:
    """A line with nothing random: no absences, no lost hours, always exactly the plan."""

    def exactly(value, unit="days"):
        return Estimate(value=value, starting_guess=value, evidence=0, unit=unit)

    return Assumptions(
        full_line_per_hour=per_hour, workers=43, absence_rate=exactly(0.0), kept_when_absent=[[1.0]], absence_measured=False,
        plan_made=exactly(1.0), plan_made_spread=0.0, plan_made_uncertainty=0.0, lost_hour_rate=exactly(0.0, "hours"), lost_hour_output=exactly(0.5, "hours"),
    )  # fmt: skip


def guesses_only() -> Assumptions:
    style, line = load_style(), load_line()
    return learn_assumptions(style, [], MONDAY, full_line_per_hour(style, line), line)


def work_day(store, day: date, finished: list[int], absent=(), unusual_hours=()):
    """A started day on the usual seating, with `finished` shirts at the last step in each hour."""
    style, line = load_style(), load_line()
    plan = line.standard_plan
    store.start_day(line.id, day, list(absent), None, plan, evaluate_plan(style, line, plan))
    for hour, pieces in enumerate(finished):
        store.save_hour(line.id, day, hour, "typed", [StepCount(operation_id=LAST_STEP, pieces=pieces)], unusual=hour in unusual_hours)


# --- Working days ---


def test_fridays_and_public_holidays_are_days_off():
    assert not is_working_day(date(2026, 12, 11))  # Friday
    assert not is_working_day(date(2026, 12, 16))  # Victory Day
    assert is_working_day(date(2026, 12, 17))
    assert working_days(MONDAY, 4) == [date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 17), date(2026, 12, 19)]


@pytest.mark.parametrize(
    ("ship", "sewing_done_by"),
    [
        (date(2026, 12, 24), date(2026, 12, 21)),  # pack Tue 22 and Wed 23
        (date(2026, 12, 19), date(2026, 12, 14)),  # pack Tue 15 and Thu 17: Wed 16 and Fri 18 are off
    ],
)
def test_sewing_must_finish_before_the_packing_days(ship, sewing_done_by):
    assert sew_by(ship) == sewing_done_by


# --- What the line has made ---


def test_made_so_far_counts_finished_shirts_since_the_order_started(store):
    work_day(store, date(2026, 12, 9), [100, 100])  # before the order: another order's shirts
    work_day(store, date(2026, 12, 10), [90, 95])
    work_day(store, date(2026, 12, 12), [80])
    days = store.all_days("line-a")
    assert made_so_far(load_style(), order(5000, date(2026, 12, 24), date(2026, 12, 10), made_before=500), days, MONDAY) == 500 + 90 + 95 + 80


# --- The line's habits ---


def test_with_no_saved_days_the_starting_guesses_are_used():
    a = guesses_only()
    assert (a.absence_rate.value, a.plan_made.value, a.lost_hour_rate.value) == (ABSENCE_GUESS, PLAN_MADE_GUESS, LOST_HOUR_GUESS)
    assert a.absence_rate.evidence == 0
    assert a.full_line_per_hour == pytest.approx(160.4, abs=0.1)


def test_habits_are_learned_from_saved_days(store):
    target = evaluate_plan(load_style(), load_line(), load_line().standard_plan).output_per_hour
    seventy_percent = int(target * 0.7)
    for i in range(8):
        work_day(store, date(2026, 12, 1 + i), [seventy_percent] * 8, absent=["W01", "W02", "W03", "W04"], unusual_hours=[3] if i < 2 else [])

    a = learn_assumptions(load_style(), store.all_days("line-a"), MONDAY, 160.0, load_line())

    assert a.absence_rate.value == pytest.approx(blend(ABSENCE_GUESS, 10, [4 / 43] * 8, [1] * 8))
    assert a.absence_rate.evidence == 8
    # 6 days with 8 normal hours, 2 with 7: finished / promised = 0.69 in every normal hour
    assert a.plan_made.value == pytest.approx(blend(PLAN_MADE_GUESS, 3, [seventy_percent / target] * 8, [1] * 6 + [7 / 8] * 2))
    assert a.lost_hour_rate.value == pytest.approx((40 * LOST_HOUR_GUESS + 2) / (40 + 64))


def test_more_saved_days_make_the_average_more_certain(store):
    before = guesses_only().plan_made_uncertainty
    for i in range(10):
        work_day(store, date(2026, 12, 1 + i), [90] * 8)
    after = learn_assumptions(load_style(), store.all_days("line-a"), MONDAY, 160.0, load_line()).plan_made_uncertainty
    assert after < before / 2


# --- The futures ---


def test_in_a_certain_world_the_finish_is_simple_arithmetic():
    # 100 an hour x 8 hours = 800 a day: 4,000 shirts take 5 working days, Mon 14 to Sun 20.
    on_time = forecast(load_style(), order(4000, date(2026, 12, 24)), [], MONDAY, certain_world())
    assert (on_time.finish_typical, on_time.finish_late) == (date(2026, 12, 20), date(2026, 12, 20))
    assert [(d.day, d.runs) for d in on_time.finish_days] == [(date(2026, 12, 20), on_time.runs)]
    assert on_time.chance_on_time == 1.0
    assert on_time.needed_per_day == pytest.approx(4000 / 6, abs=0.1)  # Mon 14 to Mon 21: 6 working days

    one_day_short = forecast(load_style(), order(4000, date(2026, 12, 22)), [], MONDAY, certain_world())  # sew by Sat 19
    assert one_day_short.chance_on_time == 0.0


def test_a_bigger_order_never_has_a_better_chance():
    # Mon 14 to Mon 21 is 6 working days of about 1,000 shirts.
    chances = [forecast(load_style(), order(q, date(2026, 12, 24)), [], MONDAY, guesses_only()).chance_on_time for q in (4000, 5500, 7000, 9000)]
    assert chances == sorted(chances, reverse=True)
    assert chances[0] > 0.9 and chances[-1] < 0.1


def test_the_same_question_gets_the_same_answer():
    the_order, assumptions = order(5800, date(2026, 12, 24)), guesses_only()
    assert forecast(load_style(), the_order, [], MONDAY, assumptions) == forecast(load_style(), the_order, [], MONDAY, assumptions)


def test_an_order_already_made_is_certain():
    f = forecast(load_style(), order(1000, date(2026, 12, 24), made_before=1200), [], MONDAY, guesses_only())
    assert (f.remaining, f.chance_on_time, f.finish_days) == (0, 1.0, [])


def test_a_ship_date_too_close_has_no_chance():
    f = forecast(load_style(), order(5000, date(2026, 12, 15)), [], MONDAY, guesses_only())  # sewing had to finish on the 10th
    assert f.chance_on_time == 0.0
    assert f.needed_per_day is None


def test_today_counts_only_the_hours_not_saved_yet(store):
    work_day(store, MONDAY, [100] * 6)
    [today] = store.all_days("line-a")
    known = today_known(today, MONDAY)
    assert known.hours_left == 2
    assert known.per_hour == today.plans[0].metrics.output_per_hour  # today's plan already knows who came in

    f = forecast(load_style(), order(4000, date(2026, 12, 24), started_on=MONDAY), [today], MONDAY, certain_world())
    assert f.made == 600
    assert f.working_days_left == pytest.approx(0.25 + 5)  # 2 of today's 8 hours, then Tue 15 to Mon 21


def test_who_is_absent_matters_more_than_how_many():
    """Why the forecast uses a curve measured with the optimizer, not "each absence costs 1/43"."""
    style, line = load_style(), load_line()
    full = full_line_per_hour(style, line)

    def kept(absent):
        try:
            return balance_line(style, line, absent, settings=BalanceSettings(time_limit_seconds=5.0)).metrics.output_per_hour / full
        except NoFeasiblePlan:
            return 0.0

    assert kept({"W10", "W21", "W37", "W42"}) > 0.99  # four people the line can spare: nothing lost
    assert kept({"W18", "W39"}) == 0.0  # the only two trained for button holes: the line stops


def test_the_measured_absence_curve_matches_the_line_file():
    """If this fails, the line file changed: run `npm run forecast:curve` to measure it again."""
    kept, measured = absence_curve(load_line())
    assert measured
    assert kept[0] == [1.0]
    average = [sum(row) / len(row) for row in kept]
    assert average[2] > 0.9  # a couple of absences: the line has spare people
    assert average[10] < average[5] < average[2]
    assert min(kept[1]) < 0.7  # but one person can matter a lot: W39, the button-hole operator


def test_without_a_measured_curve_each_absence_costs_one_share():
    changed = load_line().model_copy(update={"name": "Line A, rearranged"})
    kept, measured = absence_curve(changed)
    assert not measured
    assert kept[3] == [40 / 43]


# --- Through the API ---


def test_api_no_order_yet():
    assert client.get("/api/order").json() is None
    assert client.get("/api/order/forecast", params={"day": "2026-12-14"}).status_code == 404


def test_api_set_an_order_then_forecast_it():
    first = client.put("/api/order", json={"reference": "PO 4470", "quantity": 3000, "ship_date": "2026-12-20", "started_on": "2026-12-14"})
    second = client.put("/api/order", json={"reference": "PO 4471", "quantity": 5500, "ship_date": "2026-12-24", "started_on": "2026-12-14"})
    assert second.json()["id"] == first.json()["id"] + 1
    assert client.get("/api/order").json()["reference"] == "PO 4471"  # the latest is the current order

    f = client.get("/api/order/forecast", params={"day": "2026-12-14"}).json()
    assert (f["remaining"], f["sew_by"], f["runs"]) == (5500, "2026-12-21", 5000)
    assert 0 < f["chance_on_time"] < 1
    assert sum(d["runs"] for d in f["finish_days"]) + f["not_finished"] == 5000


def test_api_the_forecast_counts_saved_hours(store):
    client.put("/api/order", json={"reference": "PO 4471", "quantity": 5000, "ship_date": "2026-12-24", "started_on": "2026-12-14"})
    work_day(store, MONDAY, [104, 99])
    f = client.get("/api/order/forecast", params={"day": "2026-12-14"}).json()
    assert (f["made"], f["remaining"]) == (203, 4797)


@pytest.mark.parametrize(
    "body",
    [
        {"reference": "PO 1", "quantity": 100, "ship_date": "2026-12-14", "started_on": "2026-12-14"},  # ships the day it starts
        {"reference": "PO 1", "quantity": 0, "ship_date": "2026-12-24", "started_on": "2026-12-14"},
        {"reference": "", "quantity": 100, "ship_date": "2026-12-24", "started_on": "2026-12-14"},
    ],
)
def test_api_refuses_bad_orders(body):
    assert client.put("/api/order", json=body).status_code == 422
