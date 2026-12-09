"""Learning each worker's real speed on each job from the confirmed hourly counts.

The line file says how fast each worker is on each job (their skill: 0.8 = 80% of
standard pace). Someone wrote that down once, as a guess. Every confirmed hour shows
what really happened, so the app corrects the guess, carefully:

1. Which counts show speed? A step can only make what reaches it. If it made about
   as many as the step before it, it may have been waiting for work, so its count
   says nothing about how fast its people are. Two kinds of count are trusted:
   - the first step's (cut pieces are always there to sew), and
   - a step that made clearly fewer (TRUST_MARGIN) than the step before it: work was
     left over, so the step was holding things up and its people worked flat out.
   Hours the supervisor marked unusual (power cut, breakdown) are skipped, and so is
   a count of 0 (the step didn't run, which isn't about speed).
2. What speed did it show? A trusted step made m pieces. At the line file's speeds,
   the plan in force expected E. Everyone on that step showed m / E of their file
   speed there (one count can't tell two people on the same step apart).
3. How much does one hour count? Each person's evidence is weighted by how much of
   the hour they spent on the step and how much of its output was theirs. The file
   speed counts as PRIOR_HOURS hours of evidence, and the estimate is the weighted
   average of everything:

       learned = (PRIOR_HOURS x file speed + sum(weight x seen)) / (PRIOR_HOURS + sum(weight))

   One hour moves the estimate a little; two weeks of hours move it most of the way.

Learned speeds aren't stored. They are worked out from the saved hours each time, so
they can't go stale when an hour is corrected. A day's plans use what was learned from
the days before it, so the numbers behind a plan don't change while people are
sitting in it.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from pydantic import BaseModel, Field

from app.domain import Line, Style
from app.hour_review import plan_in_force
from app.line_math import MINUTES_PER_HOUR
from app.storage import DayRecord, HourRecord

PRIOR_HOURS = 16.0  # the line file's speed counts as two working days of evidence
TRUST_MARGIN = 0.03  # a step must make at least 3% fewer than the step before for its count to show speed
SPEED_LIMITS = (0.3, 1.5)  # one hour can't say someone is slower than 30% or faster than 150% of what was expected
NOTICEABLE = 0.02  # a learned speed 2 points (e.g. 0.80 -> 0.78) or more from the file's counts as changed


class Observation(BaseModel):
    """One person's speed on one job, as one trusted count showed it."""

    day: date
    hour: int
    worker_id: str
    operation_id: int
    seen: float = Field(description="The skill the count showed, e.g. 0.72.")
    weight: float = Field(description="Hours of evidence: share of the hour on the step x share of the step's output.")


class SkillEstimate(BaseModel):
    worker_id: str
    operation_id: int
    file_skill: float = Field(description="The skill written in the line file.")
    learned: float
    evidence_hours: float = Field(description="Hours of evidence behind it, after weighting.")


class LearningSummary(BaseModel):
    """What plans learned from, for the whole line. Deliberately not per person."""

    hours_used: int = Field(description="Counted hours that showed somebody's speed.")
    days: int = Field(description="Days those hours came from.")
    unusual_hours_skipped: int = Field(description="Hours marked unusual, left out on purpose.")
    slower: int = Field(description="Worker-job speeds learned noticeably slower than the line file says.")
    faster: int = Field(description="Worker-job speeds learned noticeably faster than the line file says.")


class Learning(BaseModel):
    line: Line = Field(description="The line with every learned speed in place of the file's.")
    estimates: list[SkillEstimate] = Field(description="Every worker-job speed with evidence behind it.")
    summary: LearningSummary


def trusted_steps(style: Style, made: dict[int, int]) -> list[int]:
    """The steps whose count shows their people's speed, not how much work reached them."""
    trusted: list[int] = []
    previous: int | None = None
    for i, op in enumerate(style.operations):
        count = made.get(op.id)
        if count and (i == 0 or (previous is not None and count <= previous * (1 - TRUST_MARGIN))):
            trusted.append(op.id)
        previous = count
    return trusted


def hour_observations(style: Style, line: Line, day: DayRecord, hour: HourRecord) -> list[Observation]:
    """Everything one hour shows about people's speeds. `line` must be the line file, unlearned."""
    if hour.unusual:
        return []
    plan = plan_in_force(day, hour.hour).plan
    made = {c.operation_id: c.pieces for c in hour.counts}
    workers = {w.id: w for w in line.workers}
    low, high = SPEED_LIMITS
    found = []
    for op_id in trusted_steps(style, made):
        smv = style.operation(op_id).smv
        on_step = {w: jobs[op_id] for w, jobs in plan.allocations.items() if op_id in jobs}
        if not on_step or any(w not in workers for w in on_step):
            continue  # nobody planned there, or someone the line file no longer has
        # What each person was expected to make in the hour at their file speed.
        expected = {w: share * MINUTES_PER_HOUR / smv * workers[w].skills.get(op_id, 0.0) for w, share in on_step.items()}
        total = sum(expected.values())
        if total <= 0:
            continue
        ratio = min(high, max(low, made[op_id] / total))
        found += [
            Observation(
                day=day.day,
                hour=hour.hour,
                worker_id=w,
                operation_id=op_id,
                seen=workers[w].skills[op_id] * ratio,
                weight=on_step[w] * expected[w] / total,
            )
            for w in on_step
            if expected[w] > 0
        ]
    return found


def shrink(file_skill: float, seen: list[Observation]) -> float:
    """The file speed and the evidence, averaged: the file counts as PRIOR_HOURS hours."""
    weight = sum(o.weight for o in seen)
    return (PRIOR_HOURS * file_skill + sum(o.weight * o.seen for o in seen)) / (PRIOR_HOURS + weight)


def learn(style: Style, line: Line, days: list[DayRecord], before: date | None = None) -> Learning:
    """Learn speeds from the saved days, only those before `before` if it's given."""
    days = [d for d in days if before is None or d.day < before]
    by_pair: dict[tuple[str, int], list[Observation]] = defaultdict(list)
    hours_used: set[tuple[date, int]] = set()
    for day in days:
        for hour in day.hours:
            for o in hour_observations(style, line, day, hour):
                by_pair[(o.worker_id, o.operation_id)].append(o)
                hours_used.add((day.day, hour.hour))

    workers = {w.id: w for w in line.workers}
    estimates = [
        SkillEstimate(
            worker_id=w,
            operation_id=op,
            file_skill=workers[w].skills[op],
            learned=round(shrink(workers[w].skills[op], seen), 4),
            evidence_hours=round(sum(o.weight for o in seen), 2),
        )
        for (w, op), seen in sorted(by_pair.items())
    ]

    learned: dict[str, dict[int, float]] = defaultdict(dict)
    for e in estimates:
        learned[e.worker_id][e.operation_id] = e.learned
    learned_line = line.model_copy(
        update={"workers": [w.model_copy(update={"skills": {**w.skills, **learned[w.id]}}) for w in line.workers]}
    )
    return Learning(
        line=learned_line,
        estimates=estimates,
        summary=LearningSummary(
            hours_used=len(hours_used),
            days=len({d for d, _ in hours_used}),
            unusual_hours_skipped=sum(h.unusual for d in days for h in d.hours),
            slower=sum(e.learned <= e.file_skill - NOTICEABLE for e in estimates),
            faster=sum(e.learned >= e.file_skill + NOTICEABLE for e in estimates),
        ),
    )
