"""Daily inputs for the specialist school. This module does not place lessons."""

from typing import Literal, Self

from pydantic import StrictBool, model_validator

from .common import Count, LocalDate, Record, SLOT_IDS, SlotId, SlotSet
from .school import Block, Pupil, SchoolId, SchoolScope, Subject


class Phone(Record):
    household_id: SchoolId
    blocked_slots: SlotSet
    source: Literal["SUBMITTED", "DEFAULT"]
    version: Count

    @model_validator(mode="after")
    def check_source(self) -> Self:
        if self.source == "DEFAULT" and (self.version or self.blocked_slots):
            raise ValueError("a default phone has version zero and no blocked slots")
        if self.source == "SUBMITTED" and not self.version:
            raise ValueError("a submitted response requires a positive version")
        return self

    @property
    def free_slots(self) -> tuple[str, ...]:
        return tuple(slot for slot in SLOT_IDS if slot not in self.blocked_slots)


class Duty(Record):
    teacher_id: SchoolId
    subject: Subject
    official_mark: Literal["PRESENT", "ABSENT", "UNCONFIRMED"]
    scheduled: StrictBool
    version: Count

    @model_validator(mode="after")
    def check_mark(self) -> Self:
        if (self.official_mark == "UNCONFIRMED") != (self.version == 0):
            raise ValueError("only unconfirmed attendance has version zero")
        if self.scheduled != (self.official_mark != "ABSENT"):
            raise ValueError("only absent teachers are excluded from scheduling")
        return self


class Task(Record):
    lesson_id: SchoolId
    section_id: SchoolId
    teacher_id: SchoolId
    subject: Subject
    original_slot: SlotId
    cancelled: StrictBool


class DailyInputs(Record):
    """Immutable daily portion of SolveInput. Original slots are reference times only."""

    scope: SchoolScope
    date: LocalDate
    revision: Count
    blocks: tuple[Block, ...]
    pupils: tuple[Pupil, ...]
    phones: tuple[Phone, ...]
    teachers: tuple[Duty, ...]
    lessons: tuple[Task, ...]

    @property
    def active_lessons(self) -> tuple[Task, ...]:
        return tuple(task for task in self.lessons if not task.cancelled)

    @property
    def required_pairs(self) -> tuple[tuple[str, str], ...]:
        # A blocked phone affects access, never enrollment or lesson demand.
        active = self.active_lessons
        return tuple((p.child_id, task.lesson_id) for p in self.pupils
                     for task in active if p.section_id == task.section_id)
