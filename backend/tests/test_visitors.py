"""The public demo with many visitors (app/visitors.py), and what one small server can take."""

import threading
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

import app.demo as demo
import app.main as main
from app import visitors
from app.data_loader import load_line, load_style
from app.demo import build_demo, fill_demo, sample_photo
from app.hour_analysis import analyse_day
from app.optimizer import NoFeasiblePlan, SolverTimedOut
from app.skill_learning import learn
from app.storage import StepCount, Store

client = TestClient(main.app)
DHAKA, NEW_YORK = date(2026, 12, 27), date(2026, 12, 26)  # the same moment, two dates


@pytest.fixture
def public_demo(tmp_path, monkeypatch):
    """Demo mode with the real get_store, its databases in a temporary folder."""
    monkeypatch.setenv("LINESATHI_DEMO", "1")
    monkeypatch.setenv("LINESATHI_DB", str(tmp_path / "demo.db"))
    main.app.dependency_overrides.pop(main.get_store, None)
    return tmp_path / "demo-visitors"


def visitor(letter: str, day: date) -> dict[str, str]:
    return {"X-Demo-Visitor": letter * 32, "X-Demo-Day": day.isoformat()}


def hours_saved(who: dict[str, str]) -> int:
    return len(client.get(f"/api/days/{who['X-Demo-Day']}", headers=who).json()["hours"])


def save_hour(who: dict[str, str], hour: int) -> None:
    counts = [{"operation_id": op.id, "pieces": 120} for op in load_style().operations]
    answer = client.put(f"/api/days/{who['X-Demo-Day']}/hours/{hour}", json={"source": "typed", "counts": counts}, headers=who)
    assert answer.status_code == 200


def test_two_visitors_dont_see_or_reset_each_other(public_demo):
    a, b = visitor("a", DHAKA), visitor("b", DHAKA)
    for who in (a, b):
        assert client.post(f"/api/demo/open?day={DHAKA}", headers=who).json()["enabled"]
    save_hour(a, 2)
    assert (hours_saved(a), hours_saved(b)) == (3, 2)
    client.post(f"/api/demo/reset?day={DHAKA}", headers=b)
    assert hours_saved(a) == 3, "b's reset is b's own"


def test_a_visitor_in_another_time_zone_changes_nothing_for_the_first(public_demo):
    a, b = visitor("a", DHAKA), visitor("b", NEW_YORK)
    client.post(f"/api/demo/open?day={DHAKA}", headers=a)
    save_hour(a, 2)
    client.post(f"/api/demo/open?day={NEW_YORK}", headers=b)
    assert hours_saved(a) == 3 and hours_saved(b) == 2
    assert client.get(f"/api/days/{DHAKA}/plan", headers=a).status_code == 200


def test_a_page_left_open_works_after_the_server_forgot_its_files(public_demo):
    """A free server loses its files when it sleeps. The next tap isn't an open, and still finds a demo."""
    a = visitor("a", DHAKA)
    client.post(f"/api/demo/open?day={DHAKA}", headers=a)
    for copy in public_demo.iterdir():
        copy.unlink()
    assert client.get(f"/api/days/{DHAKA}/plan", headers=a).status_code == 200


def test_a_strange_id_never_reaches_a_file_name(public_demo):
    for bad in ("../../linesathi", "a" * 31, "A" * 32, "a" * 33):
        client.get(f"/api/days/{DHAKA}", headers={"X-Demo-Visitor": bad, "X-Demo-Day": DHAKA.isoformat()})
        with pytest.raises(ValueError):
            visitors.visitor_store(bad, DHAKA)
    assert not public_demo.exists()


def test_outside_the_demo_the_headers_mean_nothing(public_demo, monkeypatch):
    monkeypatch.delenv("LINESATHI_DEMO")
    main.default_store.cache_clear()
    try:
        assert client.get(f"/api/days/{DHAKA}", headers=visitor("a", DHAKA)).json() is None
    finally:
        main.default_store.cache_clear()
    assert not public_demo.exists()


def test_only_the_latest_visitors_are_kept(public_demo, monkeypatch):
    monkeypatch.setattr(visitors, "MAX_VISITORS", 2)
    for letter in "abc":
        visitors.visitor_store(letter * 32, DHAKA)
        time.sleep(0.02)
    assert sorted(f.stem[0] for f in public_demo.glob("*.db")) == ["b", "c"]


def test_a_copied_demo_is_the_built_demo(store, tmp_path):
    built = Store(tmp_path / "built.db")
    build_demo(built, DHAKA)
    fill_demo(store, DHAKA)
    line_id = load_line().id
    assert store.all_days(line_id) == built.all_days(line_id)
    mine, theirs = store.current_order(line_id), built.current_order(line_id)
    assert mine.model_dump(exclude={"created_at"}) == theirs.model_dump(exclude={"created_at"})


def test_reading_during_a_reset_sees_a_whole_demo(store):
    """It used to find a day in the list, then fail because the reset had just deleted it."""
    line_id = load_line().id
    fill_demo(store, DHAKA)
    stop, seen, errors = threading.Event(), [], []

    def read():
        while not stop.is_set():
            try:
                seen.append(len(store.all_days(line_id)))
            except Exception as error:  # noqa: BLE001  (any error at all is the failure this looks for)
                errors.append(repr(error))

    readers = [threading.Thread(target=read) for _ in range(2)]
    for r in readers:
        r.start()
    resets, give_up = 0, time.monotonic() + 20
    while (resets < 15 or len(seen) < 20) and not errors and time.monotonic() < give_up:
        fill_demo(store, DHAKA)
        resets += 1
    stop.set()
    for r in readers:
        r.join()
    assert errors == [] and len(seen) >= 20 and set(seen) == {13}


def test_the_demo_is_built_once_for_everyone(public_demo, monkeypatch):
    demo._demo_contents.cache_clear()
    built = []
    real = demo.build_demo
    monkeypatch.setattr(demo, "build_demo", lambda *args: (built.append(1), real(*args)))
    threads = [threading.Thread(target=visitors.visitor_store, args=(letter * 32, DHAKA)) for letter in "abc"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1 and len(list(public_demo.glob("*.db"))) == 3


# --- One big picture at a time -------------------------------------------------------


def test_two_sample_photos_at_once_are_drawn_once(store, monkeypatch):
    """Two visitors asking together used to draw two photos side by side, which crashed the 512 MB server."""
    fill_demo(store, DHAKA)
    demo._photos.clear()
    real, drawing, most = demo.photograph, [], []

    def slow(*args, **kwargs):
        drawing.append(1)
        most.append(len(drawing))
        time.sleep(0.2)
        try:
            return real(*args, **kwargs)
        finally:
            drawing.pop()

    monkeypatch.setattr(demo, "photograph", slow)
    photos = []
    threads = [threading.Thread(target=lambda: photos.append(sample_photo(store, DHAKA))) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most == [1], "drawn once, and never two at a time"
    assert len(photos) == 3 and photos[0] == photos[1] == photos[2]


def test_a_photo_is_read_only_when_no_other_picture_is_in_memory(store, monkeypatch):
    import app.hour_review as hour_review
    import app.sheet_reader as sheet_reader
    from app.machine import ONE_PICTURE

    held = []

    def look(*args):
        held.append(ONE_PICTURE.locked())
        raise sheet_reader.SheetPhotoError("enough")

    monkeypatch.setattr(hour_review, "straighten_photo", look)
    monkeypatch.setattr(sheet_reader, "straighten_photo", look)
    for read in (lambda: hour_review.review_photo(b"", None, None, None), lambda: sheet_reader.read_sheet_photo(b"", None, None)):
        with pytest.raises(sheet_reader.SheetPhotoError):
            read()
    assert held == [True, True] and not ONE_PICTURE.locked()


# --- What the screen may say about a hurried plan ------------------------------------


@pytest.mark.parametrize("rushed", [False, True])
def test_keeping_someone_gets_no_price_when_the_server_ran_out_of_time(store, monkeypatch, rushed):
    """The live demo said keeping Alamgir "costs 34 shirts an hour". It costs nothing: the search was cut short."""
    real = main.balance_line

    def hurried(style, line, absent, settings):
        result = real(style, line, absent, settings=settings)
        return result.model_copy(update={"rushed": rushed and bool(settings.keep)})

    monkeypatch.setattr(main, "balance_line", hurried)
    answer = client.post("/api/plan", json={"absent": [], "keep": ["W10"]}).json()
    assert answer["optimized"]["rushed"] is rushed
    assert (answer["if_nobody_kept"] is None) is rushed


def test_a_search_cut_short_on_a_small_server_says_so(monkeypatch):
    from app.optimizer import BalanceSettings, solve_line

    style, line = load_style(), load_line()
    monkeypatch.setenv("LINESATHI_CPUS", "1")
    monkeypatch.setenv("LINESATHI_SOLVER_TIME_FACTOR", "1")
    assert solve_line(style, line, settings=BalanceSettings(max_moves=0)).rushed is False, "a small question, finished"
    cut_short = solve_line(style, line, settings=BalanceSettings(time_limit_seconds=1.5))
    assert cut_short.status == "feasible" and cut_short.rushed is True


def test_running_out_of_time_is_not_called_impossible(store, monkeypatch):
    def fail(error):
        def balance(*args, **kwargs):
            raise error

        return balance

    monkeypatch.setattr(main, "balance_line", fail(SolverTimedOut("no plan within 2.0 s")))
    late = client.post("/api/plan", json={"absent": []})
    assert late.status_code == 503 and "ran out of time" in late.json()["detail"]
    monkeypatch.setattr(main, "balance_line", fail(NoFeasiblePlan("Nobody can do step 7")))
    assert client.post("/api/plan", json={"absent": []}).status_code == 409


# --- "4 short", and "made its target" ------------------------------------------------


def test_a_few_short_is_not_called_making_the_target(store):
    """After the demo's suggested change, its next hour finishes 120 of 124: close, but not made."""
    style, line = load_style(), load_line()
    fill_demo(store, DHAKA)
    speeds = learn(style, line, store.all_days(line.id), before=DHAKA).line
    change = analyse_day(style, speeds, store.get_day(line.id, DHAKA)).suggestion
    store.change_plan(line.id, DHAKA, 2, change.plan, main.evaluate_plan(style, speeds, change.plan))
    record = store.get_day(line.id, DHAKA)
    counts = demo.sample_hour(style, line, demo.load_demo(), record, 2)

    def reason(finished: int) -> str:
        last = [StepCount(operation_id=counts[-1].operation_id, pieces=finished)]
        store.save_hour(line.id, DHAKA, 2, "photo", [*counts[:-1], *last], False)
        return analyse_day(style, speeds, store.get_day(line.id, DHAKA)).no_suggestion_reason

    assert counts[-1].pieces == 120
    assert reason(120) == "near_target"
    assert reason(124) == "on_target"
