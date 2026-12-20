"""Independent specialist v1 recount. No optimization or solver scoring calls."""

from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from .daily import DailyInputs
from .school import SUBJECTS
from .wire import (BackendOutcome, BackendPolicy, Budget, Digest, HistoryDay, WirePolicy,
                   SolveOutput, canonical_digest,
                   input_digest, wire_dict)


class _Request(DailyInputs):
    # Use the shared field types without SolveInput's solver history summarizer.
    schema_version: Literal[1]
    run_id: UUID
    input_digest: Digest
    history: tuple[HistoryDay, ...]
    policy: WirePolicy
    budget_ms: Budget


class _Rejected(Exception):
    pass


def _require(condition, rule, *ids):
    if not condition:
        raise _Rejected(dict(rule=rule, entityIds=list(ids), slots=[], actual=None, limit=None))


def _validate_request(data):
    r = _Request.model_validate(data)
    _require(type(data["schemaVersion"]) is int and wire_dict(r) == data, "INPUT_FORMAT")
    _require(input_digest(data) == r.input_digest, "INPUT_DIGEST")
    if isinstance(r.policy, BackendPolicy):
        _require(0 < r.budget_ms <= 120_000, "BUDGET")
    for rows, key in ((r.lessons, "lesson_id"), (r.pupils, "child_id"),
                      (r.teachers, "teacher_id"), (r.phones, "household_id")):
        ids = [getattr(row, key) for row in rows]
        _require(ids == sorted(set(ids)), "INPUT_IDS")
    expected = [(f"S{i+1:02}", start, start+30, start+45)
                for i in range(10) for start in [540 + 45*i + 30*(i >= 5)]]
    _require([(s.slot_id, s.start_minute, s.live_end_minute, s.reserved_end_minute)
              for s in r.blocks] == expected, "BLOCK_GRID")
    sections = {t.section_id for t in r.lessons}
    pairs = Counter((t.section_id, t.subject) for t in r.lessons)
    _require(sections and all(pairs[s, sub] == 1 for s in sections for sub in SUBJECTS),
             "SECTION_SUBJECT")
    teachers = {t.teacher_id: t for t in r.teachers}
    for lesson in r.lessons:
        teacher = teachers.get(lesson.teacher_id)
        _require(teacher and teacher.subject == lesson.subject, "ASSIGNMENT", lesson.lesson_id)
        _require(lesson.cancelled == (teacher.official_mark == "ABSENT"),
                 "CANCELLATION", lesson.lesson_id)
    _require(all(p.section_id in sections and p.joined_on <= r.date for p in r.pupils),
             "ENROLLMENT")
    _require({p.household_id for p in r.pupils} == {h.household_id for h in r.phones},
             "PHONE_COVERAGE")
    return r


def _history(r):
    _require(len(r.history) <= 4, "HISTORY_LENGTH")
    prior = defaultdict(Counter)
    before = r.date
    for row in r.history:
        _require(row.date < before, "HISTORY_ORDER")
        before = row.date
        enrolled = {p.child_id: p.household_id for p in r.pupils if p.joined_on <= row.date}
        _require(enrolled == {c: v.household_id for c, v in row.children.items()},
                 "HISTORY_ENROLLMENT")
        for child, entry in row.children.items():
            prior[child].update(s for s, kind in entry.outcomes.items() if kind == "CLASH")
    return prior


def _timetable(r, out):
    active = {t.lesson_id: t for t in r.lessons if not t.cancelled}
    slots = {p.lesson_id: p.slot_id for p in out.placements}
    _require(len(slots) == len(out.placements) and slots.keys() == active.keys(), "PLACEMENTS")
    blocks = {b.slot_id: b for b in r.blocks}
    calendars = defaultdict(list)
    occupied = set()
    moved = 0
    for lid, slot in slots.items():
        t = active[lid]
        _require((t.section_id, slot) not in occupied, "SECTION_OVERLAP", t.section_id)
        occupied.add((t.section_id, slot))
        calendars[t.teacher_id].append(blocks[slot])
        moved += slot != t.original_slot
    for teacher, lessons in calendars.items():
        lessons.sort(key=lambda b: b.start_minute)
        _require(lessons[-1].reserved_end_minute - lessons[0].start_minute <= 480,
                 "TEACHER_SPAN", teacher)
        streak = 1
        for a, b in zip(lessons, lessons[1:]):
            _require(a.reserved_end_minute <= b.start_minute, "TEACHER_OVERLAP", teacher)
            streak = streak + 1 if a.reserved_end_minute == b.start_minute else 1
            _require(streak <= 2, "TEACHER_STREAK", teacher)
    return slots, moved


def _recount(r, out, prior, slots, moved):
    by_section = defaultdict(list)
    for t in r.lessons:
        by_section[t.section_id].append(t)
    blocked = {h.household_id: set(h.blocked_slots) for h in r.phones}
    demand = defaultdict(lambda: defaultdict(list))
    groups = defaultdict(Counter)
    for p in r.pupils:
        home = p.household_id
        for t in by_section[p.section_id]:
            if t.cancelled:
                continue
            lid = t.lesson_id
            groups[home][lid] += 1
            if slots[lid] not in blocked[home]:
                demand[home, slots[lid]][lid].append(p.child_id)
    choices = {}
    for a in out.allocations:
        key = a.household_id, a.slot_id
        _require(key in demand and key not in choices, "PHONE_SLOT", a.household_id)
        _require(tuple(demand[key].get(a.lesson_id, ())) == a.child_ids,
                 "PHONE_MEMBERS", a.household_id, a.lesson_id)
        choices[key] = a.lesson_id
    _require(choices.keys() == demand.keys(), "ALLOCATION_COVERAGE")
    outcomes = {(o.child_id, o.lesson_id): o for o in out.outcomes}
    _require(len(outcomes) == len(r.pupils) * len(SUBJECTS), "OUTCOME_COVERAGE")
    counts = Counter()
    fairness = subject = 0
    homes = defaultdict(Counter)
    for p in r.pupils:
        cid, home = p.child_id, p.household_id
        old = sum(prior[cid].values())
        missed = 0
        for t in by_section[p.section_id]:
            lid = t.lesson_id
            if t.cancelled:
                kind = "CANCELLED"
            elif slots[lid] in blocked[home]:
                kind = "BLOCKED"
            elif choices[home, slots[lid]] == lid:
                kind = "OFFERED"
            else:
                kind = "CLASH"
            row = outcomes.get((cid, lid))
            _require(row and row.outcome == kind, "OUTCOME", cid, lid)
            if not isinstance(row, BackendOutcome):
                if kind in ("CANCELLED", "BLOCKED"):
                    _require(row.reason_code is None, "REASON", cid, lid)
                shared = kind == "OFFERED" and groups[home][lid] > 1
                _require((row.reason_code == "SHARED_LESSON") == shared, "SHARED_LESSON", cid, lid)
            counts[kind] += 1
            if kind in ("CLASH", "BLOCKED"):
                missed += 1
                subject += 2 * prior[cid][t.subject] + 1
        fairness += 100 * missed * (2 * old + missed)
        homes[home].update(old=old, missed=missed, size=1)
    for h in homes.values():
        loss, n = h["missed"], h["size"]
        fairness += (100 * loss * (2*h["old"] + loss) + n//2) // n

    # A fixed timetable gives a feasible lower bound by choosing the largest
    # group on each slot. Free-phone capacity gives a placement-free ceiling.
    lower = sum(max(map(len, options.values())) for options in demand.values())
    upper = sum(sum(sorted(sizes.values(), reverse=True)[:10-len(blocked[h])])
                for h, sizes in groups.items())
    # Only a proven maximum must reach the lower bound. An unproven one is the best
    # access found, and SCORING.md forbids trading any of it away for fairness.
    maximum = out.stages[0].optimum
    proven = out.stages[0].solver_status == "OPTIMAL"
    _require((lower <= maximum or not proven) and maximum <= upper, "ACCESS_BOUND")
    required = sum(sum(sizes.values()) for sizes in groups.values())
    minimum = max(0, maximum - required * r.policy.access_loss_bps // 10000)
    _require((minimum if proven else maximum) <= counts["OFFERED"] <= maximum, "ACCESS_FLOOR")
    _require(required == counts["OFFERED"] + counts["BLOCKED"] + counts["CLASH"], "BALANCE")
    return dict(required=required, accessible=counts["OFFERED"], maxAccessible=maximum,
                minAccessible=minimum, blocked=counts["BLOCKED"], clashLosses=counts["CLASH"],
                cancelledLessons=len(r.lessons)-len(slots), movedLessons=moved,
                fairnessPenalty=fairness, subjectPenalty=subject)


def check(request: dict, output: dict) -> dict:
    """Check exact camelCase wire records. Never infer an optimality proof."""
    digest = canonical_digest(output)
    violations = []
    totals = None
    try:
        r = _validate_request(request)
        prior = _history(r)
        out = SolveOutput.model_validate(output)
        _require(wire_dict(out) == output, "OUTPUT_FORMAT")
        _require(out.run_id == r.run_id and out.input_digest == r.input_digest
                 and out.scoring_revision == r.policy.scoring_revision, "RUN_IDENTITY")
        _require(out.status in ("OPTIMAL", "FEASIBLE") and len(out.stages) == 5, "INCOMPLETE")
        compact = isinstance(r.policy, BackendPolicy)
        _require(all(isinstance(row, BackendOutcome) == compact for row in out.outcomes),
                 "OUTCOME_FORMAT")
        slots, moved = _timetable(r, out)
        totals = _recount(r, out, prior, slots, moved)
        for stage, (name, field) in zip(out.stages, (
                ("ACCESS", "maxAccessible"), ("FAIRNESS", "fairnessPenalty"),
                ("SUBJECT", "subjectPenalty"), ("RECOVER", "accessible"), ("MOVES", "movedLessons"))):
            _require(stage.name == name and stage.solver_status in ("OPTIMAL", "FEASIBLE")
                     and stage.optimum == totals[field], "STAGE_" + name)
        _require(totals == output["totals"], "TOTALS")
    except _Rejected as error:
        violations.append(error.args[0])
    except (ValueError, TypeError, KeyError):
        violations.append(dict(rule="INVALID_RECORD", entityIds=[], slots=[], actual=None, limit=None))
    return dict(passed=not violations, checkerRevision="independent_v1", resultDigest=digest,
                recounted=totals, violations=violations,
                checkedAt=datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"))

