"""Resume certified partitions of the household relaxation across solves."""

from concurrent.futures import ThreadPoolExecutor
from heapq import heappop, heappush
from itertools import count
from threading import local
from time import monotonic

import numpy as np

from .pattern_bound import (_Patterns, _Relaxation, _branch, _data, _eligible_masks,
                            _price_node, SCALE)

# A single immutable snapshot. Workers have private simplex instances.
_snapshot = None


def advance(groups, proof, initial, deadline, workers, *, prepare=False):
    global _snapshot
    key = tuple(groups.items()), proof
    saved = _snapshot
    n, edges, costs = _data(groups)
    if saved is None or saved[0] != key:
        cutoff = proof[0] + 1450
        if not prepare or initial >= cutoff or n > 25:
            return initial, None
        universe = _eligible_masks(n, edges, proof, cutoff, deadline)
        if universe is None or monotonic() >= deadline:
            return initial, None
        masks, deficits = universe
        if not len(masks):
            return cutoff, None
        p = _Patterns(n, edges, masks)
        leaves = ((initial, {}),)
    else:
        _, p, deficits, leaves, cutoff = saved
    seq = count()
    queue = []
    for bound, changes in leaves:
        heappush(queue, (max(initial, bound), next(seq), changes))
    state = local()

    def visit(node):
        parent, _, changes = node
        if monotonic() >= deadline:
            return [(parent, changes)], True
        target = min(cutoff, parent + 300)
        length = int(np.searchsorted(deficits, SCALE*(target-proof[0]), side="right"))
        if not length:
            return [(target, changes)], False
        if not hasattr(state, "lp") or len(state.lp.columns) > 1550:
            state.lp = _Relaxation(p, costs, 320)
        lp = state.lp
        lower, choices = _price_node(lp, changes, parent, length, target, deadline)
        if lower >= target:
            return [(lower, changes)], False
        split = _branch(lp, changes, choices, deadline)
        if split is None:
            return [(lower, changes)], True
        return [(lower, child) for child in split], False

    # Reinsert every unfinished node, even when a sibling hits the deadline.
    stopped = False
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while queue and not stopped and monotonic() < deadline - 0.12 and len(queue) < 50000:
            batch = [heappop(queue) for _ in range(min(workers, len(queue)))]
            for children, done in pool.map(visit, batch):
                stopped |= done
                for bound, changes in children:
                    if bound < cutoff:
                        heappush(queue, (bound, next(seq), changes))
    leaves = tuple((bound, changes) for bound, _, changes in queue)
    _snapshot = (key, p, deficits, leaves, cutoff)
    return (queue[0][0] if queue else cutoff), (p, deficits, costs, cutoff)

