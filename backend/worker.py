"""Asynchronous, single-owner solve, check and publish."""
import time
from uuid import uuid4

from . import adapter, results
from .domain import RESERVE_MS, SOLVER_MAX_BUDGET_MS, encode, instant, now, parse
from .store import STORAGE_ERRORS, PublicationUnknown, Store

FAILURES = {"TIMEOUT": "SOLVER_TIMEOUT", "INVALID": "INVALID_INPUT",
            "INFEASIBLE": "INFEASIBLE", "INCOMPLETE": "INCOMPLETE"}


def execute(store, run, worker, metrics):
    # expiresAt <= startedAt + 14 min always falls inside the 15-minute Lambda limit.
    deadline = parse(run["expiresAt"])

    def remaining():
        return (deadline - now()).total_seconds()

    def fail(reason):
        store.fail(run, worker, reason)
        return "EXPIRED" if now() >= deadline else reason

    failure = "INVALID_INPUT"
    try:
        dataset = run["datasetId"]
        school = store.config(dataset)
        phones, attendance = store.inputs(dataset, run["date"])
        start = time.monotonic()
        history = results.history(store, run, school)
        metrics["historyMs"] = int((time.monotonic() - start) * 1000)
        metrics["priorDays"] = len(history)

        from scheduling_engine.exchange import solve

        budget = min(SOLVER_MAX_BUDGET_MS, int(remaining() * 1000) - RESERVE_MS)
        if not history and not any(phones.values()) and "ABSENT" not in attendance.values():
            budget = min(budget, 15_000)
        if budget <= 0:
            return fail("SOLVER_TIMEOUT")
        request = adapter.build_request(run, school["SETTINGS"], school["CHILD"],
                                        school["TEACHER"], school["LESSON"],
                                        phones, attendance, history, budget)
        # Invalid envelopes (including EnvelopeError) fail the accepted attempt.
        output = solve(request)
        stages = output.model_dump(mode="json", by_alias=True, include={"stages"})["stages"]
        metrics["stageMs"] = {s["name"]: s["elapsedMs"] for s in stages}
        if output.status not in ("OPTIMAL", "FEASIBLE"):
            return fail(FAILURES.get(output.status, "INVALID_INPUT"))

        failure = "VALIDATION_FAILED"
        start = time.monotonic()
        try:
            adapter.validate(request, output)
        except Exception:
            return fail("VALIDATION_FAILED")
        finally:
            metrics["checkerMs"] = int((time.monotonic() - start) * 1000)
        placements, totals, rows = results.prepare(request, output)
        failure = "STAGING_FAILED"
        start = time.monotonic()
        metrics["households"] = len(rows)
        metrics["largestResultBytes"] = store.stage(run, rows, remaining)
        metrics["stagingMs"] = int((time.monotonic() - start) * 1000)
        if remaining() <= 0:
            return fail(failure)
        start = time.monotonic()
        published = store.publish(run, worker, placements, totals)
        metrics["publishMs"] = int((time.monotonic() - start) * 1000)
        return "PUBLISHED" if published else "EXPIRED"
    except PublicationUnknown:
        # A later GET resolves the outcome. Never undo a possibly committed publication.
        raise
    except STORAGE_ERRORS:
        return fail("STAGING_FAILED")
    except Exception:
        return fail(failure)


def runWorker(event, context):
    dataset, day, run_id = event.get("datasetId"), event.get("date"), event.get("runId")
    metrics = {"runId": run_id}
    try:
        store = Store()
        pointer = store.day(dataset, day)
        if not pointer or pointer["runId"] != run_id:
            return
        run = store.run(dataset, day, run_id)
        worker = str(uuid4())
        if run["state"] != "RUNNING" or instant(now()) >= run["expiresAt"]:
            return
        if not store.claim(run, worker):
            return
        metrics["status"] = execute(store, run, worker, metrics)
        print(encode(metrics))
    except Exception:
        # Never send exception details (potentially containing school data) to logs.
        raise RuntimeError("TEMPORARY_FAILURE") from None
