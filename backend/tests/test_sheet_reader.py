"""Reading a photo of the hourly sheet, tested on fake photos (see synthetic.py)."""

from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.digit_model import load_digit_model
from app.main import app
from app.sheet_layout import layout_for
from app.sheet_pdf import build_sheet_pdf
from app.sheet_reader import SheetPhotoError, SheetReading, clean_box, read_sheet_photo
from synthetic import cover, photograph, random_values, render, write_numbers

client = TestClient(app)
HOURS_WRITTEN = [0, 1, 2]  # a sheet photographed at 11, with three hours filled in


@pytest.fixture(scope="module")
def layout():
    return layout_for(load_style(), load_line())


@pytest.fixture(scope="module")
def blank(layout):
    style, line = load_style(), load_line()
    return render(build_sheet_pdf(style, line, line.standard_plan, date(2026, 12, 8)))


@pytest.fixture(scope="module")
def values(layout):
    return random_values(layout, HOURS_WRITTEN, seed=1)


@pytest.fixture(scope="module")
def written(blank, layout, values):
    return write_numbers(blank, layout, values, seed=2)


def score(reading: SheetReading, layout, values) -> dict:
    """Compare a reading with what was written."""
    row_of = {row.operation_id: i for i, row in enumerate(layout.rows)}
    result = {"right": 0, "wrong": 0, "wrong_unflagged": 0, "ghosts": 0}
    for cell in reading.cells:
        truth = values.get((row_of[cell.operation_id], cell.hour))
        if truth is None:
            result["ghosts"] += cell.value is not None  # an empty cell read as a number
        elif cell.value == truth:
            result["right"] += 1
        else:
            result["wrong"] += 1
            result["wrong_unflagged"] += not cell.needs_check
    return result


@pytest.mark.parametrize(
    "camera",
    [
        pytest.param({"tilt": 0, "shadow": 0, "blur": 0, "noise": 0}, id="flat-scan"),
        pytest.param({"tilt": 0.05, "shadow": 0.35, "blur": 0.8}, id="phone"),
        pytest.param({"turns": 2, "tilt": 0.07, "shadow": 0.5, "blur": 1.1, "noise": 6}, id="upside-down-dim"),
        pytest.param({"turns": 1, "bend": 2.0, "shadow": 0.4}, id="sideways-bent-2mm"),
        pytest.param({"turns": 3, "bend": 3.0}, id="bent-3mm"),
    ],
)
def test_reads_every_number_in_a_photo(written, layout, values, camera):
    reading = read_sheet_photo(photograph(written, seed=3, **camera), layout, load_digit_model())
    result = score(reading, layout, values)
    assert result == {"right": len(values), "wrong": 0, "wrong_unflagged": 0, "ghosts": 0}
    assert reading.filled == len(values)
    assert reading.markers_found == [0, 1, 2, 3]
    assert reading.needs_check <= 10  # flagging everything would be useless


def test_a_blank_sheet_reads_as_blank(blank, layout):
    reading = read_sheet_photo(photograph(blank, seed=4), layout, load_digit_model())
    assert reading.filled == 0
    assert reading.needs_check == 0


def test_three_corner_markers_are_enough(written, layout, values):
    photo = photograph(cover(written, layout, [1]), seed=5)
    reading = read_sheet_photo(photo, layout, load_digit_model())
    assert reading.markers_found == [0, 2, 3]
    assert score(reading, layout, values)["right"] == len(values)


def test_two_markers_is_an_error_naming_the_missing_corners(written, layout):
    photo = photograph(cover(written, layout, [1, 2]), seed=6)
    with pytest.raises(SheetPhotoError, match="missing top right, bottom right"):
        read_sheet_photo(photo, layout, load_digit_model())


def test_something_that_is_not_a_photo(layout):
    with pytest.raises(SheetPhotoError, match="isn't a photo"):
        read_sheet_photo(b"not an image", layout, load_digit_model())


def test_a_photo_without_a_sheet(layout):
    rng = np.random.default_rng(0)
    noise = (rng.random((900, 700)) * 255).astype(np.uint8)
    import cv2

    _, jpeg = cv2.imencode(".jpg", noise)
    with pytest.raises(SheetPhotoError, match="corner squares"):
        read_sheet_photo(jpeg.tobytes(), layout, load_digit_model())


def test_cleaning_ignores_specks_and_frame_slivers():
    box = np.zeros((38, 32), np.float32)
    box[10, 10] = 1.0  # a speck of dust
    box[:, 0:2] = 0.4  # the printed frame, pushed into the crop by a bent page
    assert clean_box(box).patch is None


def test_cleaning_frames_a_digit_like_mnist():
    box = np.zeros((38, 32), np.float32)
    box[6:32, 14:18] = 0.6  # a "1", in a faint pen
    patch = clean_box(box).patch
    assert patch.shape == (28, 28)
    rows, cols = np.nonzero(patch > 0.1)
    assert rows.max() - rows.min() + 1 == 20  # the tall side is fitted to 20 pixels
    assert abs(np.average(np.arange(28), weights=patch.sum(axis=1)) - 14) < 1  # centred
    assert patch.max() == pytest.approx(1.0, abs=0.05)  # faint pen made bold


def test_photo_endpoint_returns_every_cell(written):
    photo = photograph(written, seed=7)
    response = client.post("/api/sheet/photo", content=photo, headers={"Content-Type": "image/jpeg"})
    assert response.status_code == 200
    body = response.json()
    assert body["filled"] == 99
    assert len(body["cells"]) == 33 * 8
    first = body["cells"][0]
    assert first["operation_id"] == 1 and first["hour_label"] == "8–9"
    assert len(first["digits"]) == 3


def test_photo_endpoint_explains_what_went_wrong():
    empty = client.post("/api/sheet/photo", content=b"", headers={"Content-Type": "image/jpeg"})
    assert empty.status_code == 422
    garbage = client.post("/api/sheet/photo", content=b"hello", headers={"Content-Type": "image/jpeg"})
    assert garbage.status_code == 422
    assert "JPEG" in garbage.json()["detail"]
