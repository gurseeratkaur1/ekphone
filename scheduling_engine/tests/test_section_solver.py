"""Check the proof boundary between abstract calendars and actual teachers."""

from itertools import combinations
from time import monotonic

from ortools.sat.python import cp_model as cp

from scheduling_engine import fair_bound, free_day, section_solver
from scheduling_engine.access_demo import all_present
from scheduling_engine.common import SLOT_IDS
from scheduling_engine.specialist import AccessModel, assignment_groups


def _solve(model):
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    assert solver.solve(model) == cp.OPTIMAL
    return solver


def test_master_orders_columns_and_matches_full_optimum():
    problem = AccessModel(all_present(), placement_only=True)
    fairness, _ = free_day.penalties(problem, 22)
    problem.model.add(problem.access >= 21)
    problem.model.minimize(fairness)
    witness = _solve(problem.model)
    master, sections, columns, score = section_solver._master(
        problem, 22, 21, witness, witness.value(fairness), 0)
    solution = _solve(master.model)
    order = [solution.value(v) for v in columns]
    assert order == sorted(order)
    assert solution.value(score) == witness.value(fairness) == 333
    status, trial, _ = section_solver._teacher_trial(
        problem, sections, order[::-1], 1, monotonic()+5)
    assert status == cp.OPTIMAL and trial.value(fairness) == 333


def test_teacher_subproblem_can_reorder_consecutive_slots():
    # Abstract columns can be mapped to nonconsecutive real periods.
    problem = AccessModel(all_present(), placement_only=True)
    sections = sorted(problem.home_sections["H1"])
    columns = [7, 7, 7, 7, 0, 0, 0, 0, 0, 0]
    status, trial, _ = section_solver._teacher_trial(
        problem, sections, columns, 1, monotonic()+5)
    assert status == cp.OPTIMAL
    real = [sum(trial.value(problem.live[s, slot]) for s in sections) for slot in SLOT_IDS]
    assert sorted(real) == [0]*6 + [3]*4


def test_teacher_conflict_is_proven_over_all_permutations():
    # An additional two-room cap makes three simultaneous sections
    # impossible in every order, while the unrestricted calendar is feasible.
    problem = AccessModel(all_present(), placement_only=True)
    sections = sorted(problem.home_sections["H1"])
    for slot in SLOT_IDS:
        problem.model.add(sum(problem.live[s, slot] for s in sections) <= 2)
    assert _solve(problem.model)
    status, _, core = section_solver._teacher_trial(
        problem, sections, [0]*6 + [7]*4, 1, monotonic()+5)
    assert status == cp.INFEASIBLE and core
    assert all(slot in SLOT_IDS[:6] for _, slot in core)
    status, _, core = section_solver._teacher_trial(
        problem, sections, [0]*6 + [7]*4, 1, monotonic()-1)
    assert status == cp.UNKNOWN and not core


def test_incumbent_is_not_treated_as_a_proof():
    problem = AccessModel(all_present(), placement_only=True)
    fair, _ = free_day.penalties(problem, 22)
    problem.model.maximize(fair)
    seed = _solve(problem.model)
    assert seed.value(fair) > 333
    status, found, bound, _ = section_solver.optimize(
        problem, fair, 22, 16, seed, 1, monotonic()+8, 0)
    assert status == cp.OPTIMAL and found.value(fair) == bound == 333
    assert section_solver.optimize(
        problem, fair, 22, 16, seed, 1, monotonic()-1, 0)[0] == cp.UNKNOWN


def test_assignment_cache_tracks_changed_roster():
    tasks = all_present().active_lessons
    original = assignment_groups(tasks)
    assert assignment_groups(tasks) is original
    assert assignment_groups(tasks[1:]) != original
    reassigned = tasks[0].model_copy(update={"teacher_id": "OTHER"})
    assert "OTHER" in assignment_groups([reassigned, *tasks[1:]])[1]
    assert "OTHER" not in original[1]


def test_both_integer_branches_are_lower_bounds():
    groups = [(0, 1), (1, 2), (0, 2), (0, 1, 2)]
    tables = [{k: free_day.COSTS[len(g)][k]
               for k in range(max(0, 4*len(g)-10), 4*len(g)-3)} for g in groups]
    for side in (True, False):
        restricted = tables.copy()
        restricted[0] = {k: c for k, c in tables[0].items() if (k <= 1) == side}
        cert = fair_bound._certificate(3, groups, restricted, [300000]*3,
                                       [150000]*3+[267000], monotonic()+3)
        for k in restricted[0]:
            a, b = set(range(4)), set(range(4-k, 8-k))
            for c in combinations(range(10), 4):
                sets = [a, b, set(c)]
                total = sum(table[4*len(g)-len(set.union(*(sets[i] for i in g)))]
                            for table, g in zip(restricted, groups))
                assert total >= cert[0]

