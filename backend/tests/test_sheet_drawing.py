"""The demo's sample photo is drawn in a way that fits a 512 MB server (step 9.3), without changing a pixel."""

import tracemalloc
from datetime import date

import numpy as np
import pytest

from app.data_loader import load_line, load_style
from app.sheet_drawing import BAND_ROWS, add_noise, photograph, render
from app.sheet_pdf import build_sheet_pdf


@pytest.mark.parametrize("rows", [1, BAND_ROWS - 1, BAND_ROWS, BAND_ROWS * 3 + 7])
def test_noise_drawn_in_bands_is_the_same_as_drawn_at_once(rows):
    """The random numbers come out in the same order either way, so the photo can't tell the difference."""
    banded = np.zeros((rows, 50, 3), np.float32)
    add_noise(banded, np.random.default_rng(4), 6)
    at_once = np.zeros((rows, 50, 3), np.float32)
    at_once += np.random.default_rng(4).normal(0, 6, at_once.shape)
    assert np.array_equal(banded, at_once)


def test_the_light_ramp_is_lowest_and_highest_in_the_top_or_bottom_row():
    """photograph() finds the ramp's range from two rows only; that's right for every angle."""
    width, height = 240, 320
    xs = np.arange(width, dtype=np.float32)[None, :]
    ys = np.arange(height, dtype=np.float32)[:, None]
    for angle in np.random.default_rng(0).uniform(0, 2 * np.pi, 200):
        ramp = np.cos(angle) * (xs / width) + np.sin(angle) * (ys / height)
        ends = np.concatenate([ramp[:1], ramp[-1:]])
        assert (ends.min(), ends.max()) == (ramp.min(), ramp.max())


def test_a_sample_photo_needs_far_less_memory_than_before():
    """Drawing a 2400 x 3200 photo took 615 MB of arrays at its peak before step 9.3, and 207 MB after.
    Over 300 MB and the free server is at risk again."""
    style, line = load_style(), load_line()
    page = render(build_sheet_pdf(style, line, line.standard_plan, date(2026, 12, 18)))
    tracemalloc.start()
    photograph(page, seed=1)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 300e6
