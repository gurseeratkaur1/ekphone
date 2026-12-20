"""Generate local JSON Schemas and synthetic T1/T4 examples. No checker approval is fabricated."""

import json
from pathlib import Path
from uuid import UUID

from .access_demo import all_present
from .daily_demo import example
from .exchange import solve
from .fair_solver import DEMO_POLICY
from .subject_demo import demo_history
from .wire import CheckReport, SolveInput, SolveOutput, freeze_input, wire_dict

ROOT = Path(__file__).parent / "contracts_v1"


def schema(model):
    document = model.model_json_schema(by_alias=True, mode="validation")
    document["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    if model is SolveInput:
        document["properties"]["blocks"].update(minItems=10, maxItems=10)
        document["if"] = {"properties": {"policy": {"$ref": "#/$defs/BackendPolicy"}}}
        document["then"] = {"properties": {"budgetMs": {"maximum": 120000}}}
        defs = document["$defs"]
        defs["DailyCount"]["properties"]["outcomes"].update(minProperties=4, maxProperties=4)
        defs["HistoryDay"]["properties"]["children"]["additionalProperties"] = False
        defs["Phone"]["properties"]["blockedSlots"]["uniqueItems"] = True
    if model is SolveOutput:
        document["$defs"]["Allocation"]["properties"]["childIds"].update(minItems=1, uniqueItems=True)
        document["properties"]["stages"]["maxItems"] = 5
        document["if"] = {"properties": {"status": {"enum": ["OPTIMAL", "FEASIBLE"]}}}
        document["then"] = {"properties": {
            "stages": {"minItems": 5, "items": {"properties": {
                "solverStatus": {"enum": ["OPTIMAL", "FEASIBLE"]}, "optimum": {"type": "integer"}}}},
            "totals": {"type": "object"}, "failure": {"type": "null"}}}
        document["else"] = {"properties": {
            "placements": {"maxItems": 0}, "allocations": {"maxItems": 0},
            "outcomes": {"maxItems": 0}, "totals": {"type": "null"}, "failure": {"type": "object"}}}
    return document


def write(name, data):
    (ROOT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def main():
    ROOT.mkdir(exist_ok=True)
    for model in (SolveInput, SolveOutput, CheckReport):
        write(f"{model.__name__}.schema.json", schema(model))
    for i, (name, day, budget) in enumerate([
        ("all_present", all_present(), 15_000),
        ("absence", example(), 15_000),
        ("timeout", all_present(), 0),
    ], start=1):
        request = freeze_input(day, run_id=UUID(f"ab46fa17-d3cc-4ffa-9602-a0000000000{i}"),
                               history=demo_history(), policy=DEMO_POLICY, budget_ms=budget)
        result = solve(request)
        if result.status != ("TIMEOUT" if budget == 0 else "OPTIMAL"):
            raise RuntimeError(f"unexpected {name} result: {result.status}")
        write(f"{name}.input.json", wire_dict(request))
        write(f"{name}.output.json", wire_dict(result))
        print(name, result.status, result.digest())


if __name__ == "__main__":
    main()
