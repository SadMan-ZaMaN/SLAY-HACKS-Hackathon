"""A filled-in hourly sheet, photographed, without paper, pen or camera.

The real PDF is rendered, handwritten digits are "written" into its boxes in blue pen,
and the page is laid on a table, tilted, shadowed, blurred and saved as a JPEG.

Used for the demo's sample photo (app/demo.py) and by the reader's tests. It shows the
reading pipeline at work. How well the reader does on real handwriting is measured on
real photos instead (scripts/evaluate_photos.py).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium

from app.sheet_layout import SheetLayout

SAMPLE_DIGITS = Path(__file__).parent / "data" / "sample_digits.npz"  # made by scripts/make_sample_digits.py
PEN = np.array([150, 70, 35], np.float32)  # a blue ballpoint, in OpenCV's blue-green-red order
TABLE = np.array([95, 120, 150], np.float32)  # a wooden table

Digits = dict[int, list[np.ndarray]]  # digit -> pictures of it, 28x28, 0 = paper, 1 = ink


@lru_cache
def sample_digits() -> Digits:
    """400 handwritten digits from MNIST's test set, by writers the reader never trained on.

    MNIST: Yann LeCun and Corinna Cortes, Creative Commons Attribution-Share Alike 3.0."""
    data = np.load(SAMPLE_DIGITS)
    images, labels = data["images"].astype(np.float32) / 255, data["labels"]
    return {d: [images[i] for i in np.flatnonzero(labels == d)] for d in range(10)}


def render(pdf: bytes, dpi: int = 200) -> np.ndarray:
    """The first page of a PDF as a picture (blue-green-red)."""
    image = pdfium.PdfDocument(pdf)[0].render(scale=dpi / 72).to_pil().convert("RGB")
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def write_numbers(
    page: np.ndarray, layout: SheetLayout, values: dict[tuple[int, int], int], digits: Digits, seed: int, dpi: int = 200
) -> np.ndarray:
    """Write each number right-aligned into its hour's boxes, one digit per box.

    values: (row, hour) -> number. Each digit is picked at random from `digits`, sized
    and placed a little differently each time, as a hand would."""
    rng = np.random.default_rng(seed)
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


BAND_ROWS = 256  # rows of noise drawn at a time: 256 x 2400 x 3 float64 is 15 MB


def add_noise(picture: np.ndarray, rng: np.random.Generator, sd: float) -> None:
    """picture += normal noise (mean 0, this sd), a band of rows at a time, in place."""
    for top in range(0, picture.shape[0], BAND_ROWS):
        band = picture[top : top + BAND_ROWS]
        band += rng.normal(0, sd, band.shape)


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

    # Memory: a 2400 x 3200 colour picture in floats is 92 MB, and the free server has 512 MB in all, so the
    # steps below work in place, and the noise is drawn a band of rows at a time (a whole picture of
    # noise at once is a 184 MB float64 array). Drawn band by band in order, the random numbers, and so
    # the photo, are exactly the same as drawing them all at once (tests/test_sheet_drawing.py checks).
    photo = np.empty((height, width, 3), np.float32)
    photo[:] = TABLE
    add_noise(photo, rng, 6)
    mask = cv2.warpPerspective(np.ones((h, w), np.float32), transform, (width, height))[..., None]
    warped = cv2.warpPerspective(page, transform, (width, height))  # still 8-bit: a quarter of the size
    for top in range(0, height, BAND_ROWS):  # table where the page isn't, page where it is
        rows = slice(top, top + BAND_ROWS)
        photo[rows] *= 1 - mask[rows]
        photo[rows] += warped[rows].astype(np.float32) * mask[rows]
    del warped, mask

    # Light falls off toward one side.
    angle = rng.uniform(0, 2 * np.pi)
    xs = np.arange(width, dtype=np.float32)[None, :]
    ys = np.arange(height, dtype=np.float32)[:, None]

    def ramp(rows: slice) -> np.ndarray:
        return np.cos(angle) * (xs / width) + np.sin(angle) * (ys[rows] / height)

    # The ramp is a straight slope, so its lowest and highest values are in the top or bottom row.
    ends = np.concatenate([ramp(slice(0, 1)), ramp(slice(height - 1, height))])
    low, high = ends.min(), ends.max()
    for top in range(0, height, BAND_ROWS):
        rows = slice(top, top + BAND_ROWS)
        photo[rows] *= (1 - shadow * ((ramp(rows) - low) / (high - low)))[..., None]

    if blur:
        cv2.GaussianBlur(photo, (0, 0), blur, dst=photo)  # in place: no second 92 MB copy
    add_noise(photo, rng, noise)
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
