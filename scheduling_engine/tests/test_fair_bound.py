"""Exhaustive checks for compressed fairness costs and slot inequalities."""

from collections import Counter
from itertools import combinations, product
from pathlib import Path
from random import Random
from time import monotonic

from ortools.sat.python import cp_model as cp

from scheduling_engine import fair_bound, free_day
from scheduling_engine.fair_hint import _calendars
from scheduling_engine.precompute import prepare_school
from scheduling_engine.school_benchmark import measure
from scheduling_engine.wire import input_digest, read_json


def _brute(calendars):
    """Enumerate every legal phone choice, including single-child slots."""
    options = [tuple(i for i, slots in enumerate(calendars) if slot in slots)
               for slot in range(10)]
    slots = [row for row in options if row]
    n = len(calendars)
    loss = 4*n - len(slots)
    best = min(sum((4 - schedule.count(i))**2 for i in range(n))
               for schedule in product(*slots))
    return loss, 100*best + (100*loss*loss + n//2)//n


def test_every_overlap_type_matches_exhaustive_stream_allocations():
    # Up to renaming slots, the first pair is determined by its intersection.
    # Sweep all 210 possibilities for the third pupil for each such pair.
    model = cp.CpModel()
    examples = {}
    a = set(range(4))
    for k in range(5):
        b = set(range(4-k, 8-k))
        loss, score = _brute([a, b])
        examples[loss, ()] = score
        for third in combinations(range(10), 4):
            c = set(third)
            loss, score = _brute([a, b, c])
            overlaps = (len(a & b), len(a & c), len(b & c))
            assert examples.setdefault((loss, overlaps), score) == score
    results = [(free_day._group_cost(model, loss, overlaps), score)
               for (loss, overlaps), score in examples.items()]
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    assert solver.solve(model) == cp.OPTIMAL
    assert all(solver.value(term) == score for term, score in results)


def test_integer_transform_matches_all_slot_subsets():
    rng = Random(17)
    for n in range(3, 10):
        groups = [g for k in (2, 3) for g in combinations(range(n), k)]
        x = [rng.randrange(-500, 500) for _ in range(n)]
        y = [rng.randrange(1000) for _ in groups]
        result = fair_bound._slot_scores(n, groups, x, y, monotonic()+10)
        for mask in range(1 << n):
            live = {i for i in range(n) if mask >> i & 1}
            losses = sum(max(0, len(live.intersection(group))-1)*price
                         for group, price in zip(groups, y))
            assert result[mask] == sum(x[i] for i in live) - losses


def test_partial_scan_or_unsafe_integer_range_yields_no_bound():
    assert fair_bound._slot_scores(2, [(0, 1)], [0, 1], [2], monotonic()-1) is None
    assert fair_bound._slot_scores(2, [(0, 1)], [0, 1], [2**31], monotonic()+1) is None


def test_verified_dual_holds_for_small_enumerated_schedules():
    groups = [(0, 1), (0, 2), (1, 2), (0, 1, 2)]
    weights = [2, 1, 1, 3]
    tables = [{k: w*free_day.COSTS[len(group)][k]
               for k in range(max(0, len(group)*4-10), 4*len(group)-3)}
              for group, w in zip(groups, weights)]
    deadline = monotonic()+5
    x, y = fair_bound._prices(3, groups, tables, deadline)
    peak = int(fair_bound._slot_scores(3, groups, x, y, deadline).max())
    scale = fair_bound.SCALE
    intercept = sum(min(scale*cost - slope*k for k, cost in table.items())
                    for slope, table in zip(y, tables))
    bound = -(-(4*sum(x) - 10*peak + intercept)//scale)
    assert bound > 0
    for k in range(5):
        for third in combinations(range(10), 4):
            calendar = [set(range(4)), set(range(4-k, 8-k)), set(third)]
            score = sum(w*_brute([calendar[i] for i in group])[1]
                        for group, w in zip(groups, weights))
            assert bound <= score


def test_calendar_hints_preserve_load_and_floor():
    groups = Counter({(0, 1): 2, (2, 3): 1, (1, 2, 3): 1})
    solutions = _calendars(list(range(4)), groups, 6, monotonic()+0.5)
    assert solutions
    for masks in solutions:
        assert all(mask.bit_count() == 4 and mask < 1024 for mask in masks)
        a, b, c, d = masks
        assert 2*(a & b).bit_count() + (c & d).bit_count() + 12-(b | c | d).bit_count() <= 6


def test_benchmark_records_search_evidence_separately():
    path = Path(__file__).parents[1] / "contracts_v1" / "all_present.input.json"
    row = measure(read_json(path.read_bytes()))
    assert row["status"] == "OPTIMAL" and row["passed"] and row["alteredScoreRejected"]
    assert row["fairnessSearch"] == {"candidate": 2400, "bound": 2400}


def test_all_five_proofs_with_pricing_and_calendar_hints():
    # Ten sections activate the new pricing path. Each pair shares a phone
    # with two disjoint four-slot calendars, so zero penalty is attainable.
    path = Path(__file__).parents[1] / "contracts_v1" / "backend_sample.input.json"
    data = read_json(path.read_bytes())
    pupil, phone = data["pupils"][0], data["phones"][0]
    teachers, lessons = data["teachers"], data["lessons"][:4]
    data.update(pupils=[], phones=[], teachers=[], lessons=[], budgetMs=15000)
    for i in range(10):
        section, home = f"C{i}", f"H{i//2}"
        data["pupils"].append(dict(pupil, childId=f"P{i}", sectionId=section, householdId=home))
        if i % 2 == 0:
            data["phones"].append(dict(phone, householdId=home))
        for teacher in teachers:
            data["teachers"].append(dict(teacher, teacherId=section+teacher["teacherId"]))
        for j, task in enumerate(lessons):
            data["lessons"].append(dict(task, lessonId=f"L{i}{j}", sectionId=section,
                                        teacherId=section+task["teacherId"],
                                        originalSlot=f"S{1+4*(i % 2)+j:02d}"))
    data["inputDigest"] = input_digest(data)
    row = measure(data)
    assert row["passed"] and row["alteredScoreRejected"]
    assert [s["optimum"] for s in row["stages"]] == [40, 0, 0, 40, 0]
    diagnostics = prepare_school(data)
    assert diagnostics["unavoidableLosses"] == 0
    assert diagnostics["fairnessBound"] == 0
    prepared = measure(data)
    assert prepared["passed"] and row["totals"] == prepared["totals"]
    # Keep IDs and policy unchanged but put the first two pupils in the
    # same section. A stale calendar or score certificate must not be used.
    data["pupils"][1]["sectionId"] = data["pupils"][0]["sectionId"]
    data["inputDigest"] = input_digest(data)
    changed = measure(data)
    assert changed["passed"] and changed["totals"]["accessible"] == 40

