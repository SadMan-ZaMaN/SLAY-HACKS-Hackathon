"""Line balancing optimizer: who should sit where today.

We describe the problem to Google OR-Tools' CP-SAT solver as
  variables   - what share of each worker's hour goes to each operation,
  constraints - the rules a real line must follow,
  objective   - the goal: make the slowest operation as fast as possible,
and the solver searches for the best values. See chronicle/05-concepts/details/02-optimization-concepts.md.

It solves in three rounds:
  1. Find the highest possible output.
  2. Find the fewest moves that keep output within `output_tolerance` of that.
  3. With that many moves, get the highest output again.
Round 2 matters because a supervisor would rather make 4 moves for 140/hr
than 25 moves for 141/hr.
"""

from __future__ import annotations

import math
import time

from ortools.sat.python import cp_model
from pydantic import BaseModel, Field

from app.domain import Line, LinePlan, MachineType, Style
from app import plan_cache
from app.machine import cpus, solver_time_factor
from app.line_math import (
    MINUTES_PER_HOUR,
    Move,
    PlanMetrics,
    PlanRules,
    evaluate_plan,
    list_moves,
    validate_plan,
)

STEPS_PER_HOUR = 20  # shares are chosen in 5% steps, which a supervisor can actually follow
SCALE = 100  # capacities are counted in hundredths of a piece, because the solver only uses whole numbers
WALL_CLOCK_MARGIN = 10  # a repeatable search is limited by work; the clock stops it only if something is badly wrong


class BalanceSettings(PlanRules):
    """The plan rules (inherited from PlanRules) plus settings for the solver."""

    max_moves: int | None = Field(default=None, ge=0, description="Limit on how many workers may change jobs.")
    output_tolerance: float = Field(default=0.01, ge=0, lt=1, description="Output we give up to save moves (0.01 = 1%).")
    time_limit_seconds: float = Field(
        default=2.0,
        gt=0,
        description=(
            "Time limit for each of the three rounds. With repeatable, a limit on the solver's work instead "
            "(deterministic time: about this many seconds on a typical machine), with the clock only as a safety net."
        ),
    )
    repeatable: bool = Field(
        default=False,
        description=(
            "Search with one thread and a fixed seed, and limit work rather than seconds, so the same question always "
            "gets the same answer: even when several answers are equally good, and even on a busy or slow machine. "
            "Slower on big searches; the hourly suggestion (one move) uses it."
        ),
    )
    best_output_only: bool = Field(
        default=False,
        description=(
            "Stop after round 1, the highest output, without looking for fewer moves. For measuring what "
            "the line can make (scripts/absence_curve.py): status 'optimal' then means the output is proven best."
        ),
    )
    keep: list[str] = Field(
        default_factory=list,
        description=(
            "Workers the supervisor won't move: each keeps the jobs they have in the base plan, and the plan works "
            "around them. Their shares of those jobs may still change, unless keep_unmoved_shares. Absent ones are ignored."
        ),
    )
    keep_unmoved_shares: bool = Field(
        default=False,
        description=(
            "Workers who don't move keep exactly the shares they had in the base plan. For changes during the day, "
            "when only the person who moves should be told anything new. A change of share then counts as a move too."
        ),
    )


class BalanceResult(BaseModel):
    plan: LinePlan
    metrics: PlanMetrics
    moves: list[Move]
    status: str  # "optimal" if the solver proved it's the best, "feasible" if it ran out of time first, "saved" if read back from the day
    solve_seconds: float
    rushed: bool = Field(
        default=False,
        description="The server is too small to finish in time, so a much better plan may exist: don't draw conclusions from this one's output.",
    )


class NoFeasiblePlan(Exception):
    """Raised when no arrangement of the present workers can run the line."""


class SolverTimedOut(NoFeasiblePlan):
    """The solver ran out of time before finding any plan. A longer time limit may find one.

    A kind of NoFeasiblePlan, so code that only needs "no plan" can treat both alike;
    code that measures the line (scripts/absence_curve.py) must tell them apart.
    """


def balance_line(
    style: Style,
    line: Line,
    absent: set[str] = frozenset(),
    base_plan: LinePlan | None = None,
    settings: BalanceSettings = BalanceSettings(),
) -> BalanceResult:
    """The best plan for the workers present. On a server with the plan cache on (plan_cache.py), a question
    asked before is answered from the cache; anything else is solved here."""
    key = plan_cache.question_key(style, line, absent, base_plan, settings)
    saved = plan_cache.lookup(key)
    if saved is not None:
        return BalanceResult.model_validate(saved)
    result = solve_line(style, line, absent, base_plan, settings)
    plan_cache.record(key, result)
    return result


def solve_line(
    style: Style,
    line: Line,
    absent: set[str] = frozenset(),
    base_plan: LinePlan | None = None,
    settings: BalanceSettings = BalanceSettings(),
) -> BalanceResult:
    """Solve it now, with CP-SAT, in the three rounds described at the top of this file."""
    started = time.perf_counter()
    base = base_plan or line.standard_plan
    present = [w for w in line.workers if w.id not in absent]
    operations = {op.id: op for op in style.operations}

    uncovered = [
        op.name for op in style.operations if not any(w.skills.get(op.id, 0) > 0 for w in present)
    ]
    if uncovered:
        raise NoFeasiblePlan("Nobody present is trained for: " + ", ".join(uncovered))

    model = cp_model.CpModel()
    min_steps = max(1, math.ceil(settings.min_share * STEPS_PER_HOUR))

    # --- Variables -----------------------------------------------------------
    # steps[w, o]: how many 5% steps of worker w's hour go to operation o (0 to 20).
    # uses[w, o]:  True if worker w works on operation o at all.
    steps: dict[tuple[str, int], cp_model.IntVar] = {}
    uses: dict[tuple[str, int], cp_model.IntVar] = {}
    for w in present:
        for op_id, efficiency in w.skills.items():
            if efficiency <= 0 or op_id not in operations:
                continue
            s = model.new_int_var(0, STEPS_PER_HOUR, f"steps_{w.id}_{op_id}")
            u = model.new_bool_var(f"uses_{w.id}_{op_id}")
            model.add(s >= min_steps).only_enforce_if(u)
            model.add(s == 0).only_enforce_if(~u)
            steps[w.id, op_id] = s
            uses[w.id, op_id] = u

    # --- Constraints on each worker --------------------------------------------
    machine_users: dict[MachineType, list[cp_model.IntVar]] = {}
    for w in present:
        mine = [op_id for (wid, op_id) in steps if wid == w.id]
        # Nobody works more than one hour per hour.
        model.add(sum(steps[w.id, o] for o in mine) <= STEPS_PER_HOUR)
        # At most a few different jobs each.
        model.add(sum(uses[w.id, o] for o in mine) <= settings.max_operations_per_worker)
        # Two jobs of one worker must be close together on the line.
        for i, a in enumerate(mine):
            for b in mine[i + 1 :]:
                if abs(a - b) > settings.max_distance:
                    model.add(uses[w.id, a] + uses[w.id, b] <= 1)

        # A worker occupies one machine of each type they use (manual work needs none).
        # Two jobs on two different machine types means two machines, which the
        # machine count below has to allow. Same rule as validate_plan().
        machine_of = {o: operations[o].machine for o in mine if operations[o].machine != MachineType.MNL}
        sits_at = {m: model.new_bool_var(f"machine_{w.id}_{m.value}") for m in set(machine_of.values())}
        for o, m in machine_of.items():
            model.add_implication(uses[w.id, o], sits_at[m])
        for m, var in sits_at.items():
            machine_users.setdefault(m, []).append(var)

    # The line can't use more machines of a type than it has.
    for m, users in machine_users.items():
        model.add(sum(users) <= line.machines.get(m, 0))

    # --- Output: the slowest operation ------------------------------------------
    # One step of a worker on an operation produces
    #   (60 / 20) * efficiency / SMV pieces per hour, stored x100 as a whole number.
    output = model.new_int_var(0, 10_000 * SCALE, "output_x100")
    for op in style.operations:
        terms = []
        for w in present:
            if (w.id, op.id) in steps:
                coefficient = round(SCALE * (MINUTES_PER_HOUR / STEPS_PER_HOUR) * w.skills[op.id] / op.smv)
                terms.append(coefficient * steps[w.id, op.id])
        model.add(sum(terms) >= output)

    # --- Moves: a worker has moved if they gain a job or drop one of their usual jobs ---
    moved = {}
    for w in present:
        base_jobs = set(base.allocations.get(w.id, {}))
        mine = [o for (wid, o) in uses if wid == w.id]
        new_jobs = [uses[w.id, o] for o in mine if o not in base_jobs]
        kept_jobs = [uses[w.id, o] for o in mine if o in base_jobs]
        dropped_untrained = base_jobs - set(mine)  # a usual job they can no longer do counts as a move
        moved[w.id] = model.new_bool_var(f"moved_{w.id}")
        for u in new_jobs:
            model.add_implication(u, moved[w.id])
        for u in kept_jobs:
            model.add_implication(~u, moved[w.id])
        if dropped_untrained:
            model.add(moved[w.id] == 1)
    for wid in settings.keep:
        if wid in moved:  # absent people aren't on the line to keep
            model.add(moved[wid] == 0)  # the supervisor's override: the plan works around this person
    if settings.keep_unmoved_shares:
        # Unless a worker counts as moved, every share stays exactly as in the base plan.
        for (wid, op_id), s in steps.items():
            kept = round(base.allocations.get(wid, {}).get(op_id, 0) * STEPS_PER_HOUR)
            model.add(s == kept).only_enforce_if(~moved[wid])
    total_moves = sum(moved.values())
    if settings.max_moves is not None:
        model.add(total_moves <= settings.max_moves)
    total_steps = sum(steps.values())  # used only to break ties, see round 3

    # --- Solve in three rounds --------------------------------------------------
    solver = cp_model.CpSolver()
    # Eight threads search in parallel and the first good answer wins, so when answers tie the winner
    # can differ from run to run. One thread with a fixed seed always takes the same path.
    # On a small server, one thread per processor it has (machine.py): more would only take turns.
    solver.parameters.num_workers = 1 if settings.repeatable else (cpus() or 8)
    if settings.repeatable:
        solver.parameters.random_seed = 0
        # A limit in seconds stops a search at a different point on a busy or slower machine, and so can
        # change the answer. A limit on work (deterministic time) stops it at the same point everywhere;
        # the clock stays only as a safety net.
        solver.parameters.max_deterministic_time = settings.time_limit_seconds
        solver.parameters.max_time_in_seconds = settings.time_limit_seconds * WALL_CLOCK_MARGIN * solver_time_factor()
    else:
        # On a slow server the clock allows proportionally more (machine.py); elsewhere the factor is 1.
        solver.parameters.max_time_in_seconds = settings.time_limit_seconds * solver_time_factor()
    statuses = []

    def solve() -> None:
        status = solver.solve(model)
        if status == cp_model.UNKNOWN:
            raise SolverTimedOut(f"The solver found no plan within {settings.time_limit_seconds} s")
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise NoFeasiblePlan(f"Solver found no plan (status {solver.status_name(status)})")
        statuses.append(status)
        # Start the next round from this answer, so it never gets worse.
        model.clear_hints()
        for var in list(steps.values()) + list(uses.values()) + list(moved.values()):
            model.add_hint(var, solver.value(var))

    model.maximize(output)  # round 1: the highest output possible
    solve()
    best_output = solver.value(output)

    if not settings.best_output_only:
        # Round 2: the fewest moves that keep output within the tolerance.
        model.add(output >= math.floor(best_output * (1 - settings.output_tolerance)))
        model.minimize(total_moves)
        solve()

        # Round 3: with that many moves, the highest output again. Ties are broken by
        # keeping people busy: total_steps is at most 20 per worker (under 1,000 for any
        # real line), so multiplying output by 1,000 means output always wins and
        # total_steps only decides between plans with equal output.
        model.add(total_moves <= solver.value(total_moves))
        model.maximize(output * 1_000 + total_steps)
        solve()

    # --- Turn the answer back into a plan ---------------------------------------
    allocations: dict[str, dict[int, float]] = {}
    for (wid, op_id), s in steps.items():
        value = solver.value(s)
        if value > 0:
            allocations.setdefault(wid, {})[op_id] = value / STEPS_PER_HOUR
    plan = LinePlan(allocations={w.id: allocations[w.id] for w in present if w.id in allocations})

    problems = validate_plan(style, line, plan, settings)
    if problems:  # should never happen: the solver follows the same rules
        raise RuntimeError("Optimizer produced an invalid plan: " + "; ".join(problems))

    return BalanceResult(
        plan=plan,
        metrics=evaluate_plan(style, line, plan),
        moves=list_moves(line, base, plan, absent),
        status="optimal" if all(s == cp_model.OPTIMAL for s in statuses) else "feasible",
        solve_seconds=round(time.perf_counter() - started, 2),
        # On a full-size computer "feasible" is still at or near the best. With the threads limited it can be far off.
        rushed=cpus() is not None and any(s != cp_model.OPTIMAL for s in statuses),
    )
