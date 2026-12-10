"""Scoring forecasts against outcomes (app/calibration.py), and the pretend lines that test the forecast (scripts/calibration.py)."""

import numpy as np
import pytest

from app.calibration import brier_score, reliability, skill_score, wilson_interval
from app.data_loader import load_line, load_style
from app.forecast import absence_curve, full_line_per_hour, learn_assumptions
from scripts.calibration import TODAY, Habits, TrueLine, history_days


def test_the_wilson_interval_for_8_of_10():
    low, high = wilson_interval(8, 10)
    assert (low, high) == (pytest.approx(0.490, abs=0.001), pytest.approx(0.943, abs=0.001))


def test_the_wilson_interval_stays_between_0_and_1():
    assert wilson_interval(0, 20) == (0.0, pytest.approx(0.161, abs=0.001))
    assert wilson_interval(20, 20)[1] == 1.0
    assert wilson_interval(0, 0) == (0.0, 1.0)  # no orders: anything is possible


def test_chances_fall_into_bins_by_their_first_digit():
    table = reliability([0.0, 0.1, 0.55, 0.99, 1.0], [False, False, True, True, True])
    assert [b.orders for b in table] == [1, 1, 0, 0, 0, 1, 0, 0, 0, 2]  # 1.0 goes in the last bin


def test_an_honest_forecaster_passes_and_an_overconfident_one_fails():
    rng = np.random.default_rng(3)
    truth = rng.uniform(0, 1, 20_000)
    outcomes = (rng.uniform(0, 1, truth.size) < truth).tolist()

    honest = reliability(truth.tolist(), outcomes)
    assert all(abs(b.came_true - b.forecast) < 0.04 for b in honest if b.came_true is not None and b.forecast is not None)

    too_sure = np.clip(0.5 + 1.6 * (truth - 0.5), 0, 1)  # says 98% when it's really 80%
    table = reliability(too_sure.tolist(), outcomes)
    assert not table[-1].honest and table[-1].came_true is not None and table[-1].forecast is not None
    assert table[-1].came_true < table[-1].forecast


def test_the_brier_score_and_skill():
    outcomes = [True, False, True, True]
    assert brier_score([1.0, 0.0, 1.0, 1.0], outcomes) == 0.0
    assert brier_score([0.5] * 4, outcomes) == 0.25
    assert skill_score([0.75] * 4, outcomes) == pytest.approx(0.0)  # the average itself: no skill
    assert skill_score([0.9, 0.1, 0.9, 0.9], outcomes) > 0.8


def test_a_pretend_lines_saved_days_teach_the_forecast_its_true_habits():
    """If they didn't, the calibration check would be testing the pretend world, not the forecast."""
    style, line = load_style(), load_line()
    kept, _ = absence_curve(line)
    habits = Habits(absence_rate=0.08, plan_made=0.80, plan_made_spread=0.06, lost_hour_rate=0.04, lost_hour_output=0.5)
    rng = np.random.default_rng(11)
    true_line = TrueLine(habits, 0.0, kept, full_line_per_hour(style, line), len(line.workers), rng)

    records = history_days(true_line, 200, rng)
    assert len(records) == 200 and max(r.day for r in records) < TODAY
    a = learn_assumptions(style, records, TODAY, 160.0, line)
    assert a.absence_rate.value == pytest.approx(0.08, abs=0.01)
    assert a.plan_made.value == pytest.approx(0.80, abs=0.015)
    assert a.plan_made_spread == pytest.approx(0.06, abs=0.015)
    assert a.lost_hour_rate.value == pytest.approx(0.04, abs=0.01)
    assert a.lost_hour_output.value == pytest.approx(0.5, abs=0.05)
