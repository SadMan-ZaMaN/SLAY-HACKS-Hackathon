"""Reads the hourly sheet from a phone photo.

    photo -> find the 4 corner markers -> straighten the page
          -> line up each hour's three boxes -> clean each box the MNIST way
          -> the digit model -> a number per box group, and how sure we are

Every position comes from sheet_layout.py, the same file the PDF is drawn from.
Anything the reader isn't sure about is flagged for the supervisor to check.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import cv2
import numpy as np
from pydantic import BaseModel, Field

from app.machine import ONE_PICTURE
from app.digit_model import DigitModel
from app.sheet_layout import MARKER_DICTIONARY, Rect, SheetLayout

PX_PER_MM = 8  # the straightened page is 1680 x 2376 px; one box is about 39 x 45 px
MAX_SIDE = 3200  # larger photos are shrunk first: faster, and the boxes still get 8+ px per mm

ALIGN_MARGIN_MM = 1.0  # blank space around the box frames in the alignment template
ALIGN_SEARCH_MM = 3.0  # how far a box group may have drifted from where the page says (paper bends)
ALIGN_FINE_MM = 0.75  # second pass: fine-tuning around the first estimate
ALIGN_FINE_MAX_PX = 3  # ...but a group may only differ this much from its neighbours
ALIGN_INK_CAP = 0.45  # see frame_lines()
ALIGN_MIN_SCORE = 0.25  # a weaker match than this is ignored; neighbours decide instead
INSET_MM = 0.5  # cut this far inside each box, so its printed frame stays out of the crop

INK_LEVEL = 0.22  # how much darker than the paper around it a pixel must be to count as ink
SPECK_MM2 = 0.12  # blobs smaller than this are dust or camera noise
EMPTY_MM2 = 0.45  # less ink than this: the box is empty
FAINT_MM2 = 0.9  # between EMPTY and this: a faint mark, ask a person
EDGE_PX = 3  # see clean_box()

CORNER_NAMES = {0: "top left", 1: "top right", 2: "bottom right", 3: "bottom left"}


class SheetPhotoError(ValueError):
    """The photo can't be read. The message tells the supervisor what to do."""


class DigitReading(BaseModel):
    digit: int | None = Field(description="The digit in this box, or null if the box is empty.")
    confidence: float = Field(description="0..1. For an empty box: how sure it is empty.")


class CellReading(BaseModel):
    operation_id: int
    hour: int = Field(description="Index of the hour column, from 0.")
    hour_label: str
    value: int | None = Field(description="The number written in this hour's boxes, or null if nothing was written.")
    confidence: float = Field(description="The least sure of its digits, 0..1.")
    needs_check: bool
    reasons: list[str] = Field(description="Why a person should check it: unsure, faint, gap.")
    digits: list[DigitReading]


class SheetReading(BaseModel):
    layout_version: int
    markers_found: list[int] = Field(description="Corner marker ids found in the photo (0 to 3). Three are enough.")
    filled: int = Field(description="Hour cells with a number in them.")
    needs_check: int = Field(description="Cells a person should look at.")
    cells: list[CellReading] = Field(description="Every cell, row by row, hour by hour.")
    seconds: float


@dataclass(frozen=True)
class Straightened:
    """The photo turned into a flat, scanner-like page, plus what the reader found on it."""

    page: np.ndarray  # greyscale, PX_PER_MM pixels per mm
    ink: np.ndarray  # 0..1: how much darker than the paper around it each pixel is
    markers_found: tuple[int, ...]
    offsets: np.ndarray  # (rows, hours, 2): how far each box group had drifted, in px (x, y)


# --- 1. open the photo and find the corner markers -----------------------------


def decode(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise SheetPhotoError("That file isn't a photo we can open. Send a JPEG or PNG.")
    longest = max(image.shape)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image


def find_markers(gray: np.ndarray) -> dict[int, np.ndarray]:
    """Marker id -> its 4 corners in the photo (top-left, top-right, bottom-right, bottom-left)."""
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX  # corners to a fraction of a pixel
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, MARKER_DICTIONARY)), params)
    corners, ids, _ = detector.detectMarkers(gray)
    found: dict[int, np.ndarray] = {}
    if ids is None:
        return found
    for marker_id, quad in zip(ids.ravel().tolist(), corners, strict=True):
        quad = quad.reshape(4, 2)
        # Keep the biggest if an id shows up twice (a second sheet in the background).
        if marker_id in CORNER_NAMES and (marker_id not in found or cv2.contourArea(quad) > cv2.contourArea(found[marker_id])):
            found[marker_id] = quad
    return found


# --- 2. straighten the page ------------------------------------------------------


def straighten(gray: np.ndarray, layout: SheetLayout) -> tuple[np.ndarray, tuple[int, ...]]:
    """Map the photo onto the flat page, so every box sits where sheet_layout.py says.

    A homography is the 3x3 transform that maps one flat plane seen at an angle onto
    another. Four points are enough to work it out; we have 12 or 16 (every marker corner).
    """
    found = find_markers(gray)
    if len(found) < 3:
        missing = [CORNER_NAMES[i] for i in sorted(CORNER_NAMES) if i not in found]
        raise SheetPhotoError(
            f"Found {len(found)} of the 4 corner squares; missing {', '.join(missing)}. "
            "Take the photo again with the whole sheet in view, flat and in good light."
        )
    by_id = {m.id: m for m in layout.markers}
    ids = sorted(found)
    photo_points = np.concatenate([found[i] for i in ids]).astype(np.float32)
    page_points = np.concatenate([np.array(by_id[i].corners) for i in ids]).astype(np.float32) * PX_PER_MM
    homography, _ = cv2.findHomography(photo_points, page_points, 0)
    if homography is None:
        raise SheetPhotoError("The corner squares are in an impossible position. Take the photo again, flat and from above.")

    # If the markers don't agree with each other, it isn't our sheet (or not this layout).
    moved = cv2.perspectiveTransform(photo_points.reshape(-1, 1, 2), homography).reshape(-1, 2)
    if np.abs(moved - page_points).max() / PX_PER_MM > 3.0:
        raise SheetPhotoError("The corner squares don't line up. Is this a LineSathi hourly sheet, photographed flat?")

    size = (round(layout.page.width * PX_PER_MM), round(layout.page.height * PX_PER_MM))
    page = cv2.warpPerspective(gray, homography, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return page, tuple(ids)


def ink_map(page: np.ndarray) -> np.ndarray:
    """0..1 per pixel: how much darker it is than the paper around it.

    Comparing with the paper *nearby* (not with pure white) is what makes shadows and
    uneven light harmless: a shadowed patch of paper is still "paper" for its neighbours.
    """
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))  # wider than any pen stroke
    paper = cv2.morphologyEx(page, cv2.MORPH_CLOSE, kernel)  # wipes out thin dark marks, leaves the paper
    paper = cv2.GaussianBlur(paper, (0, 0), 2).astype(np.float32)
    ink = (paper - page.astype(np.float32)) / np.maximum(paper, 40)
    return np.clip(ink, 0, 1)


# --- 3. line up each hour's boxes ------------------------------------------------


def px(mm: float) -> int:
    return round(mm * PX_PER_MM)


def group_template(layout: SheetLayout) -> np.ndarray:
    """What three empty box frames look like, with a margin of blank paper around them."""
    boxes = layout.rows[0].boxes[0]
    left, top = boxes[0].x - ALIGN_MARGIN_MM, boxes[0].y - ALIGN_MARGIN_MM
    width = boxes[-1].right - boxes[0].x + 2 * ALIGN_MARGIN_MM
    height = boxes[0].height + 2 * ALIGN_MARGIN_MM
    template = np.zeros((px(height), px(width)), np.float32)
    for box in boxes:
        cv2.rectangle(template, (px(box.x - left), px(box.y - top)), (px(box.right - left), px(box.bottom - top)), 1.0, 2)
    return template


def match_groups(
    ink: np.ndarray, layout: SheetLayout, template: np.ndarray, guess: np.ndarray, search_mm: float
) -> tuple[np.ndarray, np.ndarray]:
    """Slide the empty-frame template around each box group, starting from a guess.
    Returns the best offset (x, y) in px for every group, and how good each match was."""
    rows, hours = guess.shape[:2]
    offsets = guess.copy()
    scores = np.zeros((rows, hours), np.float32)
    reach = px(search_mm)
    for r, row in enumerate(layout.rows):
        for h, boxes in enumerate(row.boxes):
            gx, gy = (int(v) for v in guess[r, h])
            x0 = px(boxes[0].x - ALIGN_MARGIN_MM) + gx - reach
            y0 = px(boxes[0].y - ALIGN_MARGIN_MM) + gy - reach
            if x0 < 0 or y0 < 0:
                continue
            region = ink[y0 : y0 + template.shape[0] + 2 * reach, x0 : x0 + template.shape[1] + 2 * reach]
            if region.shape[0] < template.shape[0] or region.shape[1] < template.shape[1]:
                continue
            result = cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED)
            _, best, _, (bx, by) = cv2.minMaxLoc(result)
            offsets[r, h] = (gx + bx - reach, gy + by - reach)
            scores[r, h] = best
    return offsets, scores


def neighbour_median(offsets: np.ndarray, trusted: np.ndarray) -> np.ndarray:
    """For each group, the median offset of the trusted groups around it (2 rows and
    1 hour either way). A bend moves neighbouring boxes the same way, so this is a good
    guess, and one scribbled-over frame can't pull it off course."""
    rows, hours = trusted.shape
    everywhere = np.median(offsets[trusted], axis=0) if trusted.any() else np.zeros(2, np.float32)
    field = np.empty_like(offsets)
    for r in range(rows):
        for h in range(hours):
            near = (slice(max(0, r - 2), r + 3), slice(max(0, h - 1), h + 2))
            values = offsets[near][trusted[near]]
            field[r, h] = np.median(values, axis=0) if len(values) else everywhere
    return field


def frame_lines(ink: np.ndarray) -> np.ndarray:
    """Only the long straight lines of the page: box frames and table rules.

    Handwriting inside a box confuses the frame template, so we remove it first.
    A morphological "opening" with a long, thin window keeps only marks that fill the
    whole window: straight lines longer than it. Pen strokes are curves and short
    bars, so they vanish; a box edge (4.9 mm across, 5.6 mm tall) survives.
    The ink is capped first, so a thick black rule (the bottom of the table) can't
    outweigh the grey box frames, and blurred a little, so a line that isn't
    perfectly level still fills the window.
    """
    lines = cv2.GaussianBlur(np.minimum(ink, ALIGN_INK_CAP), (0, 0), 1.0)
    horizontal = cv2.morphologyEx(lines, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (px(3.5), 1)))
    vertical = cv2.morphologyEx(lines, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, px(4.5))))
    return np.maximum(horizontal, vertical)


def align(ink: np.ndarray, layout: SheetLayout) -> np.ndarray:
    """How far each group of three boxes sits from where the layout says, in px (x, y).

    Paper bends and phone lenses bulge, so even after straightening a box can be off by
    a few millimetres. Two passes:
      1. a wide search (3 mm) around every group, smoothed with its neighbours, gives
         the overall bend of the paper;
      2. a narrow search (0.75 mm) around that estimate fine-tunes each group.
    A group whose match is weak or odd (a scribble over the frame) keeps the estimate.
    """
    template = group_template(layout)
    lines = frame_lines(ink)
    start = np.zeros((len(layout.rows), len(layout.hours), 2), np.float32)

    wide, wide_scores = match_groups(lines, layout, template, start, ALIGN_SEARCH_MM)
    bend = np.round(neighbour_median(wide, wide_scores >= ALIGN_MIN_SCORE))

    fine, fine_scores = match_groups(lines, layout, template, bend, ALIGN_FINE_MM)
    good = (fine_scores >= ALIGN_MIN_SCORE) & (np.abs(fine - bend).max(axis=2) <= ALIGN_FINE_MAX_PX)
    return np.where(good[..., None], fine, bend)


# --- 4. clean each box ------------------------------------------------------------


@dataclass(frozen=True)
class BoxInk:
    patch: np.ndarray | None  # 28x28, MNIST framing, or None if the box is empty
    faint: bool  # too little ink to be sure either way


def crop(ink: np.ndarray, box: Rect, offset: np.ndarray) -> np.ndarray:
    dx, dy = offset
    x0, y0 = px(box.x + INSET_MM) + int(dx), px(box.y + INSET_MM) + int(dy)
    x1, y1 = px(box.right - INSET_MM) + int(dx), px(box.bottom - INSET_MM) + int(dy)
    return ink[max(0, y0) : y1, max(0, x0) : x1]


def clean_box(box_ink: np.ndarray) -> BoxInk:
    """Keep the pen strokes, drop specks, and frame the digit the way MNIST does:
    fitted into 20x20 pixels, then placed so its centre of mass is the centre of 28x28."""
    area_px = PX_PER_MM**2
    mask = (box_ink > INK_LEVEL).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    # A strip along the crop's edges: ink that lies almost entirely in it is a sliver
    # of the printed box frame (a bent page moved it in), not pen.
    rim = np.ones(mask.shape, bool)
    rim[EDGE_PX:-EDGE_PX, EDGE_PX:-EDGE_PX] = False
    keep = np.zeros(mask.shape, bool)
    for label in range(1, count):
        blob = labels == label
        area = stats[label, cv2.CC_STAT_AREA]
        if area >= SPECK_MM2 * area_px and (blob & rim).sum() < 0.85 * area:
            keep |= blob
    ink_area = int(keep.sum()) / area_px  # mm²
    if ink_area < EMPTY_MM2:
        return BoxInk(None, faint=ink_area >= 0.6 * EMPTY_MM2)

    ys, xs = np.nonzero(keep)
    digit = np.where(keep, box_ink, 0)[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    strength = np.percentile(digit[digit > 0], 90)
    digit = np.clip(digit / max(strength, 0.15), 0, 1)  # a faint pen becomes as bold as MNIST's ink

    height, width = digit.shape
    scale = 20 / max(height, width)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    small = np.clip(cv2.resize(digit, size, interpolation=cv2.INTER_AREA), 0, 1)

    moments = cv2.moments(small)
    cx = moments["m10"] / moments["m00"] if moments["m00"] else small.shape[1] / 2
    cy = moments["m01"] / moments["m00"] if moments["m00"] else small.shape[0] / 2
    left = int(np.clip(round(14 - cx), 0, 28 - small.shape[1]))
    top = int(np.clip(round(14 - cy), 0, 28 - small.shape[0]))
    patch = np.zeros((28, 28), np.float32)
    patch[top : top + small.shape[0], left : left + small.shape[1]] = small
    return BoxInk(patch, faint=ink_area < FAINT_MM2)


# --- 5. read everything ---------------------------------------------------------------


def straighten_photo(data: bytes, layout: SheetLayout) -> Straightened:
    page, found = straighten(decode(data), layout)
    ink = ink_map(page)
    return Straightened(page, ink, found, align(ink, layout))


def read_straightened(sheet: Straightened, layout: SheetLayout, model: DigitModel) -> list[CellReading]:
    boxes = [
        (r, h, d, clean_box(crop(sheet.ink, box, sheet.offsets[r, h])))
        for r, row in enumerate(layout.rows)
        for h, hour_boxes in enumerate(row.boxes)
        for d, box in enumerate(hour_boxes)
    ]
    written = [b for b in boxes if b[3].patch is not None]
    digits, confidences = (
        model.predict(np.stack([b[3].patch for b in written])) if written else (np.zeros(0, int), np.zeros(0))
    )
    read = {(r, h, d): (int(digit), float(conf)) for (r, h, d, _), digit, conf in zip(written, digits, confidences, strict=True)}
    faint = {(r, h, d) for r, h, d, box in boxes if box.faint}

    cells = []
    for r, row in enumerate(layout.rows):
        for h, column in enumerate(layout.hours):
            per_box = [read.get((r, h, d)) for d in range(len(row.boxes[h]))]
            reasons = []
            if any((r, h, d) in faint for d in range(len(per_box))):
                reasons.append("faint")
            filled = [i for i, v in enumerate(per_box) if v is not None]
            if filled and filled != list(range(filled[0], filled[-1] + 1)):
                reasons.append("gap")  # e.g. [1][ ][7]: was something missed?
            if any(v is not None and v[1] < model.sure_threshold for v in per_box):
                reasons.append("unsure")
            value = int("".join(str(v[0]) for v in per_box if v is not None)) if filled else None
            confidence = min((v[1] for v in per_box if v is not None), default=1.0)
            cells.append(
                CellReading(
                    operation_id=row.operation_id,
                    hour=h,
                    hour_label=column.label,
                    value=value,
                    confidence=round(confidence, 4),
                    needs_check=bool(reasons),
                    reasons=reasons,
                    digits=[
                        DigitReading(digit=v[0], confidence=round(v[1], 4)) if v else DigitReading(digit=None, confidence=1.0)
                        for v in per_box
                    ],
                )
            )
    return cells


def read_sheet_photo(data: bytes, layout: SheetLayout, model: DigitModel) -> SheetReading:
    started = time.perf_counter()
    with ONE_PICTURE:
        sheet = straighten_photo(data, layout)
        cells = read_straightened(sheet, layout, model)
    return SheetReading(
        layout_version=layout.version,
        markers_found=list(sheet.markers_found),
        filled=sum(c.value is not None for c in cells),
        needs_check=sum(c.needs_check for c in cells),
        cells=cells,
        seconds=round(time.perf_counter() - started, 3),
    )
