"""Check the pricing oracle, cutoff and search against independent counts."""

from itertools import combinations
from time import monotonic

import numpy as np

from scheduling_engine import pattern_bound as pb
from scheduling_engine.fair_bound import SCALE, _slot_scores


def test_repricing_signed_prices_multiple_blocks_and_prefixes():
    n = 7
    edges = [g for size in (2, 3) for g in combinations(range(n), size)]
    masks = np.arange(1 << n, dtype=np.int32)[::-1]
    patterns = pb._Patterns(n, edges, masks)
    x = [i*1203 - 3456 for i in range(n)]
    y = [i*593 - 17000 for i in range(len(edges))]
    expected = _slot_scores(n, edges, x, y, monotonic()+2)[masks]
    for length in (1, 13, len(masks)):
        np.testing.assert_array_equal(patterns.evaluate(x, y, length), expected[:length])


def test_filter_and_bound_against_all_three_section_calendars():
    # Up to permutations, two four-slot sets are identified by their overlap.
    groups = {(0, 1): 2, (0, 2): 1, (1, 2): 1, (0, 1, 2): 1}
    # Supporting slope 150 on every pair and zero for the triple (min 333).
    # A slot containing one or two sections has peak price 150.
    proof = (633, (150000,)*3, (150000,)*3 + (0,), 150000)
    deadline = monotonic()+5
    masks, deficits = pb._eligible_masks(3, list(groups), proof, 750, deadline)
    assert set(masks) == set(range(1, 7))
    assert all(deficits == 0)
    best = float("inf")
    for k in range(5):
        a, b = set(range(4)), set(range(4-k, 8-k))
        for row in combinations(range(10), 4):
            c = set(row)
            overlaps = (k, len(a & c), len(b & c))
            total = 12-len(a | b | c)
            # Exhaust every integral distribution satisfying the pair demands.
            triple = min(100*(i*i+j*j+h*h) + (100*total**2+1)//3
                         for i in range(5) for j in range(5) for h in [total-i-j]
                         if 0 <= h <= 4 and i+j >= k and i+h >= overlaps[1]
                         and j+h >= overlaps[2])
            score = triple + sum(w*(0, 150, 400, 950, 1600)[v]
                                 for w, v in zip((2, 1, 1), overlaps))
            best = min(best, score)
            if score < 750:
                assert all(sum(1 << i for i, s in enumerate((a, b, c)) if t in s)
                           in masks for t in range(10))
    assert best == 633
    assert pb.refine(groups, proof, 633, 750, deadline) == best
    assert pb.refine(groups, (0, (0,)*3, (0,)*4, 0), 0, 750, deadline) == best


def test_fractional_search_interruption_retains_parent(monkeypatch):
    groups = dict.fromkeys(combinations(range(6), 2), 1)
    # 24 appearances give at least 18 pair collisions, of which at least
    # three cost an extra 100. Ten slots below realize that lower bound.
    slots = ["012", "034", "135", "245", "05", "14", "23", "05", "14", "23"]
    assert all(sum(str(i) in s for s in slots) == 4 for i in range(6))
    assert sum((0, 150, 400, 950, 1600)[sum(str(i) in s and str(j) in s for s in slots)]
               for i, j in groups) == 3000
    proof = (2700, (300*SCALE,)*6, (150*SCALE,)*15, 450*SCALE)
    calls = []
    original = pb._branch

    def stop_after_split(*args):
        calls.append(1)
        return original(*args) if len(calls) == 1 else None

    monkeypatch.setattr(pb, "_branch", stop_after_split)
    assert pb.refine(groups, proof, 2700, 3300, monotonic()-1) == 2700
    assert pb.refine(groups, proof, 2700, 3300, monotonic()+5) == 3000
    assert len(calls) >= 2

