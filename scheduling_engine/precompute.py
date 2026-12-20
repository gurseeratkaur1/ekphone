"""Optional in-process preparation for recurring school schedules.

Keep at most one entry per proof type. No request, pupil IDs, teacher marks
or timetable solutions are cached. Reuse is by exact structural equality.
"""

from collections import Counter, defaultdict
from time import monotonic

from .access_bounds import demand_groups
from .free_day import COSTS, eligible
from .slot_bound import layout, _prices

access_cache = {}
fairness_cache = {}


def prepare_school(request, *, refinement_seconds=12):
    """Prepare bounds outside the daily solve. Returns nonpersonal diagnostics.

    refinement_seconds budgets extra work on the independent fairness
    partitions. Zero leaves just the original price and split certificates.
    """
    from .fair_bound import compile_bound
    from .specialist import _validate, assignment_groups
    from .wire import SolveInput, wire_dict
    from .subject_history import summarize
    from .fair_hint import neighborhoods

    start = monotonic()
    data = wire_dict(request) if isinstance(request, SolveInput) else request
    day = SolveInput.model_validate(data)
    _validate(day)
    assignment_groups(sorted(day.active_lessons, key=lambda t: t.lesson_id))
    diagnostics = {}
    info = layout(day.active_lessons, demand_groups(day))
    if info:
        _, masks, counts = info
        price = _prices(masks, counts, monotonic()+30)
        access_cache.clear()
        access_cache[masks, counts] = price
        diagnostics["unavoidableLosses"] = price[0]
    if eligible(day, summarize(day, tuple(day.history))):
        homes = defaultdict(set)
        for p in day.pupils:
            homes[p.household_id].add(p.section_id)
        groups = Counter(tuple(sorted(s)) for s in homes.values() if len(s) > 1)
        neighborhoods()
        proof = compile_bound(groups, COSTS, monotonic()+40, split=True)
        if proof is not None:
            fairness_cache.clear()
            fairness_cache[tuple(groups.items())] = proof
            bound, split = proof
            diagnostics["baseFairnessBound"] = bound[0]
            if split:
                diagnostics["splitBounds"] = list(split[2:])
            diagnostics["fairnessBound"] = max(bound[0], min(split[2:]) if split else 0)
            if refinement_seconds > 0 and len(bound[1]) >= 15:
                from .frontier import advance
                refined, data = advance(groups, bound, diagnostics["fairnessBound"],
                                        monotonic()+refinement_seconds, day.policy.workers,
                                        prepare=True)
                if data is not None:
                    diagnostics["refinedFairnessBound"] = refined
    diagnostics["elapsedMs"] = round(1000*(monotonic()-start))
    return diagnostics

