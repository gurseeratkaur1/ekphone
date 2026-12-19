"""Compare our solver with the backend branch on the same 750-pupil requests.

You need a copy of the backend branch (commit b87bc266) somewhere on disk.
Set EKPHONE_BACKEND to that folder, then run from the repository root:

    python benchmarks/backend-comparison/compare.py build            # make free/busy inputs
    python benchmarks/backend-comparison/compare.py local free 60000 # run our solver
    python benchmarks/backend-comparison/compare.py backend busy 60000
    python benchmarks/backend-comparison/compare.py check            # run both checkers

Each solve writes a short summary to results/ and the full output to raw/.
"""
import json
import logging
import os
import platform
import random
import sys
import time
import uuid
from importlib.metadata import version
from pathlib import Path

from ortools.sat.python import cp_model as cp

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BACKEND = Path(os.environ.get("EKPHONE_BACKEND", "")).resolve()
COMMIT = "b87bc266473b7b257b9c184f58dccad1a4e09dfa"
RESULTS, RAW = HERE / "results", HERE / "raw"

if not (BACKEND / "backend").is_dir():
    sys.exit("Set EKPHONE_BACKEND to a checkout of the backend branch.")
mode = sys.argv[1]
# The backend branch has its own scheduling_engine. Put the one we test first.
sys.path.insert(0, str(BACKEND if mode == "backend" else REPO))
sys.path.append(str(BACKEND))

from backend import adapter, domain  # noqa: E402
from checker import check as backend_check  # noqa: E402
from scheduling_engine.exchange import solve  # noqa: E402
from scheduling_engine.wire import input_digest, wire_dict  # noqa: E402


def build():
    """Make the two requests from the backend's own 750-pupil roster."""
    import fixtures
    school = fixtures.build(dict(datasetId="D1", joinedOn="2026-12-01",
                                 joinHost="example.org", fixture="full"))
    for case in ("free", "busy"):
        rng = random.Random(42)
        # Busy: each phone blocks 0-4 random slots, like the backend demo.
        phones = {} if case == "free" else {
            h["householdId"]: sorted(rng.sample(domain.SLOTS, rng.randint(0, 4)))
            for h in school["HOUSEHOLD"]}
        request = adapter.build_request(
            dict(runId=str(uuid.uuid5(uuid.NAMESPACE_DNS, "benchmark750-" + case)), date="2026-12-21"),
            school["SETTINGS"], school["CHILD"], school["TEACHER"], school["LESSON"],
            phones, {}, [], 60000)
        (HERE / f"{case}.input.json").write_text(json.dumps(request, indent=2))
        print(case, len(request["pupils"]), "pupils,",
              sum(len(h["blockedSlots"]) for h in request["phones"]), "blocked slots")


def check_all():
    """Run our checker and the backend checker on every saved output."""
    from scheduling_engine.checker import check as local_check
    for raw_file in sorted(RAW.glob("*.output.json")):
        name = raw_file.name.split(".")[0]
        summary_file = RESULTS / f"{name}.json"
        summary = json.loads(summary_file.read_text())
        request = json.loads((HERE / f"{summary['case']}.input.json").read_text())
        request["budgetMs"] = summary["budgetMs"]
        output = json.loads(raw_file.read_text())
        assert request["inputDigest"] == output["inputDigest"] == input_digest(request)
        summary["checks"] = {}
        if output["status"] in ("OPTIMAL", "FEASIBLE"):
            for who, fn in (("ours", local_check), ("backend", backend_check)):
                start = time.perf_counter()
                report = fn(request, output)
                summary["checks"][who] = dict(
                    passed=report["passed"],
                    elapsedMs=round(1000 * (time.perf_counter() - start), 2),
                    rules=[v["rule"] for v in report["violations"]],
                    totalsMatch=report["recounted"] == output["totals"])
        print(name, summary["checks"] or "no timetable to check")
        summary_file.write_text(json.dumps(summary, indent=2) + "\n")


def run(case, budget_ms):
    """Solve one request and record each stage's value, bound and gap."""
    name = f"{case}-{mode}-{budget_ms // 1000}" + ("-6w" if mode == "backend" and os.cpu_count() == 6 else "")
    request = json.loads((HERE / f"{case}.input.json").read_text())
    request["budgetMs"] = budget_ms
    assert input_digest(request) == request["inputDigest"]
    evidence = {}
    if mode == "backend":
        # The backend does not log bounds, so read them from each CP-SAT call.
        original = cp.CpSolver.solve

        def track(self, *args, **kwargs):
            caller = sys._getframe(1)
            status = original(self, *args, **kwargs)
            if caller.f_code.co_name == "run" and status in (cp.OPTIMAL, cp.FEASIBLE):
                evidence[caller.f_locals["name"]] = dict(candidate=int(self.objective_value),
                                                        bound=int(self.best_objective_bound))
            return status
        cp.CpSolver.solve = track
    else:
        from scheduling_engine.school_benchmark import _DiagnosticLog
        capture = _DiagnosticLog()
        logging.getLogger("scheduling_engine.fair_solver").addHandler(capture)
        logging.basicConfig(level=logging.INFO)
    start = time.perf_counter()
    output = wire_dict(solve(request))
    elapsed = time.perf_counter() - start
    if mode == "local":
        evidence.update(capture.stages)
        evidence.update(capture.conditional)
    RAW.mkdir(exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    (RAW / f"{name}.output.json").write_text(json.dumps(output))
    summary = dict(case=case, solver=mode, backendCommit=COMMIT,
                   workers=os.cpu_count() if mode == "backend" else 6,
                   python=platform.python_version(), ortools=version("ortools"),
                   inputDigest=request["inputDigest"], budgetMs=budget_ms,
                   elapsedMs=round(elapsed * 1000, 2), status=output["status"],
                   failure=output["failure"], totals=output["totals"], stages=[])
    proven_so_far = True
    for stage in output["stages"]:
        e = evidence.get(stage["name"], {})
        value = e.get("candidate", stage["optimum"])
        bound = e.get("bound")
        if stage["solverStatus"] == "OPTIMAL" and proven_so_far:
            bound = value
        gap = (round(100 * abs(value - bound) / max(1, abs(value)), 4)
               if value is not None and bound is not None else None)
        # After an unproven stage, later stages only optimise around fixed earlier values.
        summary["stages"].append(dict(stage, candidate=value, bound=bound, gapPercent=gap,
                                      dependsOnUnprovenStage=not proven_so_far))
        proven_so_far &= stage["solverStatus"] == "OPTIMAL"
    summary["allFiveProven"] = len(summary["stages"]) == 5 and proven_so_far
    (RESULTS / f"{name}.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(name, summary["elapsedMs"], summary["status"], summary["allFiveProven"], summary["totals"])


if mode == "build":
    build()
elif mode == "check":
    check_all()
else:
    run(sys.argv[2], int(sys.argv[3]))
