"""Daily inputs for the specialist school. This module does not place lessons."""

from collections.abc import Iterable
from datetime import date as Date
from typing import Literal, Self

from pydantic import StrictBool, model_validator

from .common import Count, LocalDate, Record, SLOT_IDS, SlotId, SlotSet
from .school import Block, Pupil, School, SchoolId, SchoolScope, Subject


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

    @property
    def reason(self) -> str | None:
        return "TEACHER_ABSENT" if self.cancelled else None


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


def prepare_day(school: School, day: Date, phones: Iterable[Phone] = (),
                duties: Iterable[Duty] = ()) -> DailyInputs:
    """Build inputs for one school date from the latest submissions."""
    pupils = school.pupils_on(day)
    homes = sorted({p.household_id for p in pupils})
    by_home = {}
    for phone in phones:
        if phone.household_id not in homes or phone.household_id in by_home:
            raise ValueError("duplicate or inactive household")
        by_home[phone.household_id] = phone
    for home in homes:
        if home not in by_home:
            by_home[home] = Phone(householdId=home, blockedSlots=(), source="DEFAULT", version=0)

    subjects = {t.teacher_id: t.subject for t in school.teachers}
    by_teacher = {}
    for duty in duties:
        if subjects.get(duty.teacher_id) != duty.subject or duty.teacher_id in by_teacher:
            raise ValueError("duplicate or mismatched specialist")
        by_teacher[duty.teacher_id] = duty
    for tid, subject in subjects.items():
        if tid not in by_teacher:
            by_teacher[tid] = Duty(teacherId=tid, subject=subject, officialMark="UNCONFIRMED",
                                   scheduled=True, version=0)
    tasks = tuple(Task(lessonId=l.lesson_id, sectionId=l.section_id, teacherId=l.teacher_id,
                       subject=l.subject, originalSlot=l.original_slot,
                       cancelled=not by_teacher[l.teacher_id].scheduled) for l in school.lessons)
    return DailyInputs(scope=school.scope, date=day, revision=school.revision, blocks=school.blocks,
                       pupils=pupils, phones=tuple(by_home[h] for h in homes),
                       teachers=tuple(by_teacher[t] for t in sorted(subjects)), lessons=tasks)
