"""Specialist fairness checks independent of the CP-SAT cost expressions."""

from collections import Counter
from datetime import date
from itertools import combinations
from uuid import UUID

import pytest
from ortools.sat.python import cp_model as cp
from pydantic import ValidationError

from scheduling_engine.access_demo import all_present
from scheduling_engine.daily import Phone
from scheduling_engine.daily_demo import example
from scheduling_engine.fair_solver import DEMO_POLICY, Policy, StageFailure, access_floor, solve_fair
from scheduling_engine.common import SLOT_IDS
from scheduling_engine.school import SUBJECTS
from scheduling_engine.subject_demo import demo_history
from scheduling_engine.subject_history import DailyCount, HistoryDay, counts_for_day, latest_history, summarize


def policy_with(**changes):
    return Policy.model_validate({**DEMO_POLICY.model_dump(by_alias=True), **changes})


@pytest.fixture(scope="module")
def result():
    return solve_fair(all_present(), history=demo_history(), policy=DEMO_POLICY)


def test_five_proofs_and_preserved_optima(result):
    assert [s.name for s in result.stages] == ["ACCESS", "FAIRNESS", "SUBJECT", "RECOVER", "MOVES"]
    assert all(s.solver_status == "OPTIMAL" and s.elapsed_ms >= 0 for s in result.stages)
    assert [s.optimum for s in result.stages] == [
        result.max_accessible, result.fairness_penalty, result.subject_penalty,
        result.accessible, result.moved_lessons,
    ]
    assert result.max_accessible == result.min_accessible == result.accessible == 22
    assert (result.required, result.blocked, result.clash_losses) == (24, 0, 2)
    # H1 has only four occupied slots originally. Each move can add at most one.
    assert result.moved_lessons == 10 - 4
    assert sum(len(a.child_ids) for a in result.allocations if a.household_id == "H2") == 8


def test_all_66_possible_two_loss_assignments(result):
    # Independent optimistic bound: ignore all scheduling restrictions and try
    # every way to assign two losses. A real schedule reaches this lower bound.
    previous = {
        "ananya": {"ENGLISH", "MATHS", "ENVIRONMENTAL_STUDIES"},
        "kabir": {"ENGLISH", "HINDI"},
        "meera": {"HINDI", "MATHS", "ENVIRONMENTAL_STUDIES"},
    }
    pairs = [(cid, subject) for cid in previous for subject in SUBJECTS]
    possible = []
    for missed in combinations(pairs, 2):
        losses = Counter(c for c, _ in missed)
        individual = sum((len(s) + losses[c]) ** 2 - len(s) ** 2 for c, s in previous.items())
        home = (10**2 - 8**2) / 3
        subject = sum(3 if s in previous[c] else 1 for c, s in missed)
        possible.append((round(100 * (individual + home)), subject))
    assert len(possible) == 66
    assert (result.fairness_penalty, result.subject_penalty) == min(possible) == (2400, 2)
    today = counts_for_day(all_present(), result.outcomes)
    for cid, subjects in previous.items():
        assert all(today[cid].outcomes[s] == "OFFERED" for s in subjects)
    assert sorted(len(previous[c]) + 4 - today[c].suggested for c in previous) == [3, 3, 4]


@pytest.mark.parametrize("day_fn,access,moves,penalties", [
    (all_present, 22, 6, (333, 2)), (example, 17, 4, (133, 1)),
])
def test_no_history(day_fn, access, moves, penalties):
    day = day_fn()
    plan = solve_fair(day, history=(), policy=DEMO_POLICY)
    assert plan.accessible == access and plan.moved_lessons == moves
    assert (plan.fairness_penalty, plan.subject_penalty) == penalties


def test_absence_excludes_cancelled_lessons():
    day = example()
    plan = solve_fair(day, history=demo_history(), policy=DEMO_POLICY)
    assert (plan.required, plan.accessible, plan.cancelled_lessons) == (18, 17, 3)
    assert plan.fairness_penalty == 1067 and plan.subject_penalty == 1
    counts = counts_for_day(day, plan.outcomes)
    assert all(c.required == 3 and c.outcomes["MATHS"] == "CANCELLED" for c in counts.values())
    assert sum(c.suggested for c in counts.values()) == 17


def test_subject_history_alone_changes_which_lesson_is_protected(result):
    # Swap two subject labels in history, keeping every pupil's total unchanged.
    day = all_present()
    history = demo_history()
    prior = summarize(day, history)
    loss = next(o for o in result.outcomes if o.outcome == "CLASH")
    subject = next(l.subject for l in day.lessons if l.lesson_id == loss.lesson_id)
    previous = next(s for s in SUBJECTS if prior[loss.child_id].clashes[s])
    edited = []
    for row in history:
        data = row.model_dump(mode="json", by_alias=True)
        for child in data["children"].values():
            outcomes = child["outcomes"]
            outcomes[subject], outcomes[previous] = outcomes[previous], outcomes[subject]
        edited.append(HistoryDay.model_validate(data))
    other = solve_fair(day, history=tuple(edited), policy=DEMO_POLICY)
    assert other.fairness_penalty == result.fairness_penalty
    assert other.subject_penalty == result.subject_penalty
    assert counts_for_day(day, other.outcomes)[loss.child_id].outcomes[subject] == "OFFERED"


def test_tolerance_is_a_limit_not_a_quota():
    plan = solve_fair(all_present(), history=(), policy=policy_with(accessLossBps=500))
    assert plan.min_accessible == 21
    assert plan.max_accessible == plan.accessible == 22
    assert plan.stages[3].optimum == 22


def test_blocked_and_clash_cost_the_same_today_but_only_clashes_carry_forward():
    day = all_present()
    # All phones blocked. Today's losses cost points but give no future priority.
    phones = tuple(Phone(householdId=h.household_id, source="SUBMITTED", version=1,
                         blockedSlots=SLOT_IDS) for h in day.phones)
    blocked_day = day.model_copy(update={"phones": phones})
    plan = solve_fair(blocked_day, history=(), policy=DEMO_POLICY)
    assert (plan.accessible, plan.blocked, plan.clash_losses, plan.moved_lessons) == (0, 24, 0, 0)
    assert plan.fairness_penalty == 100 * (6 * 4**2 + 12**2 // 3 + 8**2 // 2 + 4**2)
    assert plan.subject_penalty == 24
    row = HistoryDay(date=day.date, publishedRunId=UUID(int=18),
                     children=counts_for_day(blocked_day, plan.outcomes))
    next_day = day.model_copy(update={"date": date(2026, 12, 21)})
    totals = summarize(next_day, (row,))
    assert all(t.available == t.lost == t.suggested == 0 and t.required == 4 for t in totals.values())
    assert all(not any(t.clashes.values()) for t in totals.values())


def test_converting_clash_to_blocked_never_improves_either_score(result):
    from scheduling_engine.fair_solver import _recount
    changed = tuple(r.model_copy(update={"outcome": "BLOCKED"}) if r.outcome == "CLASH" else r
                    for r in result.outcomes)
    day = all_present()
    prior = summarize(day, demo_history())
    assert _recount(day, result.model_copy(update={"outcomes": changed}), prior) == (2400, 2)


def test_all_cancelled_and_no_enrollment():
    day = all_present()
    absent = day.model_copy(update={
        "teachers": tuple(t.model_copy(update={"scheduled": False, "official_mark": "ABSENT"})
                          for t in day.teachers),
        "lessons": tuple(l.model_copy(update={"cancelled": True}) for l in day.lessons),
    })
    for inputs in [absent, day.model_copy(update={"pupils": (), "phones": ()})]:
        plan = solve_fair(inputs, history=(), policy=DEMO_POLICY)
        assert plan.required == plan.accessible == plan.moved_lessons == 0
        assert plan.fairness_penalty == plan.subject_penalty == 0
        assert all(s.optimum == 0 for s in plan.stages)
        assert not plan.allocations


@pytest.mark.parametrize("bps,floor", [(0, 22), (416, 22), (417, 21), (1250, 19), (10000, 0)])
def test_floor_uses_required_and_rounds_down(bps, floor):
    assert access_floor(24, 22, policy_with(accessLossBps=bps)) == floor


def test_explicit_tolerance_can_change_access_but_default_cannot():
    # Stress case: one free block, a pair that can share vs one child with 16 prior clashes.
    day = all_present()
    pupils = tuple(p.model_copy(update={"household_id": "H2"}) for p in day.pupils
                   if p.child_id in ("meera", "arjun", "isha"))
    phone = Phone(householdId="H2", blockedSlots=SLOT_IDS[1:], source="SUBMITTED", version=1)
    day = day.model_copy(update={"pupils": pupils, "phones": (phone,)})
    children = {p.child_id: DailyCount(
        householdId="H2", required=4, suggested=0 if p.child_id == "meera" else 4,
        outcomes={s: "CLASH" if p.child_id == "meera" else "OFFERED" for s in SUBJECTS}
    ) for p in pupils}
    history = tuple(HistoryDay(date=date(2026, 12, d), publishedRunId=UUID(int=d), children=children)
                    for d in (16, 14, 9, 7))
    strict = solve_fair(day, history=history, policy=DEMO_POLICY)
    relaxed = solve_fair(day, history=history, policy=policy_with(accessLossBps=1000))
    assert strict.max_accessible == relaxed.max_accessible == 2
    assert strict.accessible == strict.min_accessible == 2
    assert relaxed.accessible == relaxed.min_accessible == 1
    assert relaxed.fairness_penalty < strict.fairness_penalty
    assert relaxed.allocations[0].child_ids == ("meera",)


def test_rolling_dates_only_today_counts_and_no_mutation(result):
    day = all_present()
    history = demo_history()
    row = HistoryDay(date=day.date, publishedRunId=UUID(int=18),
                     children=counts_for_day(day, result.outcomes))
    assert sum(c.required for c in row.children.values()) == 24
    assert sum(c.suggested for c in row.children.values()) == 22
    assert latest_history((row, *history), day.date) == history
    window = latest_history((*reversed(history), row), date(2026, 12, 21))
    assert [r.date.day for r in window] == [18, 16, 14, 9]
    assert [r.date.day for r in history] == [16, 14, 9, 7]
    with pytest.raises(TypeError):
        row.children["meera"].outcomes["HINDI"] = "BLOCKED"
    with pytest.raises(ValueError, match="duplicate"):
        latest_history((history[0], *history), day.date)


def test_joining_late_skips_earlier_dates_and_does_not_backfill():
    day = all_present()
    joined = date(2026, 12, 14)
    day = day.model_copy(update={"pupils": tuple(p.model_copy(update={"joined_on": joined})
                        if p.child_id == "meera" else p for p in day.pupils)})
    rows = tuple(HistoryDay(date=r.date, publishedRunId=r.published_run_id,
                           children={k: v for k, v in r.children.items() if r.date >= joined or k != "meera"})
                 for r in demo_history())
    totals = summarize(day, rows)
    assert totals["meera"].required == 8 and totals["ananya"].required == 16
    assert totals["meera"].lost == 2


def test_missing_or_corrupted_history_fails_closed():
    row = demo_history()[0]
    data = row.model_dump(mode="json", by_alias=True)
    del data["children"]["ananya"]["outcomes"]["MATHS"]
    with pytest.raises(ValidationError, match="four subject"):
        HistoryDay.model_validate(data)
    data = row.model_dump(mode="json", by_alias=True)
    data["children"]["meera"]["suggested"] = 42
    with pytest.raises(ValidationError, match="counts disagree"):
        HistoryDay.model_validate(data)
    del data["children"]["meera"]
    with pytest.raises(StageFailure, match="INVALID"):
        solve_fair(all_present(), history=(HistoryDay.model_validate(data),), policy=DEMO_POLICY)


@pytest.mark.parametrize("change", [
    {"accessLossBps": -1}, {"accessLossBps": 10001}, {"accessLossBps": False},
    {"workers": 0}, {"workers": 7}, {"workers": True}, {"seed": True}, {"scoringRevision": "other"}, {"maxSpanMinutes": 390},
])
def test_unsupported_policy(change):
    with pytest.raises(ValidationError):
        policy_with(**change)


def test_missing_policy_and_exhausted_budget_return_no_plan():
    with pytest.raises(StageFailure, match="INVALID"):
        solve_fair(all_present(), history=(), policy=None)
    with pytest.raises(StageFailure, match="TIMEOUT"):
        solve_fair(all_present(), history=(), policy=DEMO_POLICY, budget_ms=0)


@pytest.mark.parametrize("status,code", [(cp.FEASIBLE, "INCOMPLETE"), (cp.UNKNOWN, "INCOMPLETE"),
                                        (cp.INFEASIBLE, "INVALID")])
def test_failure_after_access_does_not_release_partial_assignments(monkeypatch, status, code):
    solve = cp.CpSolver.solve
    calls = []
    def interrupt(self, model):
        calls.append(self.parameters.max_time_in_seconds)
        return solve(self, model) if len(calls) == 1 else status
    monkeypatch.setattr(cp.CpSolver, "solve", interrupt)
    with pytest.raises(StageFailure, match=f"FAIRNESS {code}"):
        solve_fair(all_present(), history=(), policy=DEMO_POLICY)
    assert 0 < calls[1] <= 15 < calls[0] <= 60
