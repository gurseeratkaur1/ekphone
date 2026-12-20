"""Benchmark a backend request without writing any placements or personal data."""

import argparse
from collections import defaultdict
from copy import deepcopy
from importlib.metadata import version
import json
import logging
from pathlib import Path
import platform
from random import Random
from time import perf_counter
from uuid import UUID

from .checker import check
from .common import SLOT_IDS
from .exchange import check_and_prepare, solve
from .wire import SolveInput, input_digest, read_json, wire_dict


def full_request():
    """Reproduce the full synthetic school with a fixed set of busy times."""
    from backend.adapter import build_request
    from backend.domain import SOLVER_MAX_BUDGET_MS
    from fixtures import build

    school = build(dict(datasetId="benchmark", fixture="full", joinedOn="2026-12-01",
                        joinHost="meet.example.org"))
    rng = Random(11)
    phones = {h["householdId"]: rng.sample(SLOT_IDS, rng.randint(0, 4))
              for h in school["HOUSEHOLD"]}
    run = dict(runId=str(UUID(int=750)), date="2026-12-21")
    return build_request(run, school["SETTINGS"], school["CHILD"], school["TEACHER"],
                         school["LESSON"], phones, {}, [], SOLVER_MAX_BUDGET_MS)


def configure(source, workers, budget, control=False):
    request = deepcopy(source)
    if "workers" in request["policy"]:
        request["policy"]["workers"] = workers
    elif workers != 6:
        # An explicit worker override requires the extended policy format.
        request["policy"].update(workers=workers, maxSpanMinutes=480)
    request["budgetMs"] = budget
    if control:
        # Block multi-section phones while keeping the same lesson demand.
        groups = defaultdict(set)
        for pupil in request["pupils"]:
            groups[pupil["householdId"]].add(pupil["sectionId"])
        for phone in request["phones"]:
            if len(groups[phone["householdId"]]) > 1:
                phone.update(source="SUBMITTED", version=1, blockedSlots=list(SLOT_IDS))
    request["inputDigest"] = input_digest(request)
    return request


class _DiagnosticLog(logging.Handler):
    """Collect aggregate search evidence outside the publication contract."""

    def __init__(self):
        super().__init__()
        self.stages = {}
        self.conditional = {}

    def emit(self, record):
        if hasattr(record, "conditional_stage"):
            self.conditional[record.conditional_stage] = dict(
                candidate=record.incumbent, searchStatus=record.search_status,
                bound=record.objective_bound)
        if hasattr(record, "stage_name"):
            self.stages[record.stage_name] = dict(candidate=record.incumbent,
                                                  bound=record.objective_bound)


def measure(request, control=False):
    frozen = SolveInput.model_validate(request)
    log = logging.getLogger("scheduling_engine.fair_solver")
    old_level = log.level
    capture = _DiagnosticLog()
    log.addHandler(capture)
    log.setLevel(logging.INFO)
    try:
        start = perf_counter()
        output = solve(request)
        elapsed = round(1000 * (perf_counter() - start))
    finally:
        log.removeHandler(capture)
        log.setLevel(old_level)
    result = dict(case="blocked_multi_section_control" if control else "supplied_school",
                  workers=frozen.policy.workers, budgetMs=frozen.budget_ms, elapsedMs=elapsed,
                  status=output.status, provenOptimal=output.proven_optimal, stages=[wire_dict(stage) for stage in output.stages])
    gaps = {}
    for stage in output.stages:
        name = stage.name
        evidence = capture.conditional.get(name, capture.stages.get(name, {}))
        candidate, bound = evidence.get("candidate"), evidence.get("bound")
        gap = None
        if bound is not None and candidate is not None:
            gap = round(100*abs(candidate-bound)/max(1, abs(candidate)), 4)
        gaps[name] = dict(candidate=candidate, bound=bound, gapPercent=gap,
                          conditional=name in capture.conditional)
    result["stageGaps"] = gaps
    if capture.conditional:
        result["conditionalSearch"] = capture.conditional
    if "FAIRNESS" in capture.stages:
        result["fairnessSearch"] = capture.stages["FAIRNESS"]
    if output.status in ("OPTIMAL", "FEASIBLE"):
        start = perf_counter()
        report, row = check_and_prepare(frozen, output, check)
        result.update(checkAndPrepareMs=round(1000 * (perf_counter()-start)),
                      passed=report.passed, totals=wire_dict(report.recounted),
                      childrenChecked=len(row.children))
        # A forged but internally consistent score must fail the independent recount.
        corrupted = wire_dict(output)
        corrupted["totals"]["fairnessPenalty"] += 1
        corrupted["stages"][1]["optimum"] += 1
        if check(request, corrupted)["passed"]:
            raise RuntimeError("checker accepted an altered score")
        result["alteredScoreRejected"] = True
    else:
        if output.placements or output.allocations or output.outcomes or output.totals:
            raise RuntimeError("failure exposed a schedule")
        result.update(phase=output.failure.phase, assignmentsReturned=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("request", type=Path, nargs="?")
    source.add_argument("--full", action="store_true", help="benchmark the synthetic 750-pupil school")
    parser.add_argument("--run", type=int, nargs=2, metavar=("WORKERS", "MS"), action="append")
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--prepare", action="store_true",
                        help="time and reuse structural bounds before the measured solve calls")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    data = full_request() if args.full else read_json(args.request.read_bytes())
    frozen = SolveInput.model_validate(data)
    cases = args.run or [(frozen.policy.workers, frozen.budget_ms)]
    report = dict(python=platform.python_version(), platform=platform.system(),
                  ortools=version("ortools"), pydantic=version("pydantic"),
                  pupils=len(frozen.pupils), teachers=len(frozen.teachers),
                  phones=len(frozen.phones), required=len(frozen.required_pairs), runs=[])
    if args.prepare:
        from .precompute import prepare_school
        report["preparation"] = prepare_school(frozen)
        print(json.dumps(report["preparation"]), flush=True)
    jobs = [(w, b, False) for w, b in cases]
    if args.control:
        jobs.insert(0, (6, 60000, True))
    for workers, budget, control in jobs:
        row = measure(configure(data, workers, budget, control), control)
        print(json.dumps(row), flush=True)
        report["runs"].append(row)
        if args.save:
            args.save.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()

