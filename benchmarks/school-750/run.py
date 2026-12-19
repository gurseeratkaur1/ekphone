"""Solve the 750-pupil stress test and check the result with both checkers.

Run from the repository root:

    python benchmarks/school-750/run.py

Set EKPHONE_BACKEND to a checkout of the backend branch to also run its checker.
Writes SolveOutput-750.json, CheckReport-750.json, BackendCheck-750.json and Benchmark.json.
"""
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from scheduling_engine.checker import check  # noqa: E402
from scheduling_engine.exchange import solve  # noqa: E402
from scheduling_engine.wire import wire_dict  # noqa: E402

request = json.loads((HERE / "SolveInput-750.json").read_text())
start = time.perf_counter()
output = solve(request)
elapsed = round(1000 * (time.perf_counter() - start))
raw = wire_dict(output)
(HERE / "SolveOutput-750.json").write_text(json.dumps(raw, indent=2) + "\n")

checkers = [("CheckReport-750.json", check)]
if os.environ.get("EKPHONE_BACKEND"):
    sys.path.append(str(Path(os.environ["EKPHONE_BACKEND"]).resolve()))
    from checker import check as backend_check
    checkers.append(("BackendCheck-750.json", backend_check))
passed = {}
for name, fn in checkers:
    report = fn(request, raw)
    passed[name] = report["passed"]
    (HERE / name).write_text(json.dumps(report, indent=2) + "\n")

summary = dict(budgetMs=request["budgetMs"], elapsedMs=elapsed, status=raw["status"],
               allFiveProven=output.proven_optimal, stages=raw["stages"],
               totals=raw["totals"], checksPassed=passed)
(HERE / "Benchmark.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary, indent=2))
