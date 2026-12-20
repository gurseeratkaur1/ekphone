"""Specialist school daily input acceptance tests."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from scheduling_engine.daily import Duty, Phone, prepare_day
from scheduling_engine.daily_demo import IST, InputError, LocalDay, example
from scheduling_engine.common import SLOT_IDS
from scheduling_engine.school import School, load_school

DAY = date(2026, 12, 18)
MIDNIGHT = datetime(2026, 12, 18, tzinfo=IST)
CUTOFF = MIDNIGHT + timedelta(hours=8)
PARENT_OPEN = MIDNIGHT - timedelta(hours=6)
TICK = timedelta(microseconds=1)
H1 = ["meera", "kabir", "ananya"]


def test_saved_daily_example_matches_fresh_run():
    path = Path(__file__).parents[1] / "fixtures" / "daily_inputs.json"
    inputs = example()
    assert inputs.model_dump_json(by_alias=True, indent=2) == path.read_text(encoding="utf8").strip()
    assert inputs.teachers[-1].official_mark == "UNCONFIRMED"
    assert [len(p.free_slots) for p in inputs.phones] == [8, 10, 10]
    assert len(inputs.required_pairs) == 18


def test_explicit_all_present_day(local):
    day, clock = local
    for t in day.school.teachers:
        mark(day, teacher=t.teacher_id)
    clock[0] = CUTOFF
    inputs = day.freeze()
    assert all(t.official_mark == "PRESENT" and t.version == 1 for t in inputs.teachers)
    assert len(inputs.required_pairs) == 24 and len(inputs.active_lessons) == 12


@pytest.fixture
def school():
    return load_school((Path(__file__).parents[1] / "fixtures" / "school.json").read_bytes())


@pytest.fixture
def local(school):
    clock = [MIDNIGHT]
    return LocalDay(school, DAY, clock=lambda: clock[0]), clock


def phone(day, blocked=(), children=H1, version=0, key=None):
    return day.save_availability("H1", confirmed_child_ids=children, blocked_slots=blocked,
                                 expected_version=version, request_id=key or uuid4())


def mark(day, value="PRESENT", teacher="T3", version=0, key=None):
    return day.save_attendance(teacher, mark=value, expected_version=version, request_id=key or uuid4())


def test_defaults_preserve_unknown_attendance_and_all_ten_free_slots(local):
    day, clock = local
    clock[0] = CUTOFF
    inputs = day.freeze()
    assert len(inputs.teachers) == 4 and len(inputs.phones) == 3
    assert all(t.official_mark == "UNCONFIRMED" and t.scheduled and t.version == 0
               for t in inputs.teachers)
    assert all(p.source == "DEFAULT" and p.free_slots == SLOT_IDS and p.version == 0
               for p in inputs.phones)
    assert len(inputs.active_lessons) == 12 and len(inputs.required_pairs) == 24
    assert inputs is day.freeze()


@pytest.mark.parametrize("teacher,subject", [
    ("T1", "ENGLISH"), ("T2", "HINDI"), ("T3", "MATHS"), ("T4", "ENVIRONMENTAL_STUDIES"),
])
def test_absence_cancels_only_the_specialists_lessons(local, teacher, subject):
    day, clock = local
    for t in day.school.teachers:
        mark(day, "ABSENT" if t.teacher_id == teacher else "PRESENT", t.teacher_id)
    clock[0] = CUTOFF
    inputs = day.freeze()
    cancelled = [t for t in inputs.lessons if t.cancelled]
    assert len(inputs.lessons) == 12 and len(inputs.active_lessons) == 9
    assert len(inputs.required_pairs) == 18
    assert len(cancelled) == 3 and {t.section_id for t in cancelled} == {"1A", "3B", "5C"}
    assert all(t.teacher_id == teacher and t.subject == subject and t.reason == "TEACHER_ABSENT"
               for t in cancelled)
    assert all(t.reason is None for t in inputs.active_lessons)
    assert {l.lesson_id for l in day.school.lessons} == {l.lesson_id for l in inputs.lessons}
    assert not {t.lesson_id for t in cancelled} & {lid for _, lid in inputs.required_pairs}
    for pupil in inputs.pupils:
        assert sum(cid == pupil.child_id for cid, _ in inputs.required_pairs) == 3


def test_all_absent_retains_cancelled_ids(local):
    day, clock = local
    for t in day.school.teachers:
        mark(day, "ABSENT", t.teacher_id)
    clock[0] = CUTOFF
    inputs = day.freeze()
    assert len(inputs.lessons) == 12
    assert inputs.required_pairs == inputs.active_lessons == ()


def test_correction_before_cutoff_and_independent_versions(local):
    day, clock = local
    assert mark(day, "ABSENT").version == 1
    assert phone(day, ["S01"]).version == 1
    clock[0] = CUTOFF - TICK
    assert mark(day, version=1).version == 2
    assert mark(day, teacher="T1").version == 1
    assert phone(day, ["S07", "S02"], version=1).blocked_slots == ("S02", "S07")
    clock[0] = CUTOFF
    inputs = day.freeze()
    assert len(inputs.required_pairs) == 24
    assert inputs.phones[0].version == 2 and "S01" in inputs.phones[0].free_slots
    assert inputs.teachers[2].official_mark == "PRESENT"


def test_full_day_block_explicit_free_and_no_reply_have_distinct_meanings(local):
    day, clock = local
    phone(day, SLOT_IDS)
    day.save_availability("H2", confirmed_child_ids=["isha", "arjun"], blocked_slots=[],
                          expected_version=0, request_id=uuid4())
    clock[0] = CUTOFF
    inputs = day.freeze()
    h1, h2, h3 = inputs.phones
    assert h1.free_slots == () and h1.source == "SUBMITTED"
    assert h2.source == "SUBMITTED" and h3.source == "DEFAULT"
    assert h2.free_slots == h3.free_slots == SLOT_IDS
    assert len(inputs.required_pairs) == 24
    assert sum(cid in H1 for cid, _ in inputs.required_pairs) == 12


@pytest.mark.parametrize("save,opens", [(phone, PARENT_OPEN), (mark, MIDNIGHT)])
def test_input_boundaries_use_ist_even_for_utc_service_clock(local, save, opens):
    day, clock = local
    clock[0] = (opens - TICK).astimezone(timezone.utc)
    with pytest.raises(InputError, match="TOO_EARLY"):
        save(day)
    clock[0] = opens.astimezone(timezone.utc)
    assert save(day).version == 1
    clock[0] = CUTOFF.astimezone(timezone.utc)
    with pytest.raises(InputError, match="WINDOW_CLOSED"):
        save(day, version=1)


def test_start_at_eight_until_before_nine_and_no_writes_after_freeze(local):
    day, clock = local
    clock[0] = CUTOFF - TICK
    with pytest.raises(InputError, match="TOO_EARLY"):
        day.freeze()
    clock[0] = CUTOFF
    first = day.freeze()
    clock[0] = CUTOFF - TICK
    with pytest.raises(InputError, match="WINDOW_CLOSED"):
        phone(day)
    clock[0] = CUTOFF + timedelta(hours=1) - TICK
    assert first is day.freeze()
    clock[0] += TICK
    with pytest.raises(InputError, match="WINDOW_CLOSED"):
        day.freeze()


def test_retry_after_deadline_returns_original_without_undoing_correction(local):
    day, clock = local
    key = uuid4()
    first = phone(day, ["S05", "S06"], key=key)
    corrected = phone(day, [], version=1)
    absent = mark(day, "ABSENT", key=key)
    present = mark(day, "PRESENT", version=1)
    clock[0] = CUTOFF
    assert phone(day, ["S06", "S05"], H1[::-1], key=key) == first
    assert mark(day, "ABSENT", key=key) == absent
    with pytest.raises(InputError, match="KEY_REUSED"):
        mark(day, "PRESENT", key=key)
    with pytest.raises(InputError, match="KEY_REUSED"):
        phone(day, [], key=key)
    assert day.freeze().phones[0] == corrected
    assert day.freeze().teachers[2] == present


@pytest.mark.parametrize("save", [phone, mark])
def test_stale_and_invalid_versions_rejected(local, save):
    day, _ = local
    save(day)
    with pytest.raises(InputError, match="STALE_VERSION"):
        save(day)
    with pytest.raises(InputError, match="INVALID_REQUEST"):
        save(day, version=True)


@pytest.mark.parametrize("blocks", [["LUNCH"], ["S11"], ["S05", "S05"], [1], "S01"])
def test_invalid_phone_blocks(local, blocks):
    with pytest.raises(InputError, match="INVALID_BLOCKS") as error:
        phone(local[0], blocks)
    assert error.value.status == 422


@pytest.mark.parametrize("children", [[], ["meera"], H1 + ["riya"], H1 + ["meera"]])
def test_confirm_exactly_the_active_household(local, children):
    with pytest.raises(InputError, match="INVALID_CHILD_SET"):
        phone(local[0], children=children)


def test_future_enrollment_does_not_create_phone(school):
    data = school.model_dump(mode="json", by_alias=True)
    for child in data["children"]:
        if child["childId"] in ("riya", "ananya"):
            child["joinedOn"] = "2026-12-19"
    now = [MIDNIGHT]
    day = LocalDay(School.model_validate(data), DAY, clock=lambda: now[0])
    phone(day, children=["meera", "kabir"])
    now[0] = CUTOFF
    assert [p.household_id for p in day.freeze().phones] == ["H1", "H2"]
    assert len(day.freeze().required_pairs) == 16


def test_invalid_or_invented_teacher_mark(local):
    with pytest.raises(InputError, match="INVALID_MARK"):
        mark(local[0], "UNCONFIRMED")
    with pytest.raises(InputError, match="NOT_FOUND"):
        mark(local[0], "ABSENT", "T9")


def test_daily_projection_excludes_sensitive_fields_and_keeps_tasks_immutable(local):
    day, clock = local
    mark(day, "ABSENT")
    clock[0] = CUTOFF
    result = day.freeze()
    wire = result.model_dump_json(by_alias=True)
    for field in ("displayName", "joinRef", "joinUrl", "requestId", "actorId"):
        assert field not in wire
    assert len(result.lessons) == 12
    with pytest.raises(ValidationError):
        result.lessons[0].cancelled = True


def test_prepare_day_rejects_invalid_stored_records(school):
    with pytest.raises(ValidationError):
        Duty(teacherId="T3", subject="MATHS", officialMark="ABSENT", scheduled=True, version=1)
    with pytest.raises(ValidationError):
        Phone(householdId="H1", blockedSlots=["S01"], source="DEFAULT", version=0)
    duty = Duty(teacherId="T3", subject="HINDI", officialMark="PRESENT", scheduled=True, version=1)
    with pytest.raises(ValueError, match="specialist"):
        prepare_day(school, DAY, duties=[duty])
    saved = Phone(householdId="H1", blockedSlots=[], source="SUBMITTED", version=1)
    with pytest.raises(ValueError, match="duplicate"):
        prepare_day(school, DAY, phones=[saved, saved])
