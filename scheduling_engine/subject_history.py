"""Validated subject-level history for the specialist school."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date as Date
from types import MappingProxyType
from typing import Literal, Self
from uuid import UUID

from pydantic import field_serializer, field_validator, model_validator

from .daily import DailyInputs
from .common import Count, LocalDate, Record
from .school import SUBJECTS, SchoolId, Subject
from .specialist import ChildOutcome

Outcome = Literal["OFFERED", "CLASH", "BLOCKED", "CANCELLED"]


class DailyCount(Record):
    household_id: SchoolId
    required: Count
    suggested: Count
    outcomes: Mapping[Subject, Outcome]

    @field_validator("outcomes")
    @classmethod
    def four_subjects(cls, values):
        if set(values) != set(SUBJECTS):
            raise ValueError("each pupil needs all four subject outcomes")
        return MappingProxyType({s: values[s] for s in SUBJECTS})

    @field_serializer("outcomes")
    def serialize_outcomes(self, values):
        return dict(values)

    @model_validator(mode="after")
    def check_counts(self) -> Self:
        counts = Counter(self.outcomes.values())
        if self.required != len(SUBJECTS) - counts["CANCELLED"] or self.suggested != counts["OFFERED"]:
            raise ValueError("history counts disagree with subject outcomes")
        return self


class HistoryDay(Record):
    date: LocalDate
    published_run_id: UUID
    children: Mapping[SchoolId, DailyCount]

    @field_validator("children")
    @classmethod
    def freeze_children(cls, values):
        return MappingProxyType(dict(sorted(values.items())))

    @field_serializer("children")
    def serialize_children(self, values):
        return dict(values)


def latest_history(rows: Iterable[HistoryDay], before: Date) -> tuple[HistoryDay, ...]:
    """For one school/copy, take four distinct publications before filtering by pupil."""
    earlier = sorted((r for r in rows if r.date < before), key=lambda r: r.date, reverse=True)
    if len({r.date for r in earlier}) != len(earlier):
        raise ValueError("duplicate publication date")
    return tuple(earlier[:4])


@dataclass(frozen=True)
class Prior:
    required: int
    suggested: int
    available: int
    clashes: Mapping[str, int]

    @property
    def lost(self):
        return self.available - self.suggested


def summarize(day: DailyInputs, history: tuple[HistoryDay, ...]) -> dict[str, Prior]:
    """Validate a frozen window. Never replace a skipped date for a late joiner."""
    if len(history) > 4 or latest_history(history, day.date) != history:
        raise ValueError("expected at most four earlier dates, newest first")
    pupils = {p.child_id: p for p in day.pupils}
    for row in history:
        expected = {cid for cid, p in pupils.items() if p.joined_on <= row.date}
        if set(row.children) != expected:
            raise ValueError("history does not match enrollment")
        if any(pupils[cid].household_id != entry.household_id for cid, entry in row.children.items()):
            raise ValueError("history household mismatch")
    totals = {}
    for cid in sorted(pupils):
        records = [r.children[cid] for r in history if cid in r.children]
        clashes = {s: sum(c.outcomes[s] == "CLASH" for c in records) for s in SUBJECTS}
        offered = sum(c.suggested for c in records)
        totals[cid] = Prior(sum(c.required for c in records), offered,
                            offered + sum(clashes.values()), MappingProxyType(clashes))
    return totals


def counts_for_day(day: DailyInputs, outcomes: Iterable[ChildOutcome]) -> dict[str, DailyCount]:
    """Today's counts only. T1 persists checked results only on successful publication."""
    tasks = {l.lesson_id: l for l in day.lessons}
    pupils = {p.child_id: p for p in day.pupils}
    by_child = defaultdict(dict)
    for entry in outcomes:
        task = tasks.get(entry.lesson_id)
        pupil = pupils.get(entry.child_id)
        if not task or not pupil or task.section_id != pupil.section_id:
            raise ValueError("unlinked child and lesson")
        if task.cancelled != (entry.outcome == "CANCELLED"):
            raise ValueError("outcome disagrees with cancellation")
        if task.subject in by_child[pupil.child_id]:
            raise ValueError("duplicate subject outcome")
        by_child[pupil.child_id][task.subject] = entry.outcome
    result = {}
    for cid, pupil in sorted(pupils.items()):
        values = by_child[cid]
        result[cid] = DailyCount(householdId=pupil.household_id, outcomes=values,
                                 required=sum(v != "CANCELLED" for v in values.values()),
                                 suggested=sum(v == "OFFERED" for v in values.values()))
    return result
