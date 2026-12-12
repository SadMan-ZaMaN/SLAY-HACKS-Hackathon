"""The hourly analysis: made vs planned, the real bottleneck, one suggested change (see hour_analysis.py)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.hour_analysis import MIN_GAIN, StepResult, analyse_day, line_as_seen, real_bottleneck
from app.hour_review import plan_in_force
from app.line_math import evaluate_plan, operation_capacities, validate_plan
from app.main import app
from app.optimizer import BalanceSettings, balance_line
from app.storage import DayLocked, StepCount

client = TestClient(app)
DAY = date(2026, 12, 10)


def started(store):
    """A day on the usual seating, which (unlike an optimized plan) is the same every run."""
    style, line = load_style(), load_line()
    store.start_day(line.id, DAY, [], None, line.standard_plan, evaluate_plan(style, line, line.standard_plan))
    return style, line


def hour_of_work(slow: dict[int, float] | None = None, metrics=None) -> list[StepCount]:
    """A realistic hour: each step makes what its people can, or what reaches it from the step before, whichever is less."""
    style, line = load_style(), load_line()
    metrics = metrics or evaluate_plan(style, line, line.standard_plan)
    capacity = {c.operation_id: c.capacity for c in metrics.capacities}
    flow, counts = float("inf"), []
    for op in style.operations:
        flow = min(flow, capacity[op.id] * (slow or {}).get(op.id, 1.0))
        counts.append(StepCount(operation_id=op.id, pieces=int(flow)))
    return counts


def planned_bottleneck():
    style, line = load_style(), load_line()
    return evaluate_plan(style, line, line.standard_plan).bottleneck_operation_id


# --- The real bottleneck ---


def steps(*made):
    return [StepResult(operation_id=i + 1, name=f"step {i + 1}", made=m, capacity=150, worker_ids=[]) for i, m in enumerate(made)]


@pytest.mark.parametrize(
    ("made", "expected"),
    [
        ((150, 120, 121, 119, 150), 2),  # 119 is lowest, but 120 two steps earlier is just as slow: that's the cause
        ((150, 140, 100, 100, 99), 3),  # the steps after a slow one wait for work and make the same
        ((150, None, 90, 150), 3),  # a step with no number is skipped
        ((5, 5, 5), 1),  # everything equal: the first step
        ((None, None), None),
    ],
)
def test_the_real_bottleneck_is_the_earliest_of_the_slowest(made, expected):
    assert real_bottleneck(steps(*made)) == expected


# --- One hour ---


def test_made_vs_planned_for_every_step(store):
    style, line = started(store)
    counts = hour_of_work()
    day = store.save_hour(line.id, DAY, 0, "typed", counts)
    [hour] = analyse_day(style, line, day).hours

    assert hour.label == "8–9"
    assert [s.made for s in hour.steps] == [c.pieces for c in counts]
    assert hour.finished == counts[-1].pieces
    assert hour.target == pytest.approx(evaluate_plan(style, line, line.standard_plan).output_per_hour, abs=0.1)
    assert hour.planned_bottleneck_operation_id == planned_bottleneck()


def test_a_slow_step_shows_up_as_the_real_bottleneck(store):
    style, line = started(store)
    surprise = 20 if planned_bottleneck() != 20 else 21
    day = store.save_hour(line.id, DAY, 0, "typed", hour_of_work(slow={surprise: 0.5}))
    [hour] = analyse_day(style, line, day).hours
    assert hour.bottleneck_operation_id == surprise
    assert hour.bottleneck_operation_id != hour.planned_bottleneck_operation_id


# --- The suggestion ---


def test_every_step_that_worked_flat_out_shows_its_speed(store):
    """Two slow steps in one hour. The later one is the bottleneck, but the earlier one also made clearly
    fewer than reached it, so it was working flat out too. The suggestion used to take only the bottleneck's
    speed from the hour, and promised more than the earlier step had just shown it can make (found by the
    demo's sample photo: 136.7 promised, 119 made)."""
    style, line = started(store)
    plan = line.standard_plan
    metrics = evaluate_plan(style, line, plan)
    target = metrics.output_per_hour
    capacity = {c.operation_id: c.capacity for c in metrics.capacities}
    candidates = [op.id for op in style.operations if op.id != metrics.bottleneck_operation_id and capacity[op.id] <= 1.4 * target]
    early, late = candidates[1], candidates[-1]
    slow = {early: 0.9 * target / capacity[early], late: 0.6 * target / capacity[late]}
    day = store.save_hour(line.id, DAY, 0, "typed", hour_of_work(slow=slow))
    analysis = analyse_day(style, line, day)
    [hour] = analysis.hours
    made = {s.operation_id: s.made for s in hour.steps}
    assert hour.bottleneck_operation_id == late

    seen = {c.operation_id: c.capacity for c in operation_capacities(style, line_as_seen(style, line, plan, hour), plan)}
    assert seen[late] == pytest.approx(made[late], abs=1)
    assert seen[early] == pytest.approx(made[early], abs=1), "the earlier slow step keeps the speed it showed"
    s = analysis.suggestion
    assert s is not None
    assert s.expected_after == pytest.approx(evaluate_plan(style, line_as_seen(style, line, plan, hour), s.plan).output_per_hour, abs=0.1)


def test_a_slow_hour_gets_one_change_that_moves_one_person(store):
    style, line = started(store)
    day = store.save_hour(line.id, DAY, 0, "typed", hour_of_work(slow={planned_bottleneck(): 0.7}))
    analysis = analyse_day(style, line, day)
    suggestion = analysis.suggestion

    assert suggestion is not None, analysis.no_suggestion
    assert suggestion.from_hour == 1
    assert suggestion.expected_after - suggestion.expected_now >= MIN_GAIN
    base = line.standard_plan.allocations
    changed = [w for w in set(base) | set(suggestion.plan.allocations) if base.get(w) != suggestion.plan.allocations.get(w)]
    assert changed == [suggestion.move.worker_id]
    assert suggestion.move.before == base[suggestion.move.worker_id]
    assert validate_plan(style, line, suggestion.plan) == []


def test_no_change_when_the_line_made_its_target(store):
    style, line = started(store)
    day = store.save_hour(line.id, DAY, 0, "typed", hour_of_work())
    analysis = analyse_day(style, line, day)
    assert analysis.suggestion is None
    assert "target" in analysis.no_suggestion
    assert analysis.no_suggestion_reason == "on_target"


def test_no_change_after_the_last_hour(store):
    style, line = started(store)
    day = store.save_hour(line.id, DAY, 7, "typed", hour_of_work(slow={planned_bottleneck(): 0.7}))
    last = analyse_day(style, line, day)
    assert "last hour" in last.no_suggestion and last.no_suggestion_reason == "last_hour"


def test_no_second_suggestion_once_the_next_hour_has_a_change(store):
    style, line = started(store)
    day = store.save_hour(line.id, DAY, 0, "typed", hour_of_work(slow={planned_bottleneck(): 0.7}))
    suggestion = analyse_day(style, line, day).suggestion
    day = store.change_plan(line.id, DAY, 1, suggestion.plan, evaluate_plan(style, line, suggestion.plan))
    analysis = analyse_day(style, line, day)
    assert analysis.suggestion is None
    assert "already changed" in analysis.no_suggestion
    assert analysis.no_suggestion_reason == "already_changed"


def test_no_change_suggested_from_an_unusual_hour(store):
    """A power cut makes everyone slow: moving a person wouldn't fix that."""
    style, line = started(store)
    day = store.save_hour(line.id, DAY, 0, "typed", hour_of_work(slow={planned_bottleneck(): 0.4}), unusual=True)
    analysis = analyse_day(style, line, day)
    assert analysis.hours[0].unusual
    assert analysis.suggestion is None
    assert "marked unusual" in analysis.no_suggestion
    assert analysis.no_suggestion_reason == "unusual"


def test_nothing_counted_yet(store):
    style, line = started(store)
    analysis = analyse_day(style, line, store.get_day(line.id, DAY))
    assert analysis.hours == [] and analysis.suggestion is None
    assert "Nothing counted" in analysis.no_suggestion
    assert analysis.no_suggestion_reason == "nothing_counted"


def test_totals_for_the_day(store):
    style, line = started(store)
    store.save_hour(line.id, DAY, 0, "typed", hour_of_work())
    day = store.save_hour(line.id, DAY, 1, "typed", hour_of_work(slow={planned_bottleneck(): 0.5}))
    analysis = analyse_day(style, line, day)
    assert analysis.finished_today == sum(h.finished for h in analysis.hours)
    assert analysis.target_so_far == pytest.approx(2 * analysis.hours[0].target, abs=0.2)


# --- The optimizer's "everyone else stays put" setting ---


def test_keep_unmoved_shares_changes_one_person_at_most():
    style, line = load_style(), load_line()
    result = balance_line(style, line, {"W05"}, settings=BalanceSettings(max_moves=1, keep_unmoved_shares=True))
    base = line.standard_plan.allocations
    changed = [w for w in set(base) | set(result.plan.allocations) if w != "W05" and base.get(w) != result.plan.allocations.get(w)]
    assert len(changed) <= 1


# --- Plan changes during the day ---


def test_a_change_replaces_any_plan_from_that_hour_on(store):
    style, line = started(store)
    metrics = evaluate_plan(style, line, line.standard_plan)
    store.change_plan(line.id, DAY, 3, line.standard_plan, metrics)
    day = store.change_plan(line.id, DAY, 2, line.standard_plan, metrics)
    assert [(p.from_hour, p.reason) for p in day.plans] == [(0, "morning"), (2, "change")]
    assert [plan_in_force(day, h).from_hour for h in range(5)] == [0, 0, 2, 2, 2]


def test_a_change_cant_start_at_an_hour_already_counted(store):
    style, line = started(store)
    store.save_hour(line.id, DAY, 1, "typed", hour_of_work())
    with pytest.raises(DayLocked):
        store.change_plan(line.id, DAY, 1, line.standard_plan, evaluate_plan(style, line, line.standard_plan))


# --- Through the API ---


def plan_json():
    return load_line().standard_plan.model_dump(mode="json")


def test_api_analysis_needs_a_started_day():
    assert client.get("/api/days/2026-12-10/analysis").status_code == 404


def test_api_analyse_then_accept_the_suggestion():
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    counts = [c.model_dump() for c in hour_of_work(slow={planned_bottleneck(): 0.7})]
    client.put("/api/days/2026-12-10/hours/0", json={"source": "typed", "counts": counts})

    analysis = client.get("/api/days/2026-12-10/analysis").json()
    suggestion = analysis["suggestion"]
    assert analysis["hours"][0]["bottleneck_operation_id"] == planned_bottleneck()

    response = client.put(f"/api/days/2026-12-10/plans/{suggestion['from_hour']}", json={"plan": suggestion["plan"]})
    assert response.status_code == 200
    assert [p["reason"] for p in response.json()["plans"]] == ["morning", "change"]
    assert client.get("/api/days/2026-12-10/analysis").json()["suggestion"] is None


@pytest.mark.parametrize(("hour", "expected"), [(0, 422), (8, 422), (1, 409)])
def test_api_refuses_a_change_at_the_wrong_hour(hour, expected):
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    client.put("/api/days/2026-12-10/hours/1", json={"source": "typed", "counts": [{"operation_id": 1, "pieces": 90}]})
    assert client.put(f"/api/days/2026-12-10/plans/{hour}", json={"plan": plan_json()}).status_code == expected


def test_api_a_change_is_checked_like_the_morning_plan():
    client.put("/api/days/2026-12-10", json={"absent": ["W05"], "plan": balance_line(load_style(), load_line(), {"W05"}).plan.model_dump(mode="json")})
    response = client.put("/api/days/2026-12-10/plans/1", json={"plan": plan_json()})  # gives absent W05 a job
    assert response.status_code == 422
    assert load_line().worker("W05").name in response.json()["detail"]


def test_every_reason_for_no_suggestion_has_words():
    """The screens translate the reason code; the English sentence stays for the API's readers."""
    from typing import get_args

    from app.hour_analysis import NO_SUGGESTION_TEXT, NoSuggestion

    assert set(NO_SUGGESTION_TEXT) == set(get_args(NoSuggestion))
