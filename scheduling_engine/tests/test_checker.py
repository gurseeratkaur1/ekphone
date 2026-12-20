"""Trust boundary tests using the real checker and mutated camelCase records."""

from copy import deepcopy
from pathlib import Path
from uuid import UUID

import pytest
from jsonschema import Draft202012Validator

from scheduling_engine.access_demo import all_present
from scheduling_engine.checker import check
from scheduling_engine.daily import Duty, prepare_day
from scheduling_engine.exchange import check_and_prepare, solve
from scheduling_engine.fair_solver import DEMO_POLICY, Policy
from scheduling_engine.school import School
from scheduling_engine.wire import (CheckReport, SolveInput, SolveOutput, canonical_digest,
                                    freeze_input, input_digest, read_json, wire_dict)

ROOT = Path(__file__).parents[1]


def saved(name):
    return read_json((ROOT / "contracts_v1" / name).read_bytes())


@pytest.mark.parametrize("case", ["all_present", "absence"])
def test_real_checker_publication_and_digest(case, monkeypatch):
    request, output = (saved(f"{case}.{kind}.json") for kind in ("input", "output"))
    trusted = SolveInput.model_validate(request)
    report, history = check_and_prepare(trusted, SolveOutput.model_validate(output), check)
    assert report.passed and history.published_run_id == trusted.run_id
    assert wire_dict(report.recounted) == output["totals"]
    assert report.result_digest == canonical_digest(output)
    Draft202012Validator(saved("CheckReport.schema.json")).validate(wire_dict(report))
    output["stages"][0]["elapsedMs"] += 1
    before = deepcopy((request, output))
    for module, name in [("wire", "summarize"), ("fair_solver", "_recount"),
                         ("fair_solver", "access_floor"), ("specialist", "_validate")]:
        monkeypatch.setattr(f"scheduling_engine.{module}.{name}", lambda *a: pytest.fail(name))
    again = check(request, output)
    assert again["passed"] and again["resultDigest"] != report.result_digest
    assert (request, output) == before


@pytest.mark.parametrize("corrupt", [
    lambda d: d.update(runId=str(UUID(int=0))),
    lambda d: d.update(inputDigest="0"*64),
    lambda d: d.update(scoringRevision="other"),
    lambda d: d["placements"].pop(),
    lambda d: d["placements"][0].update(slotId=d["placements"][1]["slotId"]),
    lambda d: d["placements"][0].update(slotId=d["placements"][4]["slotId"]),
    lambda d: d["allocations"][0].update(lessonId="unknown"),
    lambda d: d["allocations"][0].update(childIds=["unknown"]),
    lambda d: d["allocations"].pop(),
    lambda d: d["outcomes"][0].update(lessonId="unknown"),
    lambda d: d["outcomes"].pop(),
    lambda d: d["stages"][0].update(solverStatus="FEASIBLE"),
    lambda d: d["stages"].reverse(),
    lambda d: d["totals"].update(minAccessible=1),
    lambda d: d["totals"].update(cancelledLessons=3),
    lambda d: (d["totals"].update(fairnessPenalty=1), d["stages"][1].update(optimum=1)),
    lambda d: (d["totals"].update(subjectPenalty=0), d["stages"][2].update(optimum=0)),
    lambda d: (d["totals"].update(movedLessons=0), d["stages"][4].update(optimum=0)),
    lambda d: (d["totals"].update(maxAccessible=24), d["stages"][0].update(optimum=24)),
])
def test_rejects_tampering(corrupt):
    output = saved("all_present.output.json")
    corrupt(output)
    report = check(saved("all_present.input.json"), output)
    assert report["violations"] and not report["passed"]
    assert CheckReport.model_validate(report).result_digest == canonical_digest(output)
    Draft202012Validator(saved("CheckReport.schema.json")).validate(report)


def test_cancelled_and_blocked_are_reconstructed():
    request = saved("absence.input.json")
    request["phones"][0]["blockedSlots"] = [b["slotId"] for b in request["blocks"]]
    request["inputDigest"] = input_digest(request)
    output = wire_dict(solve(request))
    assert check(request, output)["passed"]
    a = next(o for o in output["outcomes"] if o["outcome"] == "CANCELLED")
    b = next(o for o in output["outcomes"] if o["outcome"] == "BLOCKED")
    a["outcome"], b["outcome"] = b["outcome"], a["outcome"]
    assert not check(request, output)["passed"]


def test_bad_history_even_if_rehashed():
    request, output = saved("all_present.input.json"), saved("all_present.output.json")
    request["history"].reverse()
    request["inputDigest"] = output["inputDigest"] = input_digest(request)
    assert not check(request, output)["passed"]


def test_two_specialists_absence_unconfirmed_and_inclusive_span():
    raw = read_json((ROOT / "fixtures" / "school.json").read_bytes())
    raw["lessons"][4]["originalSlot"] = "S10"
    School.model_validate(raw)
    raw["teachers"].append(dict(raw["teachers"][0], teacherId="T5"))
    raw["lessons"][4]["teacherId"] = "T5"
    school = School.model_validate(raw)
    absent = Duty(teacherId="T5", subject="ENGLISH", officialMark="ABSENT",
                  scheduled=False, version=1)
    day = prepare_day(school, all_present().date, duties=[absent])
    assert {l.lesson_id for l in day.lessons if l.cancelled} == {"3B_eng"}
    assert all(t.scheduled for t in day.teachers if t.official_mark == "UNCONFIRMED")
    policy = Policy.model_validate(dict(wire_dict(DEMO_POLICY), workers=6, accessLossBps=100))
    req = freeze_input(day, run_id=UUID(int=45), history=(), policy=policy, budget_ms=60000)
    result = solve(req)
    assert result.status == "OPTIMAL" and result.totals.cancelled_lessons == 1
    assert check_and_prepare(req, result, check)[0].passed


@pytest.mark.parametrize("workers", range(1, 7))
def test_workers_free_day_and_large_budget(workers):
    policy = Policy.model_validate(dict(wire_dict(DEMO_POLICY), workers=workers))
    req = freeze_input(all_present(), run_id=UUID(int=workers), history=(),
                       policy=policy, budget_ms=15001)
    result = solve(req)
    assert check_and_prepare(req, result, check)[0].passed
    assert [s.optimum for s in result.stages] == [22, 333, 2, 22, 6]

