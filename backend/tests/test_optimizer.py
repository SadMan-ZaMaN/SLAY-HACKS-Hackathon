"""Tests for the optimizer and the supervisor's quick fix."""

import pytest

from app.data_loader import load_line, load_style
from app.domain import Line, LinePlan, MachineType, Operation, Role, Style, Worker
from app.line_math import evaluate_plan, list_moves, validate_plan
from app.optimizer import STEPS_PER_HOUR, BalanceSettings, NoFeasiblePlan, balance_line
from app.quick_fix import supervisor_quick_fix

FAST = BalanceSettings(time_limit_seconds=1.0)


# --- The small example from learn/01-domain-concepts.md -------------------------


@pytest.fixture
def toy_style() -> Style:
    return Style(
        id="toy",
        name="Toy garment",
        source="learning example",
        operations=[
            Operation(id=1, name="A", machine=MachineType.SNL, smv=0.5),
            Operation(id=2, name="B", machine=MachineType.SNL, smv=1.0),
            Operation(id=3, name="C", machine=MachineType.SNL, smv=0.5),
            Operation(id=4, name="D", machine=MachineType.SNL, smv=1.0),
        ],
    )


@pytest.fixture
def toy_line() -> Line:
    everything = {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0}
    return Line(
        id="toy-line",
        name="Toy line",
        style_id="toy",
        machines={MachineType.SNL: 4},
        workers=[Worker(id=f"W{i}", name=f"Worker {i}", role=Role.OPERATOR, skills=dict(everything)) for i in range(1, 5)],
        standard_plan=LinePlan(allocations={"W1": {1: 1.0}, "W2": {2: 1.0}, "W3": {3: 1.0}, "W4": {4: 1.0}}),
    )


def test_toy_line_gets_close_to_the_ideal_80(toy_style, toy_line):
    # The exact 80 needs shares of 2/3 and 1/3. In 5% steps the best is 78.
    result = balance_line(toy_style, toy_line, settings=FAST)
    assert 78 <= result.metrics.output_per_hour <= 80
    assert result.status == "optimal"


def test_toy_line_with_an_absence_finds_the_best_60(toy_style, toy_line):
    result = balance_line(toy_style, toy_line, absent={"W4"}, settings=FAST)
    assert result.metrics.output_per_hour == pytest.approx(60, abs=0.01)
    assert "W4" not in result.plan.allocations


def test_raises_when_nobody_present_can_do_a_job(toy_style, toy_line):
    for worker in toy_line.workers[:3]:
        del worker.skills[4]  # only W4 can do D
    with pytest.raises(NoFeasiblePlan, match="D"):
        balance_line(toy_style, toy_line, absent={"W4"}, settings=FAST)


# --- The sample polo line ----------------------------------------------------------


@pytest.fixture(scope="module")
def sample():
    return load_style(), load_line()


def test_optimizer_beats_the_usual_seating_by_a_wide_margin(sample):
    style, line = sample
    usual = evaluate_plan(style, line, line.standard_plan).output_per_hour
    result = balance_line(style, line, settings=FAST)
    assert result.metrics.output_per_hour >= 1.3 * usual


def test_optimized_plan_follows_every_rule(sample):
    style, line = sample
    absent = {"W05", "W17", "W30"}
    settings = BalanceSettings(time_limit_seconds=1.0)
    result = balance_line(style, line, absent, settings=settings)

    assert validate_plan(style, line, result.plan) == []
    assert not absent & set(result.plan.allocations)
    for tasks in result.plan.allocations.values():
        assert len(tasks) <= settings.max_operations_per_worker
        if len(tasks) == 2:
            a, b = tasks
            assert abs(a - b) <= settings.max_distance
        for share in tasks.values():
            assert share >= settings.min_share
            assert (share * STEPS_PER_HOUR) == pytest.approx(round(share * STEPS_PER_HOUR))


def test_zero_moves_keeps_the_usual_seating(sample):
    style, line = sample
    result = balance_line(style, line, settings=BalanceSettings(max_moves=0, time_limit_seconds=1.0))
    assert result.moves == []
    usual = evaluate_plan(style, line, line.standard_plan).output_per_hour
    assert result.metrics.output_per_hour == pytest.approx(usual, abs=0.1)


def test_allowing_more_moves_never_lowers_output(sample):
    style, line = sample
    outputs = [
        balance_line(style, line, settings=BalanceSettings(max_moves=m, time_limit_seconds=1.0)).metrics.output_per_hour
        for m in (0, 1, 2)
    ]
    assert outputs == sorted(outputs)
    for m, output in zip((0, 1, 2), outputs):
        assert output > 0, f"{m} moves gave no output"


def test_moves_respect_the_limit(sample):
    style, line = sample
    result = balance_line(style, line, settings=BalanceSettings(max_moves=2, time_limit_seconds=1.0))
    assert len(result.moves) <= 2


@pytest.mark.parametrize(
    "absent",
    [{"W05", "W09", "W37"}, {"W08", "W17", "W32"}, {"W01", "W28", "W39"}, {"W15", "W18", "W29"}],
)
def test_with_equal_moves_the_optimizer_at_least_matches_the_quick_fix(sample, absent):
    style, line = sample
    quick = supervisor_quick_fix(style, line, absent)
    assert validate_plan(style, line, quick) == []
    quick_moves = len(list_moves(line, line.standard_plan, quick, absent))
    same = balance_line(style, line, absent, settings=BalanceSettings(max_moves=quick_moves, time_limit_seconds=1.0))
    assert same.metrics.output_per_hour >= evaluate_plan(style, line, quick).output_per_hour - 0.01


def test_button_hole_absence_needs_the_optimizer(sample):
    """Only W18 can cover button hole, and a 50/50 split would put her on two jobs
    28 places apart. The rule of thumb can't restart the line; the optimizer can."""
    style, line = sample
    absent = {"W01", "W28", "W39"}
    quick = supervisor_quick_fix(style, line, absent)
    assert evaluate_plan(style, line, quick).output_per_hour == 0
    result = balance_line(style, line, absent, settings=FAST)
    assert result.metrics.output_per_hour > 90


def test_quick_fix_is_valid_and_the_optimizer_beats_it(sample):
    style, line = sample
    absent = {"W08", "W17", "W32"}
    quick = supervisor_quick_fix(style, line, absent)
    assert validate_plan(style, line, quick) == []
    quick_output = evaluate_plan(style, line, quick).output_per_hour
    assert quick_output > 0
    optimized = balance_line(style, line, absent, settings=FAST)
    assert optimized.metrics.output_per_hour >= quick_output
    assert len(list_moves(line, line.standard_plan, quick, absent)) <= len(absent)
