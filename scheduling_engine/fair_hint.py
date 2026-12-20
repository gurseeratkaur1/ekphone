"""Find a fair section calendar, then let CP-SAT assign the actual teachers."""

from collections import Counter
from itertools import combinations
from functools import lru_cache
from math import exp
from random import Random
from time import monotonic

from ortools.sat.python import cp_model as cp

from .common import SLOT_IDS
from .free_day import COSTS


@lru_cache(maxsize=1)
def neighborhoods():
    masks = [sum(1 << b for b in choice) for choice in combinations(range(10), 4)]
    neighbors = {m: [b for b in masks if (m^b).bit_count() == 2] for m in masks}
    return masks, neighbors


def _calendars(sections, groups, allowed, until):
    """Anneal one section at a time. Ignore teacher feasibility only in hints."""
    index = {s: i for i, s in enumerate(sections)}
    pairs = [[] for _ in sections]
    triples = [[] for _ in sections]
    for g, count in groups.items():
        ids = [index[s] for s in g]
        for i in ids:
            other = [j for j in ids if j != i]
            if len(other) == 1:
                pairs[i].append((other[0], count))
            elif len(other) == 2:
                triples[i].append((*other, count))
    masks, neighbors = neighborhoods()
    rng = Random(1)
    results = {}
    calendar = []

    def change_cost(i, old, new):
        # A one-slot exchange only affects the households touching section i.
        score = losses = 0
        for j, count in pairs[i]:
            y = calendar[j]
            if not (old ^ new) & y:
                continue
            before, after = (old & y).bit_count(), (new & y).bit_count()
            score += count*(COSTS[2][after] - COSTS[2][before])
            losses += count*(after-before)
        for j, h, count in triples[i]:
            a, b = calendar[j], calendar[h]
            union = a | b
            before = 12 - (old | union).bit_count()
            after = 12 - (new | union).bit_count()
            common = (a & b).bit_count()
            was_tight = before in (3, 4) and before in (
                common, (old & a).bit_count(), (old & b).bit_count())
            tight = after in (3, 4) and after in (
                common, (new & a).bit_count(), (new & b).bit_count())
            score += count*(COSTS[3][after] - COSTS[3][before] + 200*(tight-was_tight))
            losses += count*(after-before)
        return score, losses

    def total():
        # Count each group once for the initial state.
        score = losses = 0
        for g, count in groups.items():
            if len(g) <= 1:
                continue
            bits = [calendar[index[s]] for s in g]
            live = 0
            for b in bits:
                live |= b
            k = 4*len(g) - live.bit_count()
            extra = len(g) == 3 and k in (3, 4) and any(
                (a & b).bit_count() == k for a, b in combinations(bits, 2))
            score += count*(COSTS[len(g)][k] + 200*extra)
            losses += count*k
        return score, losses

    for restart in range(1500):
        if monotonic() >= until:
            break
        fresh = not results or restart % 3 == 0
        if fresh:
            calendar = [rng.choice(masks) for _ in sections]
        else:
            calendar = list(results[min(results)])
        score, losses = total()
        steps = 18000 if fresh else 9000
        best = float("inf")
        for step in range(steps):
            if step % 128 == 0 and monotonic() >= until:
                break
            i = rng.randrange(len(sections))
            new = rng.choice(neighbors[calendar[i]])
            delta, lost = change_cost(i, calendar[i], new)
            next_loss = losses + lost
            change = delta + 600*(max(0, next_loss-allowed) - max(0, losses-allowed))
            temp = (260 if fresh else 140)*(1-step/steps)**2 + 8
            if change > 0 and rng.random() >= exp(-change/temp):
                continue
            calendar[i] = new
            losses = next_loss
            score += delta
            if losses <= allowed and score < best:
                best = score
                results[score] = tuple(calendar)
    return [results[v] for v in sorted(results)[:16]]


def improve(problem, fairness, floor, workers, deadline):
    """Only a fully scheduled, checked witness can cap the exact objective."""
    start = monotonic()
    if deadline - start < 0.5:
        return
    groups = Counter(tuple(sorted(s)) for s in problem.home_sections.values() if len(s) > 1)
    sections = sorted({s for g in groups for s in g},
                      key=lambda s: (-sum(c for g, c in groups.items() if s in g), s))
    if len(sections) < 10:
        return
    allowed = len(problem.day.required_pairs) - floor
    candidates = _calendars(sections, groups, allowed, deadline-min(1.2, 0.30*(deadline-start)))
    rng = Random(1)
    order = list(SLOT_IDS)
    for masks in candidates:
        rng.shuffle(order)
        trial = problem.model.clone()
        trial.clear_hints()
        trial.clear_objective()
        for section, bits in zip(sections, masks):
            for i, slot in enumerate(order):
                trial.add(problem.live[section, slot] == (bits >> i & 1))
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        witness = cp.CpSolver()
        witness.parameters.max_time_in_seconds = min(0.35, remaining)
        witness.parameters.num_search_workers = workers
        if witness.solve(trial) in (cp.OPTIMAL, cp.FEASIBLE):
            problem.model.clear_hints()
            for i, v in enumerate(witness.response_proto.solution):
                problem.model.add_hint(problem.model.get_int_var_from_proto_index(i), v)
            problem.model.add(fairness <= witness.value(fairness))
            return witness

