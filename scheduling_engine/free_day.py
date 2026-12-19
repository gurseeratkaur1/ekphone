"""Exact fairness compression for all-free days with no priority history."""

from collections import Counter, defaultdict
from itertools import combinations

from .common import SLOT_IDS


def eligible(day, prior):
    """One sibling group in a section, or up to three distinct sections."""
    if (any(p.lost for p in prior.values()) or any(t.cancelled for t in day.lessons)
            or any(h.blocked_slots for h in day.phones)):
        return False
    homes = defaultdict(Counter)
    for p in day.pupils:
        homes[p.household_id][p.section_id] += 1
    return all(len(v) == 1 or (len(v) <= 3 and max(v.values()) == 1) for v in homes.values())


def _balanced_cost(n, k):
    q, r = divmod(k, n)
    return 100*((n-r)*q*q + r*(q+1)**2) + (100*k*k + n//2)//n


COSTS = {n: tuple(_balanced_cost(n, k) for k in range(4*(n-1)+1)) for n in (2, 3)}


def _group_cost(model, loss, pair_losses):
    """Exact cost for two or three distinct sections.

    For three pupils, Hall's matching condition requires m_i+m_j >= overlap_ij
    for every pair, with sum(m)=loss. Any two pair overlaps sum to at most
    loss. Hence splitting losses evenly works by assigning the larger losses
    to the most overlapping pair, except at (loss, max overlap)=(3,3),(4,4).
    There the best splits are (2,1,0) and (2,2,0), each costing 200 extra.
    The last two supporting lines supply exactly these corrections.
    """
    costs = COSTS[3 if pair_losses else 2]
    lines = [v + (loss-k)*(costs[k+1]-v) for k, v in enumerate(costs[:-1])]
    for overlap in pair_losses:
        lines.extend((600 + 300*(loss-3) + 200*(overlap-2),
                      1133 + 400*(loss-4) + 200*(overlap-3)))
    result = model.new_int_var(0, costs[-1], "")
    model.add_max_equality(result, lines)
    return result


def penalties(problem, maximum, *, bound_until=0):
    """Calculate the optimal stream cost from the section calendars."""
    model = problem.model
    terms, misses = [], []
    overlaps, losses = {}, {}
    required = len(problem.day.required_pairs)
    groups = Counter(tuple(sorted(s)) for s in problem.home_sections.values() if len(s) > 1)
    for sections, count in groups.items():
        n = len(sections)
        loss = model.new_int_var(max(0, 4*n-10), 4*(n-1), "")
        model.add(loss == 4*n - sum(problem.coverage[sections, slot] for slot in SLOT_IDS))
        misses.append(count * loss)
        losses[sections] = loss
        if n == 2:
            overlaps[sections] = loss
    for sections, count in groups.items():
        if len(sections) == 2:
            terms.append(count * _group_cost(model, overlaps[sections], []))
            continue
        pair_losses = []
        for a, b in combinations(sections, 2):
            if (a, b) not in overlaps:
                both = []
                for slot in SLOT_IDS:
                    bit = model.new_bool_var("")
                    model.add_min_equality(bit, [problem.live[a, slot], problem.live[b, slot]])
                    both.append(bit)
                overlaps[a, b] = sum(both)
            pair_losses.append(overlaps[a, b])
        terms.append(count * _group_cost(model, losses[sections], pair_losses))
    model.add(sum(misses) == required - problem.access)
    triples = sum(count for group, count in groups.items() if len(group) == 3)
    model.add(sum(terms) >= 150*(required-maximum) + 33*triples)
    if bound_until:
        from .fair_bound import strengthen
        strengthen(problem, sum(terms), groups, COSTS, bound_until, losses)
    problem.balance_streams = True
    return sum(terms), required - problem.access


def balanced_streams(problem, slots):
    """Recover a minimum-square matching per home by a small dynamic program."""
    by_section = defaultdict(dict)
    for t in problem.tasks:
        by_section[t.section_id][slots[t.lesson_id]] = t.lesson_id
    for home, group in sorted(problem.home_sections.items()):
        sections = sorted(group)
        states = {(0,)*len(sections): ()}
        for slot in SLOT_IDS:
            choices = [(i, by_section[s][slot]) for i, s in enumerate(sections)
                       if slot in by_section[s]]
            if choices:
                updated = {}
                for credit, path in states.items():
                    for i, lid in choices:
                        key = list(credit)
                        key[i] += 1
                        updated[tuple(key)] = path + ((home, lid, slot),)
                states = updated
        best = min(states, key=lambda counts: sum((4-v)**2 for v in counts))
        yield from states[best]

