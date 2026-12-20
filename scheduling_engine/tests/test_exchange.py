"""T1/T2/T4 integration boundary. The test double is not an independent checker."""

import hashlib
import json
from uuid import UUID

import pytest
from jsonschema import Draft202012Validator
from ortools.sat.python import cp_model as cp
from pydantic import ValidationError

from scheduling_engine.contract_examples import ROOT, schema
from scheduling_engine.exchange import EnvelopeError, check_and_prepare, checked_history, solve
from scheduling_engine.wire import (CheckReport, SolveInput, SolveOutput, input_digest, read_json,
                                    wire_dict)


def saved(name):
    return read_json((ROOT / name).read_bytes())


@pytest.fixture
def data():
    return saved("all_present.input.json")


@pytest.fixture
def pair(data):
    return SolveInput.model_validate(data), SolveOutput.model_validate(saved("all_present.output.json"))


def independent_digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf8")).hexdigest()


def checker_stub(request, output):
    # Only tests transport, equality and binding. No feasibility check or real approval.
    assert request["runId"] == output["runId"]
    return {"passed": True, "checkerRevision": "TEST_ONLY", "resultDigest": independent_digest(output),
            "recounted": output["totals"], "violations": [], "checkedAt": "2026-12-18T02:31:00.000Z"}


@pytest.mark.parametrize("model", [SolveInput, SolveOutput, CheckReport])
def test_generated_schemas_are_valid_and_current(model):
    document = saved(f"{model.__name__}.schema.json")
    Draft202012Validator.check_schema(document)
    assert document == schema(model)


@pytest.mark.parametrize("case,score", [("all_present", (22, 24, 6)), ("absence", (17, 18, 4)),
                                         ("timeout", None)])
def test_file_exchange_including_schema_and_fresh_solve(case, score):
    raw = (ROOT / f"{case}.input.json").read_bytes()
    data = read_json(raw)
    Draft202012Validator(saved("SolveInput.schema.json")).validate(data)
    assert data["inputDigest"] == independent_digest({
        k: v for k, v in data.items() if k not in ("runId", "inputDigest", "budgetMs")})
    for forbidden in ("displayName", "joinUrl", "joinRef", "actorId", "requestId", "occupation", "income"):
        assert forbidden not in raw.decode()
    result = solve(raw)
    validator = Draft202012Validator(saved("SolveOutput.schema.json"))
    for output in (saved(f"{case}.output.json"), wire_dict(result)):
        validator.validate(output)
        assert output == wire_dict(SolveOutput.model_validate(output))
        assert output["runId"] == data["runId"]
        assert output["inputDigest"] == data["inputDigest"]
        assert output["scoringRevision"] == data["policy"]["scoringRevision"]
        if score:
            t = output["totals"]
            assert output["status"] == "OPTIMAL" and output["failure"] is None
            assert (t["accessible"], t["required"], t["movedLessons"]) == score
            assert len(output["outcomes"]) == 24
            assert len(output["placements"]) == 12 - t["cancelledLessons"]
            assert len(output["stages"]) == 5
        else:
            assert output["status"] == "TIMEOUT" and output["failure"]["retryable"]
            # A stage may be listed as UNKNOWN, but it never carries a value.
            assert output["totals"] is None
            assert all(s["solverStatus"] == "UNKNOWN" and s["optimum"] is None
                       for s in output["stages"])
            assert output["allocations"] == output["placements"] == output["outcomes"] == []


def test_run_identity_and_budget_do_not_change_business_hash(data):
    assert input_digest({**data, "budgetMs": 0, "runId": str(UUID(int=900))}) == data["inputDigest"]
    for key, replacement in [("date", "2026-12-19"), ("revision", 2), ("history", []),
                             ("scope", {**data["scope"], "copyId": "other"}),
                             ("policy", {**data["policy"], "accessLossBps": 1})]:
        changed = {**data, key: replacement}
        assert input_digest(changed) != data["inputDigest"]
        output = solve(changed)
        assert output.status == "INVALID" and output.failure.violations[0].rule == "INPUT_DIGEST"
        assert output.totals is None and not output.outcomes


@pytest.mark.parametrize("path,bad", [
    (("teachers", 0, "officialMark"), "ABSENT"),
    (("phones", 0, "blockedSlots"), ["S02", "S02"]),
    (("phones", 0, "blockedSlots"), ["LUNCH"]),
    (("blocks", 5, "startMinute"), 765),
    (("policy", "scoringRevision"), "unsupported"),
    (("policy", "seed"), True),
    (("budgetMs",), -1),
    (("lessons", 0, "cancelled"), True),
    (("pupils", 0, "displayName"), "PRIVATE_NAME"),
    (("lessons", 0, "joinUrl"), "https://private.invalid/private-link"),
    (("history", 0, "children", "meera", "suggested"), 99),
    (("history", 0, "date"), "2026-12-18"),
])
def test_invalid_even_when_rehashed(data, path, bad):
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = bad
    data["inputDigest"] = input_digest(data)
    result = solve(data)
    assert result.status == "INVALID" and not result.failure.retryable
    assert not result.stages and not result.placements and not result.allocations and not result.outcomes
    assert "PRIVATE_NAME" not in result.model_dump_json()
    assert "private-link" not in result.model_dump_json()


@pytest.mark.parametrize("raw", [b"{", b'{"runId":"a","runId":"b"}', "[]", "{}", b"\xff",
                                  '{"schemaVersion":1,"runId":null}', '{"budgetMs":1.2}'])
def test_unrecoverable_identity_never_fabricates_a_run(raw):
    with pytest.raises(EnvelopeError):
        solve(raw)


def test_foreign_or_duplicate_ids_rejected(data):
    data["pupils"].reverse()
    data["inputDigest"] = input_digest(data)
    assert solve(data).status == "INVALID"
    data["pupils"].reverse()
    data["pupils"][1]["childId"] = data["pupils"][0]["childId"]
    data["inputDigest"] = input_digest(data)
    assert solve(data).status == "INVALID"


@pytest.mark.parametrize("status,expected", [(cp.FEASIBLE, "INCOMPLETE"), (cp.UNKNOWN, "INCOMPLETE"),
                                              (cp.INFEASIBLE, "INVALID"), (cp.MODEL_INVALID, "INVALID")])
def test_second_stage_failure_keeps_diagnostics_only(data, monkeypatch, status, expected):
    solve_cp = cp.CpSolver.solve
    calls = []
    def fail_second(self, model):
        calls.append(1)
        return solve_cp(self, model) if len(calls) == 1 else status
    monkeypatch.setattr(cp.CpSolver, "solve", fail_second)
    result = solve(data)
    assert result.status == expected and result.failure.phase == "FAIRNESS"
    assert [s.solver_status for s in result.stages] == ["OPTIMAL", status.name]
    assert result.stages[0].optimum == 22 and result.stages[1].optimum is None
    assert not result.placements and not result.allocations and not result.outcomes and result.totals is None
    Draft202012Validator(saved("SolveOutput.schema.json")).validate(wire_dict(result))


@pytest.mark.parametrize("budget", [60000, 1800000])
def test_verified_feasible_suffix_passes(data, monkeypatch, budget):
    from scheduling_engine.checker import check
    original = cp.CpSolver.solve
    calls = []

    def interrupt(self, model):
        calls.append(self.parameters.max_time_in_seconds)
        if len(calls) == 3:
            return cp.UNKNOWN  # Use the carried witness for RECOVER and MOVES.
        status = original(self, model)
        assert status == cp.OPTIMAL
        return cp.FEASIBLE if len(calls) == 2 else status

    monkeypatch.setattr(cp.CpSolver, "solve", interrupt)
    data["budgetMs"] = budget
    output = solve(data)
    assert len(calls) == 5 and max(calls) <= min(120, budget/1000) and calls[1] <= 15
    assert output.status == "FEASIBLE" and not output.proven_optimal
    assert [s.solver_status for s in output.stages] == ["OPTIMAL"] + ["FEASIBLE"]*4
    assert all(s.optimum is not None for s in output.stages)
    assert output.placements and output.allocations and output.totals is not None
    report, history = check_and_prepare(SolveInput.model_validate(data), output, check)
    assert report.passed and len(history.children) == len(data["pupils"])
    Draft202012Validator(saved("SolveOutput.schema.json")).validate(wire_dict(output))
    forged = wire_dict(output)
    forged["stages"][2]["optimum"] += 1
    assert not check(data, forged)["passed"]
    with pytest.raises(ValidationError):
        SolveOutput.model_validate(forged)


def test_short_request_remains_a_hard_cap(data, monkeypatch):
    original = cp.CpSolver.solve
    calls = []

    def interrupt(self, model):
        calls.append(self.parameters.max_time_in_seconds)
        status = original(self, model)
        return cp.FEASIBLE if len(calls) == 2 else status

    monkeypatch.setattr(cp.CpSolver, "solve", interrupt)
    data["budgetMs"] = 5000
    output = solve(data)
    assert len(calls) == 5 and max(calls) <= 5
    assert output.status == "FEASIBLE" and output.placements


def test_infeasible_returns_only_school_entity_ids(data, monkeypatch):
    monkeypatch.setattr(cp.CpSolver, "solve", lambda self, model: cp.INFEASIBLE)
    output = solve(data)
    assert output.status == "INFEASIBLE" and not output.placements
    violation = output.failure.violations[0]
    assert "T1" in violation.entity_ids and "1A_eng" in violation.entity_ids
    assert not set(violation.entity_ids) & {p["childId"] for p in data["pupils"]}


def test_checker_adapter_only_builds_today_counts(pair):
    request, output = pair
    report, row = check_and_prepare(request, output, checker_stub)
    Draft202012Validator(saved("CheckReport.schema.json")).validate(wire_dict(report))
    assert report.result_digest == output.digest()
    assert row.published_run_id == request.run_id and row.date == request.date
    assert sum(c.required for c in row.children.values()) == 24
    assert sum(c.suggested for c in row.children.values()) == 22
    assert len(request.history) == 4
    assert check_and_prepare(request, output, checker_stub)[1] == row


@pytest.mark.parametrize("field,bad", [
    ("passed", False), ("resultDigest", "0" * 64), ("recounted", None),
    ("violations", [{"rule": "MISMATCH", "entityIds": [], "slots": [], "actual": 3, "limit": 2}]),
])
def test_failed_or_stale_checker_report_cannot_create_history(pair, field, bad):
    request, output = pair
    def reject(req, result):
        return {**checker_stub(req, result), field: bad}
    with pytest.raises(ValueError):
        check_and_prepare(request, output, reject)


def test_checker_result_bound_to_full_output_and_run(pair):
    request, output = pair
    report, _ = check_and_prepare(request, output, checker_stub)
    changed = wire_dict(output)
    changed["stages"][0]["elapsedMs"] += 1
    with pytest.raises(ValueError, match="stale"):
        checked_history(request, SolveOutput.model_validate(changed), report)
    with pytest.raises(ValueError, match="run"):
        checked_history(request.model_copy(update={"run_id": UUID(int=23)}), output, report)
    with pytest.raises(ValueError, match="report"):
        checked_history(request, output, None)


def test_failed_run_cannot_reach_checker():
    request = SolveInput.model_validate(saved("timeout.input.json"))
    output = solve(request)
    with pytest.raises(ValueError, match="failed schedule"):
        check_and_prepare(request, output, lambda *_: pytest.fail("checker should not run"))


@pytest.mark.parametrize("field", ["totals", "failure", "stages", "placements", "outcomes", "allocations"])
def test_nullable_and_empty_fields_are_still_required(field):
    output = saved("timeout.output.json")
    del output[field]
    with pytest.raises(ValidationError):
        SolveOutput.model_validate(output)


def test_unproven_or_partial_result_rejected():
    output = saved("all_present.output.json")
    output["stages"][-1]["solverStatus"] = "FEASIBLE"
    with pytest.raises(ValidationError):
        SolveOutput.model_validate(output)
    failed = saved("timeout.output.json")
    failed["placements"] = output["placements"]
    with pytest.raises(ValidationError):
        SolveOutput.model_validate(failed)
