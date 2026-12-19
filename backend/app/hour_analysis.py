"""What happened on the line in each counted hour, and the one change that would help most.

For each saved hour:
- made vs planned for every step: the count the supervisor confirmed, next to what
  the plan said the step can make (its capacity);
- shirts finished: the count at the last step;
- today's real bottleneck: the step that made the fewest. Steps after a slow step
  wait for work, so their counts are low too; among the steps about as slow as the
  slowest, the earliest is the cause.

For the latest hour, one suggested change for the next hour:
1. Take the speeds the hour really showed. The bottleneck wasn't waiting for work
   (it's the slowest), so its count is what its people can actually do right now.
   Neither was any step that made clearly fewer than the step before it (the same
   rule speed learning uses, skill_learning.trusted_steps): work was left over, so
   its people worked flat out. Scale their speed on those steps to match. Without
   that, fixing the slowest step would promise more than the next-slowest one
   showed it can make. The line passed in already has the speeds learned on
   earlier days (skill_learning.py); this hour adjusts them for today.
2. Ask the optimizer for the best plan that changes **one person**, starting from
   the plan in force, with everyone else exactly where they are.
3. Suggest it only if it adds at least MIN_GAIN shirts an hour.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.domain import Line, LinePlan, Style
from app.hour_review import plan_in_force
from app.line_math import Move, evaluate_plan, operation_capacities
from app.optimizer import BalanceSettings, NoFeasiblePlan, balance_line
from app.sheet_layout import MAX_HOURS, hour_labels
from app.skill_learning import SPEED_LIMITS, trusted_steps
from app.storage import DayRecord, HourRecord

NEAR_SLOWEST = 0.05  # steps within 5% (or 1 piece) of the slowest count as just as slow
MIN_GAIN = 2.0  # a suggestion must add at least this many shirts an hour
ON_TARGET = 0.98  # finishing 98% of the target counts as on target


class StepResult(BaseModel):
    operation_id: int
    name: str
    made: int | None = Field(description="Pieces the step made in the hour, as confirmed. null if it has no number.")
    capacity: float = Field(description="What the plan said the step can make in an hour.")
    worker_ids: list[str]


class HourAnalysis(BaseModel):
    hour: int
    label: str
    unusual: bool = Field(description="Marked unusual by the supervisor (power cut, breakdown...).")
    target: float = Field(description="Shirts an hour the plan in force promised.")
    finished: int | None = Field(description="Shirts finished: the count at the last step.")
    bottleneck_operation_id: int | None = Field(description="Today's real slowest step in this hour.")
    planned_bottleneck_operation_id: int = Field(description="The step the plan expected to be slowest.")
    steps: list[StepResult]


class Suggestion(BaseModel):
    from_hour: int = Field(description="The first hour the change would apply to.")
    move: Move = Field(description="The one person whose job changes: before and after.")
    plan: LinePlan = Field(description="The whole plan with the change, ready to save.")
    expected_now: float = Field(description="Shirts an hour at the speeds seen this hour, without the change.")
    expected_after: float = Field(description="Shirts an hour at the speeds seen this hour, with the change.")


NoSuggestion = Literal["last_hour", "already_changed", "unusual", "no_numbers", "on_target", "near_target", "no_change_possible", "balanced", "nothing_counted"]

# Why there is no suggestion, in English. The screens show their own words for each reason, in English or Bangla.
NO_SUGGESTION_TEXT: dict[str, str] = {
    "last_hour": "That was the last hour of the day.",
    "already_changed": "You already changed the plan for the next hour. Its numbers will show how the change worked.",
    "unusual": "{label} was marked unusual, so no change is suggested from it. The next normal hour will show where the line stands.",
    "no_numbers": "The hour has no numbers to go on.",
    "on_target": "The line made its target. No change needed.",
    "near_target": "The line came close to its target. No change needed.",
    "no_change_possible": "No single change can be made with the people present.",
    "balanced": "No single change would help much. The line is as balanced as one move can make it.",
    "nothing_counted": "Nothing counted yet. Save {first} first.",
}


class DayAnalysis(BaseModel):
    hours: list[HourAnalysis] = Field(description="Every saved hour, in order.")
    finished_today: int = Field(description="Shirts finished in the saved hours.")
    target_so_far: float = Field(description="What the plans promised for the saved hours.")
    suggestion: Suggestion | None
    no_suggestion: str | None = Field(description="Why there is no suggestion, in plain English.")
    no_suggestion_reason: NoSuggestion | None = Field(description="The same reason as a code, so a screen can say it in its own language.")


def real_bottleneck(steps: list[StepResult]) -> int | None:
    """The earliest step that made about as little as the slowest one."""
    counted = [s for s in steps if s.made is not None]
    if not counted:
        return None
    slowest = min(s.made for s in counted if s.made is not None)
    limit = max(slowest * (1 + NEAR_SLOWEST), slowest + 1)
    return next(s.operation_id for s in counted if s.made is not None and s.made <= limit)


def analyse_hour(style: Style, day: DayRecord, hour: HourRecord) -> HourAnalysis:
    plan = plan_in_force(day, hour.hour)
    made = {c.operation_id: c.pieces for c in hour.counts}
    steps = [
        StepResult(
            operation_id=c.operation_id,
            name=c.name,
            made=made.get(c.operation_id),
            capacity=round(c.capacity, 1),
            worker_ids=c.worker_ids,
        )
        for c in plan.metrics.capacities
    ]
    return HourAnalysis(
        hour=hour.hour,
        label=hour.label,
        unusual=hour.unusual,
        target=round(plan.metrics.output_per_hour, 1),
        finished=made.get(style.operations[-1].id),
        bottleneck_operation_id=real_bottleneck(steps),
        planned_bottleneck_operation_id=plan.metrics.bottleneck_operation_id,
        steps=steps,
    )


def line_as_seen(style: Style, line: Line, plan: LinePlan, hour: HourAnalysis) -> Line:
    """The line with the speeds the hour showed: on the bottleneck, and on every step
    that made clearly fewer than the step before it (both were working flat out)."""
    made = {s.operation_id: s.made for s in hour.steps if s.made is not None}
    shown = set(trusted_steps(style, made))
    if hour.bottleneck_operation_id in made:
        shown.add(hour.bottleneck_operation_id)
    # Compared with each step's capacity at the speeds in `line`, not the morning's snapshot:
    # the two differ if an earlier day's hours were saved or corrected since the plan was made.
    capacity = {c.operation_id: c.capacity for c in operation_capacities(style, line, plan)}
    low, high = SPEED_LIMITS
    factors = {op: min(high, max(low, made[op] / capacity[op])) for op in shown if capacity.get(op, 0) > 0}
    if not factors:
        return line
    workers = []
    for w in line.workers:
        jobs = plan.allocations.get(w.id, {})
        skills = {op: s * factors[op] if op in factors and op in jobs else s for op, s in w.skills.items()}
        workers.append(w.model_copy(update={"skills": skills}))
    return line.model_copy(update={"workers": workers})


def suggest(style: Style, line: Line, day: DayRecord, latest: HourAnalysis) -> tuple[Suggestion | None, NoSuggestion | None]:
    """One change for the next hour, or the reason there is none."""
    next_hour = latest.hour + 1
    if next_hour >= MAX_HOURS:
        return None, "last_hour"
    if any(p.from_hour == next_hour and p.reason == "change" for p in day.plans):
        return None, "already_changed"
    if latest.unusual:
        return None, "unusual"
    if latest.bottleneck_operation_id is None:
        return None, "no_numbers"
    bottleneck = next(s for s in latest.steps if s.operation_id == latest.bottleneck_operation_id)
    if bottleneck.made is not None and bottleneck.made >= latest.target * ON_TARGET:
        # The slowest step kept up, but a few pieces can still be short at the end of the line: don't call that made.
        made_it = latest.finished is not None and latest.finished >= latest.target * ON_TARGET
        return None, "on_target" if made_it else "near_target"

    base = plan_in_force(day, next_hour).plan
    seen = line_as_seen(style, line, plan_in_force(day, latest.hour).plan, latest)
    absent = set(day.absent)
    expected_now = evaluate_plan(style, seen, base).output_per_hour
    try:
        result = balance_line(
            style, seen, absent, base_plan=base,
            # repeatable: when two moves tie, the same one is suggested on every reload, not one then the other
            # 2.0 units of work a round: about 4x the most a one-move search was seen to need (0.53)
            settings=BalanceSettings(max_moves=1, keep_unmoved_shares=True, time_limit_seconds=2.0, keep=day.kept, repeatable=True),
        )
    except NoFeasiblePlan:
        return None, "no_change_possible"

    changed = [
        Move(worker_id=w.id, worker_name=w.name, before=base.allocations.get(w.id, {}), after=result.plan.allocations.get(w.id, {}))
        for w in line.workers
        if w.id not in absent and base.allocations.get(w.id, {}) != result.plan.allocations.get(w.id, {})
    ]
    gain = result.metrics.output_per_hour - expected_now
    if not changed or gain < MIN_GAIN:
        return None, "balanced"
    return (
        Suggestion(
            from_hour=next_hour,
            move=changed[0],
            plan=result.plan,
            expected_now=round(expected_now, 1),
            expected_after=round(result.metrics.output_per_hour, 1),
        ),
        None,
    )


def analyse_day(style: Style, line: Line, day: DayRecord) -> DayAnalysis:
    hours = [analyse_hour(style, day, h) for h in day.hours]
    if hours:
        suggestion, reason = suggest(style, line, day, hours[-1])
    else:
        suggestion, reason = None, "nothing_counted"
    text = NO_SUGGESTION_TEXT[reason].format(label=hours[-1].label if hours else "", first=hour_labels(MAX_HOURS)[0]) if reason else None
    return DayAnalysis(
        hours=hours,
        finished_today=sum(h.finished or 0 for h in hours),
        target_so_far=round(sum(h.target for h in hours), 1),
        suggestion=suggestion,
        no_suggestion=text,
        no_suggestion_reason=reason,
    )
