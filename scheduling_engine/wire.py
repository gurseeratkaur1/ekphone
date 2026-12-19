"""Version 1 JSON records shared by the specialist solver, backend and checker."""

import hashlib
import json
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, field_validator, model_validator

from .daily import DailyInputs
from .fair_solver import Policy, Stage
from .common import Count, Record, SlotId, _unique_keys
from .school import SchoolId
from .specialist import Allocation, ChildOutcome, Placement
from .subject_history import HistoryDay, summarize


Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Budget = Annotated[StrictInt, Field(ge=0)]
STAGES = ("ACCESS", "FAIRNESS", "SUBJECT", "RECOVER", "MOVES")


def wire_dict(record: Record) -> dict:
    return record.model_dump(mode="json", by_alias=True)


def _invalid_number(_):
    raise ValueError("only integer numbers are accepted")


def read_json(raw: str | bytes) -> dict:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    value = json.loads(raw, object_pairs_hook=_unique_keys, parse_float=_invalid_number,
                       parse_constant=_invalid_number)
    if not isinstance(value, dict):
        raise ValueError("expected one JSON object")
    return value


def canonical_digest(value: dict) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def input_digest(data: dict) -> str:
    return canonical_digest({k: v for k, v in data.items()
                             if k not in {"runId", "inputDigest", "budgetMs"}})


class BackendPolicy(Record):
    """The six fields serialized by backend/adapter.py at b87bc266."""
    policy_id: Literal["specialist"]
    version: Literal[1]
    access_loss_bps: Annotated[StrictInt, Field(ge=0, le=10_000)]
    scoring_revision: Literal["squared_v1"]
    seed: Literal[1]
    max_consecutive: Literal[2]

    @field_validator("version", "seed", "max_consecutive", mode="before")
    @classmethod
    def strict_integer(cls, value):
        if type(value) is not int:
            raise ValueError("policy settings must be integers")
        return value

    @property
    def workers(self) -> int:
        # Local execution settings must never enter the backend digest.
        return 6

    def internal(self) -> Policy:
        return Policy(**wire_dict(self), workers=self.workers, maxSpanMinutes=480)


WirePolicy = Policy | BackendPolicy


class BackendOutcome(Record):
    child_id: SchoolId
    lesson_id: SchoolId
    outcome: Literal["OFFERED", "CLASH", "BLOCKED", "CANCELLED"]


class SolveInput(DailyInputs):
    schema_version: Literal[1]
    run_id: UUID
    input_digest: Digest
    history: Annotated[tuple[HistoryDay, ...], Field(max_length=4)]
    policy: WirePolicy
    budget_ms: Budget

    @field_validator("schema_version", mode="before")
    @classmethod
    def version_is_integer(cls, value):
        if type(value) is not int:
            raise ValueError("invalid schema version")
        return value

    @model_validator(mode="after")
    def verify_input(self) -> Self:
        if isinstance(self.policy, BackendPolicy) and self.budget_ms > 120_000:
            raise ValueError("backend budget exceeds 120000 ms")
        for rows, key in ((self.pupils, "child_id"), (self.phones, "household_id"),
                          (self.teachers, "teacher_id"), (self.lessons, "lesson_id")):
            ids = [getattr(row, key) for row in rows]
            if ids != sorted(set(ids)):
                raise ValueError("expected unique records sorted by ID")
        summarize(self, self.history)
        if self.input_digest != input_digest(wire_dict(self)):
            raise ValueError("business input digest mismatch")
        return self


def freeze_input(day: DailyInputs, *, run_id: UUID, history: tuple[HistoryDay, ...],
                 policy: WirePolicy, budget_ms: int) -> SolveInput:
    """Build the same immutable request for T2 and T4 from T1's scoped records."""
    data = wire_dict(day)
    data.update(schemaVersion=1, runId=str(run_id), history=[wire_dict(row) for row in history],
                policy=wire_dict(policy), budgetMs=budget_ms)
    data["inputDigest"] = input_digest(data)
    return SolveInput.model_validate(data)


class Violation(Record):
    rule: str
    entity_ids: tuple[SchoolId, ...]
    slots: tuple[SlotId, ...]
    actual: StrictInt | None
    limit: StrictInt | None


class Failure(Record):
    code: str
    phase: str
    retryable: StrictBool
    violations: tuple[Violation, ...]


class Totals(Record):
    required: Count
    accessible: Count
    max_accessible: Count
    min_accessible: Count
    blocked: Count
    clash_losses: Count
    cancelled_lessons: Count
    moved_lessons: Count
    fairness_penalty: Count
    subject_penalty: Count

    @model_validator(mode="after")
    def check_arithmetic(self) -> Self:
        if not self.min_accessible <= self.accessible <= self.max_accessible <= self.required:
            raise ValueError("access outside limits")
        if self.required != self.accessible + self.blocked + self.clash_losses:
            raise ValueError("outcome totals do not balance")
        return self


class SolveOutput(Record):
    schema_version: Literal[1]
    run_id: UUID
    input_digest: Digest
    scoring_revision: SchoolId
    status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "INCOMPLETE", "TIMEOUT", "INVALID"]
    stages: tuple[Stage, ...]
    placements: tuple[Placement, ...]
    allocations: tuple[Allocation, ...]
    outcomes: tuple[ChildOutcome, ...] | tuple[BackendOutcome, ...]
    totals: Totals | None
    failure: Failure | None

    @field_validator("schema_version", mode="before")
    @classmethod
    def version_is_integer(cls, value):
        if type(value) is not int:
            raise ValueError("invalid schema version")
        return value

    @property
    def proven_optimal(self) -> bool:
        return (self.status == "OPTIMAL" and len(self.stages) == len(STAGES)
                and all(s.solver_status == "OPTIMAL" for s in self.stages))

    @model_validator(mode="after")
    def verify_shape(self) -> Self:
        if tuple(s.name for s in self.stages) != STAGES[:len(self.stages)]:
            raise ValueError("incorrect stage order")
        if self.status not in ("OPTIMAL", "FEASIBLE"):
            if self.failure is None or self.totals is not None or self.placements or self.allocations or self.outcomes:
                raise ValueError("failed results require a failure and no assignments or totals")
            for stage in self.stages:
                if stage.solver_status not in ("OPTIMAL", "FEASIBLE") and stage.optimum is not None:
                    raise ValueError("missing assignment cannot carry a value")
            return self
        if any(s.solver_status not in ("OPTIMAL", "FEASIBLE") for s in self.stages):
            raise ValueError("incomplete stage in a successful result")
        # Backend v1 uses OPTIMAL as the sole transport success code.
        # The extended format distinguishes feasible results at both levels.
        backend = bool(self.outcomes) and isinstance(self.outcomes[0], BackendOutcome)
        if self.status == "OPTIMAL" and not backend and not self.proven_optimal:
            raise ValueError("unproven extended result must be FEASIBLE")
        if self.status == "FEASIBLE" and all(s.solver_status == "OPTIMAL" for s in self.stages):
            raise ValueError("missing feasible stage")
        t = self.totals
        if t is None or self.failure is not None:
            raise ValueError("successful output requires totals and no failure")
        if tuple(s.optimum for s in self.stages) != (
                t.max_accessible, t.fairness_penalty, t.subject_penalty, t.accessible, t.moved_lessons):
            raise ValueError("five achieved stage values must match totals")
        for rows, key in ((self.placements, lambda r: r.lesson_id),
                          (self.allocations, lambda r: (r.household_id, r.slot_id)),
                          (self.outcomes, lambda r: (r.child_id, r.lesson_id))):
            keys = [key(r) for r in rows]
            if keys != sorted(set(keys)):
                raise ValueError("expected unique, ordered assignments")
        for allocation in self.allocations:
            if not allocation.child_ids or tuple(sorted(set(allocation.child_ids))) != allocation.child_ids:
                raise ValueError("expected at least one unique child per stream")
        if sum(len(a.child_ids) for a in self.allocations) != t.accessible:
            raise ValueError("phone credits disagree with access")
        for kind, count in (("OFFERED", t.accessible), ("CLASH", t.clash_losses), ("BLOCKED", t.blocked)):
            if sum(row.outcome == kind for row in self.outcomes) != count:
                raise ValueError("child outcomes disagree with totals")
        return self

    def digest(self) -> str:
        return canonical_digest(wire_dict(self))


class CheckReport(Record):
    """Produced by the independent checker, never synthesized by the solver."""

    passed: StrictBool
    checker_revision: SchoolId
    result_digest: Digest
    recounted: Totals | None
    violations: tuple[Violation, ...]
    checked_at: Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")]

    @field_validator("checked_at")
    @classmethod
    def valid_utc(cls, value):
        datetime.fromisoformat(value)
        return value
