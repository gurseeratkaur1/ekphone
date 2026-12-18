"""Benchmark the local version 1 JSON exchange. No deployment or checker required."""

import argparse
import json
import math
import platform
import statistics
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter


CASES = {"all_present": (22, 24, 6), "absence": (17, 18, 4)}


def measure(case, repeats):
    from .exchange import solve
    from .wire import STAGES, wire_dict

    raw = (Path(__file__).parent / "contracts_v1" / f"{case}.input.json").read_bytes()
    for _ in range(1 + repeats):
        start = perf_counter()
        result = solve(raw)
        payload = json.dumps(wire_dict(result), separators=(",", ":")).encode("utf8")
        elapsed = (perf_counter() - start) * 1000
        t = result.totals
        if result.status != "OPTIMAL" or (t.accessible, t.required, t.moved_lessons) != CASES[case]:
            raise RuntimeError(f"unexpected {case} benchmark outcome: {result.status}")
        if tuple(s.name for s in result.stages) != STAGES:
            raise RuntimeError("incomplete solver evidence")
        print(json.dumps({"exchangeMs": round(elapsed, 3), "outputBytes": len(payload),
                          "stagesMs": {s.name: s.elapsed_ms for s in result.stages}}), flush=True)


def summary(values):
    values = sorted(values)
    return dict(n=len(values), medianMs=round(statistics.median(values), 3),
                p95Ms=values[math.ceil(0.95 * len(values)) - 1], maxMs=values[-1])


def benchmark(processes=3, repeats=5):
    runs = []
    for _ in range(processes):
        for case in CASES:
            command = [sys.executable, "-B", "-m", "scheduling_engine.specialist_benchmark",
                       "--worker", case, "--repeats", str(repeats)]
            start = perf_counter()
            with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as worker:
                line = worker.stdout.readline()
                first_ms = round((perf_counter() - start) * 1000, 3)
                rest = worker.stdout.readlines()
                if worker.wait() != 0 or not line or len(rest) != repeats:
                    raise RuntimeError(f"benchmark worker failed for {case}")
            samples = [json.loads(row) for row in [line, *rest]]
            runs.append(dict(case=case, startupThroughFirstResultMs=first_ms, samples=samples))

    def aggregate(group):
        return {
            "startupThroughFirstResult": summary(r["startupThroughFirstResultMs"] for r in group),
            "firstExchange": summary(r["samples"][0]["exchangeMs"] for r in group),
            "warmExchange": summary(s["exchangeMs"] for r in group for s in r["samples"][1:]),
        }

    return {
        "scope": "Local JSON input validation, five-stage optimization and JSON serialization. "
                 "Excludes independent checking, backend, network and browser.",
        "environment": {"platform": platform.system(), "python": platform.python_version(),
                        "ortools": version("ortools"), "pydantic": version("pydantic")},
        "method": "Sequential fresh processes. First exchange follows imports and file read. "
                  "Startup includes process launch through first measurement receipt. "
                  "Remaining samples are warm. P95 uses nearest rank.",
        "combined": aggregate(runs),
        "byCase": {case: aggregate([r for r in runs if r["case"] == case]) for case in CASES},
        "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=CASES, help=argparse.SUPPRESS)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--processes", type=int, default=3, help="fresh processes per scenario")
    args = parser.parse_args()
    if min(args.repeats, args.processes) < 1:
        parser.error("processes and repeats must be positive")
    if args.worker:
        measure(args.worker, args.repeats)
    else:
        print(json.dumps(benchmark(args.processes, args.repeats), indent=2))


if __name__ == "__main__":
    main()
