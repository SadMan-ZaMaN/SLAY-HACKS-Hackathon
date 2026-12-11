"""The supervisor's quick fix: a common rule of thumb, used as a baseline.

When someone is absent, fill their job with the best-trained person who can be
spared and move them over completely. If nobody can be spared, the
best-trained person splits their time 50/50. There's no balancing of the rest
of the line. Anyone the supervisor keeps in place is never picked.

It follows the same rules as every other plan (PlanRules), so the comparison
with the optimizer is fair: it can't, for example, send someone to two jobs at
opposite ends of the line.
"""

from __future__ import annotations

from app.domain import Line, LinePlan, Style
from app.line_math import PlanRules, validate_plan


def supervisor_quick_fix(
    style: Style,
    line: Line,
    absent: set[str],
    base_plan: LinePlan | None = None,
    rules: PlanRules = PlanRules(),
    keep: frozenset[str] = frozenset(),
) -> LinePlan:
    base = base_plan or line.standard_plan
    plan = {w: dict(tasks) for w, tasks in base.allocations.items() if w not in absent}

    def people_on(op_id: int) -> int:
        return sum(1 for tasks in plan.values() if op_id in tasks)

    def can_be_spared(worker_id: str) -> bool:
        """Every job they do now has someone else on it too."""
        return all(people_on(op_id) >= 2 for op_id in plan[worker_id])

    def follows_rules(candidate: dict[str, dict[int, float]]) -> bool:
        return not validate_plan(style, line, LinePlan(allocations=candidate), rules)

    for absent_id in sorted(absent):
        for op_id in base.allocations.get(absent_id, {}):
            if people_on(op_id) > 0:
                continue  # someone else already does this job
            trained = sorted(
                (w for w in line.workers if w.id in plan and w.id not in keep and w.skills.get(op_id, 0) > 0),
                key=lambda w: -w.skills[op_id],
            )
            # Options in the order a supervisor would try them.
            options = [{w.id: {op_id: 1.0}} for w in trained if can_be_spared(w.id)]
            options += [
                {w.id: {**{o: s / 2 for o, s in plan[w.id].items()}, op_id: 0.5}} for w in trained
            ]
            for change in options:
                if follows_rules({**plan, **change}):
                    plan.update(change)
                    break
            # If no option follows the rules, the job stays empty and the line stops.

    return LinePlan(allocations=plan)
