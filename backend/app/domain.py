"""Core data types: the garment being sewn, the line's workers, and a seating plan.

Everything else in the backend (the maths, the optimizer, the API) works with
these types, so they are the vocabulary of the whole app.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, computed_field


class MachineType(str, Enum):
    """What an operation is done on. Codes follow the published operation bulletin."""

    SNL = "SNL"  # single-needle lockstitch
    OL = "OL"  # overlock
    FL = "FL"  # flatlock
    BH = "BH"  # button-hole machine
    BA = "BA"  # button-attach machine
    IRON = "IRON"  # iron table
    MNL = "MNL"  # manual work by hand, needs no machine


class Operation(BaseModel):
    """One step in making the garment."""

    id: int = Field(description="Position in the bulletin, starting at 1. Also the sewing order.")
    name: str
    machine: MachineType
    smv: float = Field(gt=0, description="Standard minutes for one piece at 100% efficiency.")
    source_workers: int = Field(
        default=1,
        ge=1,
        description="Workers on this operation in the published bulletin. Only used to build the sample line.",
    )


class Style(BaseModel):
    """A garment style and its operation bulletin."""

    id: str
    name: str
    source: str
    operations: list[Operation]

    @computed_field
    @property
    def total_smv(self) -> float:
        """Total work in one garment, in standard minutes."""
        return round(sum(op.smv for op in self.operations), 4)

    def operation(self, operation_id: int) -> Operation:
        for op in self.operations:
            if op.id == operation_id:
                return op
        raise KeyError(f"No operation {operation_id} in style {self.id}")


class Role(str, Enum):
    OPERATOR = "operator"  # runs a sewing machine
    HELPER = "helper"  # manual work and ironing


class Worker(BaseModel):
    id: str
    name: str
    role: Role
    skills: dict[int, float] = Field(
        description=(
            "Operation id -> this worker's efficiency on it (0.8 = 80% of standard pace). "
            "An operation that is missing means the worker can't do it."
        )
    )


class LinePlan(BaseModel):
    """Who works on what.

    allocations maps worker id -> {operation id: share of that worker's time}.
    Example: {"W01": {4: 0.5, 6: 0.5}} means W01 spends half of each hour on
    operation 4 and half on operation 6.
    """

    allocations: dict[str, dict[int, float]]


class Line(BaseModel):
    id: str
    name: str
    style_id: str
    machines: dict[MachineType, int] = Field(
        description="Machines available on the line. Manual work (MNL) needs none."
    )
    workers: list[Worker]
    standard_plan: LinePlan = Field(description="The usual seating when everyone is present.")
    regular_hours_per_day: float = 8

    def worker(self, worker_id: str) -> Worker:
        for w in self.workers:
            if w.id == worker_id:
                return w
        raise KeyError(f"No worker {worker_id} on line {self.id}")
