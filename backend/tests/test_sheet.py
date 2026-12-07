"""The printed hourly sheet: its geometry, the PDF, and that a camera-style reader can find it."""

from datetime import date
from itertools import combinations

import cv2
import numpy as np
import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient

from app.data_loader import load_line, load_style
from app.main import app
from app.sheet_layout import BOX_HEIGHT, BOX_WIDTH, QUIET_ZONE, build_layout, hour_labels
from app.sheet_pdf import build_sheet_pdf, fit, register_fonts, row_texts, text_width

client = TestClient(app)
DAY = date(2026, 12, 7)


@pytest.fixture(scope="module")
def layout():
    return build_layout([op.id for op in load_style().operations], hours=8)


@pytest.fixture(scope="module")
def sheet_pdf():
    style, line = load_style(), load_line()
    return build_sheet_pdf(style, line, line.standard_plan, DAY)


def render(pdf: bytes, dpi: int) -> np.ndarray:
    """The PDF's page as a greyscale image, the way a scanner would see it."""
    page = pdfium.PdfDocument(pdf)[0]
    return np.array(page.render(scale=dpi / 72).to_pil().convert("L"))


# --- layout -----------------------------------------------------------------


def test_hour_labels_skip_lunch():
    assert hour_labels(8) == ["8–9", "9–10", "10–11", "11–12", "12–1", "2–3", "3–4", "4–5"]
    assert hour_labels(3) == ["8–9", "9–10", "10–11"]


def test_one_row_per_operation_and_three_boxes_per_hour(layout):
    assert [row.operation_id for row in layout.rows] == list(range(1, 34))
    assert len(layout.all_boxes()) == 33 * 8 * 3


def test_boxes_sit_inside_the_table_and_never_overlap(layout):
    boxes = layout.all_boxes()
    assert all(layout.table.contains(box) for box in boxes)
    for row in layout.rows:
        row_boxes = [box for hour in row.boxes for box in hour]
        assert all(row.rect.contains(box) for box in row_boxes)
        assert not any(a.overlaps(b) for a, b in combinations(row_boxes, 2))


def test_boxes_are_big_enough_to_write_in(layout):
    assert all(box.width >= BOX_WIDTH and box.height >= BOX_HEIGHT for box in layout.all_boxes())


def test_markers_sit_in_the_corners_with_clear_paper_around_them(layout):
    assert [m.id for m in layout.markers] == [0, 1, 2, 3]
    for marker in layout.markers:
        assert layout.page.contains(marker.rect.grown(QUIET_ZONE))
        clear = marker.rect.grown(QUIET_ZONE)
        assert not clear.overlaps(layout.table)
        assert not clear.overlaps(layout.header)
        assert not clear.overlaps(layout.footer)


def test_layout_refuses_what_does_not_fit():
    with pytest.raises(ValueError, match="at most"):
        build_layout(list(range(1, 61)))
    with pytest.raises(ValueError, match="hours"):
        build_layout([1, 2, 3], hours=12)


# --- text on the sheet -------------------------------------------------------


def test_rows_name_who_sits_where():
    style, line = load_style(), load_line()
    rows = row_texts(style, line, line.standard_plan)
    assert rows[0].job == "Care label attach with back part"
    assert rows[0].workers == "Sumaiya"
    # Operation 5 has two people in the usual plan.
    assert rows[4].workers.count(",") == 1


def test_long_text_is_shrunk_then_cut():
    register_fonts()
    text, size = fit("Button attach position mark at lower placket", "AnekBangla-SemiBold", 7.5, 40, 6.25)
    assert size == 6.25
    assert text.endswith("…")
    assert text_width(text, "AnekBangla-SemiBold", size) <= 40


# --- the PDF -----------------------------------------------------------------


def test_pdf_is_one_a4_page(sheet_pdf):
    assert sheet_pdf.startswith(b"%PDF")
    document = pdfium.PdfDocument(sheet_pdf)
    assert len(document) == 1
    width, height = document[0].get_size()
    assert round(width * 25.4 / 72) == 210
    assert round(height * 25.4 / 72) == 297


@pytest.mark.parametrize("dpi", [100, 200])
def test_a_reader_finds_all_four_markers_where_the_layout_says(sheet_pdf, layout, dpi):
    image = render(sheet_pdf, dpi)
    detector = cv2.aruco.ArucoDetector(
        cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), cv2.aruco.DetectorParameters()
    )
    corners, ids, _ = detector.detectMarkers(image)
    assert ids is not None
    found = {int(i): c.reshape(4, 2) for i, c in zip(ids.ravel(), corners, strict=True)}
    assert sorted(found) == [0, 1, 2, 3]

    px_per_mm = dpi / 25.4
    for marker in layout.markers:
        expected = np.array(marker.corners) * px_per_mm
        assert np.abs(found[marker.id] - expected).max() < 2.0  # pixels


def test_boxes_are_drawn_exactly_where_the_layout_says(sheet_pdf, layout):
    dpi = 200
    image = render(sheet_pdf, dpi)
    px = dpi / 25.4
    for box in (layout.box(0, 0, 0), layout.box(16, 4, 1), layout.box(32, 7, 2)):
        # The middle of an empty box is paper...
        assert image[round((box.y + box.height / 2) * px), round((box.x + box.width / 2) * px)] > 240
        # ...and its left edge has a grey line on it.
        edge = image[round((box.y + box.height / 2) * px), round(box.x * px) - 2 : round(box.x * px) + 3]
        assert edge.min() < 200


def test_same_plan_and_day_give_the_same_file():
    style, line = load_style(), load_line()
    assert build_sheet_pdf(style, line, line.standard_plan, DAY) == build_sheet_pdf(style, line, line.standard_plan, DAY)


# --- the endpoint ------------------------------------------------------------


def test_sheet_endpoint_returns_a_pdf_download():
    plan = client.post("/api/plan", json={"absent": ["W08"]}).json()["optimized"]["plan"]
    response = client.post("/api/sheet", json={"plan": plan, "day": "2026-12-07"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert 'filename="hourly-sheet-2026-12-07.pdf"' in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF")


def test_sheet_endpoint_rejects_unknown_workers_and_operations():
    bad_worker = client.post("/api/sheet", json={"plan": {"allocations": {"W99": {"1": 1}}}, "day": "2026-12-07"})
    assert bad_worker.status_code == 422
    assert "W99" in bad_worker.json()["detail"]
    bad_operation = client.post("/api/sheet", json={"plan": {"allocations": {"W01": {"99": 1}}}, "day": "2026-12-07"})
    assert bad_operation.status_code == 422
    assert "99" in bad_operation.json()["detail"]
