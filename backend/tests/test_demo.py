"""The demo: a ready-made working day, built for whatever day it's opened on (app/demo.py)."""

import re
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.demo import WOBBLE, build_demo, load_demo, sample_hour, sample_photo, ship_date, work_hour
from app.digit_model import load_digit_model
from app.hour_analysis import analyse_day
from app.hour_review import review_photo
from app.line_math import evaluate_plan, validate_plan
from app.main import app
from app.safeguards import today_check
from app.sheet_layout import MAX_HOURS, layout_for
from app.skill_learning import learn
from app.storage import DEMO_PATH, database_path
from app.work_calendar import WEEKLY_DAY_OFF, is_working_day

client = TestClient(app)
MONDAY = date(2026, 12, 14)
FRIDAY = date(2026, 12, 18)  # the weekly day off: the demo still opens on a working day
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"


@pytest.fixture
def demo_mode(monkeypatch):
    monkeypatch.setenv("LINESATHI_DEMO", "1")


def speeds_before(store, day):
    style, line = load_style(), load_line()
    return learn(style, line, store.all_days(line.id), before=day)


# --- The demo file ---------------------------------------------------------------


def test_the_demo_file_fits_the_line():
    style, line = load_style(), load_line()
    demo = load_demo()
    steps = [op.id for op in style.operations]
    agos = [d.working_days_ago for d in demo.days]
    assert agos == sorted(agos, reverse=True) and len(set(agos)) == len(agos), "oldest first, one per day"
    assert agos[-1] == 0, "today is last"

    for d in demo.days:
        for plan in [d.plan, *(c.plan for c in d.changes)]:
            assert validate_plan(style, line, plan) == [], f"{d.working_days_ago} days ago"
            assert not set(d.absent) & set(plan.allocations), "nobody absent works"
        for h in d.hours:
            assert len(h.pieces) == len(steps)
            assert set(h.read_as) <= set(steps)
        assert all(1 <= c.from_hour < len(d.hours) for c in d.changes), "a change starts at an hour that was then counted"
        if d.working_days_ago:
            assert len(d.hours) == MAX_HOURS, "past days are fully counted"
    assert demo.order.started_working_days_ago <= agos[0], "the order started on a day the demo has"


def test_todays_absence_is_the_morning_plans_sample():
    """The morning plan shows the same three people absent before a day is started: one story either way."""
    sample = re.search(r"const SAMPLE_ABSENT = \[([^\]]*)\]", (FRONTEND / "pages" / "MorningPlan.tsx").read_text(encoding="utf-8"))
    assert sample, "SAMPLE_ABSENT moved: update this test"
    assert sorted(re.findall(r'"(W\d+)"', sample[1])) == load_demo().days[-1].absent


# --- Building it -------------------------------------------------------------------


def test_building_the_demo(store):
    style, line = load_style(), load_line()
    build_demo(store, MONDAY)
    days = store.all_days(line.id)

    past, today = days[:-1], days[-1]
    assert today.day == MONDAY and len(past) == 12
    assert all(is_working_day(d.day) and d.day < MONDAY for d in past)
    assert [d.day for d in days] == sorted(d.day for d in days)

    assert today.absent == ["W08", "W17", "W32"]
    assert [h.label for h in today.hours] == ["8–9", "9–10"]
    assert today.plans[0].created_at == datetime(2026, 12, 14, 1, 50, tzinfo=timezone.utc), "saved at 7:50 in Dhaka"
    assert all(len(d.hours) == MAX_HOURS for d in past)
    assert sum(h.unusual for d in past for h in d.hours) == 1, "one power cut"
    assert any(p.reason == "change" for d in past for p in d.plans), "some past days had an accepted change"
    assert any(d.overtime_hours for d in past)

    order = store.current_order(line.id)
    assert order is not None and order.started_on in {d.day for d in past}
    assert order.ship_date == ship_date(MONDAY, load_demo().order.ships_in_working_days) > MONDAY

    learning = speeds_before(store, MONDAY)
    assert learning.summary.hours_used == 12 * MAX_HOURS - 1, "every counted hour but the power cut"


def test_each_promise_is_what_its_plan_can_make(store):
    """The same check as the safeguards screen: the saved promise equals the plan worked out again."""
    style = load_style()
    build_demo(store, MONDAY)
    check = today_check(style, speeds_before(store, MONDAY).line, store.get_day(load_line().id, MONDAY))
    assert check.target_per_hour == pytest.approx(check.can_make_per_hour)


def test_this_hour_has_a_change_waiting(store):
    """Today's slow worker holds the line back, and one move wins most of it back: the story This hour tells."""
    style = load_style()
    build_demo(store, MONDAY)
    analysis = analyse_day(style, speeds_before(store, MONDAY).line, store.get_day(load_line().id, MONDAY))
    s = analysis.suggestion
    assert s is not None and s.from_hour == 2
    assert s.expected_after - s.expected_now >= 20
    assert s.move.worker_id not in {"W08", "W17", "W32"}


def test_the_suggestion_is_the_same_every_time(store):
    """Equally good moves used to come back in any order from the solver's 8 threads: a reload could name
    someone else. The suggestion's search is repeatable now."""
    style = load_style()
    build_demo(store, MONDAY)
    speeds, record = speeds_before(store, MONDAY).line, store.get_day(load_line().id, MONDAY)
    answers = {analyse_day(style, speeds, record).suggestion.model_dump_json() for _ in range(4)}
    assert len(answers) == 1


def test_the_demo_moves_with_the_day(store):
    line = load_line()
    build_demo(store, FRIDAY)
    days = store.all_days(line.id)
    assert days[-1].day == FRIDAY and len(days[-1].hours) == 2
    assert all(d.day.weekday() != WEEKLY_DAY_OFF for d in days[:-1])
    assert store.current_order(line.id).ship_date == ship_date(FRIDAY, load_demo().order.ships_in_working_days)


def test_building_again_forgets_what_was_saved(store):
    line = load_line()
    build_demo(store, MONDAY)
    store.save_overtime(line.id, MONDAY, 2, 200)
    store.set_order(line.id, "Mine", 100, date(2027, 1, 30), MONDAY)
    build_demo(store, MONDAY)
    assert store.get_day(line.id, MONDAY).overtime_hours == 0
    assert store.current_order(line.id).reference.startswith("PO 4471")
    assert len(store.all_days(line.id)) == 13


def test_the_order_is_worth_a_question(store):
    """Likely on time without overtime, not certain: the what-ifs have something to show."""
    build_demo(store, MONDAY)
    f = client.get("/api/order/forecast", params={"day": MONDAY.isoformat()}).json()
    chances = [w["chance_on_time"] for w in f["what_ifs"]]
    assert 0.5 <= chances[0] <= 0.85
    assert chances[2] >= 0.9
    assert all(w["within_yearly_limit"] for w in f["what_ifs"])


# --- The sample photo --------------------------------------------------------------


def real_line():
    line = load_line()
    real = load_demo().real_today
    return line.model_copy(update={"workers": [w.model_copy(update={"skills": real[w.id]}) for w in line.workers]})


def test_the_real_speeds_made_todays_counted_hours():
    """The pretend line's real speeds, kept for the sample photo, are the ones today's two hours were made
    with: every step's count is within the hourly wobble of what they make under the morning plan (give or
    take the whole pieces each step rounds down to)."""
    style, demo = load_style(), load_demo()
    today = demo.days[-1]
    flow = work_hour(style, real_line(), today.plan, {op.id: 1.0 for op in style.operations})
    for hour in today.hours:
        for count, expected in zip(hour.pieces, flow, strict=True):
            assert abs(count - expected.pieces) <= expected.pieces * WOBBLE + 2


def test_the_sample_photo_reads_as_the_next_hour(store):
    """Drawn with MNIST handwriting the reader never trained on, the photo reads back as the pretend line's
    10–11: every number right, or flagged for the supervisor to check. The saved hours are on it too."""
    style, line = load_style(), load_line()
    build_demo(store, MONDAY)
    photo, hour = sample_photo(store, MONDAY)
    day = store.get_day(line.id, MONDAY)
    assert hour == 2 and photo[:2] == b"\xff\xd8"  # a JPEG
    review = review_photo(photo, layout_for(style, line), load_digit_model(), day)
    assert review.already_saved == [0, 1] and [h.hour for h in review.hours] == [2]
    truth = {c.operation_id: c.pieces for c in sample_hour(style, line, load_demo(), day, 2)}
    cells = review.hours[0].cells
    assert all(c.value == truth[c.operation_id] or c.needs_check for c in cells)
    assert sum(c.needs_check for c in cells) <= 3, "a few to check, not a sheet's worth"


def test_after_the_suggested_change_the_next_hour_keeps_its_promise(store):
    """Make the change This hour suggests, and the photo's next hour shows the line making what it said."""
    style, line = load_style(), load_line()
    build_demo(store, MONDAY)
    speeds = speeds_before(store, MONDAY).line
    s = analyse_day(style, speeds, store.get_day(line.id, MONDAY)).suggestion
    store.change_plan(line.id, MONDAY, s.from_hour, s.plan, evaluate_plan(style, speeds, s.plan))
    made = sample_hour(style, line, load_demo(), store.get_day(line.id, MONDAY), s.from_hour)
    assert made[-1].pieces == pytest.approx(s.expected_after, rel=WOBBLE + 0.01)


# --- The API ---------------------------------------------------------------------


def test_outside_demo_mode_nothing_happens(store, monkeypatch):
    monkeypatch.delenv("LINESATHI_DEMO", raising=False)
    answer = client.post("/api/demo/open", params={"day": MONDAY.isoformat()})
    assert answer.status_code == 200 and answer.json() == {"enabled": False, "day": None, "built": False}
    assert store.all_days(load_line().id) == []
    assert client.post("/api/demo/reset", params={"day": MONDAY.isoformat()}).status_code == 404


def test_opening_builds_once_a_day(store, demo_mode):
    line = load_line()
    first = client.post("/api/demo/open", params={"day": MONDAY.isoformat()}).json()
    assert first == {"enabled": True, "day": "2026-12-14", "built": True}

    # A visitor saves the next hour; opening again the same day keeps it.
    counts = [{"operation_id": op.id, "pieces": 120} for op in load_style().operations]
    assert client.put(f"/api/days/{MONDAY}/hours/2", json={"source": "typed", "counts": counts}).status_code == 200
    assert client.post("/api/demo/open", params={"day": MONDAY.isoformat()}).json()["built"] is False
    assert len(store.get_day(line.id, MONDAY).hours) == 3

    # The next day, it's built again for that day.
    tuesday = date(2026, 12, 15)
    assert client.post("/api/demo/open", params={"day": tuesday.isoformat()}).json()["built"] is True
    assert store.all_days(line.id)[-1].day == tuesday and len(store.get_day(line.id, tuesday).hours) == 2


def test_reset_starts_the_demo_over(store, demo_mode):
    line = load_line()
    client.post("/api/demo/open", params={"day": MONDAY.isoformat()})
    counts = [{"operation_id": op.id, "pieces": 120} for op in load_style().operations]
    client.put(f"/api/days/{MONDAY}/hours/2", json={"source": "typed", "counts": counts})
    answer = client.post("/api/demo/reset", params={"day": MONDAY.isoformat()})
    assert answer.json() == {"enabled": True, "day": "2026-12-14", "built": True}
    assert len(store.get_day(line.id, MONDAY).hours) == 2


def test_api_sample_photo(store, demo_mode):
    line = load_line()
    url, day = "/api/demo/sample-photo", {"day": MONDAY.isoformat()}
    assert client.get(url, params=day).status_code == 409, "today isn't started: no sheet yet"
    client.post("/api/demo/open", params=day)
    answer = client.get(url, params=day)
    assert answer.status_code == 200 and answer.headers["content-type"] == "image/jpeg"
    assert answer.headers["x-sample-hour"] == "2" and answer.headers["cache-control"] == "no-store"

    counts = [{"operation_id": op.id, "pieces": 120} for op in load_style().operations]
    for hour in range(2, MAX_HOURS):
        client.put(f"/api/days/{MONDAY}/hours/{hour}", json={"source": "typed", "counts": counts})
    assert len(store.get_day(line.id, MONDAY).hours) == MAX_HOURS
    assert client.get(url, params=day).status_code == 409, "every hour saved: no next hour"


def test_api_no_sample_photo_outside_demo_mode(store, monkeypatch):
    monkeypatch.delenv("LINESATHI_DEMO", raising=False)
    assert client.get("/api/demo/sample-photo", params={"day": MONDAY.isoformat()}).status_code == 404


def test_demo_mode_keeps_its_own_database(monkeypatch):
    monkeypatch.delenv("LINESATHI_DB", raising=False)
    monkeypatch.setenv("LINESATHI_DEMO", "1")
    assert database_path() == DEMO_PATH and DEMO_PATH.name == "demo.db"
    monkeypatch.setenv("LINESATHI_DB", "elsewhere.db")
    assert database_path() == Path("elsewhere.db"), "a named file still wins"
