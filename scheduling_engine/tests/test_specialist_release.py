"""End-to-end regression cases for the six-pupil specialist school."""

from pathlib import Path
from uuid import UUID

import pytest

from scheduling_engine.access_demo import all_present
from scheduling_engine.common import SLOT_IDS
from scheduling_engine.daily import Duty, Phone, prepare_day
from scheduling_engine.exchange import solve
from scheduling_engine.fair_solver import DEMO_POLICY
from scheduling_engine.school import load_school
from scheduling_engine.subject_demo import demo_history
from scheduling_engine.wire import STAGES, freeze_input


def run_day(mask, blocked=()):
    school = load_school((Path(__file__).parents[1] / "fixtures" / "school.json").read_bytes())
    day = all_present()
    duties = []
    for i, teacher in enumerate(school.teachers):
        present = bool(mask & (1 << i))
        duties.append(Duty(teacherId=teacher.teacher_id, subject=teacher.subject,
                           officialMark="PRESENT" if present else "ABSENT",
                           scheduled=present, version=1))
    phones = [Phone(householdId=h.household_id, blockedSlots=blocked, source="SUBMITTED",
                    version=1) for h in school.households]
    inputs = prepare_day(school, day.date, phones, duties)
    request = freeze_input(inputs, run_id=UUID(int=100 + mask + 16 * bool(blocked)),
                           history=demo_history(), policy=DEMO_POLICY, budget_ms=15_000)
    result = solve(request.model_dump_json(by_alias=True))
    assert result.status == "OPTIMAL", result.failure
    assert tuple(s.name for s in result.stages) == STAGES
    assert len(result.outcomes) == 24
    assert {p.lesson_id for p in result.placements} == {l.lesson_id for l in inputs.active_lessons}
    return result


@pytest.mark.parametrize("mask", range(16), ids=lambda n: f"teachers-{n:04b}")
def test_all_teacher_attendance_combinations(mask):
    result = run_day(mask)
    present = mask.bit_count()
    # H1 has three different lessons per teacher and ten phone slots.
    # H2's siblings share a stream, while H3 can watch every active subject.
    expected = min(3 * present, 10) + 3 * present
    assert len(result.placements) == 3 * present
    assert len(result.allocations) == expected - present
    assert result.totals.required == 6 * present
    assert result.totals.accessible == result.totals.max_accessible == expected
    assert result.totals.cancelled_lessons == 3 * (4 - present)
    assert result.totals.blocked == 0


def test_no_phone_available_still_keeps_every_school_lesson():
    result = run_day(15, blocked=SLOT_IDS)
    assert len(result.placements) == 12
    assert not result.allocations
    assert result.totals.required == result.totals.blocked == 24
    assert result.totals.accessible == result.totals.clash_losses == 0
