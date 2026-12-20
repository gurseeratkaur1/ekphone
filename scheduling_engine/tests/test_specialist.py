"""Step 3: reconstruct lesson and phone use independently of CP-SAT variables."""

from collections import Counter, defaultdict
from itertools import product
from pathlib import Path

import pytest
from ortools.sat.python import cp_model as cp

from scheduling_engine.access_demo import all_present
from scheduling_engine.daily import Duty, Phone, prepare_day
from scheduling_engine.daily_demo import example
from scheduling_engine.common import SLOT_IDS
from scheduling_engine.school import load_school
from scheduling_engine.specialist import AccessFailure, AccessModel, solve_access


@pytest.fixture(scope="module")
def school():
    return load_school((Path(__file__).parents[1] / "fixtures" / "school.json").read_bytes())


def check_day(day, result):
    tasks = {t.lesson_id: t for t in day.lessons}
    slots = {p.lesson_id: p.slot_id for p in result.placements}
    assert result.solver_status == "OPTIMAL"
    assert len(slots) == len(result.placements)
    assert set(slots) == {lid for lid, t in tasks.items() if not t.cancelled}
    assert result.moved_lessons == sum(slot != tasks[lid].original_slot for lid, slot in slots.items())
    assert result.cancelled_lessons == len(tasks) - len(slots)
    teacher_slots = defaultdict(list)
    section_slots = set()
    blocks = {b.slot_id: b for b in day.blocks}
    for lid, slot in slots.items():
        task = tasks[lid]
        assert (task.section_id, slot) not in section_slots
        section_slots.add((task.section_id, slot))
        teacher_slots[task.teacher_id].append(blocks[slot])
    for calendar in teacher_slots.values():
        calendar.sort(key=lambda block: block.start_minute)
        assert calendar[-1].reserved_end_minute - calendar[0].start_minute <= 480
        streak = 1
        for a, b in zip(calendar, calendar[1:]):
            assert b.start_minute >= a.reserved_end_minute
            streak = streak + 1 if b.start_minute == a.reserved_end_minute else 1
            assert streak <= 2

    # Reconstruct all streams that could be watched in each household.
    eligible = defaultdict(lambda: defaultdict(set))
    phones = {h.household_id: h for h in day.phones}
    for pupil in day.pupils:
        for lid, slot in slots.items():
            if tasks[lid].section_id == pupil.section_id:
                eligible[pupil.household_id, slot][lid].add(pupil.child_id)
    used = set()
    offered = set()
    for stream in result.allocations:
        key = stream.household_id, stream.slot_id
        assert key not in used
        used.add(key)
        assert stream.lesson_id in eligible[key]
        assert list(stream.child_ids) == sorted(eligible[key][stream.lesson_id])
        offered.update((c, stream.lesson_id) for c in stream.child_ids)
    assert used == {(h, s) for h, s in eligible if s not in phones[h].blocked_slots}

    expected = {}
    for pupil in day.pupils:
        for lid, task in tasks.items():
            if task.section_id != pupil.section_id:
                continue
            pair = pupil.child_id, lid
            if task.cancelled:
                expected[pair] = "CANCELLED"
            elif slots[lid] in phones[pupil.household_id].blocked_slots:
                expected[pair] = "BLOCKED"
            else:
                expected[pair] = "OFFERED" if pair in offered else "CLASH"
    assert len(result.outcomes) == len(expected)
    assert {(r.child_id, r.lesson_id): r.outcome for r in result.outcomes} == expected
    counts = Counter(expected.values())
    assert result.accessible == counts["OFFERED"]
    assert result.blocked == counts["BLOCKED"]
    assert result.clash_losses == counts["CLASH"]
    assert result.required == result.accessible + result.blocked + result.clash_losses


def test_reference_and_maximum_and_shared_streams():
    day = all_present()
    reference = solve_access(day, fixed_reference=True)
    check_day(day, reference)
    assert (reference.accessible, reference.required, reference.moved_lessons) == (16, 24, 0)
    best = solve_access(day)
    check_day(day, best)
    assert (best.accessible, best.required, best.clash_losses, best.blocked) == (22, 24, 2, 0)
    assert Counter(a.household_id for a in best.allocations) == {"H1": 10, "H2": 4, "H3": 4}
    assert all(a.child_ids == ("arjun", "isha") for a in best.allocations if a.household_id == "H2")
    assert sum(r.reason_code == "SHARED_LESSON" for r in best.outcomes) == 8


@pytest.mark.parametrize("present", list(product([False, True], repeat=4)))
def test_every_attendance_pattern(school, present):
    duties = [Duty(teacherId=t.teacher_id, subject=t.subject, version=1,
                   officialMark="PRESENT" if active else "ABSENT", scheduled=active)
              for t, active in zip(school.teachers, present)]
    day = prepare_day(school, all_present().date, duties=duties)
    result = solve_access(day)
    check_day(day, result)
    # H1 has 3 distinct lessons per active subject but only 10 slots.
    # The 3 other pupils can all watch every active subject.
    n = sum(present)
    assert result.required == 6 * n
    assert result.accessible == min(3 * n, 10) + 3 * n
    assert result.cancelled_lessons == (4 - n) * 3


def test_daily_example_absent_maths_and_two_blocks():
    day = example()
    assert solve_access(day, fixed_reference=True).accessible == 13
    result = solve_access(day)
    check_day(day, result)
    assert (result.required, result.accessible, result.cancelled_lessons) == (18, 17, 3)
    assert result.clash_losses + result.blocked == 1
    assert sum(r.outcome == "CANCELLED" for r in result.outcomes) == 6
    assert not any(p.lesson_id.endswith("_math") for p in result.placements)


@pytest.mark.parametrize("blocked,access,losses", [
    ({"H1"}, 12, 12), ({"H2"}, 14, 8), ({"H3"}, 18, 4), ({"H1", "H2", "H3"}, 0, 24),
])
def test_fully_blocked_households(school, blocked, access, losses):
    phones = [Phone(householdId=h, blockedSlots=SLOT_IDS, source="SUBMITTED", version=1)
              for h in sorted(blocked)]
    day = prepare_day(school, all_present().date, phones=phones)
    result = solve_access(day)
    check_day(day, result)
    assert len(result.placements) == 12
    assert (result.required, result.accessible, result.blocked) == (24, access, losses)
    assert not any(a.household_id in blocked for a in result.allocations)
    assert not any(r.outcome == "CLASH" and r.child_id in
                   {p.child_id for p in day.pupils if p.household_id in blocked} for r in result.outcomes)


def test_mixed_household_prioritizes_two_credits_with_only_one_free_slot(school):
    # Move the same-section pair to H1 for a test of two competing streams.
    data = school.model_dump(mode="json", by_alias=True)
    for child in data["children"]:
        if child["householdId"] == "H2":
            child["householdId"] = "H1"
    phone = Phone(householdId="H1", blockedSlots=SLOT_IDS[1:], source="SUBMITTED", version=1)
    day = prepare_day(type(school).model_validate(data), all_present().date, phones=[phone])
    result = solve_access(day, fixed_reference=True)
    check_day(day, result)
    streams = [a for a in result.allocations if a.household_id == "H1"]
    assert len(streams) == 1 and streams[0].lesson_id == "3B_hindi"
    assert streams[0].child_ids == ("ananya", "arjun", "isha")
    assert result.accessible == 7


def test_free_phone_cannot_be_idle_even_without_an_objective():
    problem = AccessModel(all_present(), fixed_reference=True)
    for (home, _, slot), var in problem.selected.items():
        if home == "H1" and slot == "S01":
            problem.model.add(var == 0)
    assert cp.CpSolver().solve(problem.model) == cp.INFEASIBLE


@pytest.mark.parametrize("slots,allowed", [
    (("S04", "S05", "S06"), True), (("S05", "S06", "S07"), True),
    (("S03", "S04", "S05"), False), (("S06", "S07", "S08"), False),
    (("S01", "S06", "S10"), True), (("S01", "S01", "S03"), False),
])
def test_specialist_reservations(slots, allowed):
    problem = AccessModel(all_present())
    for section, slot in zip(("1A", "3B", "5C"), slots):
        problem.model.add(problem.x[f"{section}_math", slot] == 1)
    assert cp.CpSolver().solve(problem.model) == (cp.OPTIMAL if allowed else cp.INFEASIBLE)


def test_duplicate_section_reservation_is_infeasible():
    problem = AccessModel(all_present())
    for subject in ("eng", "math"):
        problem.model.add(problem.x[f"1A_{subject}", "S03"] == 1)
    assert cp.CpSolver().solve(problem.model) == cp.INFEASIBLE


def test_unconfirmed_duties_and_missing_phones_use_same_rules_as_all_present(school):
    marked = all_present()
    missing = prepare_day(school, marked.date)
    assert solve_access(missing) == solve_access(marked)


def test_no_eligible_pupils_still_schedules_classes(school):
    day = prepare_day(school, all_present().date.replace(year=2025))
    result = solve_access(day)
    check_day(day, result)
    assert result.accessible == result.required == 0 and len(result.placements) == 12


def test_inconsistent_cancellation_rejected():
    day = all_present()
    wrong = day.lessons[0].model_copy(update={"cancelled": True})
    with pytest.raises(AccessFailure, match="INVALID"):
        solve_access(day.model_copy(update={"lessons": (wrong, *day.lessons[1:])}))


def test_no_partial_output_on_expired_budget():
    with pytest.raises(AccessFailure, match="TIMEOUT"):
        solve_access(all_present(), budget_ms=0)


def test_unproven_access_is_not_returned(monkeypatch):
    monkeypatch.setattr(cp.CpSolver, "solve", lambda self, model: cp.FEASIBLE)
    with pytest.raises(AccessFailure, match="INCOMPLETE"):
        solve_access(all_present())


def _uneven_day(school):
    # H2 gets a third child in 5C: two siblings in 3B, one in 5C.
    data = school.model_dump(mode="json", by_alias=True)
    data["children"].append(dict(next(c for c in data["children"] if c["childId"] == "isha"),
                                 childId="zoya", displayName="Zoya", sectionId="5C"))
    return prepare_day(type(school).model_validate(data), all_present().date)


def _overlap_once(problem, a="3B", b="5C"):
    model = problem.model
    both = []
    for slot in SLOT_IDS:
        live = [sum(problem.x[t.lesson_id, slot] for t in problem.tasks if t.section_id == s)
                for s in (a, b)]
        var = model.new_bool_var("")
        model.add(var <= live[0])
        model.add(var <= live[1])
        model.add(var >= live[0] + live[1] - 1)
        both.append(var)
    model.add(sum(both) == 1)


def test_uneven_sibling_groups_keep_child_multiplicity(school):
    # CodeRabbit: placement-only ACCESS must count 2 credits when the 3B pair is
    # chosen and 1 for the 5C child, also in the one slot where both are live.
    day = _uneven_day(school)
    values = []
    for placement_only in (True, False):
        problem = AccessModel(day, placement_only=placement_only)
        _overlap_once(problem)
        problem.model.maximize(problem.access)
        solver = cp.CpSolver()
        solver.parameters.num_search_workers = 8
        solver.parameters.max_time_in_seconds = 60
        assert solver.solve(problem.model) == cp.OPTIMAL
        values.append(solver.value(problem.access))
        schedule = problem.extract(solver)  # raises if objective and outcomes disagree
        h2 = {p.child_id for p in day.pupils if p.household_id == "H2"}
        offered = sum(o.outcome == "OFFERED" for o in schedule.outcomes if o.child_id in h2)
        assert offered == 11  # 3 pair slots x 2 + 3 solo slots x 1 + overlap 2
    assert values[0] == values[1]


def test_missing_lesson_rejected():
    # Compact fairness formulas assume four lessons per section.
    day = all_present()
    lessons = tuple(t for t in day.lessons if t.lesson_id != "1A_math")
    with pytest.raises(AccessFailure, match="INVALID"):
        solve_access(day.model_copy(update={"lessons": lessons}))

