"""Is "80%" honest? Scoring forecasts against what really happened.

A forecast is **calibrated** if its chances come true as often as they say: of all
the orders given about 80%, about 80% ship on time. Calibration is checked by
putting forecasts into bins by their chance (0-10%, 10-20%, ...) and comparing each
bin's average chance with the share that came true: a **reliability table**.

A bin of 40 orders can't pin down a share exactly, so each observed share comes
with a 95% interval (the Wilson score interval). A bin is fine if its average
chance lies inside the interval: then the difference could be luck.

The **Brier score** sums it up in one number: the average of (chance - outcome)^2,
with outcome 1 for on time and 0 for late. 0 is perfect; always saying 50% scores
0.25. The **skill score** compares it with always saying the overall on-time share:
above 0, the forecast knows something about each order beyond the average.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Z_95 = 1.959964  # 95% of a normal distribution lies within this many standard deviations


class ReliabilityBin(BaseModel):
    low: float = Field(description="Chances from this (inclusive)...")
    high: float = Field(description="...to this (exclusive; the last bin includes 1).")
    orders: int
    forecast: float | None = Field(description="The bin's average chance. null if the bin is empty.")
    came_true: float | None = Field(description="Share of the bin's orders that shipped on time.")
    interval: tuple[float, float] | None = Field(description="95% interval for came_true: the true rate is likely in here.")
    honest: bool | None = Field(description="True if the average chance lies inside the interval. null if the bin is empty.")


def wilson_interval(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """A 95% interval for a share seen as successes out of n. Unlike share ± 2 standard errors,
    it stays between 0 and 1 and works for shares near 0 or 1 and for small n."""
    if n == 0:
        return 0.0, 1.0
    share = successes / n
    centre = (share + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def reliability(chances: Sequence[float], outcomes: Sequence[bool], bins: int = 10) -> list[ReliabilityBin]:
    """The reliability table: forecasts grouped by chance, each group's average chance against what came true."""
    if len(chances) != len(outcomes):
        raise ValueError("one outcome per chance")
    groups: list[list[int]] = [[] for _ in range(bins)]
    for i, chance in enumerate(chances):
        groups[min(bins - 1, int(chance * bins))].append(i)

    table = []
    for b, members in enumerate(groups):
        low, high = b / bins, (b + 1) / bins
        if not members:
            table.append(ReliabilityBin(low=low, high=high, orders=0, forecast=None, came_true=None, interval=None, honest=None))
            continue
        forecast = sum(chances[i] for i in members) / len(members)
        hits = sum(1 for i in members if outcomes[i])
        interval = wilson_interval(hits, len(members))
        table.append(
            ReliabilityBin(
                low=low,
                high=high,
                orders=len(members),
                forecast=forecast,
                came_true=hits / len(members),
                interval=interval,
                honest=interval[0] <= forecast <= interval[1],
            )
        )
    return table


def brier_score(chances: Sequence[float], outcomes: Sequence[bool]) -> float:
    """Average of (chance - outcome)^2: 0 is perfect, 0.25 is "always 50%"."""
    if not chances:
        raise ValueError("no forecasts to score")
    return sum((c - (1.0 if o else 0.0)) ** 2 for c, o in zip(chances, outcomes, strict=True)) / len(chances)


def skill_score(chances: Sequence[float], outcomes: Sequence[bool]) -> float:
    """1 - Brier / Brier of always saying the overall on-time share. 1 is perfect, 0 knows nothing beyond the average."""
    base_rate = sum(outcomes) / len(outcomes)
    reference = brier_score([base_rate] * len(outcomes), outcomes)
    return 1.0 - brier_score(chances, outcomes) / reference if reference > 0 else 0.0


# --- The last full check, saved by scripts/calibration.py for the safeguards screen ---

CALIBRATION_FILE = Path(__file__).parent / "data" / "calibration.json"


class CalibrationRun(BaseModel):
    world: Literal["steady", "streaky"] = Field(
        description="steady: each day's luck is new, as the forecast assumes. streaky: good and bad days come in runs, which it doesn't model."
    )
    saved_days: int = Field(description="Saved days the forecast could learn from on each pretend line.")
    orders: int
    brier: float
    skill: float
    bins: list[ReliabilityBin]


class CalibrationReport(BaseModel):
    checked_on: date
    lines: int = Field(description="Pretend lines in each run, one order each.")
    runs: list[CalibrationRun]


def load_calibration() -> CalibrationReport | None:
    """The last full calibration check, or None if scripts/calibration.py hasn't saved one."""
    if not CALIBRATION_FILE.exists():
        return None
    return CalibrationReport.model_validate_json(CALIBRATION_FILE.read_text(encoding="utf-8"))
