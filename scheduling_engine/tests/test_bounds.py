"""Check the certified bounds and the compressed fair model against small oracles."""

from collections import Counter
from random import Random
from time import monotonic

import pytest
from ortools.sat.python import cp_model as cp

from scheduling_engine import free_day
from scheduling_engine.access_bounds import capacity_bound, demand_groups
from scheduling_engine.access_demo import all_present
from scheduling_engine.common import SLOT_IDS
from scheduling_engine.fair_solver import _penalties
from scheduling_engine.slot_bound import _prices, _scan
from scheduling_engine.specialist import AccessModel
from scheduling_engine.subject_history import summarize


def test_triangle_bound_charges_distinct_unit_demands_once():
    groups = Counter({(("A", "B"), SLOT_IDS): 2, (("A", "C"), SLOT_IDS): 1,
                      (("B", "C"), SLOT_IDS): 2})
    assert capacity_bound(groups, Counter(A=4, B=4, C=4)) == 5*8 - 2


def test_integer_scan_matches_exhaustive_subsets():
    rng = Random(11)
    for _ in range(12):
        masks = [rng.getrandbits(13) for _ in range(7)]
        prices = [rng.randrange(10000) for _ in masks]
        scores = []
        for pattern in range(1 << len(masks)):
            score = used = 0
            for i, mask in enumerate(masks):
                if pattern >> i & 1:
                    score += prices[i] - 1000 * (used & mask).bit_count()
                    used |= mask
            scores.append((score, pattern))
        best, winners = _scan(masks, prices, monotonic()+5)
        assert best == max(scores)[0]
        assert set(winners) == {(v, p) for v, p in scores if v >= best-1200}
    assert _prices([3, 5, 6], [4, 4, 4], monotonic()+5)[0] == 2
    assert _prices([3, 5, 6], [4, 4, 4], monotonic()-1) == (0, [])


@pytest.mark.parametrize("sections", [
    ("1A", "3B", "5C"), ("1A", "3B"), ("3B", "5C"), ("1A",),
])
def test_compressed_cost_and_recovered_streams_match_full_model(sections):
    day = all_present()
    pupils = tuple(p for p in day.pupils
                   if p.household_id != "H1" or p.section_id in sections)
    day = day.model_copy(update={"pupils": pupils})
    prior = summarize(day, ())
    assert free_day.eligible(day, prior)
    results = []
    for compact in (False, True):
        problem = AccessModel(day, fixed_reference=True, placement_only=compact)
        solver = cp.CpSolver()
        solver.parameters.num_search_workers = 1
        problem.model.maximize(problem.access)
        assert solver.solve(problem.model) == cp.OPTIMAL
        maximum = solver.value(problem.access)
        if compact:
            fair, subject = free_day.penalties(problem, maximum)
        else:
            fair, subject = _penalties(problem, prior)
        problem.model.minimize(fair)
        assert solver.solve(problem.model) == cp.OPTIMAL
        plan = problem.extract(solver)
        missed = Counter(o.child_id for o in plan.outcomes if o.outcome == "CLASH")
        actual = 100 * sum(v*v for v in missed.values())
        actual += (100 * sum(missed.values())**2 + len(sections)//2) // len(sections)
        assert solver.value(fair) == actual
        results.append((plan.accessible, actual, solver.value(subject)))
    assert results[0] == results[1]


def test_nested_credit_levels_for_unequal_sibling_groups():
    day = all_present()
    pupils = tuple(p.model_copy(update={"household_id": "H1"}) for p in day.pupils)
    day = day.model_copy(update={"pupils": pupils, "phones": day.phones[:1]})
    assert sum(demand_groups(day).values()) == 3
    for fixed in (True, False):
        scores = []
        for compact in (False, True):
            problem = AccessModel(day, fixed_reference=fixed, placement_only=compact)
            problem.model.maximize(problem.access)
            solver = cp.CpSolver()
            solver.parameters.num_search_workers = 1
            assert solver.solve(problem.model) == cp.OPTIMAL
            scores.append(problem.extract(solver).accessible)
        assert scores[0] == scores[1]

