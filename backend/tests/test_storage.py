import re
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.line_math import evaluate_plan, without_workers
from app.main import app
from app.storage import MIGRATIONS, MIGRATIONS_DIR, DayLocked, DayNotStarted, StepCount, Store, load_migrations

client = TestClient(app)
DAY = date(2026, 12, 10)
LINE_ID = "line-a"


def standard():
    line = load_line()
    return line.standard_plan, evaluate_plan(load_style(), line, line.standard_plan)


def counts(*pieces):
    return [StepCount(operation_id=i + 1, pieces=p) for i, p in enumerate(pieces)]


# --- The store itself ---


def test_a_new_database_is_empty_and_at_the_latest_version(store):
    assert store.get_day(LINE_ID, DAY) is None
    with sqlite3.connect(store.path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)


def test_a_started_day_comes_back_as_it_was_saved(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, ["W08"], 3, plan, metrics)

    day = store.get_day(LINE_ID, DAY)
    assert day.absent == ["W08"]
    assert day.max_moves == 3
    assert [p.reason for p in day.plans] == ["morning"]
    assert day.plans[0].plan == plan
    assert day.plans[0].metrics == metrics
    assert day.hours == []


def test_saved_days_survive_a_restart(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    store.save_hour(LINE_ID, DAY, 0, "typed", counts(90, 88))

    reopened = Store(store.path)  # like the server starting again
    day = reopened.get_day(LINE_ID, DAY)
    assert [c.pieces for c in day.hours[0].counts] == [90, 88]


def test_days_are_kept_apart_by_date_and_line(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    assert store.get_day(LINE_ID, date(2026, 12, 11)) is None
    assert store.get_day("line-b", DAY) is None


def test_starting_again_replaces_the_morning_plan(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    smaller = without_workers(plan, {"W08"})
    day = store.start_day(LINE_ID, DAY, ["W08"], None, smaller, evaluate_plan(load_style(), load_line(), smaller))

    assert day.absent == ["W08"]
    assert len(day.plans) == 1
    assert "W08" not in day.plans[0].plan.allocations


def test_the_morning_plan_is_locked_once_an_hour_is_saved(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    store.save_hour(LINE_ID, DAY, 0, "typed", counts(90))
    with pytest.raises(DayLocked):
        store.start_day(LINE_ID, DAY, [], None, plan, metrics)


def test_an_hour_needs_a_started_day(store):
    with pytest.raises(DayNotStarted):
        store.save_hour(LINE_ID, DAY, 0, "typed", counts(90))


def test_saving_an_hour_again_replaces_it(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    store.save_hour(LINE_ID, DAY, 2, "photo", [StepCount(operation_id=1, pieces=90, read_as=96), StepCount(operation_id=2, pieces=80)])
    day = store.save_hour(LINE_ID, DAY, 2, "typed", counts(91))

    [hour] = day.hours
    assert (hour.hour, hour.label, hour.source) == (2, "10–11", "typed")
    assert [(c.operation_id, c.pieces, c.read_as) for c in hour.counts] == [(1, 91, None)]


def test_hours_come_back_in_order_with_what_the_reader_read(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    store.save_hour(LINE_ID, DAY, 1, "photo", [StepCount(operation_id=3, pieces=70, read_as=10)])
    day = store.save_hour(LINE_ID, DAY, 0, "photo", [StepCount(operation_id=3, pieces=75, read_as=75)])

    assert [h.hour for h in day.hours] == [0, 1]
    assert day.hours[1].counts[0].read_as == 10


def test_a_failed_save_changes_nothing(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    store.save_hour(LINE_ID, DAY, 0, "typed", counts(90))
    with pytest.raises(sqlite3.IntegrityError):
        # The same step twice breaks the counts table's primary key halfway through the save.
        store.save_hour(LINE_ID, DAY, 0, "typed", [StepCount(operation_id=1, pieces=5), StepCount(operation_id=1, pieces=6)])

    assert [c.pieces for c in store.get_day(LINE_ID, DAY).hours[0].counts] == [90]


def test_deleting_a_day_removes_its_hours_and_counts_too(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    store.save_hour(LINE_ID, DAY, 0, "typed", counts(90, 88))

    assert store.delete_day(LINE_ID, DAY)
    assert not store.delete_day(LINE_ID, DAY)
    with sqlite3.connect(store.path) as db:
        for table in ("days", "plans", "hours", "counts"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_an_hour_can_be_marked_unusual(store):
    plan, metrics = standard()
    store.start_day(LINE_ID, DAY, [], None, plan, metrics)
    store.save_hour(LINE_ID, DAY, 0, "typed", counts(90))
    day = store.save_hour(LINE_ID, DAY, 1, "typed", counts(40), unusual=True)
    assert [h.unusual for h in day.hours] == [False, True]


def test_all_days_come_back_oldest_first(store):
    plan, metrics = standard()
    for d in (date(2026, 12, 9), date(2026, 12, 7), date(2026, 12, 8)):
        store.start_day(LINE_ID, d, [], None, plan, metrics)
    store.start_day("line-b", DAY, [], None, plan, metrics)
    assert [d.day.day for d in store.all_days(LINE_ID)] == [7, 8, 9]


def test_the_migrations_folder_has_the_tables():
    assert sorted(f.name for f in MIGRATIONS_DIR.glob("*.sql"))[0] == "001_days.sql"
    assert "CREATE TABLE days" in MIGRATIONS[0]
    for script in MIGRATIONS:
        # storage.py wraps each file in its own transaction, so the files mustn't start or end one
        assert not re.search(r"^\s*(BEGIN|COMMIT|ROLLBACK)\b", script, re.IGNORECASE | re.MULTILINE)


@pytest.mark.parametrize("names", [["001_a.sql", "003_c.sql"], ["001_a.sql", "001_b.sql"], ["1_a.sql"], ["002_b.sql"]])
def test_badly_numbered_migrations_are_refused(tmp_path, names):
    for name in names:
        (tmp_path / name).write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(RuntimeError, match="001_name.sql"):
        load_migrations(tmp_path)


def test_migrations_run_in_number_order(tmp_path):
    folder = tmp_path / "migrations"
    folder.mkdir()
    (folder / "002_more.sql").write_text("ALTER TABLE t ADD COLUMN b INTEGER;", encoding="utf-8")
    (folder / "001_first.sql").write_text("CREATE TABLE t (a INTEGER);", encoding="utf-8")
    assert load_migrations(folder) == ["CREATE TABLE t (a INTEGER);", "ALTER TABLE t ADD COLUMN b INTEGER;"]


def test_a_database_from_newer_code_is_refused(tmp_path):
    path = tmp_path / "newer.db"
    with sqlite3.connect(path) as db:
        db.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 1}")
    with pytest.raises(RuntimeError, match="newer"):
        Store(path)


def test_a_database_from_before_migration_2_is_upgraded_and_keeps_its_hours(tmp_path):
    """Like the database on a laptop that ran the app before hours could be marked unusual."""
    path = tmp_path / "old.db"
    plan, metrics = standard()
    with sqlite3.connect(path) as db:
        db.executescript(f"{MIGRATIONS[0]} PRAGMA user_version = 1;")
        db.execute("INSERT INTO days VALUES (1, ?, ?, '[]', NULL, '2026-12-09T02:00:00+00:00')", (LINE_ID, DAY.isoformat()))
        db.execute(
            "INSERT INTO plans VALUES (1, 0, 'morning', ?, ?, '2026-12-09T02:00:00+00:00')",
            (plan.model_dump_json(), metrics.model_dump_json()),
        )
        db.execute("INSERT INTO hours VALUES (1, 0, 'typed', '2026-12-09T03:00:00+00:00')")
        db.execute("INSERT INTO counts VALUES (1, 0, 1, 90, NULL)")

    day = Store(path).get_day(LINE_ID, DAY)  # opening it runs migration 002

    [hour] = day.hours
    assert (hour.unusual, hour.counts[0].pieces) == (False, 90)
    assert (day.overtime_hours, day.overtime_finished) == (0, 0)  # migration 004
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)


def test_many_requests_can_open_a_new_database_at_once(tmp_path):
    """The app's first page sends its requests together, and each one may open the store: only one
    of them may create the tables, or the others fail with "table days already exists"."""
    path = tmp_path / "new.db"
    together = threading.Barrier(8)

    def open_store(_):
        together.wait()  # all eight start at the same moment
        return Store(path)

    for _ in range(5):  # a race doesn't lose every time: give it several chances
        path.unlink(missing_ok=True)
        with ThreadPoolExecutor(8) as pool:
            stores = list(pool.map(open_store, range(8)))  # re-raises any thread's error
        assert all(s.get_day(LINE_ID, DAY) is None for s in stores)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)


# --- Through the API ---


def plan_json():
    return load_line().standard_plan.model_dump(mode="json")


def test_api_a_day_is_null_until_it_is_started():
    response = client.get("/api/days/2026-12-10")
    assert response.status_code == 200
    assert response.json() is None
    assert client.get("/api/days/2026-12-10/plan").status_code == 404


def test_api_start_a_day_then_read_it_back():
    started = client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    assert started.status_code == 200
    body = client.get("/api/days/2026-12-10").json()
    assert body["day"] == "2026-12-10"
    assert body["line_id"] == load_line().id
    assert body["plans"][0]["metrics"]["output_per_hour"] > 0


def test_api_an_optimized_plan_can_start_the_day():
    absent = ["W08", "W17", "W32"]
    optimized = client.post("/api/plan", json={"absent": absent, "max_moves": 2}).json()["optimized"]["plan"]
    response = client.put("/api/days/2026-12-10", json={"absent": absent, "max_moves": 2, "plan": optimized})
    assert response.status_code == 200
    assert response.json()["absent"] == absent
    assert response.json()["max_moves"] == 2


def test_api_refuses_a_plan_that_gives_an_absent_worker_a_job():
    response = client.put("/api/days/2026-12-10", json={"absent": ["W05"], "plan": plan_json()})
    assert response.status_code == 422
    assert load_line().worker("W05").name in response.json()["detail"]


def test_api_refuses_a_plan_that_breaks_the_rules():
    plan = plan_json()
    first_worker = next(iter(plan["allocations"]))
    plan["allocations"][first_worker] = {"1": 0.9, "2": 0.9}
    response = client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan})
    assert response.status_code == 422
    assert "rules" in response.json()["detail"]


def test_api_refuses_a_plan_that_stops_the_line():
    line = load_line()
    alone = next(
        w.id for w in line.workers
        if evaluate_plan(load_style(), line, without_workers(line.standard_plan, {w.id})).output_per_hour == 0
    )
    plan = without_workers(line.standard_plan, {alone}).model_dump(mode="json")
    response = client.put("/api/days/2026-12-10", json={"absent": [alone], "plan": plan})
    assert response.status_code == 422
    assert "stops the line" in response.json()["detail"]


def test_api_save_an_hour():
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    response = client.put(
        "/api/days/2026-12-10/hours/0",
        json={"source": "photo", "counts": [{"operation_id": 1, "pieces": 92, "read_as": 82}, {"operation_id": 2, "pieces": 90}]},
    )
    assert response.status_code == 200
    [hour] = response.json()["hours"]
    assert hour["label"] == "8–9"
    assert hour["counts"][0] == {"operation_id": 1, "pieces": 92, "read_as": 82}
    assert hour["unusual"] is False


def test_api_save_an_unusual_hour():
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    response = client.put("/api/days/2026-12-10/hours/3", json={"source": "typed", "unusual": True, "counts": [{"operation_id": 1, "pieces": 30}]})
    assert response.json()["hours"][0]["unusual"] is True


@pytest.mark.parametrize(
    ("hour", "body", "expected"),
    [
        (8, {"source": "typed", "counts": [{"operation_id": 1, "pieces": 9}]}, 422),  # only hours 0 to 7
        (0, {"source": "typed", "counts": []}, 422),
        (0, {"source": "typed", "counts": [{"operation_id": 99, "pieces": 9}]}, 422),
        (0, {"source": "typed", "counts": [{"operation_id": 1, "pieces": 1000}]}, 422),
        (0, {"source": "typed", "counts": [{"operation_id": 1, "pieces": -1}]}, 422),
        (0, {"source": "guess", "counts": [{"operation_id": 1, "pieces": 9}]}, 422),
        (0, {"source": "typed", "counts": [{"operation_id": 1, "pieces": 9}, {"operation_id": 1, "pieces": 8}]}, 422),
    ],
)
def test_api_refuses_bad_hours(hour, body, expected):
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    assert client.put(f"/api/days/2026-12-10/hours/{hour}", json=body).status_code == expected


def test_api_an_hour_before_the_day_is_started_is_a_conflict():
    response = client.put("/api/days/2026-12-10/hours/0", json={"source": "typed", "counts": [{"operation_id": 1, "pieces": 9}]})
    assert response.status_code == 409
    assert "morning plan" in response.json()["detail"]


def test_api_the_morning_plan_is_locked_after_the_first_hour():
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    client.put("/api/days/2026-12-10/hours/0", json={"source": "typed", "counts": [{"operation_id": 1, "pieces": 9}]})
    response = client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    assert response.status_code == 409


def test_api_delete_a_day():
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": plan_json()})
    assert client.delete("/api/days/2026-12-10").status_code == 204
    assert client.get("/api/days/2026-12-10").json() is None
    assert client.delete("/api/days/2026-12-10").status_code == 204  # deleting twice is fine


def test_api_refuses_a_date_that_is_not_a_date():
    assert client.get("/api/days/tomorrow").status_code == 422


def test_api_the_saved_plan_comes_back_exactly_not_solved_again():
    absent = ["W08", "W17", "W32"]
    chosen = client.post("/api/plan", json={"absent": absent}).json()["optimized"]
    client.put("/api/days/2026-12-10", json={"absent": absent, "plan": chosen["plan"]})

    for _ in range(3):  # solving again could pick another, equally good seating
        shown = client.get("/api/days/2026-12-10/plan").json()
        assert shown["optimized"]["plan"] == chosen["plan"]
        assert shown["optimized"]["status"] == "saved"
        assert shown["optimized"]["metrics"] == chosen["metrics"]
        assert len(shown["optimized"]["moves"]) == len(chosen["moves"])
        assert shown["usual_after_absence"]["output_per_hour"] < shown["usual_full_line"]["output_per_hour"]
