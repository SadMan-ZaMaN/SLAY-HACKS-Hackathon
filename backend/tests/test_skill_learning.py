"""Learning real speeds from confirmed hours (see skill_learning.py).

The simulated line: everyone works at the line file's speed except one person who
is really slower (or faster) on one job. Each hour, every step makes what its people
can, or what reaches it from the step before, whichever is less.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.domain import Line
from app.line_math import evaluate_plan, operation_capacities
from app.main import app
from app.sheet_layout import MAX_HOURS
from app.skill_learning import PRIOR_HOURS, SPEED_LIMITS, Observation, hour_observations, learn, shrink, trusted_steps
from app.storage import StepCount

client = TestClient(app)
FIRST_DAY = date(2026, 12, 1)
PLACKET_ROLLING = 4  # W04 works it alone, all day, in the usual seating
HALF_MOON_ATTACH = 9  # W12 and W13 share it


def with_speed(line: Line, worker_id: str, operation_id: int, factor: float) -> Line:
    """The line with one person really `factor` times as fast on one job as the file says."""
    return line.model_copy(
        update={
            "workers": [
                w.model_copy(update={"skills": {**w.skills, operation_id: w.skills[operation_id] * factor}}) if w.id == worker_id else w
                for w in line.workers
            ]
        }
    )


def hour_of_work(true_line: Line) -> list[StepCount]:
    """One hour on the usual seating, at the true speeds."""
    flow, counts = float("inf"), []
    for c in operation_capacities(load_style(), true_line, load_line().standard_plan):
        flow = min(flow, c.capacity)
        counts.append(StepCount(operation_id=c.operation_id, pieces=int(flow)))
    return counts


def work_days(store, true_line: Line, days: int, unusual: bool = False) -> None:
    style, line = load_style(), load_line()
    metrics = evaluate_plan(style, line, line.standard_plan)
    for i in range(days):
        day = FIRST_DAY + timedelta(days=i)
        store.start_day(line.id, day, [], None, line.standard_plan, metrics)
        for hour in range(MAX_HOURS):
            store.save_hour(line.id, day, hour, "typed", hour_of_work(true_line), unusual=unusual)


def file_skill(worker_id: str, operation_id: int) -> float:
    return load_line().worker(worker_id).skills[operation_id]


def learned_skill(store, worker_id: str, operation_id: int, before: date | None = None) -> float:
    line = learn(load_style(), load_line(), store.all_days(load_line().id), before=before).line
    return line.worker(worker_id).skills[operation_id]


# --- Which counts show speed ---


@pytest.mark.parametrize(
    ("made", "expected"),
    [
        ((100, 90, 90, 80), [1, 2, 4]),  # step 3 made as many as step 2: it may have been waiting for work
        ((100, 98), [1]),  # 2% fewer is too close to call
        ((100, 97), [1, 2]),
        ((None, 80, 70), [3]),  # step 2 can't be judged: the step before it has no number
        ((100, 120, 90), [1, 3]),  # step 2 made more than reached it (pieces left from before): not trusted
        ((100, 0, 50), [1]),  # 0 means the step didn't run, which isn't about speed
    ],
)
def test_only_counts_that_werent_waiting_for_work_are_trusted(made, expected):
    counts = {i + 1: m for i, m in enumerate(made) if m is not None}
    assert trusted_steps(load_style(), counts) == expected


# --- What one hour shows ---


def test_a_slow_person_alone_on_a_step_shows_their_real_speed(store):
    work_days(store, with_speed(load_line(), "W04", PLACKET_ROLLING, 0.7), days=1)
    day = store.get_day(load_line().id, FIRST_DAY)

    seen = hour_observations(load_style(), load_line(), day, day.hours[0])

    [w04] = [o for o in seen if o.worker_id == "W04"]
    assert w04.operation_id == PLACKET_ROLLING
    assert w04.seen == pytest.approx(file_skill("W04", PLACKET_ROLLING) * 0.7, rel=0.01)
    assert w04.weight == 1.0  # a whole hour on the step, and all its output was theirs
    # Steps after the slow one only got 95 pieces an hour, so none of them can show speed.
    assert {o.operation_id for o in seen} == {1, PLACKET_ROLLING}


def test_two_people_on_one_step_share_the_evidence(store):
    work_days(store, with_speed(load_line(), "W12", HALF_MOON_ATTACH, 0.3), days=1)
    day = store.get_day(load_line().id, FIRST_DAY)

    seen = [o for o in hour_observations(load_style(), load_line(), day, day.hours[0]) if o.operation_id == HALF_MOON_ATTACH]

    assert {o.worker_id for o in seen} == {"W12", "W13"}
    # One count can't tell them apart: both get the same share of their file speed...
    ratios = [o.seen / file_skill(o.worker_id, HALF_MOON_ATTACH) for o in seen]
    assert ratios[0] == pytest.approx(ratios[1])
    # ...and the hour of evidence is split between them by how much each was expected to make.
    assert sum(o.weight for o in seen) == pytest.approx(1.0)


def test_one_wild_count_can_only_move_a_speed_so_far(store):
    line = load_line()
    store.start_day(line.id, FIRST_DAY, [], None, line.standard_plan, evaluate_plan(load_style(), line, line.standard_plan))
    day = store.save_hour(line.id, FIRST_DAY, 0, "typed", [StepCount(operation_id=1, pieces=999)])

    [o] = hour_observations(load_style(), line, day, day.hours[0])
    assert o.seen == pytest.approx(file_skill("W01", 1) * SPEED_LIMITS[1])


# --- How much the hours count ---


def test_one_hour_moves_a_speed_a_little_and_many_hours_most_of_the_way():
    def hours(n):
        return [Observation(day=FIRST_DAY, hour=0, worker_id="W04", operation_id=4, seen=0.6, weight=1.0)] * n

    assert shrink(0.8, []) == 0.8
    assert shrink(0.8, hours(1)) == pytest.approx(0.788, abs=0.001)
    assert shrink(0.8, hours(int(PRIOR_HOURS))) == pytest.approx(0.7)  # as much evidence as the file: halfway
    assert shrink(0.8, hours(160)) == pytest.approx(0.618, abs=0.001)


def test_the_learned_speed_gets_close_to_the_real_one_over_days(store):
    file, real = file_skill("W04", PLACKET_ROLLING), file_skill("W04", PLACKET_ROLLING) * 0.7
    work_days(store, with_speed(load_line(), "W04", PLACKET_ROLLING, 0.7), days=10)

    after = {n: learned_skill(store, "W04", PLACKET_ROLLING, before=FIRST_DAY + timedelta(days=n)) for n in (1, 2, 10)}

    assert real < after[10] < after[2] < after[1] < file
    assert after[2] == pytest.approx((file + real) / 2, abs=0.01)  # 16 hours: halfway
    assert (file - after[10]) / (file - real) > 0.8  # 80 hours: more than 80% of the way


def test_a_faster_person_is_learned_too(store):
    work_days(store, with_speed(load_line(), "W01", 1, 1.2), days=3)
    assert learned_skill(store, "W01", 1) > file_skill("W01", 1) * 1.1


def test_unusual_hours_teach_nothing(store):
    work_days(store, with_speed(load_line(), "W04", PLACKET_ROLLING, 0.5), days=2, unusual=True)

    learning = learn(load_style(), load_line(), store.all_days(load_line().id))

    assert learning.estimates == []
    assert learning.line == load_line()
    assert (learning.summary.hours_used, learning.summary.unusual_hours_skipped) == (0, 16)


def test_the_summary_counts_hours_and_changed_speeds_for_the_whole_line(store):
    work_days(store, with_speed(load_line(), "W04", PLACKET_ROLLING, 0.7), days=2)
    summary = learn(load_style(), load_line(), store.all_days(load_line().id)).summary
    assert (summary.hours_used, summary.days, summary.slower, summary.faster) == (16, 2, 1, 0)


# --- Through the API ---


def test_api_plans_use_speeds_learned_on_the_days_before(store):
    work_days(store, with_speed(load_line(), "W04", PLACKET_ROLLING, 0.5), days=2)
    file_capacity = next(c.capacity for c in evaluate_plan(load_style(), load_line(), load_line().standard_plan).capacities if c.operation_id == 4)

    def usual_capacity(response):
        return next(c["capacity"] for c in response["usual_full_line"]["capacities"] if c["operation_id"] == PLACKET_ROLLING)

    next_day = client.post("/api/plan", json={"absent": [], "day": "2026-12-03"}).json()
    assert next_day["learning"]["hours_used"] == 16
    assert usual_capacity(next_day) < file_capacity * 0.8

    # The first day's own plan learned nothing: it came before any counted hour.
    first_day = client.post("/api/plan", json={"absent": [], "day": "2026-12-01"}).json()
    assert first_day["learning"]["hours_used"] == 0
    assert usual_capacity(first_day) == pytest.approx(file_capacity)


def test_api_a_started_day_promises_what_the_learned_speeds_say(store):
    work_days(store, with_speed(load_line(), "W04", PLACKET_ROLLING, 0.5), days=2)
    planned = client.post("/api/plan", json={"absent": [], "day": "2026-12-03"}).json()["usual_full_line"]

    started = client.put("/api/days/2026-12-03", json={"absent": [], "plan": load_line().standard_plan.model_dump(mode="json")}).json()

    assert started["plans"][0]["metrics"] == planned


def test_api_unusual_hours_are_kept_but_not_learned_from(store):
    client.put("/api/days/2026-12-01", json={"absent": [], "plan": load_line().standard_plan.model_dump(mode="json")})
    counts = [c.model_dump() for c in hour_of_work(with_speed(load_line(), "W04", PLACKET_ROLLING, 0.3))]
    client.put("/api/days/2026-12-01/hours/0", json={"source": "typed", "counts": counts, "unusual": True})

    learning = client.post("/api/plan", json={"absent": [], "day": "2026-12-02"}).json()["learning"]
    assert learning == {"hours_used": 0, "days": 0, "unusual_hours_skipped": 1, "slower": 0, "faster": 0}
