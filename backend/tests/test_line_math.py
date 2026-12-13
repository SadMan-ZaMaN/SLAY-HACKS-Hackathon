"""Tests for the line maths, using the small example from chronicle/05-concepts/details/01-domain-concepts.md.

Four operations (SMV 0.5, 1.0, 0.5, 1.0) and four workers who are 100%
efficient on everything, so the answers can be checked by hand.
"""

import pytest

from app.domain import Line, LinePlan, MachineType, Operation, Role, Style, Worker
from app.line_math import PlanRules, evaluate_plan, line_efficiency, validate_plan, without_workers


@pytest.fixture
def style() -> Style:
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
def line() -> Line:
    everything = {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0}
    return Line(
        id="toy-line",
        name="Toy line",
        style_id="toy",
        machines={MachineType.SNL: 4},
        workers=[Worker(id=f"W{i}", name=f"Worker {i}", role=Role.OPERATOR, skills=everything) for i in range(1, 5)],
        standard_plan=LinePlan(allocations={"W1": {1: 1.0}, "W2": {2: 1.0}, "W3": {3: 1.0}, "W4": {4: 1.0}}),
    )


def test_one_worker_per_operation_is_limited_by_the_slowest(style, line):
    metrics = evaluate_plan(style, line, line.standard_plan)
    assert metrics.output_per_hour == 60
    assert metrics.bottleneck_operation_id == 2  # B and D tie, the first one wins
    assert metrics.line_efficiency == 0.75


def test_sharing_work_reaches_the_ideal_80(style, line):
    # At 80 garments an hour, each worker has 0.75 minutes of work per garment.
    # W1 does all of A (0.5 min = 2/3 of their hour) and a quarter of B (0.25 min = 1/3).
    # W2 does the other three quarters of B, which fills their whole hour. W3 and W4 mirror this on C and D.
    balanced = LinePlan(
        allocations={
            "W1": {1: 2 / 3, 2: 1 / 3},
            "W2": {2: 1.0},
            "W3": {3: 2 / 3, 4: 1 / 3},
            "W4": {4: 1.0},
        }
    )
    assert validate_plan(style, line, balanced) == []
    metrics = evaluate_plan(style, line, balanced)
    assert metrics.output_per_hour == pytest.approx(80, abs=0.01)
    assert metrics.line_efficiency == pytest.approx(1.0, abs=0.001)


def test_absent_worker_stops_the_line_until_someone_moves(style, line):
    plan = without_workers(line.standard_plan, {"W4"})
    metrics = evaluate_plan(style, line, plan)
    assert metrics.output_per_hour == 0
    assert metrics.bottleneck_operation_id == 4


def test_quick_guess_after_absence_gives_40(style, line):
    quick_guess = LinePlan(allocations={"W1": {1: 1.0}, "W2": {2: 1.0}, "W3": {3: 1 / 3, 4: 2 / 3}})
    metrics = evaluate_plan(style, line, quick_guess)
    assert metrics.output_per_hour == pytest.approx(40, abs=0.01)


def test_best_arrangement_after_absence_gives_60(style, line):
    best = LinePlan(allocations={"W1": {1: 0.5, 2: 0.5}, "W2": {2: 0.5, 3: 0.5}, "W3": {4: 1.0}})
    metrics = evaluate_plan(style, line, best)
    assert metrics.output_per_hour == pytest.approx(60, abs=0.01)


def test_line_efficiency_example_from_the_notes():
    # 40 workers, 150 garments of SMV 10 in one hour -> 62.5%
    assert line_efficiency(150, 10, 40) == pytest.approx(0.625)


def test_line_efficiency_with_no_workers_is_zero():
    assert line_efficiency(0, 10, 0) == 0


def test_validation_enforces_the_practical_rules(style, line):
    rules = PlanRules(max_operations_per_worker=2, min_share=0.10, max_distance=2)
    bad = LinePlan(
        allocations={
            "W1": {1: 0.3, 2: 0.3, 3: 0.3},  # three jobs
            "W2": {1: 0.5, 4: 0.5},  # jobs 1 and 4 are 3 apart
            "W3": {3: 0.95, 4: 0.05},  # 5% is below the minimum share
        }
    )
    problems = validate_plan(style, line, bad, rules)
    assert any("W1: 3 jobs" in p for p in problems)
    assert any("W2: jobs 1 and 4 are more than 2 apart" in p for p in problems)
    assert any("W3: share 0.05 on operation 4 is below the minimum" in p for p in problems)


def test_validation_catches_overbooked_untrained_and_missing_machines(style, line):
    line.workers[0].skills = {1: 1.0}  # W1 can only do A
    line.machines = {MachineType.SNL: 1}
    bad = LinePlan(allocations={"W1": {1: 0.8, 2: 0.4}, "W2": {2: 1.0}, "W9": {1: 1.0}})
    problems = validate_plan(style, line, bad)
    assert any("W1: assigned 1.20" in p for p in problems)
    assert any("W1: not trained for operation 2" in p for p in problems)
    assert any("W9: not on this line" in p for p in problems)
    assert any("SNL: 2 workers need one but the line has 1" in p for p in problems)
