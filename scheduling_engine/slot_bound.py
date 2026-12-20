"""Certified single-slot bound for large, all-free school days.

For a subset S of live sections, loss(S) is the number of competing unit
credits beyond the first per phone. For any integer section prices p, let

    B = max_S (sum(p[s] for s in S) - scale * loss(S)).

Sum over all ten slots. Each section occurs exactly its active lesson count
times. Thus scale * total_loss >= sum(load[s] * p[s]) - 10 * B.
GLOP only proposes prices. The bound uses exhaustive integer branch and
bound, never a floating-point certificate. A timeout discards partial scans.
"""

from collections import Counter, defaultdict
from random import Random
from time import monotonic

from ortools.linear_solver import pywraplp
from ortools.sat.python import cp_model as cp

from .common import SLOT_IDS

_SCALE = 1000


def _scan(masks, prices, deadline, gap=1200):
    """Enumerate near-maximizers. Additional overlaps only reduce future gains."""
    best = nodes = 0
    winners = []
    n = len(masks)

    def search(i, used, pattern, value):
        nonlocal best, winners, nodes
        nodes += 1
        if nodes % 2048 == 0 and (monotonic() >= deadline or len(winners) > 30000):
            raise TimeoutError
        if i == n:
            if value > best:
                best = value
                winners = [w for w in winners if w[0] >= best - gap]
            if value >= best - gap:
                winners.append((value, pattern))
            return
        bound = value
        for j in range(i, n):
            gain = prices[j] - (used & masks[j]).bit_count() * _SCALE
            if gain > 0:
                bound += gain
        if bound < best - gap:
            return
        gain = prices[i] - (used & masks[i]).bit_count() * _SCALE
        if gain >= -gap:
            search(i+1, used | masks[i], pattern | (1 << i), value + gain)
        search(i+1, used, pattern, value)

    search(0, 0, 0, 0)
    return best, winners


def _candidate(masks, prices, order):
    """Locally improve a proposed LP row. Only _scan certifies the bound."""
    used = pattern = 0
    for i in order:
        if prices[i] > (masks[i] & used).bit_count() * _SCALE:
            used |= masks[i]
            pattern |= 1 << i
    # Drop one redundant section and refill, for up to four passes.
    for _ in range(4):
        before = pattern
        active = [j for j in order if pattern >> j & 1]
        seen = duplicate = 0
        for j in active:
            duplicate |= seen & masks[j]
            seen |= masks[j]
        for j in active:
            if prices[j] < (masks[j] & duplicate).bit_count() * _SCALE:
                pattern ^= 1 << j
                break
        used = 0
        for j in active:
            if pattern >> j & 1:
                used |= masks[j]
        for j in order:
            if not (pattern >> j & 1) and prices[j] > (masks[j] & used).bit_count() * _SCALE:
                used |= masks[j]
                pattern |= 1 << j
        if before == pattern:
            break
    value = sum(prices[j] - masks[j].bit_count()*_SCALE for j in order if pattern >> j & 1)
    return pattern, value + used.bit_count()*_SCALE


def _prices(masks, loads, deadline):
    lp = pywraplp.Solver.CreateSolver("GLOP")
    n = len(masks)
    peak = lp.NumVar(0, lp.infinity(), "")
    variables = [lp.NumVar(0, m.bit_count(), "") for m in masks]
    lp.Minimize(10 * peak - sum(v * count for v, count in zip(variables, loads)))
    rows = set()

    def add(pattern):
        if pattern in rows:
            return
        used = loss = total = 0
        for i, mask in enumerate(masks):
            if pattern & (1 << i):
                loss += (used & mask).bit_count()
                used |= mask
                total += variables[i]
        lp.Add(peak >= total - loss)
        rows.add(pattern)

    rng = Random(1)
    lower, patterns = 0, []
    for step in range(40):
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        lp.SetTimeLimit(max(1, int(remaining * 1000)))
        if lp.Solve() != lp.OPTIMAL:
            break
        prices = [round(v.solution_value() * _SCALE) for v in variables]
        if step < 16:
            # Cheap initial inequalities from randomized greedy subsets.
            order = list(range(n))
            old = len(rows)
            target = peak.solution_value()*_SCALE
            for _ in range(125):
                rng.shuffle(order)
                pattern, value = _candidate(masks, prices, order)
                if value >= target-2:
                    add(pattern)
            if len(rows) > old + 2:
                continue
        try:
            maximum, candidates = _scan(masks, prices, deadline)
        except TimeoutError:
            break
        numerator = sum(k*p for k, p in zip(loads, prices)) - 10 * maximum
        bound = -(-numerator // _SCALE)
        if bound >= lower:
            lower = bound
            slack = lower * _SCALE - numerator
            patterns = [pat for value, pat in candidates if maximum-value <= slack]
        if bound >= -lp.Objective().Value() - 1e-6:
            break
        for _, pat in sorted(candidates, reverse=True)[:250]:
            add(pat)
    return lower, patterns


def _pattern_hint(problem, sections, loads, patterns, deadline, workers):
    # Pick a multiset of ten tight patterns, then try a few slot orders.
    # These restrictions apply only to the hint search.
    if not patterns or len(patterns) > 1500:
        return {}
    model = cp.CpModel()
    counts = [model.new_int_var(0, 10, "") for _ in patterns]
    model.add(sum(counts) == 10)
    for i, load in enumerate(loads):
        model.add(sum(c for c, pat in zip(counts, patterns) if pat >> i & 1) == load)
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    by_section = defaultdict(list)
    for t in problem.tasks:
        by_section[t.section_id].append(t.lesson_id)
    rng = Random(1)
    for _ in range(8):
        if monotonic() >= deadline:
            break
        solver.parameters.max_time_in_seconds = min(0.4, max(0.001, deadline - monotonic()))
        if solver.solve(model) not in (cp.OPTIMAL, cp.FEASIBLE):
            break
        vector = [solver.value(v) for v in counts]
        model.add_forbidden_assignments(counts, [vector])
        order = [p for p, count in zip(patterns, vector) for _ in range(count)]
        for _ in range(2):
            rng.shuffle(order)
            trial = problem.model.clone()
            for i, section in enumerate(sections):
                for slot, pat in zip(SLOT_IDS, order):
                    if not (pat >> i & 1):
                        for lid in by_section[section]:
                            trial.add(problem.x[lid, slot] == 0)
            witness = cp.CpSolver()
            witness.parameters.num_search_workers = workers
            remaining = deadline - monotonic()
            if remaining <= 0:
                return {}
            witness.parameters.max_time_in_seconds = min(0.5, remaining)
            if witness.solve(trial) in (cp.FEASIBLE, cp.OPTIMAL):
                return {lid: slot for (lid, slot), v in problem.x.items() if witness.value(v)}
    return {}


def layout(tasks, groups):
    loads = Counter(t.section_id for t in tasks)
    if not 10 <= len(loads) <= 25 or any(free != SLOT_IDS for _, free in groups):
        return None
    shared = [owners for (owners, _), weight in groups.items() if len(owners) > 1
              for _ in range(weight)]
    if not shared:
        return None
    sections = sorted(loads, key=lambda s: (-sum(s in g for g in shared), s))
    masks = [sum(1 << j for j, g in enumerate(shared) if s in g) for s in sections]
    counts = [loads[s] for s in sections]
    return sections, tuple(masks), tuple(counts)


def strengthen(problem, groups, deadline, workers):
    """Add only a certified inequality to the unrestricted ACCESS model."""
    data = layout(problem.tasks, groups)
    if data is None:
        return {}
    sections, masks, counts = data
    from .precompute import access_cache
    prepared = access_cache.get((masks, counts))
    lower, patterns = prepared if prepared is not None else _prices(masks, counts, deadline)
    problem.model.add(problem.access <= len(problem.day.required_pairs) - lower)
    return _pattern_hint(problem, sections, counts, patterns, deadline, workers)

