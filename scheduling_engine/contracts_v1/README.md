# EkPhone specialist solver · Version 1

## Backend branch compatibility

The [backend adapter at b87bc266](https://github.com/gurseeratkaur1/ekphone/blob/b87bc266473b7b257b9c184f58dccad1a4e09dfa/backend/adapter.py) sends six policy fields. Use `policyId`, `version`, `accessLossBps`, `scoringRevision`, `seed` and `maxConsecutive` together. Keep `budgetMs` between 0 and 120000. The request digest covers the original policy. The exchange layer supplies six workers and the existing 480-minute span internally. The response contains only `childId`, `lessonId` and `outcome` per child decision. The checker and history preparation use the digest of that exact response.

The extended v1 format used by the saved examples includes both `workers` and `maxSpanMinutes` and returns `reasonCode` on each outcome. Providing only one extra policy field is invalid. Select the format before computing the input digest. Both formats can return a timetable whose stages are not all proven best. Read each stage's `solverStatus` to see which ones are proven.

### Differences outside the format change

Like the backend's bundled solver, this package accepts feasible stages and allows up to 120 seconds. It uses six workers and keeps the existing teacher rules. The backend fixture loader still has its own roster restrictions. The separate frontend branch expects different routes. No fixtures, solver objectives, optimization routines or deployment files were changed for this integration.


This is the internal Python and JSON exchange for the December 18 design, sections 6–8. Use it between T1's backend, T2's solver and T4's independent checker. Keep the full inputs, assignments and history private. T3 receives the authorized day view from the backend.

| Record | Producer | Consumer |
|---|---|---|
| [SolveInput](SolveInput.schema.json) | T1 freezes the day and policy | T2 and T4 receive identical records |
| [SolveOutput](SolveOutput.schema.json) | T2 returns one result | T1 checks the status and T4 independently checks the solution |
| [CheckReport](CheckReport.schema.json) | T4 computes the output digest and recounts the result | T1 verifies the report before committing the run |

The files use JSON Schema draft 2020-12. Use the Python validation and the independent checker for rules across fields, time slots, history and proofs. Every field in a record is required, even when its value is null. Reject duplicate keys when parsing.

## Reproduce the examples

Use the project root and the environment from the [engine README](../README.md). Replace the input filename in the command to exercise each case.

```powershell
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.exchange scheduling_engine/contracts_v1/all_present.input.json
```

| Case | Frozen input | Example output | Expected result |
|---|---|---|---|
| All present | [Request](all_present.input.json) | [Result](all_present.output.json) | 22/24 offers, 18 phone sessions, 6 moves |
| Maths absent, two H1 blocks | [Request](absence.input.json) | [Result](absence.output.json) | 17/18 offers, 3 cancellations, 4 moves |
| Zero time remaining | [Request](timeout.input.json) | [Result](timeout.output.json) | TIMEOUT with no placements, allocations, outcomes or totals |

The command reads a file or standard input. It prints a single JSON object on success (exit 0) or a structured solver failure (exit 1). Exit 2 means the request could not be read or lacked an unambiguous version, run UUID, digest or scoring revision. In that case T1 should record an invalid request against its own accepted run. Do not invent missing identifiers. Normal workloads should use the in-process interface.

## T1 · Freeze a request and solve

The following local example uses synthetic data. Replace those inputs with the authorized records for one school, copy, date and revision. Use the accepted run's UUID and remaining time, allowing for checking and publication. The backend passes the remaining optimization budget in milliseconds after reserving its 60 seconds for checking and publication. Send up to 120000 ms. The backend format rejects anything larger, and the solver never runs longer than 120 seconds. Smaller budgets are honored: a 15000 ms request finishes within 15 seconds. We recommend 60000 ms with six workers. In our tests that is enough for a 750-pupil school to return a checked timetable. The [synthetic backend example](backend_sample.input.json) shows the school policy with six workers and a 180,000 ms test budget. Recompute the input digest when changing workers or policy fields. Only the budget, run ID and digest itself are excluded.

```python
from uuid import uuid4
from scheduling_engine.access_demo import all_present
from scheduling_engine.exchange import solve
from scheduling_engine.fair_solver import DEMO_POLICY
from scheduling_engine.subject_demo import demo_history
from scheduling_engine.wire import freeze_input, wire_dict

request = freeze_input(all_present(), run_id=uuid4(), history=demo_history(),
                       policy=DEMO_POLICY, budget_ms=15_000)
output = solve(request)
response_json = wire_dict(output)
```

For an existing JSON request, pass its UTF-8 bytes to `solve`. Handle `EnvelopeError` for unreadable or unidentified requests. Use `wire_dict` for JSON-compatible camelCase dictionaries. A digest detects changes to the frozen data. Authentication and binding the fields to the accepted run remain T1's responsibility.

### Optional preparation in a long-lived worker

Call `scheduling_engine.precompute.prepare_school(request)` with a validated baseline request during worker initialization. It computes reusable bounds and returns preparation timings. On larger eligible schools it also spends up to 12 seconds by default refining parallel fairness branches. Pass `refinement_seconds=0` to skip this extra work. Only matching household groups and root prices can resume a saved partition. Daily solves must still receive their own complete, validated inputs. Preparation time is separate from `budgetMs` when run beforehand. For a single end-to-end deadline, skip explicit preparation or deduct its elapsed time. Reuse applies only to matching structures in the same process. The normal `solve(request)` call also works in a fresh worker.

## T4 · Independent checking

Pass the same request and complete output to the checker. The checker must independently validate placements, household selections, subject outcomes and cancellations. Recompute all totals, the access floor, the two scores and the five preserved optima using [SCORING.md](../SCORING.md). Check every stage's status. Different schedules can tie.

Canonical bytes are UTF-8 JSON, sorted recursively by object key, with no extra whitespace, BOM, trailing newline or ASCII escaping. Use only integer-valued numeric fields and preserve array order. Sort blocks by time, pupils and lessons by ID, phones by household ID, duties by teacher ID and history by descending date. Sort allocations by household then slot, their child IDs by ID, and outcomes by child then lesson. The stage order is ACCESS, FAIRNESS, SUBJECT, RECOVER, MOVES.

- Compute `inputDigest` using lowercase SHA-256 over the complete input except the three top-level fields `runId`, `inputDigest` and `budgetMs`. Keep earlier publication IDs inside history.
- Compute `resultDigest` over the complete output, including all stage timings and null fields. Hash the delivered result once. A rerun can have different timings and a different digest.
- For independent implementations, the all-present example's input digest is `2cc6779a8c14320296bb4f1075d4da794a6fa0814dbb2fd2abac278e55ccd2ca`. The timeout example has the same business inputs.

## T1 · Before the publication transaction

Supply T4's trusted Python function taking two dictionaries and returning a CheckReport dictionary. A report sent by a browser is never a valid source. The adapter passes copies and verifies the returned report against the actual output.

```python
from scheduling_engine.checker import check
from scheduling_engine.exchange import check_and_prepare

if output.status in ("OPTIMAL", "FEASIBLE"):
    report, history_row = check_and_prepare(request, output, check)
```

The checker verifies the claimed ACCESS optimum against the best allocation on the given placements and the phone capacity ceiling. It does not optimize the timetable. A trusted checker must return a passing report, matching complete output digest, matching recounted totals, no violations and a timestamp in UTC with milliseconds. A missing, mismatched or failing report blocks the history row. A checker exception must also stop publication. The returned row contains today's counts only. T1 owns the final time, scope, revision and run checks and the atomic publication with that row. This adapter performs no writes.

**What the statuses mean.** Each of the five stages is OPTIMAL (proven best) or FEASIBLE (valid, but not proven best). The `optimum` field always holds the value the timetable actually reaches. After the first FEASIBLE stage, all later stages are FEASIBLE too. In the extended format the whole response is OPTIMAL only when all five stages are proven, and FEASIBLE otherwise. The backend worker only understands OPTIMAL as success, so a backend-format response says OPTIMAL whenever it carries a complete timetable. Use `output.proven_optimal` or the stage statuses to tell the two cases apart. The checker accepts OPTIMAL and FEASIBLE stages and recounts every value. It rejects any other stage status.

FAIRNESS has its own limit of about 15 seconds inside the overall budget.

On INFEASIBLE, INCOMPLETE, TIMEOUT or INVALID, inspect `failure` and attempted `stages` internally. These carry no timetable, so there is nothing to publish. Infeasibility identifies the affected school assignments as a group without claiming a minimal cause. Limit coordinator diagnostics to safe fields. Do not log the request, placements, household choices or history.

## Local changes and tests

`python -m scheduling_engine.contract_examples` regenerates only this folder's schemas and six example JSON files. It reruns the solver, so elapsed times may change. Run `python -m pytest -q scheduling_engine/tests/test_exchange.py` after changing the exchange. The checker tests exercise the real adapter, independent recount and rejection of corrupted results.
