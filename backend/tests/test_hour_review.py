"""Checking a photo of the sheet for a started day (see hour_review.py)."""

import base64
from datetime import date, datetime, timezone

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.digit_model import load_digit_model
from app.hour_review import TOO_HIGH, plan_in_force, review_photo, sanity_reasons
from app.line_math import evaluate_plan
from app.main import app
from app.sheet_layout import layout_for
from app.sheet_pdf import build_sheet_pdf
from app.storage import DayRecord, PlanRecord, StepCount
from synthetic import photograph, random_values, render, write_numbers

client = TestClient(app)
DAY = date(2026, 12, 10)
TOO_HIGH_ROW = 0  # step 1 gets an impossible 900 in the second hour
BLANK_ROW = 5  # step 6 is left empty in the second hour


@pytest.fixture(scope="module")
def layout():
    return layout_for(load_style(), load_line())


@pytest.fixture(scope="module")
def values(layout):
    """Two hours written on the sheet: 8–9 (saved before the photo) and 9–10 (new)."""
    written = random_values(layout, [0, 1], seed=11)
    written[(TOO_HIGH_ROW, 1)] = 900
    del written[(BLANK_ROW, 1)]
    return written


@pytest.fixture(scope="module")
def photo(layout, values):
    style, line = load_style(), load_line()
    blank = render(build_sheet_pdf(style, line, line.standard_plan, DAY))
    return photograph(write_numbers(blank, layout, values, seed=12), seed=13)


def start(store, hours_saved=()):
    style, line = load_style(), load_line()
    store.start_day(line.id, DAY, [], None, line.standard_plan, evaluate_plan(style, line, line.standard_plan))
    for hour in hours_saved:
        store.save_hour(line.id, DAY, hour, "photo", [StepCount(operation_id=1, pieces=100)])
    return store.get_day(line.id, DAY)


def test_only_new_hours_are_offered_for_checking(store, layout, photo):
    review = review_photo(photo, layout, load_digit_model(), start(store, hours_saved=[0]))
    assert review.already_saved == [0]
    assert [h.hour for h in review.hours] == [1]
    assert review.hours[0].label == "9–10"
    assert len(review.hours[0].cells) == len(layout.rows)


def test_every_number_is_read_and_the_odd_ones_are_flagged(store, layout, photo, values):
    day = start(store, hours_saved=[0])
    [hour] = review_photo(photo, layout, load_digit_model(), day).hours
    capacity = {c.operation_id: c.capacity for c in day.plans[0].metrics.capacities}

    for r, cell in enumerate(hour.cells):
        truth = values.get((r, 1))
        assert cell.value == truth, f"step {cell.operation_id}"
        if r == TOO_HIGH_ROW:
            assert "too_high" in cell.reasons
        elif r == BLANK_ROW:
            assert cell.reasons == ["missing"]
        else:
            assert ("too_high" in cell.reasons) == (truth > capacity[cell.operation_id] * TOO_HIGH)
        assert cell.needs_check == bool(cell.reasons)
    assert hour.needs_check == sum(c.needs_check for c in hour.cells)
    assert hour.needs_check <= 6  # the two planted problems, plus at most a few unsure digits


def test_each_step_comes_with_a_picture_of_its_boxes(store, layout, photo):
    [hour] = review_photo(photo, layout, load_digit_model(), start(store, hours_saved=[0])).hours
    for cell in hour.cells:
        prefix, encoded = cell.picture.split(",", 1)
        assert prefix == "data:image/jpeg;base64"
        picture = cv2.imdecode(np.frombuffer(base64.b64decode(encoded), np.uint8), cv2.IMREAD_GRAYSCALE)
        assert 130 <= picture.shape[1] <= 150 and 60 <= picture.shape[0] <= 70  # three boxes plus a margin, at 8 px/mm
        assert len(encoded) < 6000  # small enough to send 33 at once

    written, blank = hour.cells[TOO_HIGH_ROW].picture, hour.cells[BLANK_ROW].picture
    darkness = lambda p: 255 - cv2.imdecode(np.frombuffer(base64.b64decode(p.split(",")[1]), np.uint8), 0)[12:-12, 12:-12].mean()
    assert darkness(written) > darkness(blank) + 10  # the 900's ink shows; the empty boxes are plain paper


def test_a_sheet_with_every_hour_saved_offers_nothing(store, layout, photo):
    review = review_photo(photo, layout, load_digit_model(), start(store, hours_saved=[0, 1]))
    assert review.hours == []
    assert review.already_saved == [0, 1]


@pytest.mark.parametrize(
    ("value", "capacity", "expected"),
    [(None, 100, ["missing"]), (151, 100, ["too_high"]), (150, 100, []), (0, 100, []), (90, 100, [])],
)
def test_sanity_reasons(value, capacity, expected):
    assert sanity_reasons(value, capacity) == expected


def test_the_plan_in_force_is_the_latest_one_started_by_that_hour():
    style, line = load_style(), load_line()
    metrics = evaluate_plan(style, line, line.standard_plan)
    now = datetime.now(timezone.utc)
    plans = [
        PlanRecord(from_hour=0, reason="morning", plan=line.standard_plan, metrics=metrics, created_at=now),
        PlanRecord(from_hour=3, reason="change", plan=line.standard_plan, metrics=metrics, created_at=now),
    ]
    day = DayRecord(day=DAY, line_id=line.id, absent=[], max_moves=None, started_at=now, plans=plans, hours=[])
    assert [plan_in_force(day, h).from_hour for h in range(5)] == [0, 0, 0, 3, 3]


# --- Through the API ---


def test_api_a_photo_needs_a_started_day(photo):
    response = client.post("/api/days/2026-12-10/photo", content=photo, headers={"Content-Type": "image/jpeg"})
    assert response.status_code == 409


def test_api_review_a_photo(photo):
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": load_line().standard_plan.model_dump(mode="json")})
    response = client.post("/api/days/2026-12-10/photo", content=photo, headers={"Content-Type": "image/jpeg"})
    assert response.status_code == 200
    body = response.json()
    assert [h["label"] for h in body["hours"]] == ["8–9", "9–10"]
    assert body["markers_found"] == [0, 1, 2, 3]


def test_api_something_that_is_not_a_photo():
    client.put("/api/days/2026-12-10", json={"absent": [], "plan": load_line().standard_plan.model_dump(mode="json")})
    response = client.post("/api/days/2026-12-10/photo", content=b"hello", headers={"Content-Type": "image/jpeg"})
    assert response.status_code == 422
    assert "isn't a photo" in response.json()["detail"]


def test_api_the_line_lists_its_hours():
    assert client.get("/api/line").json()["hour_labels"] == ["8–9", "9–10", "10–11", "11–12", "12–1", "2–3", "3–4", "4–5"]
