"""Fake phone photos of a filled-in hourly sheet, for testing the reader without a printer.

The drawing itself (render, write, photograph) is app/sheet_drawing.py, shared with the
demo's sample photo. Here: the test digits, realistic random numbers, and covered markers.

This tests the reading *pipeline* (markers, straightening, alignment, cleaning).
How well the model reads real handwriting is measured on real photos instead
(scripts/evaluate_photos.py).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

from app import sheet_drawing
from app.digit_model import load_digit_model
from app.sheet_drawing import bend_page, photograph, render  # noqa: F401  (the tests import them from here)
from app.sheet_layout import SheetLayout

FIXTURE = Path(__file__).parent / "fixtures" / "mnist_sample.npz"


@lru_cache
def mnist_digits() -> dict[int, list[np.ndarray]]:
    """The fixture's digits, grouped by value: only ones the model reads correctly on
    their own, so a wrong reading in these tests points at the pipeline, not the model."""
    data = np.load(FIXTURE)
    images, labels = data["images"].astype(np.float32) / 255, data["labels"]
    read, confidence = load_digit_model().predict(images)
    good = (read == labels) & (confidence >= 0.9)
    return {d: [images[i] for i in np.flatnonzero(good & (labels == d))] for d in range(10)}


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
    """Write each number right-aligned into its hour's boxes, with the test digits."""
    return sheet_drawing.write_numbers(page, layout, values, mnist_digits(), seed, dpi)


def cover(page: np.ndarray, layout: SheetLayout, marker_ids: list[int], dpi: int = 200) -> np.ndarray:
    """Hide corner markers, as if a thumb or a fold were over them."""
    out = page.copy()
    px = dpi / 25.4
    for marker in layout.markers:
        if marker.id in marker_ids:
            r = marker.rect.grown(1)
            out[round(r.y * px) : round(r.bottom * px), round(r.x * px) : round(r.right * px)] = 255
    return out
