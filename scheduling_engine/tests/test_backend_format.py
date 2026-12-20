"""Backend b87bc266 and extended v1 records must each round-trip exactly."""
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from scheduling_engine.checker import check
from scheduling_engine.contract_examples import ROOT
from scheduling_engine.exchange import check_and_prepare, solve
from scheduling_engine.school_benchmark import configure
from scheduling_engine.wire import SolveInput, SolveOutput, input_digest, read_json, wire_dict


def backend_request(case="all_present"):
    data = read_json((ROOT / f"{case}.input.json").read_bytes())
    del data["policy"]["workers"], data["policy"]["maxSpanMinutes"]
    data["budgetMs"] = 120000
    data["inputDigest"] = input_digest(data)
    return data


@pytest.mark.parametrize("case", ["all_present", "absence"])
def test_backend_adapter_format(case):
    request = backend_request(case)
    unchanged = deepcopy(request)
    frozen = SolveInput.model_validate(request)
    assert wire_dict(frozen) == request == configure(request, 6, 120000)
    assert frozen.policy.internal().max_span_minutes == 480
    output = solve(frozen)
    raw = output.model_dump(mode="json", by_alias=True)
    assert request == unchanged
    assert raw["status"] == "OPTIMAL" and raw["inputDigest"] == request["inputDigest"]
    assert raw["outcomes"] and all(set(v) == {"childId", "lessonId", "outcome"}
                                   for v in raw["outcomes"])
    assert wire_dict(SolveOutput.model_validate(raw)) == raw
    for model, record in (("SolveInput", request), ("SolveOutput", raw)):
        spec = read_json((ROOT / f"{model}.schema.json").read_bytes())
        Draft202012Validator(spec).validate(record)
    report, history = check_and_prepare(frozen, output, check)
    assert report.passed and len(history.children) == len(request["pupils"])
    bad = deepcopy(raw)
    bad["stages"][1]["solverStatus"] = "FEASIBLE"
    assert not check(request, bad)["passed"]  # an unproven stage cannot claim OPTIMAL
    bad["status"] = "FEASIBLE"
    assert check(request, bad)["passed"]
    assert not SolveOutput.model_validate(bad).proven_optimal
    bad["stages"][1]["solverStatus"] = "UNKNOWN"
    assert not check(request, bad)["passed"]
    for row in raw["outcomes"]:
        row["reasonCode"] = None
    assert not check(request, raw)["passed"]


@pytest.mark.parametrize("extra", [{"workers": 6}, {"maxSpanMinutes": 480}, {"seed": True}])
def test_backend_rejects_partial_policy(extra):
    request = backend_request()
    request["policy"].update(extra)
    request["inputDigest"] = input_digest(request)
    assert solve(request).status == "INVALID"


def test_budget_and_digest_are_checked_before_conversion():
    request = backend_request()
    assert solve(dict(request, budgetMs=120001)).status == "INVALID"
    assert solve(dict(request, budgetMs=0)).status == "TIMEOUT"
    request["policy"]["accessLossBps"] = 123
    assert solve(request).failure.violations[0].rule == "INPUT_DIGEST"


def test_extended_outcomes_still_require_reason_field():
    request = read_json((ROOT / "all_present.input.json").read_bytes())
    raw = read_json((ROOT / "all_present.output.json").read_bytes())
    for row in raw["outcomes"]:
        del row["reasonCode"]
    assert not check(request, raw)["passed"]

