"""In-process and JSON entry points for the December 18 T2 contract."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from pydantic import TypeAdapter

from .fair_solver import FairResult, StageFailure, access_floor, solve_fair
from .school import SchoolId
from .specialist import AccessFailure, _validate
from .subject_history import HistoryDay, counts_for_day, summarize
from .wire import (BackendOutcome, BackendPolicy, CheckReport, Digest, Failure, SolveInput, SolveOutput, Totals, Violation,
                   input_digest, read_json, wire_dict)


class EnvelopeError(ValueError):
    """The caller cannot safely associate this request with a run."""


def _identity(data: dict) -> dict:
    try:
        if type(data["schemaVersion"]) is not int or data["schemaVersion"] != 1:
            raise ValueError
        run_id = UUID(data["runId"])
        if str(run_id) != data["runId"]:
            raise ValueError
        digest = TypeAdapter(Digest).validate_python(data["inputDigest"])
        revision = TypeAdapter(SchoolId).validate_python(data["policy"]["scoringRevision"])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise EnvelopeError("INVALID: missing or invalid version 1 run identity") from None
    return dict(schemaVersion=1, runId=run_id, inputDigest=digest, scoringRevision=revision)


def _failed(identity, status, phase, rule, stages=(), ids=()):
    violation = Violation(rule=rule, entityIds=ids, slots=(), actual=None, limit=None)
    failure = Failure(code=status, phase=phase, retryable=status in ("TIMEOUT", "INCOMPLETE"),
                      violations=(violation,))
    return SolveOutput(**identity, status=status, stages=stages, totals=None, failure=failure,
                       placements=(), allocations=(), outcomes=())


def _explain(request, plan):
    """Only attribute a two-child decision when a local one-slot swap explains it."""
    prior = summarize(request, request.history)
    children = {p.child_id: p.household_id for p in request.pupils}
    subjects = {l.lesson_id: l.subject for l in request.lessons}
    slots = {p.lesson_id: p.slot_id for p in plan.placements}
    groups = defaultdict(list)
    missed = Counter()
    for row in plan.outcomes:
        if row.outcome in ("CLASH", "BLOCKED"):
            missed[row.child_id] += 1
        if row.outcome in ("CLASH", "OFFERED"):
            groups[children[row.child_id], slots[row.lesson_id]].append(row)
    reasons = {}
    for rows in groups.values():
        if len(rows) != 2 or {r.outcome for r in rows} != {"OFFERED", "CLASH"}:
            continue
        loser, winner = sorted(rows, key=lambda r: r.outcome)
        a, b = winner.child_id, loser.child_id
        # The alternative has the same phone use, lesson count and household loss.
        other_a, other_b = missed[a], missed[b] - 1
        gap = prior[a].lost + other_a - prior[b].lost - other_b
        reason = None
        if gap > 0 and other_a == other_b:
            reason = "PRIOR_CLASH"
        elif gap == 0:
            delta = (prior[a].clashes[subjects[winner.lesson_id]]
                     - prior[b].clashes[subjects[loser.lesson_id]])
            if delta >= 0:
                reason = "SUBJECT_HISTORY" if delta else "TIE"
        for row in rows:
            reasons[row.child_id, row.lesson_id] = reason
    return tuple(row.model_copy(update={"reason_code": reasons.get(
        (row.child_id, row.lesson_id), row.reason_code)}) for row in plan.outcomes)


def _success(identity, request: SolveInput, plan: FairResult):
    totals = Totals.model_validate({k: getattr(plan, k) for k in Totals.model_fields},
                                   by_name=True)
    if isinstance(request.policy, BackendPolicy):
        outcomes = tuple(BackendOutcome(childId=row.child_id, lessonId=row.lesson_id,
                                        outcome=row.outcome) for row in plan.outcomes)
    else:
        outcomes = _explain(request, plan)
    # The existing backend worker recognizes only OPTIMAL as success.
    proven = all(stage.solver_status == "OPTIMAL" for stage in plan.stages)
    status = "OPTIMAL" if proven or isinstance(request.policy, BackendPolicy) else "FEASIBLE"
    return SolveOutput(**identity, status=status, stages=plan.stages,
                       placements=plan.placements, allocations=plan.allocations,
                       outcomes=outcomes, totals=totals, failure=None)


def solve(request: SolveInput | dict | bytes | str) -> SolveOutput:
    """Return exactly one internal result. Never publish or return a partial timetable."""
    try:
        data = wire_dict(request) if isinstance(request, SolveInput) else request
        if not isinstance(data, dict):
            data = read_json(data)
    except (ValueError, TypeError, RecursionError):
        raise EnvelopeError("INVALID: expected one unambiguous JSON object") from None
    identity = _identity(data)
    try:
        if input_digest(data) != identity["inputDigest"]:
            return _failed(identity, "INVALID", "INPUT", "INPUT_DIGEST")
        frozen = SolveInput.model_validate(data)
        if wire_dict(frozen) != data:
            return _failed(identity, "INVALID", "INPUT", "NON_CANONICAL_FIELDS")
        _validate(frozen)
    except (ValueError, TypeError, AccessFailure):
        return _failed(identity, "INVALID", "INPUT", "INVALID_INPUT")
    try:
        policy = frozen.policy
        if isinstance(policy, BackendPolicy):
            policy = policy.internal()
        plan = solve_fair(frozen, history=frozen.history, policy=policy,
                          budget_ms=frozen.budget_ms)
        return _success(identity, frozen, plan)
    except StageFailure as exc:
        if exc.status == "INFEASIBLE":
            # This is the affected constraint set, not a claim of a minimal conflict.
            ids = sorted({t.lesson_id for t in frozen.active_lessons}
                         | {t.teacher_id for t in frozen.active_lessons}
                         | {t.section_id for t in frozen.active_lessons})
            rule = ("SECTION_TEACHER_LOAD" if isinstance(frozen.policy, BackendPolicy)
                    else "SECTION_TEACHER_LOAD_AND_SPAN")
            return _failed(identity, exc.status, exc.phase, rule, exc.stages, ids)
        return _failed(identity, exc.status, exc.phase, exc.status, exc.stages)


def checked_history(request: SolveInput, output: SolveOutput, report: CheckReport) -> HistoryDay:
    """Bind a trusted independent report to this exact run before preparing today's row."""
    if not isinstance(report, CheckReport):
        raise ValueError("independent report required")
    if (request.run_id != output.run_id or request.input_digest != output.input_digest
            or request.input_digest != input_digest(wire_dict(request))
            or request.policy.scoring_revision != output.scoring_revision):
        raise ValueError("run or frozen inputs do not match")
    if (output.status not in ("OPTIMAL", "FEASIBLE") or not report.passed or report.violations
            or report.result_digest != output.digest() or report.recounted != output.totals):
        raise ValueError("independent check missing, failed or stale")
    t = output.totals
    if (t.required != len(request.required_pairs)
            or t.min_accessible != access_floor(t.required, t.max_accessible, request.policy)):
        raise ValueError("request and checked totals disagree")
    children = counts_for_day(request, output.outcomes)
    if sum(row.suggested for row in children.values()) != t.accessible:
        raise ValueError("suggestions do not match checked total")
    return HistoryDay(date=request.date, publishedRunId=request.run_id, children=children)


def check_and_prepare(request: SolveInput, output: SolveOutput,
                      checker: Callable[[dict, dict], dict]) -> tuple[CheckReport, HistoryDay]:
    """T1 calls its trusted T4 implementation with copies of the exact JSON records."""
    if output.status not in ("OPTIMAL", "FEASIBLE"):
        raise ValueError("cannot check a failed schedule for publication")
    report = CheckReport.model_validate(checker(wire_dict(request), wire_dict(output)))
    return report, checked_history(request, output, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?", help="SolveInput file, or stdin if omitted")
    args = parser.parse_args()
    try:
        output = solve(args.input.read_bytes() if args.input else sys.stdin.buffer.read())
    except (EnvelopeError, OSError):
        print("INVALID: unreadable request or missing version 1 identity", file=sys.stderr)
        return 2
    print(json.dumps(wire_dict(output), indent=2))
    return 0 if output.status in ("OPTIMAL", "FEASIBLE") else 1


if __name__ == "__main__":
    sys.exit(main())
