"""Fixed school records for the subject-specialist demo, before daily inputs."""

import argparse
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, Self, get_args

from pydantic import Field, StrictInt, field_validator, model_validator

from .common import Count, Id, LocalDate, Record, SLOT_IDS, SLOT_STARTS, SlotId, _unique_keys, local_date


SchoolId = Annotated[Id, Field(max_length=64)]
Name = Annotated[str, Field(pattern=r"\S")]
Subject = Literal["ENGLISH", "HINDI", "MATHS", "ENVIRONMENTAL_STUDIES"]
SUBJECTS = get_args(Subject)


class SchoolScope(Record):
    school_id: SchoolId
    copy_id: SchoolId


class Block(Record):
    slot_id: SlotId
    start_minute: StrictInt
    live_end_minute: StrictInt
    reserved_end_minute: StrictInt


class Section(Record):
    section_id: SchoolId
    grade: Annotated[StrictInt, Field(ge=1, le=5)]
    letter: Literal["A", "B", "C", "D", "E"]


class Household(Record):
    household_id: SchoolId


class Pupil(Record):
    child_id: SchoolId
    household_id: SchoolId
    section_id: SchoolId
    joined_on: LocalDate


class Child(Pupil):
    display_name: Name


class Teacher(Record):
    teacher_id: SchoolId
    display_name: Name
    subject: Subject


class Lesson(Record):
    lesson_id: SchoolId
    section_id: SchoolId
    teacher_id: SchoolId
    subject: Subject
    original_slot: SlotId
    join_ref: SchoolId


def _check_teacher_hours(blocks: list[Block], teacher_id: str) -> None:
    blocks = sorted(blocks, key=lambda b: b.start_minute)
    if blocks[-1].reserved_end_minute - blocks[0].start_minute > 360:
        raise ValueError(f"{teacher_id} exceeds the six-hour span")
    streak = 1
    for previous, current in zip(blocks, blocks[1:]):
        # A free block or the 30-minute lunch gap breaks a teaching streak.
        streak = streak + 1 if previous.reserved_end_minute == current.start_minute else 1
        if streak > 2:
            raise ValueError(f"{teacher_id} exceeds two consecutive blocks")


class School(Record):
    """One immutable roster and reference timetable, separate from day and run data."""

    scope: SchoolScope
    revision: Count
    time_zone: Literal["Asia/Kolkata"]
    blocks: tuple[Block, ...]
    sections: tuple[Section, ...]
    households: tuple[Household, ...]
    children: tuple[Child, ...]
    teachers: tuple[Teacher, ...]
    lessons: tuple[Lesson, ...]

    @field_validator("sections", "households", "children", "teachers", "lessons")
    @classmethod
    def sort_records(cls, records, info):
        key = {"sections": "section_id", "households": "household_id", "children": "child_id",
               "teachers": "teacher_id", "lessons": "lesson_id"}[info.field_name]
        if not records or len({getattr(r, key) for r in records}) != len(records):
            raise ValueError(f"empty list or duplicate ID in {info.field_name}")
        return tuple(sorted(records, key=lambda r: getattr(r, key)))

    @model_validator(mode="after")
    def validate_school(self) -> Self:
        grid = [(b.slot_id, b.start_minute, b.live_end_minute, b.reserved_end_minute)
                for b in self.blocks]
        if grid != [(sid, t, t + 30, t + 45) for sid, t in zip(SLOT_IDS, SLOT_STARTS)]:
            raise ValueError("expected ten chronological blocks with lunch from 12:45 to 13:15")
        sections = {s.section_id for s in self.sections}
        if len({(s.grade, s.letter) for s in self.sections}) != len(sections):
            raise ValueError("duplicate grade and section letter")
        homes = {h.household_id for h in self.households}
        for child in self.children:
            if child.household_id not in homes or child.section_id not in sections:
                raise ValueError(f"unknown household or section for {child.child_id}")

        specialists = {t.teacher_id: t.subject for t in self.teachers}
        if len(specialists) != len(SUBJECTS) or set(specialists.values()) != set(SUBJECTS):
            raise ValueError("demo requires one specialist for each of the four subjects")
        expected = {(s, subject) for s in sections for subject in SUBJECTS}
        actual = {(l.section_id, l.subject) for l in self.lessons}
        if actual != expected or len(self.lessons) != len(expected):
            raise ValueError("each section needs exactly one lesson per subject")
        if len({l.join_ref for l in self.lessons}) != len(self.lessons):
            raise ValueError("each join reference must identify a single lesson")
        blocks = {b.slot_id: b for b in self.blocks}
        occupied = set()
        teaching = defaultdict(list)
        for lesson in self.lessons:
            if specialists.get(lesson.teacher_id) != lesson.subject:
                raise ValueError(f"wrong or missing subject specialist for {lesson.lesson_id}")
            for role, owner in (("teacher", lesson.teacher_id), ("section", lesson.section_id)):
                reservation = (role, owner, lesson.original_slot)
                if reservation in occupied:
                    raise ValueError(f"{role} overlap for {owner} at {lesson.original_slot}")
                occupied.add(reservation)
            teaching[lesson.teacher_id].append(blocks[lesson.original_slot])
        for teacher_id, assigned in teaching.items():
            _check_teacher_hours(assigned, teacher_id)
        return self

    def pupils_on(self, day: date) -> tuple[Pupil, ...]:
        """Derive active enrollment without sending display names to the solver."""
        return tuple(Pupil(childId=c.child_id, sectionId=c.section_id,
                           householdId=c.household_id, joinedOn=c.joined_on)
                     for c in self.children if c.joined_on <= day)

    def required_pairs(self, day: date) -> tuple[tuple[str, str], ...]:
        """Count scheduled requirements before any daily teacher cancellations."""
        return tuple((p.child_id, lesson.lesson_id) for p in self.pupils_on(day)
                     for lesson in self.lessons if lesson.section_id == p.section_id)


def load_school(raw: str | bytes) -> School:
    return School.model_validate(json.loads(raw, object_pairs_hook=_unique_keys))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("school", type=Path, nargs="?",
                        default=Path(__file__).parent / "fixtures" / "school.json")
    parser.add_argument("--date", type=local_date, default=date(2026, 12, 18))
    args = parser.parse_args()
    try:
        school = load_school(args.school.read_bytes())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    pupils = school.pupils_on(args.date)
    print(f"{args.date} | Reference timetable | All teachers present")
    print(f"{len(school.sections)} sections, {len(school.teachers)} specialists, "
          f"{len(pupils)} pupils, {len({p.household_id for p in pupils})} phones")
    print(f"{len(school.lessons)} lessons, {len(school.required_pairs(args.date))} child-lesson pairs")
    for home in school.households:
        members = [p for p in pupils if p.household_id == home.household_id]
        print(home.household_id, ", ".join(f"{p.child_id} ({p.section_id})" for p in members))
    for teacher in school.teachers:
        tasks = sorted((l.original_slot, l.section_id) for l in school.lessons
                       if l.teacher_id == teacher.teacher_id)
        print(teacher.subject, ", ".join(f"{slot} {section}" for slot, section in tasks))


if __name__ == "__main__":
    main()
