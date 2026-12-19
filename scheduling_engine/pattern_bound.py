"""Integer-certified branch and price for ten-slot, all-free fairness.

The relaxation selects a multiset of ten section subsets. Each section must
appear exactly four times. For each household, its loss is the sum of the
excess live sections in those ten subsets.

The floating-point LP is only a price oracle. All pruning and reported lower
bounds use integer arithmetic over the full relevant subset universe.
"""

from heapq import heappop, heappush
from itertools import count
from time import monotonic

import numpy as np
from ortools.linear_solver import pywraplp

from .fair_bound import SCALE, _slot_scores
from .free_day import COSTS


def _data(groups):
    names = sorted({s for g in groups for s in g})
    index = {s: i for i, s in enumerate(names)}
    edges = [tuple(index[s] for s in g) for g in groups]
    costs = [tuple(w*c for c in COSTS[len(g)]) for g, w in groups.items()]
    return len(names), edges, costs


def _eligible_masks(n, edges, proof, cutoff, deadline, *, max_masks=450000):
    """Every schedule scoring below cutoff can use only these patterns.

    For any schedule the sum of nonnegative per-slot price deficits is at
    most SCALE*score minus the unrounded dual bound. A single deficit
    reaching SCALE*(cutoff-ceil(bound)) would therefore rule it out.
    """
    lower, x, y, peak = proof
    scores = _slot_scores(n, edges, x, y, deadline)
    if scores is None:
        return None
    # Integer scores strictly below cutoff are at most cutoff-1.
    threshold = peak - SCALE*(cutoff-lower)
    good = scores >= threshold
    if np.count_nonzero(good) > min(max_masks, 500000000 // max(1, len(edges))):
        return None
    masks = np.flatnonzero(good).astype(np.int32)
    deficits = peak - scores[masks].astype(np.int64)
    order = np.argsort(deficits, kind='stable')
    return masks[order], deficits[order]


class _Patterns:
    """Store columns as short binary feature codes for exact repricing."""

    def __init__(self, n, edges, masks):
        self.n = n
        self.masks = masks
        self.edges = edges
        self.bits = [sum(1 << i for i in g) for g in edges]
        # For triples the excess is 0, 1 or 2. Encode it with two bits:
        # at least two live, and all three live. Each has the same price.
        self.codes = []
        ids, codes = [], np.zeros(len(masks), dtype=np.uint16)

        def append(i, flag):
            nonlocal ids, codes
            codes |= flag.astype(np.uint16) << len(ids)
            ids.append(i)
            if len(ids) == 11:
                self.codes.append((ids, codes))
                ids, codes = [], np.zeros(len(masks), dtype=np.uint16)

        for i in range(n):
            append(i, (masks >> i) & 1)
        for j, edge in enumerate(edges):
            k = sum((masks >> i) & 1 for i in edge)
            append(n+j, k >= 2)
            if len(edge) == 3:
                append(n+j, k == 3)
        if ids:
            self.codes.append((ids, codes))

    def evaluate(self, x, y, length):
        coeff = x + [-v for v in y]
        if sum(abs(int(v)) for v in coeff) * 2 >= 2**62:
            raise OverflowError("slot prices outside safe integer range")
        values = np.zeros(length, dtype=np.int64)
        lookup = np.empty(2048, dtype=np.int64)
        lookup[0] = 0
        for ids, codes in self.codes:
            size = 1
            for i in ids:
                lookup[size:2*size] = lookup[:size] + coeff[i]
                size *= 2
            values += lookup[codes[:length]]
        return values


class _Relaxation:
    """Incrementally add columns and branch on integral overlap counts."""

    def __init__(self, patterns, costs, initial):
        self.p = patterns
        self.costs = costs
        self.m = m = pywraplp.Solver.CreateSolver("GLOP")
        m.SetSolverSpecificParametersAsString("use_dual_simplex:true use_preprocessing:false")
        self.total = m.Constraint(10, 10)
        self.live = [m.Constraint(4, 4) for _ in range(patterns.n)]
        self.rows, self.segments, self.ranges = [], [], []
        self.columns = {}
        self.changes = {}
        objective = m.Objective()
        objective.SetMinimization()
        for g, table in zip(patterns.edges, costs):
            lo, hi = max(0, 4*len(g)-10), len(table)-1
            self.ranges.append((lo, hi))
            row = m.Constraint(lo, lo)
            self.rows.append(row)
            segments = {}
            for k in range(lo+1, hi+1):
                v = m.NumVar(0, 1, "")
                row.SetCoefficient(v, -1)
                objective.SetCoefficient(v, table[k]-table[k-1])
                segments[k] = v
            self.segments.append(segments)
        # Slacks make a restricted LP usable before feasible columns arrive.
        # They affect the proposals only, never the certification below.
        for row in self.rows + self.live:
            for sign in (1, -1):
                v = m.NumVar(0, m.infinity(), "")
                row.SetCoefficient(v, sign)
                objective.SetCoefficient(v, 5000)
        objective.SetOffset(sum(t[r[0]] for t, r in zip(costs, self.ranges)))
        self.add(range(min(initial, len(patterns.masks))))

    def add(self, indices):
        for j in indices:
            j = int(j)
            if j in self.columns:
                continue
            mask = int(self.p.masks[j])
            v = self.m.NumVar(0, self.m.infinity(), "")
            self.columns[j] = v
            self.total.SetCoefficient(v, 1)
            for i, row in enumerate(self.live):
                if mask >> i & 1:
                    row.SetCoefficient(v, 1)
            for bits, row in zip(self.p.bits, self.rows):
                k = (mask & bits).bit_count()-1
                if k > 0:
                    row.SetCoefficient(v, k)

    def restrict(self, changes):
        for i in self.changes.keys() | changes.keys():
            lo, hi = changes.get(i, self.ranges[i])
            if (lo, hi) != self.changes.get(i, self.ranges[i]):
                for k, v in self.segments[i].items():
                    v.SetBounds(int(k <= lo), int(k <= hi))
        self.changes = changes

    def solve(self, deadline):
        remaining = deadline - monotonic()
        if remaining <= 0:
            return False
        self.m.SetTimeLimit(max(1, int(remaining*1000)))
        return self.m.Solve() == self.m.OPTIMAL

    def prices(self):
        return ([round(v.dual_value()*SCALE) for v in self.live],
                [-round(v.dual_value()*SCALE) for v in self.rows])

    def choices(self):
        candidates = []
        for i, seg in enumerate(self.segments):
            value = self.ranges[i][0] + sum(v.solution_value() for v in seg.values())
            lo, hi = self.changes.get(i, self.ranges[i])
            if lo <= int(value) < hi and abs(value-round(value)) > 1e-5:
                candidates.append((abs(value-round(value)), i, int(value)))
        return sorted(candidates, reverse=True)

    def certify(self, x, y, limit, cutoff):
        """Sum lower supports and the ten exact worst single-slot scores."""
        scores = self.p.evaluate(x, y, limit)
        intercept = 0
        for i, (t, price) in enumerate(zip(self.costs, y)):
            lo, hi = self.changes.get(i, self.ranges[i])
            intercept += min(SCALE*t[k] - price*k for k in range(lo, hi+1))
        bound = 4*sum(x) + intercept - 10*int(scores.max())
        return min(cutoff, -(-bound // SCALE)), scores


def _price_node(lp, changes, inherited, limit, cutoff, deadline):
    lp.restrict(changes)
    best = inherited
    choices = ()
    for _ in range(10):
        if not lp.solve(deadline):
            break
        x, y = lp.prices()
        lower, scores = lp.certify(x, y, limit, cutoff)
        if lower > best:
            best = lower
        if best == cutoff:
            break
        choices = lp.choices()
        # Unpriced columns are not grounds for pruning. Refit prices when
        # the exhaustive scan disagrees with the restricted LP.
        if lp.m.Objective().Value() <= lower+1:
            break
        hot = np.flatnonzero(scores > -lp.total.dual_value()*SCALE + 100)
        if not len(hot):
            break
        top = hot[np.argsort(-scores[hot])[:24]]
        old = len(lp.columns)
        lp.add(top)
        if len(lp.columns) == old:
            break
    return best, choices


def _children(lp, changes, i, k):
    lo, hi = changes.get(i, lp.ranges[i])
    return {**changes, i: (lo, k)}, {**changes, i: (k+1, hi)}


def _branch(lp, changes, choices, deadline, probes=2):
    best, children = None, None
    for _, i, k in choices[:probes]:
        trial = _children(lp, changes, i, k)
        values = []
        for branch in trial:
            lp.restrict(branch)
            if not lp.solve(deadline):
                return children
            values.append(lp.m.Objective().Value())
        ranking = min(values) + 0.15*max(values)
        if best is None or ranking > best:
            best, children = ranking, trial
    return children


def refine(groups, proof, initial, upper, deadline, *, debug=None):
    """Best-bound search. An interrupted partition retains its parent bound."""
    n, edges, costs = _data(groups)
    if n > 25 or upper <= initial or monotonic() >= deadline:
        return initial
    # Any sublevel strictly below this target is sufficient for a valid
    # certificate. Avoid unbounded memory when the incumbent is very weak.
    horizon = 800 if deadline - monotonic() < 15 else 1450
    cutoff = min(upper, proof[0] + horizon)
    if cutoff <= initial:
        return initial
    universe = _eligible_masks(n, edges, proof, cutoff, deadline)
    if universe is None or monotonic() >= deadline:
        return initial
    masks, root = universe
    if not len(masks):
        return cutoff
    p = _Patterns(n, edges, masks)
    lp = _Relaxation(p, costs, 320)
    # Price only the prefix needed to prove a modest improvement over
    # the weakest node. Every omitted pattern alone proves this target.
    seq = count()
    queue = [(initial, next(seq), {})]
    nodes = 0
    while queue and monotonic() < deadline:
        parent, _, changes = heappop(queue)
        target = min(cutoff, parent + 300)
        limit = int(np.searchsorted(root, SCALE*(target-proof[0]), side="right"))
        if limit == 0:
            return target
        # Limit simplex work as the pool grows. Dropping proposals is
        # safe because certification always scans the entire prefix.
        if len(lp.columns) > 1550:
            lp = _Relaxation(p, costs, 600)
        lower, choices = _price_node(lp, changes, parent, limit, target, deadline)
        if debug:
            debug(nodes, lower, len(lp.columns), parent, len(changes), choices)
        nodes += 1
        if lower >= cutoff:
            continue
        if lower == target:
            heappush(queue, (lower, next(seq), changes))
            continue
        children = _branch(lp, changes, choices, deadline)
        if not children:
            return min(lower, queue[0][0] if queue else cutoff)
        for child in children:
            heappush(queue, (lower, next(seq), child))
    return queue[0][0] if queue else cutoff

