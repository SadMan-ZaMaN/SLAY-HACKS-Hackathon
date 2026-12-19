"""Turns a photo of the hourly sheet into something a supervisor can check in a minute.

The sheet reader (sheet_reader.py) reads every box on the page. For one started day,
this module then:
- keeps only the hours that have numbers on the sheet but aren't saved yet;
- adds two checks the reader can't make on its own:
    too_high  a number far above what the step can make in an hour, even if the
              digit model was sure of every digit (a 1 read as 7 turns 137 into 737)
    missing   a step with no number, in an hour where other steps have numbers
- cuts out a small picture of each step's boxes, so the supervisor can compare the
  number with the handwriting without hunting for it on the paper.

Nothing is saved here. The supervisor corrects and confirms first, and the app then
saves the hour with PUT /api/days/{day}/hours/{hour}.
"""

from __future__ import annotations

import base64
import time
from typing import Literal

import cv2
import numpy as np
from pydantic import BaseModel, Field

from app.machine import ONE_PICTURE
from app.digit_model import DigitModel
from app.sheet_layout import SheetLayout, SheetRow
from app.sheet_reader import px, read_straightened, straighten_photo
from app.storage import DayRecord, PlanRecord

TOO_HIGH = 1.5  # a number above 1.5 x the step's hourly capacity is questioned
PICTURE_MARGIN_MM = 1.2  # paper shown around the boxes, so a digit that strays over the edge is still visible
PICTURE_QUALITY = 80  # JPEG quality: about 2 KB per picture, sharp enough to read

Reason = Literal["unsure", "faint", "gap", "too_high", "missing"]


class ReviewCell(BaseModel):
    operation_id: int
    value: int | None = Field(description="What the reader read, or null if the boxes are empty.")
    needs_check: bool
    reasons: list[Reason] = Field(
        description=(
            "unsure, faint, gap: from the reader. too_high: far above what the step can make in an hour. "
            "missing: no number, in an hour where other steps have one."
        )
    )
    capacity: float = Field(description="Pieces per hour the step can make under the plan in force that hour.")
    picture: str = Field(description="The step's boxes for this hour as photographed, as a JPEG data URL.")


class HourReview(BaseModel):
    hour: int
    label: str
    needs_check: int = Field(description="How many steps a person should look at.")
    cells: list[ReviewCell] = Field(description="One per step, in sewing order.")


class PhotoReview(BaseModel):
    hours: list[HourReview] = Field(description="Hours with numbers on the sheet that aren't saved yet, in order.")
    already_saved: list[int] = Field(description="Hours with numbers on the sheet that were saved before. They stay as saved.")
    markers_found: list[int]
    seconds: float


def plan_in_force(day: DayRecord, hour: int) -> PlanRecord:
    """The plan the line was working to during this hour."""
    return [p for p in day.plans if p.from_hour <= hour][-1]


def sanity_reasons(value: int | None, capacity: float) -> list[Reason]:
    if value is None:
        return ["missing"]
    if value > capacity * TOO_HIGH:
        return ["too_high"]
    return []


def whiten(picture: np.ndarray) -> np.ndarray:
    """Stretch the greys so the paper is white and the darkest marks are black.

    Room light makes paper look grey in a photo; on screen, white paper with
    black ink is quicker to read. The printed box frames are always in the
    picture, so even empty boxes have something dark to anchor the stretch.
    """
    paper = float(np.percentile(picture, 75))
    dark = min(float(np.percentile(picture, 1)), paper - 60)  # never stretch a nearly flat picture into noise
    return np.clip((picture.astype(np.float32) - dark) / (paper - dark) * 255, 0, 255).astype(np.uint8)


def boxes_picture(page: np.ndarray, row: SheetRow, hour: int, offset: np.ndarray) -> str:
    """A JPEG of one step's boxes for one hour, cut from the straightened page."""
    first, last = row.boxes[hour][0], row.boxes[hour][-1]
    dx, dy = (int(v) for v in offset)
    x0, x1 = px(first.x - PICTURE_MARGIN_MM) + dx, px(last.right + PICTURE_MARGIN_MM) + dx
    y0, y1 = px(first.y - PICTURE_MARGIN_MM) + dy, px(first.bottom + PICTURE_MARGIN_MM) + dy
    height, width = page.shape[:2]
    picture = whiten(page[max(0, y0) : min(height, y1), max(0, x0) : min(width, x1)])
    ok, jpeg = cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, PICTURE_QUALITY])
    assert ok, "OpenCV can always encode a greyscale crop"
    return "data:image/jpeg;base64," + base64.b64encode(jpeg.tobytes()).decode("ascii")


def review_photo(data: bytes, layout: SheetLayout, model: DigitModel, day: DayRecord) -> PhotoReview:
    """Read a sheet photo for a started day and prepare its new hours for checking."""
    with ONE_PICTURE:
        return _review_photo(data, layout, model, day)


def _review_photo(data: bytes, layout: SheetLayout, model: DigitModel, day: DayRecord) -> PhotoReview:
    started = time.perf_counter()
    sheet = straighten_photo(data, layout)
    cells = read_straightened(sheet, layout, model)

    saved = {h.hour for h in day.hours}
    with_numbers = sorted({c.hour for c in cells if c.value is not None})
    row_of = {row.operation_id: r for r, row in enumerate(layout.rows)}

    hours = []
    for hour in (h for h in with_numbers if h not in saved):
        capacity = {c.operation_id: c.capacity for c in plan_in_force(day, hour).metrics.capacities}
        reviewed = []
        for cell in (c for c in cells if c.hour == hour):
            r = row_of[cell.operation_id]
            reasons: list[Reason] = [*cell.reasons, *sanity_reasons(cell.value, capacity[cell.operation_id])]  # type: ignore[list-item]
            reviewed.append(
                ReviewCell(
                    operation_id=cell.operation_id,
                    value=cell.value,
                    needs_check=bool(reasons),
                    reasons=reasons,
                    capacity=round(capacity[cell.operation_id], 1),
                    picture=boxes_picture(sheet.page, layout.rows[r], hour, sheet.offsets[r, hour]),
                )
            )
        hours.append(
            HourReview(
                hour=hour,
                label=layout.hours[hour].label,
                needs_check=sum(c.needs_check for c in reviewed),
                cells=reviewed,
            )
        )

    return PhotoReview(
        hours=hours,
        already_saved=[h for h in with_numbers if h in saved],
        markers_found=list(sheet.markers_found),
        seconds=round(time.perf_counter() - started, 3),
    )
