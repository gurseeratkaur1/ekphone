"""Exact decomposition for unrestricted phone slots and history-free scores.

A section calendar is a multiset of ten columns. Feasibility is tested over
all column permutations, so sorting removes symmetry without assigning any
real times to the master problem. Only a proven impossible teacher assignment
can remove a multiset. The final MOVES model never inherits the ordering.
"""

from time import monotonic
from types import SimpleNamespace

from ortools.sat.python import cp_model as cp

from .common import SLOT_IDS
from .free_day import penalties


class _Improvement(cp.CpSolverSolutionCallback):
    """Check improving relaxed solutions before letting them cap the search."""

    def __init__(self, upper):
        super().__init__()
        self.upper = upper

    def on_solution_callback(self):
        if self.objective_value < self.upper:
            self.stop_search()


def _master(problem, maximum, floor, witness, upper, bound_until):
    model = cp.CpModel()
    sections = sorted({t.section_id for t in problem.tasks})
    live = {(s, slot): model.new_bool_var("") for s in sections for slot in SLOT_IDS}
    for section in sections:
        model.add(sum(live[section, slot] for slot in SLOT_IDS) == 4)
    coverage = {}
    losses = []
    for group, slot in problem.coverage:
        bit = model.new_bool_var("")
        model.add_max_equality(bit, [live[s, slot] for s in group])
        coverage[group, slot] = bit
    required = len(problem.day.required_pairs)
    for group in problem.home_sections.values():
        if len(group) > 1:
            key = tuple(sorted(group))
            losses.append(4*len(key) - sum(coverage[key, slot] for slot in SLOT_IDS))
    access = model.new_int_var(floor, maximum, "access")
    model.add(access == required - sum(losses))
    master = SimpleNamespace(model=model, day=problem.day, home_sections=problem.home_sections,
                             live=live, coverage=coverage, access=access)
    score, _ = penalties(master, maximum, bound_until=bound_until)
    model.add(score <= upper)
    # One penalty point dominates every possible access difference.
    master.radix = maximum - floor + 1
    model.minimize(master.radix * score + maximum - access)

    # Sort by section membership. The highest bit's four reservations therefore
    # occupy the last four columns. Original reference times play no role here.
    columns = []
    hints = []
    for slot in SLOT_IDS:
        col = model.new_int_var(0, (1 << len(sections))-1, "")
        model.add(col == sum((1 << i)*live[s, slot] for i, s in enumerate(sections)))
        if columns:
            model.add(columns[-1] <= col)
        columns.append(col)
        hints.append(sum((1 << i)*witness.value(problem.live[s, slot])
                         for i, s in enumerate(sections)))
    for slot, value in zip(SLOT_IDS, sorted(hints)):
        for i, s in enumerate(sections):
            model.add_hint(live[s, slot], (value >> i) & 1)
    return master, sections, columns, score


def _slot_order(tasks, sections, columns):
    """Best slot permutation for section retention before assigning teachers."""
    index = {s: i for i, s in enumerate(sections)}
    original = {slot: 0 for slot in SLOT_IDS}
    for task in tasks:
        original[task.original_slot] |= 1 << index[task.section_id]
    partial = {0: (0, ())}
    for column in columns:
        nxt = {}
        for taken, (reward, path) in partial.items():
            for j, slot in enumerate(SLOT_IDS):
                if taken >> j & 1:
                    continue
                mask = taken | (1 << j)
                value = reward + (column & original[slot]).bit_count()
                if mask not in nxt or value > nxt[mask][0]:
                    nxt[mask] = value, path + (j,)
        partial = nxt
    return partial[(1 << len(SLOT_IDS))-1][1]


def _teacher_trial(problem, sections, columns, workers, deadline, *, moves=False):
    """Find real times and teachers, or a conflict valid for all orders.

    Each assumption pins a section's four reservations to abstract columns.
    A smaller unsat core rules out any calendar with the same section rows.
    The six absences identify each row because every section has load four.
    """
    trial = problem.model.clone()
    trial.clear_hints()
    trial.clear_objective()
    order = [[trial.new_bool_var("") for slot in SLOT_IDS] for _ in columns]
    for row in order:
        trial.add_exactly_one(row)
    for j in range(len(SLOT_IDS)):
        trial.add_exactly_one(row[j] for row in order)
    # Identical columns stay interchangeable even if some section rows
    # are dropped during conflict analysis.
    previous = {}
    for k, col in enumerate(columns):
        position = sum(j*bit for j, bit in enumerate(order[k]))
        if col in previous:
            trial.add(previous[col] < position)
        previous[col] = position
    assumptions = {}
    for i, section in enumerate(sections):
        fixed = trial.new_bool_var("")
        active = [k for k, col in enumerate(columns) if col >> i & 1]
        assumptions[fixed.index] = [(section, slot) for k, slot in enumerate(SLOT_IDS)
                                    if k not in active]
        trial.add_assumption(fixed)
        for j, slot in enumerate(SLOT_IDS):
            trial.add(problem.live[section, slot] == sum(
                order[k][j] for k in active)).only_enforce_if(fixed)
    if moves:
        # The best permutation may violate a teacher rule, so hint only.
        for row, j in zip(order, _slot_order(problem.tasks, sections, columns)):
            trial.add_hint(row[j], 1)
        trial.minimize(problem.moves)
    check = cp.CpSolver()
    check.parameters.num_search_workers = workers
    remaining = deadline - monotonic()
    if remaining <= 0:
        return cp.UNKNOWN, None, ()
    check.parameters.max_time_in_seconds = remaining
    status = check.solve(trial)
    if status == cp.INFEASIBLE:
        core = [key for v in check.sufficient_assumptions_for_infeasibility()
                for key in assumptions[v]]
        return status, None, core
    return status, check, ()


def optimize(problem, fairness, maximum, floor, witness, workers, deadline, bound_until):
    """Return the relaxation's proof status, a real incumbent and lower bound."""
    upper = witness.value(fairness)
    master, sections, columns, score = _master(problem, maximum, floor, witness, upper, bound_until)
    problem.section_master = master, sections, columns, score
    search = cp.CpSolver()
    search.parameters.num_search_workers = workers
    search.parameters.random_seed = 1
    lower = 0
    if hasattr(master, "fair_certificate"):
        from .pattern_bound import refine
        groups, proof, lower = master.fair_certificate
        remaining = deadline - monotonic()
        if remaining > 3 and lower < upper:
            until = deadline - min(5.0, max(1.2, remaining * 0.08))
            from .frontier import advance
            lower, data = advance(groups, proof, lower, until, workers, prepare=len(proof[1]) >= 15)
            if data is None:
                lower = refine(groups, proof, lower, upper, until)
            else:
                problem.patterns = groups, proof, data
            master.model.add(score >= lower)
        if lower > upper:
            return cp.MODEL_INVALID, witness, lower, 0
        if lower == upper:
            return cp.OPTIMAL, witness, lower, 0
    cuts = 0
    while monotonic() < deadline:
        search.parameters.max_time_in_seconds = max(0.001, deadline-monotonic())
        joint = upper * master.radix + maximum - witness.value(problem.access)
        status = search.solve(master.model, _Improvement(joint))
        if status in (cp.INFEASIBLE, cp.MODEL_INVALID):
            # A verified incumbent exists, so this would contradict feasibility.
            return cp.MODEL_INVALID, witness, lower, cuts
        lower = max(lower, int(search.best_objective_bound) // master.radix)
        if status not in (cp.OPTIMAL, cp.FEASIBLE):
            return status, witness, lower, cuts
        optimum = search.value(score)
        if optimum == upper and search.value(master.access) <= witness.value(problem.access):
            return status, witness, optimum if status == cp.OPTIMAL else lower, cuts
        chosen = [search.value(v) for v in columns]
        checked, trial, conflict = _teacher_trial(problem, sections, chosen, workers, deadline)
        if checked in (cp.FEASIBLE, cp.OPTIMAL):
            if trial.value(fairness) != optimum:
                return cp.MODEL_INVALID, witness, lower, cuts
            if status == cp.OPTIMAL:
                return cp.OPTIMAL, trial, optimum, cuts
            upper, witness = optimum, trial
            master.model.add(score <= upper)
            master.model.clear_hints()
            for i, value in enumerate(search.response_proto.solution):
                master.model.add_hint(master.model.get_int_var_from_proto_index(i), value)
            continue
        if checked != cp.INFEASIBLE:
            return checked, witness, lower, cuts
        if conflict:
            master.model.add_bool_or([master.live[key] for key in conflict])
        else:
            master.model.add_forbidden_assignments(columns, [chosen])
        cuts += 1
    return cp.UNKNOWN, witness, lower, cuts

