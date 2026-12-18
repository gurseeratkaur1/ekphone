"""Daily inputs for the specialist school. This module does not place lessons."""

from collections.abc import Callable, Iterable
from datetime import date as Date, datetime, time, timedelta
from typing import Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import StrictBool, model_validator

from .common import Count, LocalDate, Record, SLOT_IDS, SlotId, SlotSet
from .school import Block, Pupil, School, SchoolId, SchoolScope, Subject

IST = ZoneInfo("Asia/Kolkata")


class InputError(ValueError):
    def __init__(self, code: str, status: int):
        self.code, self.status = code, status
        super().__init__(code)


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
    """T1 supplies the latest records from one date, copy and configuration revision."""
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


def _unique_ids(values, code):
    if (not isinstance(values, (tuple, list)) or any(not isinstance(i, str) for i in values)
            or len(set(values)) != len(values)):
        raise InputError(code, 422)
    return tuple(sorted(values))


class LocalDay:
    """Single-process rehearsal for T1. Actor assignments and clock are server inputs."""

    def __init__(self, school: School, day: Date, *, clock: Callable[[], datetime] | None = None):
        self.school, self.date = school, day
        self._clock = clock or (lambda: datetime.now(IST))
        midnight = datetime.combine(day, time(), IST)
        self._parent_open = midnight - timedelta(hours=6)
        self._teacher_open = midnight
        self._cutoff = midnight + timedelta(hours=8)
        self._phones: dict[str, Phone] = {}
        self._duties: dict[str, Duty] = {}
        self._receipts = {}
        self._frozen = None

    def _now(self):
        now = self._clock()
        if now.utcoffset() is None:
            raise ValueError("the service clock must be timezone-aware")
        return now.astimezone(IST)

    def _save(self, owner, request_id, expected_version, body, records, opens, create):
        if type(expected_version) is not int or expected_version < 0 or not isinstance(request_id, UUID):
            raise InputError("INVALID_REQUEST", 400)
        operation = "availability" if records is self._phones else "attendance"
        key = operation, owner, request_id
        payload = (expected_version, body)
        if key in self._receipts:
            original, saved = self._receipts[key]
            if original != payload:
                raise InputError("KEY_REUSED", 409)
            return saved
        now = self._now()
        if now < opens:
            raise InputError("TOO_EARLY", 409)
        if now >= self._cutoff or self._frozen is not None:
            raise InputError("WINDOW_CLOSED", 409)
        current = records.get(owner)
        if expected_version != (current.version if current else 0):
            raise InputError("STALE_VERSION", 409)
        saved = create(expected_version + 1)
        records[owner] = saved
        self._receipts[key] = (payload, saved)
        return saved

    def save_availability(self, household_id: str, *, confirmed_child_ids, blocked_slots,
                          expected_version: int, request_id: UUID) -> Phone:
        linked = tuple(p.child_id for p in self.school.pupils_on(self.date)
                       if p.household_id == household_id)
        if not linked:
            raise InputError("NOT_FOUND", 404)
        children = _unique_ids(confirmed_child_ids, "INVALID_CHILD_SET")
        if children != linked:
            raise InputError("INVALID_CHILD_SET", 422)
        blocks = _unique_ids(blocked_slots, "INVALID_BLOCKS")
        if not set(blocks).issubset(SLOT_IDS):
            raise InputError("INVALID_BLOCKS", 422)
        return self._save(household_id, request_id, expected_version, (children, blocks),
                          self._phones, self._parent_open,
                          lambda v: Phone(householdId=household_id, blockedSlots=blocks,
                                          source="SUBMITTED", version=v))

    def save_attendance(self, teacher_id: str, *, mark: str, expected_version: int,
                        request_id: UUID) -> Duty:
        teacher = next((t for t in self.school.teachers if t.teacher_id == teacher_id), None)
        if teacher is None:
            raise InputError("NOT_FOUND", 404)
        if mark not in ("PRESENT", "ABSENT"):
            raise InputError("INVALID_MARK", 422)
        return self._save(teacher_id, request_id, expected_version, mark,
                          self._duties, self._teacher_open,
                          lambda v: Duty(teacherId=teacher_id, subject=teacher.subject,
                                         officialMark=mark, scheduled=mark == "PRESENT", version=v))

    def freeze(self) -> DailyInputs:
        """Accept a local generation start only from 08:00 until just before 09:00 IST."""
        now = self._now()
        if now < self._cutoff:
            raise InputError("TOO_EARLY", 409)
        if now >= self._cutoff + timedelta(hours=1):
            raise InputError("WINDOW_CLOSED", 409)
        if self._frozen is None:
            self._frozen = prepare_day(self.school, self.date, self._phones.values(), self._duties.values())
        return self._frozen
