"""Line maths: each operation's capacity, the bottleneck, output and efficiency.

These are pure functions (no database, no web), so they are easy to test and
reuse. The optimizer and the hourly checks build on them.

Key formulas (see learn/01-domain-concepts.md):
    capacity of one worker on one operation = share * 60 / SMV * efficiency
    capacity of an operation = sum over the workers on it
    line output per hour      = the smallest operation capacity (the bottleneck)
    line efficiency           = output * garment SMV / (workers * 60)
"""

from __future__ import annotations

from pydantic import BaseModel

from app.domain import Line, LinePlan, MachineType, Style

MINUTES_PER_HOUR = 60
_TOLERANCE = 1e-6


class OperationCapacity(BaseModel):
    operation_id: int
    name: str
    capacity: float  # pieces per hour
    worker_ids: list[str]


class PlanMetrics(BaseModel):
    output_per_hour: float
    bottleneck_operation_id: int
    line_efficiency: float  # 0 to 1
    workers_used: int
    capacities: list[OperationCapacity]


def operation_capacities(style: Style, line: Line, plan: LinePlan) -> list[OperationCapacity]:
    """Pieces per hour each operation can produce under this plan, in sewing order."""
    capacity = {op.id: 0.0 for op in style.operations}
    workers_on = {op.id: [] for op in style.operations}

    for worker_id, tasks in plan.allocations.items():
        worker = line.worker(worker_id)
        for op_id, share in tasks.items():
            efficiency = worker.skills.get(op_id, 0.0)
            smv = style.operation(op_id).smv
            capacity[op_id] += share * MINUTES_PER_HOUR / smv * efficiency
            workers_on[op_id].append(worker_id)

    return [
        OperationCapacity(
            operation_id=op.id,
            name=op.name,
            capacity=round(capacity[op.id], 2),
            worker_ids=workers_on[op.id],
        )
        for op in style.operations
    ]


def line_efficiency(output_per_hour: float, total_smv: float, workers: int) -> float:
    """Share of the workers' minutes that turns into finished garments."""
    if workers == 0:
        return 0.0
    return output_per_hour * total_smv / (workers * MINUTES_PER_HOUR)


def evaluate_plan(style: Style, line: Line, plan: LinePlan) -> PlanMetrics:
    """Output, bottleneck and efficiency of a plan."""
    capacities = operation_capacities(style, line, plan)
    # min() keeps the first of equal values, so ties go to the earliest operation.
    bottleneck = min(capacities, key=lambda c: c.capacity)
    workers_used = sum(
        1 for tasks in plan.allocations.values() if any(share > 0 for share in tasks.values())
    )
    output = bottleneck.capacity
    return PlanMetrics(
        output_per_hour=output,
        bottleneck_operation_id=bottleneck.operation_id,
        line_efficiency=round(line_efficiency(output, style.total_smv, workers_used), 4),
        workers_used=workers_used,
        capacities=capacities,
    )


def without_workers(plan: LinePlan, absent: set[str]) -> LinePlan:
    """The same plan with absent workers removed, before anyone is moved."""
    return LinePlan(
        allocations={w: tasks for w, tasks in plan.allocations.items() if w not in absent}
    )


def validate_plan(style: Style, line: Line, plan: LinePlan) -> list[str]:
    """Return every rule the plan breaks. An empty list means the plan is valid."""
    problems: list[str] = []
    worker_ids = {w.id for w in line.workers}
    op_ids = {op.id for op in style.operations}
    machine_users: dict[MachineType, set[str]] = {}

    for worker_id, tasks in plan.allocations.items():
        if worker_id not in worker_ids:
            problems.append(f"{worker_id}: not on this line")
            continue
        worker = line.worker(worker_id)

        total_share = sum(tasks.values())
        if total_share > 1 + _TOLERANCE:
            problems.append(f"{worker_id}: assigned {total_share:.2f} of an hour, more than 1")

        for op_id, share in tasks.items():
            if op_id not in op_ids:
                problems.append(f"{worker_id}: operation {op_id} is not in the bulletin")
                continue
            if not 0 < share <= 1:
                problems.append(f"{worker_id}: share {share} on operation {op_id} must be above 0 and at most 1")
            if worker.skills.get(op_id, 0) <= 0:
                problems.append(f"{worker_id}: not trained for operation {op_id}")
            machine = style.operation(op_id).machine
            if machine != MachineType.MNL:
                machine_users.setdefault(machine, set()).add(worker_id)

    for machine, users in machine_users.items():
        available = line.machines.get(machine, 0)
        if len(users) > available:
            problems.append(f"{machine.value}: {len(users)} workers need one but the line has {available}")

    return problems
