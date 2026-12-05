"""Checks that the sample style and line load and make sense."""

import pytest

from app.data_loader import load_line, load_style
from app.line_math import evaluate_plan, validate_plan


def test_polo_bulletin_matches_the_published_total():
    style = load_style()
    assert len(style.operations) == 33
    assert style.total_smv == pytest.approx(10.32)
    assert [op.id for op in style.operations] == list(range(1, 34))


def test_sample_line_has_one_worker_per_published_seat():
    style, line = load_style(), load_line()
    assert len(line.workers) == sum(op.source_workers for op in style.operations) == 43
    assert len({w.id for w in line.workers}) == 43


def test_standard_plan_is_valid_and_covers_every_operation():
    style, line = load_style(), load_line()
    assert validate_plan(style, line, line.standard_plan) == []
    metrics = evaluate_plan(style, line, line.standard_plan)
    assert all(c.capacity > 0 for c in metrics.capacities)


def test_every_operation_has_a_backup_worker():
    """Rebalancing after an absence needs at least two trained people per operation."""
    style, line = load_style(), load_line()
    for op in style.operations:
        trained = [w.id for w in line.workers if op.id in w.skills]
        assert len(trained) >= 2, f"Only {trained} can do operation {op.id}"
