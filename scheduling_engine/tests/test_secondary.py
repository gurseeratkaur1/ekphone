"""Compare the new relaxations to complete calendars and teacher models."""

from collections import Counter
from itertools import combinations
from time import monotonic

import numpy as np
from ortools.sat.python import cp_model as cp

from scheduling_engine import frontier, free_day, section_solver, secondary
from scheduling_engine.access_demo import all_present
from scheduling_engine.common import SLOT_IDS
from scheduling_engine.pattern_bound import _Patterns, _data
from scheduling_engine.specialist import AccessModel


def test_secondary_price_proofs_against_enumerated_calendar_scores():
    groups = {(0, 1): 2, (1, 2): 1, (0, 1, 2): 2}
    n, edges, costs = _data(groups)
    p = _Patterns(n, edges, np.arange(1 << n, dtype=np.int32))
    originals = [1, 3, 3, 1, 2, 4, 4, 4, 4, 2]
    cases = {}
    for k in range(5):
        a, b = set(range(4)), set(range(4-k, 8-k))
        for c in combinations(range(10), 4):
            c = set(c)
            calendar = [int(j in a)+2*(j in b)+4*(j in c) for j in range(10)]
            moves = sum((old & ~new).bit_count() for old, new in zip(originals, calendar))
            losses = (k, len(b & c), 12-len(a | b | c))
            score = sum(t[v] for t, v in zip(costs, losses))
            if losses[-1] in (3, 4) and max(k, len(a & c), len(b & c)) == losses[-1]:
                score += 400
            lost = sum(w*v for w, v in zip(groups.values(), losses))
            cases[score, lost] = min(cases.get((score, lost), 100), moves)
    for (score, lost), moves in sorted(cases.items())[::5]:
        for demand, slots, target in [(None, [], lost), (lost, originals, moves)]:
            lp = secondary._Secondary(p, costs, list(groups.values()), 8, score, demand, slots)
            assert 0 <= lp.bound(monotonic()+3) <= target


def test_parallel_partition_reuse_and_changed_key(monkeypatch):
    monkeypatch.setattr(frontier, "_snapshot", None)
    groups = dict.fromkeys(combinations(range(6), 2), 1)
    proof = (2700, (300000,)*6, (150000,)*15, 450000)
    # Four triples and six pairs attain 3000 (see test_pattern_bound).
    bound, data = frontier.advance(groups, proof, 2700, monotonic()+2, 3, prepare=True)
    assert bound == 3000 and data is not None
    resumed, _ = frontier.advance(groups, proof, 2700, monotonic()+1, 2)
    assert resumed == bound
    changed = dict(groups)
    changed[0, 1] += 1
    assert frontier.advance(changed, proof, 2700, monotonic()+1, 2) == (2700, None)


def test_teacher_and_slot_bounds_preserve_full_model_optimum():
    problem = AccessModel(all_present(), placement_only=True)
    fairness, subject = free_day.penalties(problem, 22)
    model = problem.model
    model.add(problem.access >= 21)
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    for term in (fairness, subject, problem.moves):
        model.minimize(term)
        assert solver.solve(model) == cp.OPTIMAL
        model.add(term == solver.value(term))
    optimum = solver.value(problem.moves)
    groups = Counter(tuple(sorted(s)) for s in problem.home_sections.values() if len(s) > 1)
    n, edges, costs = _data(groups)
    patterns = _Patterns(n, edges, np.arange(1 << n, dtype=np.int32))
    problem.patterns = groups, (0,), (patterns, np.zeros(1 << n, dtype=np.int64), costs, 99999)
    bound = secondary.strengthen(problem, solver.value(fairness), solver.value(subject), monotonic()+4)
    assert bound <= optimum
    # A certificate capped below the actual penalty must be widened before
    # using it for MOVES. Zero prices deliberately keep every pattern.
    proof = (0, (0,)*n, (0,)*len(groups), 0)
    problem.patterns = groups, proof, (patterns, np.zeros(1 << n, dtype=np.int64), costs, 1)
    widened = secondary.strengthen(problem, solver.value(fairness), solver.value(subject),
                                    monotonic()+5)
    assert widened == bound and problem.patterns[2][3] == solver.value(fairness)+1
    assert solver.solve(model) == cp.OPTIMAL
    names = sorted({t.section_id for t in problem.tasks})
    columns = sorted(sum(1 << i for i, name in enumerate(names)
                         if solver.value(problem.live[name, slot])) for slot in SLOT_IDS)
    order = section_solver._slot_order(problem.tasks, names, columns)
    assert sorted(order) == list(range(10))
    status, res, _ = section_solver._teacher_trial(problem, names, columns, 1,
                                                   monotonic()+5, moves=True)
    assert status == cp.OPTIMAL and res.value(problem.moves) == optimum

