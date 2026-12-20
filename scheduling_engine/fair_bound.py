"""Certified lower bound for FAIRNESS on all-free days without prior losses.

For each competing household group g, let L be total missed lessons. A line
b[g] + y[g]*L below its balanced cost table is a valid underestimate. L is
the sum of max(0, number of live sections in g - 1) over the ten slots.
For any section prices x, compute the maximum of x(S) - y*loss(S) over
all possible sets S of live sections. Subtract ten such maxima from
4*sum(x) + sum(b) to get a global lower bound. Teacher restrictions can
only increase the minimum. All verification after pricing is integer-only.
"""

from itertools import combinations
from time import monotonic

import numpy as np
from ortools.linear_solver import pywraplp

from .common import SLOT_IDS

SCALE = 1000


def _slot_scores(n, groups, x, y, deadline):
    """Subset sums of the multilinear expansion of the per-slot score.

    A pair incurs its price when both are live. For triples, sum the three
    pair indicators and subtract the all-three indicator to count two
    losses when all are live. Peak scratch space at 25 sections is 128 MiB.
    """
    # This bounds every partial sum as well as the final transformed array.
    if sum(map(abs, x)) + 4 * sum(map(abs, y)) >= 2**31:
        return None
    try:
        scores = np.zeros(1 << n, dtype=np.int32)
    except MemoryError:
        return None
    for i, price in enumerate(x):
        scores[1 << i] = price
    for group, price in zip(groups, y):
        for a, b in combinations(group, 2):
            scores[(1 << a) | (1 << b)] -= price
        if len(group) == 3:
            scores[sum(1 << i for i in group)] += price
    for i in range(n):
        if monotonic() >= deadline:
            return None
        pairs = scores.reshape(-1, 2, 1 << i)
        pairs[:, 1] += pairs[:, 0]
    return scores


def _slot_candidates(rng, incidence, x, y):
    """Local search gives inexpensive candidate inequalities for the LP."""
    n = len(x)
    active = rng.integers(0, 2, (512, n), dtype=np.int16)
    use = active @ incidence
    for _ in range(4):
        for i in rng.permutation(n):
            idx = np.flatnonzero(incidence[i])
            others = use[:, idx] - active[:, i, None]
            cost = ((others > 0) * y[idx]).sum(axis=1)
            include = (cost < x[i]).astype(np.int16)
            use[:, idx] += (include - active[:, i])[:, None]
            active[:, i] = include
    scores = (active*x).sum(axis=1) - (np.maximum(use-1, 0)*y).sum(axis=1)
    return active @ (1 << np.arange(n)), scores


def _prices(n, groups, tables, deadline, splits=None):
    """Floating point proposes prices only. Missing inequalities are safe."""
    lp = pywraplp.Solver.CreateSolver("GLOP")
    lp.SetSolverSpecificParametersAsString("use_dual_simplex: true use_preprocessing: false")
    incidence = np.zeros((n, len(groups)), dtype=np.int16)
    bits = []
    slopes, intercepts, supports = [], [], []
    for j, (group, table) in enumerate(zip(groups, tables)):
        incidence[list(group), j] = 1
        bits.append(sum(1 << i for i in group))
        differences = [table[k+1]-table[k] for k in range(min(table), max(table))]
        slope = lp.NumVar(min(differences), max(differences), "")
        intercept = lp.NumVar(-lp.infinity(), lp.infinity(), "")
        supports.append({k: lp.Add(intercept <= cost - k*slope) for k, cost in table.items()})
        slopes.append(slope)
        intercepts.append(intercept)
    peak = lp.NumVar(0, lp.infinity(), "")
    prices = [lp.NumVar(0, sum(max(t.values()) for g, t in zip(groups, tables) if i in g), "")
              for i in range(n)]
    lp.Maximize(4*sum(prices) + sum(intercepts) - 10*peak)
    seen = set()
    rng = np.random.default_rng(1)
    best, proposal = 0, None
    idle = 0
    for _ in range(90):
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        lp.SetTimeLimit(max(1, int(remaining*1000)))
        if lp.Solve() != lp.OPTIMAL:
            break
        x = np.array([v.solution_value() for v in prices])
        y = np.array([v.solution_value() for v in slopes])
        masks, scores = _slot_candidates(rng, incidence, x, y)
        target = peak.solution_value()
        estimate = lp.Objective().Value() - 10*max(0, scores.max()-target)
        cuts = sorted(set(map(int, masks[scores > target + 1e-6])) - seen)
        idle = idle + 1 if not cuts else 0
        # An early price vector may look too good because separation missed
        # a pattern. Prefer the final fit after repeated clean searches.
        if estimate >= best - 1e-6 or idle >= 6:
            best = estimate
            proposal = ([round(float(v)*SCALE) for v in x], [round(float(v)*SCALE) for v in y])
        if idle >= 6:
            break
        for mask in cuts:
            seen.add(mask)
            row = lp.RowConstraint(0, lp.infinity(), "")
            row.SetCoefficient(peak, 1)
            for i, var in enumerate(prices):
                if mask >> i & 1:
                    row.SetCoefficient(var, -1)
            for bit, slope in zip(bits, slopes):
                loss = (mask & bit).bit_count()-1
                if loss > 0:
                    row.SetCoefficient(slope, loss)
    if splits is not None and proposal and idle >= 6:
        # Seed both branches with near-tight subsets. This affects only
        # the quality of proposed prices; each branch is certified anew.
        scores = _slot_scores(n, groups, *proposal, deadline)
        if scores is None:
            return proposal
        limit = int(scores.max()) - 420*SCALE
        for pattern in np.flatnonzero(scores >= limit)[:5500]:
            mask = int(pattern)
            if mask in seen:
                continue
            row = lp.RowConstraint(0, lp.infinity(), "")
            row.SetCoefficient(peak, 1)
            for i, var in enumerate(prices):
                if mask >> i & 1:
                    row.SetCoefficient(var, -1)
            for bit, slope in zip(bits, slopes):
                loss = (mask & bit).bit_count()-1
                if loss > 0:
                    row.SetCoefficient(slope, loss)
        del scores
        if lp.Solve() != lp.OPTIMAL:
            return proposal
        _split_prices(lp, prices, slopes, supports, tables=tables,
                      deadline=deadline, output=splits)
    return proposal


def _split_prices(lp, prices, slopes, supports, *, tables, deadline, output):
    """Choose a fractional household loss and reprice both integer cases.

    The dual of each supporting line gives the relaxed weight for that loss.
    Branch selection affects speed only. No LP objective is used as a bound.
    """
    base = lp.Objective().Value()
    candidates = []
    for i, lines in enumerate(supports):
        mean = sum(k*line.dual_value() for k, line in lines.items())
        if min(lines) < mean < max(lines) and abs(mean-round(mean)) > 0.1:
            candidates.append((abs(mean-int(mean)-0.5), i, int(mean)))
    best = base
    for _, i, split in sorted(candidates)[:16]:
        slope = slopes[i]
        limits = slope.lb(), slope.ub()
        slope.SetBounds(0, 2*limits[1])
        cases = []
        for low_side in (True, False):
            for k, line in supports[i].items():
                line.SetUb(tables[i][k] if (k <= split) == low_side else lp.infinity())
            remaining = deadline-monotonic()
            if remaining <= 0:
                return
            lp.SetTimeLimit(max(1, int(remaining*1000)))
            if lp.Solve() != lp.OPTIMAL:
                break
            cases.append((lp.Objective().Value(),
                          [round(v.solution_value()*SCALE) for v in prices],
                          [round(v.solution_value()*SCALE) for v in slopes]))
        slope.SetBounds(*limits)
        for k, line in supports[i].items():
            line.SetUb(tables[i][k])
        if len(cases) == 2 and min(c[0] for c in cases) > best:
            best = min(c[0] for c in cases)
            output[:] = [(i, split, cases)]


def _certificate(n, indexed, tables, x, y, deadline):
    scores = _slot_scores(n, indexed, x, y, deadline)
    if scores is None:
        return None
    peak = int(scores.max())
    intercept = sum(min(SCALE*cost - price*k for k, cost in t.items())
                    for price, t in zip(y, tables))
    lower = 4*sum(x) + intercept - 10*peak
    return -(-lower // SCALE), tuple(x), tuple(y), peak


def compile_bound(groups, costs, deadline, *, split=False):
    sections = sorted({s for g in groups for s in g})
    if not 10 <= len(sections) <= 25 or deadline-monotonic() < 1.5:
        return None
    index = {s: i for i, s in enumerate(sections)}
    indexed = [tuple(index[s] for s in g) for g in groups]
    tables = [{k: count*costs[len(g)][k] for k in range(max(0, 4*len(g)-10), 4*len(g)-3)}
              for g, count in groups.items()]
    branches = [] if split else None
    proposed = _prices(len(sections), indexed, tables, deadline-1.6, branches)
    if proposed is None or monotonic() >= deadline:
        return None
    proof = _certificate(len(sections), indexed, tables, *proposed, deadline)
    if proof is None:
        return None
    conditional = None
    if branches:
        j, threshold, cases = branches[0]
        bounds = []
        for low_side, (_, x, y) in zip((True, False), cases):
            restricted = tables.copy()
            restricted[j] = {k: v for k, v in tables[j].items() if (k <= threshold) == low_side}
            cert = _certificate(len(sections), indexed, restricted, x, y, deadline)
            if cert is not None:
                bounds.append(cert[0])
        # Both cases must have finished the exhaustive integer scan.
        if len(bounds) == 2:
            conditional = (list(groups)[j], threshold, *bounds)
    return proof, conditional


def strengthen(problem, objective, groups, costs, deadline, losses):
    from .precompute import fairness_cache
    compiled = fairness_cache.get(tuple(groups.items()))
    if compiled is None:
        compiled = compile_bound(groups, costs, deadline)
    if compiled is None:
        return
    (lower, x, y, peak), conditional = compiled
    if conditional:
        group, threshold, left, right = conditional
        low = problem.model.new_bool_var("split_loss")
        problem.model.add(losses[group] <= threshold).only_enforce_if(low)
        problem.model.add(losses[group] >= threshold+1).only_enforce_if(~low)
        problem.model.add(objective >= left).only_enforce_if(low)
        problem.model.add(objective >= right).only_enforce_if(~low)
        lower = max(lower, min(left, right))
    problem.fair_certificate = groups, compiled[0], lower
    problem.model.add(objective >= lower)
    sections = sorted({s for g in groups for s in g})
    net = dict(zip(sections, x))
    for group, price in zip(groups, y):
        for s in group:
            net[s] -= price
    problem.deficits = []
    for slot in SLOT_IDS:
        rewards = sum(v*problem.live[s, slot] for s, v in net.items())
        covered = sum(v*problem.coverage[g, slot] for g, v in zip(groups, y))
        deficit = peak - rewards - covered
        problem.model.add(deficit >= 0)
        problem.deficits.append(deficit)
    problem.model.add(sum(problem.deficits) <= SCALE*(objective-compiled[0][0]+1)-1)
