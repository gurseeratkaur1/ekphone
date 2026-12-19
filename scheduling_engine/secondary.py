"""Certified secondary objectives on the household section relaxation."""

from collections import defaultdict
from itertools import combinations
from time import monotonic

import numpy as np
from ortools.sat.python import cp_model as cp

from .common import SLOT_IDS
from .pattern_bound import _Relaxation, SCALE

UNIT = 10**7


class _Secondary(_Relaxation):
    """Price missed lessons or displaced sections under a fairness ceiling.

    With misses fixed, each slot has its own reward for retaining original
    sections. Ignoring which teacher teaches a retained section is optimistic.
    """

    def __init__(self, patterns, costs, weights, limit, fairness, misses, originals):
        super().__init__(patterns, costs, 0)
        self.weights = weights
        self.limit = limit
        self.fairness = fairness
        self.misses = misses
        self.originals = originals
        m = self.m
        obj = m.Objective()
        offset = sum(w*r[0] for w, r in zip(weights, self.ranges))
        base = sum(t[r[0]] for t, r in zip(costs, self.ranges))
        self.cap = m.Constraint(-m.infinity(), fairness-base)
        # Pair penalties and triple imbalance corrections are multiples
        # of 50. A triple contributes 33 mod 50 iff its loss isn't a
        # multiple of three. Here 47 is the inverse of 33 modulo 50.
        triples = sum(w for w, g in zip(weights, patterns.edges) if len(g) == 3)
        self.residue = fairness * 47 % 50
        self.count_row = None
        if self.residue <= triples < self.residue + 50:
            delta = self.residue - triples  # triple loss starts at two
            self.count_row = m.Constraint(delta, delta)
        self.loss = None
        if originals:
            self.loss = m.Constraint(misses-offset, misses-offset)
        obj.SetOffset(0 if originals else offset)
        for t, w, seg in zip(costs, weights, self.segments):
            previous = None
            for k, v in seg.items():
                if len(t) == 9 and self.count_row is not None:
                    self.count_row.SetCoefficient(v, w*(int(k % 3 != 0)-int((k-1) % 3 != 0)))
                    if previous is not None:
                        m.Add(previous >= v)
                    previous = v
                self.cap.SetCoefficient(v, t[k]-t[k-1])
                obj.SetCoefficient(v, 0 if originals else w)
                if self.loss is not None:
                    self.loss.SetCoefficient(v, w)
        if originals:
            self.total.SetBounds(0, 0)
            self.slots = [m.Constraint(1, 1) for _ in originals]
            self.displaced = [np.bitwise_count(mask & ~patterns.masks[:limit]).astype(np.int64)
                              for mask in originals]
        else:
            self.slots = [self.total]
            self.displaced = [0]
        for slot in range(len(self.slots)):
            self.insert(slot, range(min(limit, 65 if originals else 320)))

    def insert(self, slot, indices):
        for j in indices:
            j = int(j)
            if (slot, j) in self.columns:
                continue
            mask = int(self.p.masks[j])
            v = self.m.NumVar(0, self.m.infinity(), "")
            self.columns[slot, j] = v
            self.slots[slot].SetCoefficient(v, 1)
            if self.originals:
                self.m.Objective().SetCoefficient(v, int(self.displaced[slot][j]))
            for i, row in enumerate(self.live):
                if mask >> i & 1:
                    row.SetCoefficient(v, 1)
            for bits, row in zip(self.p.bits, self.rows):
                k = (mask & bits).bit_count()-1
                if k > 0:
                    row.SetCoefficient(v, k)

    def bound(self, deadline):
        best = 0
        while self.solve(deadline):
            x = [round(v.dual_value()*UNIT) for v in self.live]
            y = [-round(v.dual_value()*UNIT) for v in self.rows]
            a = max(0, -round(self.cap.dual_value()*UNIT))
            b = -round(self.loss.dual_value()*UNIT) if self.loss is not None else UNIT
            c = -round(self.count_row.dual_value()*UNIT) if self.count_row is not None else 0
            # For every real solution a*(cost-F) <= 0. In the move search
            # b*(loss-L) = 0. Sum the supports and subtract every slot peak.
            raw = 4*sum(x) - a*self.fairness - (b*self.misses if self.originals else 0)
            raw -= c*self.residue
            for t, w, price, (lo, hi) in zip(self.costs, self.weights, y, self.ranges):
                raw += min(a*t[k] + (b*w-price)*k
                           + (c*w if len(t) == 9 and k % 3 else 0)
                           for k in range(lo, hi+1))
            scores = self.p.evaluate(x, y, self.limit)
            new = []
            for slot, (row, moved) in enumerate(zip(self.slots, self.displaced)):
                values = scores - UNIT*moved
                raw -= int(values.max()) * (1 if self.originals else len(SLOT_IDS))
                hot = np.flatnonzero(values > -row.dual_value()*UNIT + 10)
                if len(hot):
                    top = hot[np.argsort(-values[hot])[:8 if self.originals else 24]]
                    new.append((slot, top))
            best = max(best, -(-raw // UNIT))
            old = len(self.columns)
            for slot, indices in new:
                self.insert(slot, indices)
            if len(self.columns) == old:
                break
        return best


def _teacher_cuts(problem):
    """Bound individually retainable lessons by enumerating legal busy slots."""
    by_teacher = defaultdict(list)
    for t in problem.tasks:
        by_teacher[t.teacher_id].append(t)
    blocks = problem.day.blocks
    total = 0
    for tasks in by_teacher.values():
        possible = []
        for selected in combinations(range(len(blocks)), len(tasks)):
            if blocks[selected[-1]].reserved_end_minute - blocks[selected[0]].start_minute > 480:
                continue
            if any(c == a+2 and blocks[a].reserved_end_minute == blocks[b].start_minute
                   and blocks[b].reserved_end_minute == blocks[c].start_minute
                   for a, b, c in zip(selected, selected[1:], selected[2:])):
                continue
            possible.append({SLOT_IDS[j] for j in selected})
        original = {t.original_slot for t in tasks}
        keep = max(len(original & layout) for layout in possible)
        total += len(tasks)-keep
        problem.model.add(sum(problem.x[t.lesson_id, t.original_slot] for t in tasks) <= keep)
        for t in tasks:
            if not any(t.original_slot in layout for layout in possible):
                problem.model.add(problem.x[t.lesson_id, t.original_slot] == 0)
    return total


def _move_dp(problem, p, deficits, limit, budget, names):
    """Minimize displacement over all slot combinations within the deficit budget."""
    dp = {0: 0}
    originals = []
    for slot in SLOT_IDS:
        present = {t.section_id for t in problem.tasks if t.original_slot == slot}
        mask = sum(1 << i for i, name in enumerate(names) if name in present)
        originals.append(mask)
        displaced = np.bitwise_count(mask & ~p.masks[:limit])
        costs = np.full(len(names)+1, budget+1, dtype=np.int64)
        np.minimum.at(costs, displaced, deficits[:limit])
        # Even the best possible live set cannot preserve more lessons
        # from this slot than the number of original sections it retains.
        feasible = np.flatnonzero(costs <= budget)
        stays = [problem.x[t.lesson_id, slot] for t in problem.tasks
                 if t.original_slot == slot and t.section_id in names]
        if stays:
            problem.model.add(sum(stays) <= mask.bit_count() - int(feasible[0]))
        nxt = {}
        for j in feasible:
            for k, value in dp.items():
                v = value + int(costs[j])
                if v <= budget:
                    idx = k+int(j)
                    nxt[idx] = min(nxt.get(idx, budget+1), v)
        dp = nxt
        for i, name in enumerate(names):
            if mask >> i & 1 and not np.any(p.masks[:limit] & (1 << i)):
                problem.model.add(problem.live[name, slot] == 0)
    return min(dp), originals


def strengthen(problem, fairness, misses, deadline):
    """Use only complete scans. A missing or oversized universe is harmless."""
    moving = misses is not None
    lower = _teacher_cuts(problem) if moving else 0
    if not hasattr(problem, "patterns") or monotonic() + 0.6 >= deadline:
        return lower
    groups, proof, (p, deficits, costs, cutoff) = problem.patterns
    if fairness >= cutoff:
        # A weaker cold-start incumbent may need more patterns than the
        # fairness tree. Widen only the request-local secondary relaxation.
        from .pattern_bound import _eligible_masks, _Patterns
        if deadline - monotonic() < 3:
            return lower
        universe = _eligible_masks(p.n, p.edges, proof, fairness+1, deadline,
                                   max_masks=1500000)
        if universe is None or monotonic() + 1 >= deadline:
            return lower
        masks, deficits = universe
        p = _Patterns(p.n, p.edges, masks)
        problem.patterns = groups, proof, (p, deficits, costs, fairness+1)
    budget = (fairness+1-proof[0])*SCALE-1
    limit = int(np.searchsorted(deficits, budget, side="right"))
    if not limit:
        return lower
    originals = []
    if moving:
        names = sorted({s for g in groups for s in g})
        dp, originals = _move_dp(problem, p, deficits, limit, budget, names)
        lower = max(lower, dp)
    lp = _Secondary(p, costs, list(groups.values()), limit, fairness, misses, originals)
    return max(lower, lp.bound(deadline))


def improve_secondary(problem, witness, fairness, misses, workers, deadline):
    """Reuse the section model for subject and remap an incumbent for moves."""
    from .section_solver import _teacher_trial
    master, sections, columns, score = problem.section_master
    moving = misses is not None
    lower = strengthen(problem, fairness, misses, min(deadline, monotonic()+4))
    required = len(problem.day.required_pairs)
    if moving:
        # Optimize real slot order and teacher assignments for one calendar.
        # This is a primal hint only, never a bound on other calendars.
        chosen = sorted(sum(1 << i for i, name in enumerate(sections)
                            if witness.value(problem.live[name, slot])) for slot in SLOT_IDS)
    else:
        loss = required - master.access
        master.model.add(score == fairness)
        master.model.add(loss >= lower)
        master.model.add(loss <= required - witness.value(problem.access))
        master.model.minimize(loss)
        search = cp.CpSolver()
        search.parameters.num_search_workers = workers
        remaining = deadline - monotonic()
        if remaining < 0.5:
            return witness, lower
        search.parameters.max_time_in_seconds = remaining * 0.8
        result = search.solve(master.model)
        if result in (cp.OPTIMAL, cp.FEASIBLE, cp.UNKNOWN):
            lower = max(lower, int(search.best_objective_bound))
        if result not in (cp.OPTIMAL, cp.FEASIBLE) or (
                search.value(master.access) <= witness.value(problem.access)):
            return witness, lower
        chosen = [search.value(v) for v in columns]
    if monotonic() + 0.1 < deadline:
        status, trial, _ = _teacher_trial(problem, sections, chosen, workers, deadline,
                                          moves=moving)
        if status in (cp.OPTIMAL, cp.FEASIBLE):
            if not moving or trial.value(problem.moves) < witness.value(problem.moves):
                witness = trial
    return witness, lower


