"""Specialist school setup tests for the December 18 design."""

import json
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from scheduling_engine.school import SUBJECTS, School, load_school

SOURCE = Path(__file__).parents[1] / "fixtures" / "school.json"
DAY = date(2026, 12, 18)


@pytest.fixture
def data():
    return json.loads(SOURCE.read_bytes())


def test_live_roster_and_requirements():
    school = load_school(SOURCE.read_bytes())
    assert [s.section_id for s in school.sections] == ["1A", "3B", "5C"]
    assert len(school.teachers) == 4
    assert SUBJECTS == ("ENGLISH", "HINDI", "MATHS", "ENVIRONMENTAL_STUDIES")
    assert len(school.lessons) == 12
    for teacher in school.teachers:
        assigned = [l for l in school.lessons if l.teacher_id == teacher.teacher_id]
        assert {l.section_id for l in assigned} == {"1A", "3B", "5C"}
        assert {l.subject for l in assigned} == {teacher.subject}
    pupils = school.pupils_on(DAY)
    assert len(pupils) == 6
    assert len(school.households) == 3
    membership = {h.household_id: sorted(p.section_id for p in pupils if p.household_id == h.household_id)
                  for h in school.households}
    assert membership == {"H1": ["1A", "3B", "5C"], "H2": ["3B", "3B"], "H3": ["5C"]}
    pairs = school.required_pairs(DAY)
    assert len(pairs) == len(set(pairs)) == 24
    assert Counter(child for child, _ in pairs) == {p.child_id: 4 for p in pupils}
    # H2 needs eight child-lesson pairs but only four distinct streams.
    for home, distinct in [("H1", 12), ("H2", 4), ("H3", 4)]:
        children = {p.child_id for p in pupils if p.household_id == home}
        assert len({lid for cid, lid in pairs if cid in children}) == distinct


def test_no_personal_fields_and_enrollment_starts_on_join_date(data):
    data["children"][0]["joinedOn"] = DAY.isoformat()
    school = School.model_validate(data)
    assert len(school.required_pairs(date(2026, 12, 17))) == 20
    assert len(school.required_pairs(DAY)) == 24
    for pupil in school.pupils_on(DAY):
        assert set(pupil.model_dump(by_alias=True)) == {"childId", "sectionId", "householdId", "joinedOn"}


def test_canonical_record_order(data):
    original = School.model_validate(data)
    for group in ("teachers", "children", "households", "sections", "lessons"):
        data[group].reverse()
    assert School.model_validate(data) == original


@pytest.mark.parametrize("slot", ["S04", "S07"])
def test_lunch_is_a_gap_and_resets_consecutive_count(data, slot):
    # Both S04–S06 and S05–S07 cross the lunch break.
    data["lessons"][0]["originalSlot"] = slot
    school = School.model_validate(data)
    assert len(school.blocks) == 10
    assert school.blocks[4].reserved_end_minute == 765
    assert school.blocks[5].start_minute == 795
    for block in school.blocks:
        assert block.live_end_minute - block.start_minute == 30
        assert block.reserved_end_minute - block.live_end_minute == 15


def test_subject_order_is_free(data):
    for lesson in data["lessons"]:
        if lesson["originalSlot"] in ("S01", "S02"):
            lesson["originalSlot"] = "S02" if lesson["originalSlot"] == "S01" else "S01"
    school = School.model_validate(data)
    assert next(l for l in school.lessons if l.lesson_id == "1A_eng").original_slot == "S02"


@pytest.mark.parametrize("record,index,field,value,reason", [
    ("sections", 0, "grade", 6, "grade"),
    ("sections", 1, "letter", "F", "letter"),
    ("teachers", 0, "subject", "HINDI", "one specialist"),
    ("teachers", 0, "teacherId", "T2", "duplicate ID"),
    ("households", 0, "householdId", "x" * 65, "householdId"),
    ("children", 0, "householdId", "H4", "unknown household"),
    ("children", 0, "sectionId", "2D", "unknown household or section"),
    ("children", 1, "childId", "ananya", "duplicate ID"),
    ("lessons", 0, "lessonId", "1A_evs", "duplicate ID"),
    ("lessons", 0, "teacherId", "T3", "wrong or missing"),
    ("lessons", 0, "teacherId", "T9", "wrong or missing"),
    ("lessons", 0, "subject", "MATHS", "one lesson per subject"),
    ("lessons", 0, "joinRef", "ref_1A_evs", "join reference"),
    ("lessons", 0, "joinUrl", "https://school.invalid", "extra_forbidden"),
    ("lessons", 0, "originalSlot", "S02", "section overlap"),
    ("lessons", 4, "originalSlot", "S09", "six-hour span"),
    ("blocks", 4, "reservedEndMinute", 780, "lunch"),
    ("blocks", 5, "startMinute", 765, "lunch"),
    ("blocks", 0, "liveEndMinute", 585, "chronological blocks"),
])
def test_invalid_reference_records(data, record, index, field, value, reason):
    data[record][index][field] = value
    with pytest.raises(ValidationError, match=reason):
        School.model_validate(data)


def test_three_afternoon_lessons_in_a_row_are_rejected(data):
    # English already has S06. Add S07 and S08 without a break.
    data["lessons"][0]["originalSlot"] = "S07"
    data["lessons"][8]["originalSlot"] = "S08"
    with pytest.raises(ValidationError, match="two consecutive"):
        School.model_validate(data)


def test_same_specialist_cannot_teach_two_sections_at_once(data):
    # Clear 3B's S01 before putting its English lesson alongside 1A English.
    data["lessons"][6]["originalSlot"] = "S03"
    data["lessons"][4]["originalSlot"] = "S01"
    with pytest.raises(ValidationError, match="teacher overlap"):
        School.model_validate(data)


def test_missing_lesson_rejected(data):
    data["lessons"].pop()
    with pytest.raises(ValidationError, match="one lesson per subject"):
        School.model_validate(data)
