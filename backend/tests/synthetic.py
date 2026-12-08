"""Fake phone photos of a filled-in hourly sheet, for testing the reader without a printer.

The real PDF is rendered, MNIST digits are "written" into the boxes in blue pen, and
the page is laid on a table, tilted, shadowed, blurred and saved as a JPEG.

This tests the reading *pipeline* (markers, straightening, alignment, cleaning).
How well the model reads real handwriting is measured on real photos instead
(scripts/evaluate_photos.py).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium

from app.digit_model import load_digit_model
from app.sheet_layout import SheetLayout

FIXTURE = Path(__file__).parent / "fixtures" / "mnist_sample.npz"
PEN = np.array([150, 70, 35], np.float32)  # a blue ballpoint, in OpenCV's blue-green-red order
TABLE = np.array([95, 120, 150], np.float32)  # a wooden table


@lru_cache
def mnist_digits() -> dict[int, list[np.ndarray]]:
    """The fixture's digits, grouped by value: only ones the model reads correctly on
    their own, so a wrong reading in these tests points at the pipeline, not the model."""
    data = np.load(FIXTURE)
    images, labels = data["images"].astype(np.float32) / 255, data["labels"]
    read, confidence = load_digit_model().predict(images)
    good = (read == labels) & (confidence >= 0.9)
    return {d: [images[i] for i in np.flatnonzero(good & (labels == d))] for d in range(10)}


def render(pdf: bytes, dpi: int = 200) -> np.ndarray:
    image = pdfium.PdfDocument(pdf)[0].render(scale=dpi / 72).to_pil().convert("RGB")
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def random_values(layout: SheetLayout, hours: list[int], seed: int) -> dict[tuple[int, int], int]:
    """Realistic hourly counts: mostly 100-199, some two-digit, a few single digits."""
    rng = np.random.default_rng(seed)
    values = {}
    for r in range(len(layout.rows)):
        for h in hours:
            kind = rng.random()
            values[(r, h)] = int(rng.integers(100, 200) if kind < 0.65 else rng.integers(10, 100) if kind < 0.95 else rng.integers(0, 10))
    return values


def write_numbers(
    page: np.ndarray, layout: SheetLayout, values: dict[tuple[int, int], int], seed: int, dpi: int = 200
) -> np.ndarray:
    """Write each number right-aligned into its hour's boxes, one digit per box."""
    rng = np.random.default_rng(seed)
    digits = mnist_digits()
    px = dpi / 25.4
    out = page.astype(np.float32)
    for (r, h), value in values.items():
        text = str(value)
        boxes = layout.rows[r].boxes[h][len(layout.rows[r].boxes[h]) - len(text) :]
        for char, box in zip(text, boxes, strict=True):
            choices = digits[int(char)]
            digit = choices[rng.integers(len(choices))]
            ys, xs = np.nonzero(digit > 0.1)
            digit = digit[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
            height = box.height * rng.uniform(0.6, 0.85) * px
            scale = height / digit.shape[0]
            size = (max(2, round(digit.shape[1] * scale)), max(2, round(height)))
            ink = cv2.resize(digit, size, interpolation=cv2.INTER_LINEAR) * rng.uniform(0.75, 0.95)
            cx = (box.x + box.width / 2 + rng.uniform(-0.3, 0.3)) * px
            cy = (box.y + box.height / 2 + rng.uniform(-0.3, 0.3)) * px
            x0, y0 = round(cx - size[0] / 2), round(cy - size[1] / 2)
            region = out[y0 : y0 + size[1], x0 : x0 + size[0]]
            alpha = ink[: region.shape[0], : region.shape[1], None]
            region[:] = region * (1 - alpha) + PEN * alpha
    return out.clip(0, 255).astype(np.uint8)


def cover(page: np.ndarray, layout: SheetLayout, marker_ids: list[int], dpi: int = 200) -> np.ndarray:
    """Hide corner markers, as if a thumb or a fold were over them."""
    out = page.copy()
    px = dpi / 25.4
    for marker in layout.markers:
        if marker.id in marker_ids:
            r = marker.rect.grown(1)
            out[round(r.y * px) : round(r.bottom * px), round(r.x * px) : round(r.right * px)] = 255
    return out


def photograph(
    page: np.ndarray,
    seed: int,
    *,
    turns: int = 0,
    tilt: float = 0.05,
    shadow: float = 0.35,
    blur: float = 0.8,
    noise: float = 4.0,
    canvas: tuple[int, int] = (2400, 3200),
    quality: int = 85,
    bend: float = 0.0,
) -> bytes:
    """Lay the page on a table and take a JPEG "photo" of it.

    turns: quarter turns of the phone (2 = upside down). tilt: how far each corner
    may move, as a share of the page size (perspective). shadow: how much darker the
    darkest side gets. bend: how far the middle of the page bulges, in mm (paper that
    won't lie flat), which a straight-line correction can't undo.
    """
    rng = np.random.default_rng(seed)
    if bend:
        page = bend_page(page, bend, rng)
    page = np.ascontiguousarray(np.rot90(page, k=turns))
    h, w = page.shape[:2]
    width, height = canvas
    fit = min(width / w, height / h) * 0.84
    cx, cy = width / 2, height / 2
    corners = np.array([[-w, -h], [w, -h], [w, h], [-w, h]], np.float32) * fit / 2 + (cx, cy)
    corners = (corners + rng.uniform(-tilt, tilt, (4, 2)) * (w * fit, h * fit)).astype(np.float32)
    source = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    transform = cv2.getPerspectiveTransform(source, corners)

    table = np.empty((height, width, 3), np.float32)
    table[:] = TABLE
    table += rng.normal(0, 6, table.shape)
    warped = cv2.warpPerspective(page, transform, (width, height)).astype(np.float32)
    mask = cv2.warpPerspective(np.ones((h, w), np.float32), transform, (width, height))[..., None]
    photo = table * (1 - mask) + warped * mask

    # Light falls off toward one side.
    angle = rng.uniform(0, 2 * np.pi)
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    ramp = (np.cos(angle) * (xs / width) + np.sin(angle) * (ys / height))
    ramp = (ramp - ramp.min()) / (ramp.max() - ramp.min())
    photo *= (1 - shadow * ramp)[..., None]

    if blur:
        photo = cv2.GaussianBlur(photo, (0, 0), blur)
    photo += rng.normal(0, noise, photo.shape)
    ok, jpeg = cv2.imencode(".jpg", photo.clip(0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return jpeg.tobytes()


def bend_page(page: np.ndarray, bend_mm: float, rng: np.random.Generator, dpi: int = 200) -> np.ndarray:
    """Curl the paper: a smooth wave that moves the middle of the page while the corners stay put."""
    h, w = page.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    amount = bend_mm * dpi / 25.4
    phase = rng.uniform(0.7, 1.3)
    wave = np.sin(np.pi * xs / w) * np.sin(np.pi * ys / h * phase)
    map_x = xs + amount * 0.6 * wave
    map_y = ys + amount * wave
    return cv2.remap(page, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
