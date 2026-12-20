"""Placement-only maximum access. No household choices are fixed for later stages."""

from collections import Counter, defaultdict
from itertools import combinations
from math import exp
from random import Random
from time import monotonic

from .common import SLOT_IDS


def demand_groups(day):
    """Decompose the largest sibling credit into nested levels of unit credits.

    E.g. three siblings in A and one in B earn 1 for A or B plus 2 for A.
    At ACCESS each free slot independently selects its largest live group.
    This identity is valid even when that choice would be unfair later.
    """
    members = defaultdict(Counter)
    for pupil in day.pupils:
        members[pupil.household_id][pupil.section_id] += 1
    groups = Counter()
    for phone in day.phones:
        sizes = members[phone.household_id]
        previous = 0
        for size in sorted(set(sizes.values())):
            sections = tuple(sorted(s for s, n in sizes.items() if n >= size))
            groups[sections, phone.free_slots] += size - previous
            previous = size
    return groups


def capacity_bound(groups, loads):
    """Pack disjoint pairs of section demands into triangles for a safe bound.

    Three sections with four lessons each use 12 places in 10 slots.
    Summing pairwise overlaps counts at least the two excess places.
    A pair with multiplicity n can be charged at most n times.
    """
    upper = 0
    pairs = Counter()
    for (sections, free), weight in groups.items():
        upper += weight * min(len(free), sum(loads[s] for s in sections))
        if len(sections) == 2 and free == SLOT_IDS:
            pairs[sections] += weight
    neighbors = defaultdict(set)
    for a, b in pairs:
        neighbors[a].add(b)
    for a, b in sorted(pairs):
        for c in sorted(neighbors[a] & neighbors[b]):
            n = min(pairs[a, b], pairs[a, c], pairs[b, c])
            if n:
                upper -= n * max(0, loads[a] + loads[b] + loads[c] - len(SLOT_IDS))
                pairs[a, b] -= n
                pairs[a, c] -= n
                pairs[b, c] -= n
    return upper


def placement_access(problem, groups):
    model = problem.model
    loads = Counter(t.section_id for t in problem.tasks)
    sections = defaultdict(list)
    for t in problem.tasks:
        sections[t.section_id].append(t.lesson_id)
    live = {}
    for section, lessons in sections.items():
        for slot in SLOT_IDS:
            live[section, slot] = model.new_bool_var("")
            model.add(live[section, slot] == sum(problem.x[lid, slot] for lid in lessons))
    credits = []
    union = {}
    for (owners, free), weight in groups.items():
        active = tuple(s for s in owners if loads[s])
        if not active or not free:
            continue
        if len(active) == 1 and free == SLOT_IDS:
            credits.append(weight * loads[active[0]])
            continue
        covered = []
        for slot in free:
            if (active, slot) not in union:
                values = [live[s, slot] for s in active]
                if len(values) == 1:
                    used = values[0]
                else:
                    used = model.new_bool_var("")
                    model.add_max_equality(used, values)
                union[active, slot] = used
            covered.append(union[active, slot])
        credits.append(weight * sum(covered))
    problem.live = live
    problem.coverage = union
    total = model.new_int_var(0, capacity_bound(groups, loads), "placement_access")
    model.add(total == sum(credits))
    return total


def placement_hint(tasks, groups, until):
    """Search valid single-lesson moves using ten-bit calendars. Only a hint."""
    rng = Random(1)
    section = defaultdict(int)
    teacher = defaultdict(int)
    current = []
    for t in tasks:
        bit = 1 << SLOT_IDS.index(t.original_slot)
        if (section[t.section_id] | teacher[t.teacher_id]) & bit:
            return {}
        current.append(bit)
        section[t.section_id] |= bit
        teacher[t.teacher_id] |= bit

    # Each half-day has five slots. No three adjacent teaching reservations.
    def allowed(mask):
        return not (mask & (mask >> 1) & (mask >> 2) & 0b0011100111)

    if not all(map(allowed, teacher.values())):
        return {}
    affected = defaultdict(list)
    for (owners, free), weight in groups.items():
        if len(owners) == 1 and free == SLOT_IDS:
            continue
        mask = sum(1 << SLOT_IDS.index(s) for s in free)
        for owner in owners:
            others = tuple(s for s in owners if s != owner)
            affected[owner].append((mask, others, weight))
    best = current.copy()
    score = peak = 0
    for step in range(250_000):
        if step % 256 == 0 and monotonic() >= until:
            break
        i = rng.randrange(len(tasks))
        t = tasks[i]
        s, tid = t.section_id, t.teacher_id
        old = current[i]
        new = 1 << rng.randrange(10)
        if (section[s] | teacher[tid]) & new:
            continue
        busy = teacher[tid] ^ old ^ new
        if not allowed(busy):
            continue
        delta = 0
        for mask, others, weight in affected[s]:
            for other in others:
                mask &= ~section[other]
            delta += weight * (bool(mask & new) - bool(mask & old))
        temperature = 2.2 * (1 - (step % 50000) / 50000) + 0.03
        if delta < 0 and rng.random() >= exp(delta / temperature):
            continue
        teacher[tid] = busy
        current[i] = new
        section[s] ^= old ^ new
        score += delta
        if score > peak:
            peak = score
            best = current.copy()
    return {t.lesson_id: SLOT_IDS[b.bit_length() - 1] for t, b in zip(tasks, best)}

