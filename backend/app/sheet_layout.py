"""Where everything sits on the printed hourly sheet, in millimetres.

This file is the single source of truth for the sheet's geometry. The PDF
writer (sheet_pdf.py) draws from it, and the photo reader crops the digit boxes
out of a photo with it, so the two can never disagree about where a box is.

Coordinates work like an image: origin at the page's top-left corner, x grows
to the right, y grows down, all in millimetres. (PDF itself counts from the
bottom-left in points; sheet_pdf.py does that conversion in one place.)

The page, top to bottom:

    [marker 0]  title, line, date, how to write   [marker 1]
    step / job / worker | 8–9 | 9–10 | ... | 4–5          <- hour header
    01 Care label ...   | □□□ | □□□  | ... | □□□          <- one row per operation
    ...
    [marker 3]  how to photograph, layout version [marker 2]

The four corner squares are ArUco markers: printed black-and-white codes that
OpenCV can find in a photo and tell apart by id. Knowing where all four are in
the photo, and where they are on this page, lets the reader undo the camera's
angle and look at the sheet as if it were scanned flat.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain import Line, Style

LAYOUT_VERSION = 1

PAGE_WIDTH = 210.0  # A4 portrait
PAGE_HEIGHT = 297.0
MARGIN = 10.0  # most home and office printers can't print closer to the edge

MARKER_SIZE = 16.0
MARKER_DICTIONARY = "DICT_4X4_50"  # 4x4 data bits plus a 1-bit black border = 6x6 modules
MARKER_MODULES = 6
QUIET_ZONE = MARKER_SIZE / MARKER_MODULES  # keep one module of plain paper around each marker

DIGITS_PER_HOUR = 3  # up to 999 pieces an hour, far above any one station
MAX_HOURS = 8
FIRST_HOUR = 8  # the shift starts at 8
LUNCH_AFTER = 5  # lunch after the fifth working hour (1 to 2)

LABEL_COLUMN_WIDTH = 54.0  # step number, job and worker names
HOUR_HEADER_HEIGHT = 8.0
GAP = 4.0  # between header band, table and footer band

BOX_WIDTH = 4.9
BOX_HEIGHT = 5.6
BOX_GAP = 0.4  # between the three boxes of one hour
MIN_ROW_HEIGHT = 6.5  # boxes plus room for the pen to wander
MAX_ROW_HEIGHT = 9.0


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    def contains(self, other: Rect) -> bool:
        eps = 1e-9
        return (
            other.x >= self.x - eps
            and other.y >= self.y - eps
            and other.right <= self.right + eps
            and other.bottom <= self.bottom + eps
        )

    def overlaps(self, other: Rect) -> bool:
        return self.x < other.right and other.x < self.right and self.y < other.bottom and other.y < self.bottom

    def grown(self, by: float) -> Rect:
        return Rect(self.x - by, self.y - by, self.width + 2 * by, self.height + 2 * by)


@dataclass(frozen=True)
class Marker:
    id: int
    rect: Rect

    @property
    def corners(self) -> tuple[tuple[float, float], ...]:
        """Top-left, top-right, bottom-right, bottom-left: the order OpenCV reports."""
        r = self.rect
        return ((r.x, r.y), (r.right, r.y), (r.right, r.bottom), (r.x, r.bottom))


@dataclass(frozen=True)
class HourColumn:
    index: int
    label: str  # "8–9"
    rect: Rect  # the whole column, header included


@dataclass(frozen=True)
class SheetRow:
    index: int
    operation_id: int
    rect: Rect  # the whole row, label column included
    label: Rect  # where the step number, job and worker names go
    boxes: tuple[tuple[Rect, ...], ...]  # boxes[hour][digit]


@dataclass(frozen=True)
class SheetLayout:
    version: int
    page: Rect
    markers: tuple[Marker, ...]  # ids 0 to 3: top-left, top-right, bottom-right, bottom-left
    header: Rect  # the band between the two top markers
    footer: Rect  # the band between the two bottom markers
    table: Rect
    hour_header: Rect
    hours: tuple[HourColumn, ...]
    rows: tuple[SheetRow, ...]

    def box(self, row: int, hour: int, digit: int) -> Rect:
        return self.rows[row].boxes[hour][digit]

    def all_boxes(self) -> list[Rect]:
        return [box for row in self.rows for hour in row.boxes for box in hour]


def hour_labels(hours: int, first_hour: int = FIRST_HOUR, lunch_after: int = LUNCH_AFTER) -> list[str]:
    """Clock labels for the working hours, skipping lunch: 8–9, 9–10, ... 12–1, 2–3."""

    def clock(hour: int) -> int:
        return (hour - 1) % 12 + 1  # 13 -> 1, 12 stays 12

    labels = []
    start = first_hour
    for worked in range(hours):
        if worked == lunch_after:
            start += 1  # the lunch hour gets no column
        labels.append(f"{clock(start)}–{clock(start + 1)}")
        start += 1
    return labels


def build_layout(operation_ids: Sequence[int], hours: int = MAX_HOURS) -> SheetLayout:
    """Lay out a sheet with one row per operation and one column per working hour."""
    if not 1 <= hours <= MAX_HOURS:
        raise ValueError(f"A sheet holds 1 to {MAX_HOURS} hours, not {hours}.")
    if not operation_ids:
        raise ValueError("A sheet needs at least one operation.")

    page = Rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT)
    left, top = MARGIN, MARGIN
    right, bottom = PAGE_WIDTH - MARGIN, PAGE_HEIGHT - MARGIN

    markers = (
        Marker(0, Rect(left, top, MARKER_SIZE, MARKER_SIZE)),
        Marker(1, Rect(right - MARKER_SIZE, top, MARKER_SIZE, MARKER_SIZE)),
        Marker(2, Rect(right - MARKER_SIZE, bottom - MARKER_SIZE, MARKER_SIZE, MARKER_SIZE)),
        Marker(3, Rect(left, bottom - MARKER_SIZE, MARKER_SIZE, MARKER_SIZE)),
    )
    band_x = left + MARKER_SIZE + GAP
    band_width = (right - MARKER_SIZE - GAP) - band_x
    header = Rect(band_x, top, band_width, MARKER_SIZE)
    footer = Rect(band_x, bottom - MARKER_SIZE, band_width, MARKER_SIZE)

    table_top = top + MARKER_SIZE + GAP
    table_bottom = bottom - MARKER_SIZE - GAP
    space_for_rows = table_bottom - table_top - HOUR_HEADER_HEIGHT
    row_height = min(MAX_ROW_HEIGHT, space_for_rows / len(operation_ids))
    if row_height < MIN_ROW_HEIGHT:
        most = int(space_for_rows // MIN_ROW_HEIGHT)
        raise ValueError(f"A sheet fits at most {most} operations; this style has {len(operation_ids)}.")

    table = Rect(left, table_top, right - left, HOUR_HEADER_HEIGHT + row_height * len(operation_ids))
    hour_header = Rect(left, table_top, table.width, HOUR_HEADER_HEIGHT)

    hours_x = left + LABEL_COLUMN_WIDTH
    hour_width = (right - hours_x) / hours
    digits_width = DIGITS_PER_HOUR * BOX_WIDTH + (DIGITS_PER_HOUR - 1) * BOX_GAP
    if digits_width > hour_width - 1.0:
        raise ValueError(f"{hours} hours leave {hour_width:.1f} mm per hour, too little for {DIGITS_PER_HOUR} boxes.")

    columns = tuple(
        HourColumn(i, label, Rect(hours_x + i * hour_width, table_top, hour_width, table.height))
        for i, label in enumerate(hour_labels(hours))
    )

    rows = []
    for index, operation_id in enumerate(operation_ids):
        y = table_top + HOUR_HEADER_HEIGHT + index * row_height
        box_y = y + (row_height - BOX_HEIGHT) / 2
        boxes = []
        for column in columns:
            first_x = column.rect.x + (hour_width - digits_width) / 2
            boxes.append(
                tuple(
                    Rect(first_x + d * (BOX_WIDTH + BOX_GAP), box_y, BOX_WIDTH, BOX_HEIGHT)
                    for d in range(DIGITS_PER_HOUR)
                )
            )
        rows.append(
            SheetRow(
                index=index,
                operation_id=operation_id,
                rect=Rect(left, y, table.width, row_height),
                label=Rect(left, y, LABEL_COLUMN_WIDTH, row_height),
                boxes=tuple(boxes),
            )
        )

    return SheetLayout(
        version=LAYOUT_VERSION,
        page=page,
        markers=markers,
        header=header,
        footer=footer,
        table=table,
        hour_header=hour_header,
        hours=columns,
        rows=tuple(rows),
    )


def layout_for(style: Style, line: Line, hours: int | None = None) -> SheetLayout:
    """The sheet for this style on this line: one row per operation, the line's regular hours."""
    return build_layout([op.id for op in style.operations], hours or min(MAX_HOURS, int(line.regular_hours_per_day)))
