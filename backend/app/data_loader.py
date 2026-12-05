"""Loads the sample style and line from app/data.

Later this can be swapped for a database without changing the code that
calls these functions.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.domain import Line, Style

DATA_DIR = Path(__file__).parent / "data"


@lru_cache
def load_style() -> Style:
    return Style.model_validate_json((DATA_DIR / "polo_style.json").read_text(encoding="utf-8"))


@lru_cache
def load_line() -> Line:
    return Line.model_validate_json((DATA_DIR / "line_a.json").read_text(encoding="utf-8"))
