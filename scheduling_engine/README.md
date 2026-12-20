# EkPhone scheduling engine

When smog moves school online, brothers and sisters often have to share one phone. If two of them have class at the same time, one misses out. This engine moves whole-section lessons to new times so that more children can join class on their family's phone.

It takes one school day as JSON (pupils, teachers, lessons, and the times each family's phone is free) and returns a new timetable, which phone shows which lesson, and an outcome for every child and lesson.

## How it decides

The solver works through five goals in order. Each goal keeps the results of the ones before it.

| Stage | Goal |
|---|---|
| ACCESS | Offer as many child-lessons as possible. |
| FAIRNESS | Spread missed lessons fairly, so the same child or family doesn't keep losing out. The school may give up a small amount of access for this (1% for the large school). |
| SUBJECT | Avoid making a child miss the same subject again. |
| RECOVER | Win back as much access as possible without hurting the two scores above. |
| MOVES | Move as few lessons as possible from their usual time. |

[SCORING.md](SCORING.md) gives the exact formulas.

## What the result means

A timetable is `OPTIMAL` if the solver proved all five stage values. A `FEASIBLE` timetable satisfies the constraints but has at least one unproven stage. The worker can publish either after independent validation. A failed solve has no timetable. Inspect `failure.phase` and `failure.code` for the reason.

All stages share one budget. The worker normally allows 60 seconds with six solver threads. It allows 15 seconds when there are no prior publications in the request, no absences and no blocked slots. Direct calls to `solve_fair` default to 60 seconds. The engine caps explicit budgets at 120 seconds. [Request formats](contracts_v1/README.md#two-request-formats) explain how validation handles larger values.

The search leaves 5% of the effective budget, capped at three seconds, for shutdown and recounting. Initial hints get at most a quarter of the budget or 15 seconds, whichever is shorter. For requests with at least 40 lessons before cancellations, the solver spends up to two seconds verifying the ACCESS assignment against the full model before optional calendar search. Later stages can keep a complete assignment when search runs out of time. The hard deadline and independent checker still apply.

The public [walkthrough generator](../showcase.py) uses one worker, seed 1 and two fixed synthetic history rows. Its regression test checks the exact JSON and the published sibling comparison. Live parallel runs can break ties differently.

## Run it

Use Python 3.11 or newer. Run these from the repository root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r scheduling_engine/requirements-dev.txt
.venv/bin/python -m scheduling_engine                 # small six-child demo
.venv/bin/python -m scheduling_engine.exchange scheduling_engine/contracts_v1/all_present.input.json
.venv/bin/python -m pytest -q scheduling_engine/tests
```

## Benchmark the solver

Run the six-pupil example first. The second command generates the full school in memory with 750 pupils, 453 phones, 20 teachers and 3,000 required child-lessons. Both use the compact backend format and run locally without AWS.

```sh
.venv/bin/python -m scheduling_engine.school_benchmark scheduling_engine/contracts_v1/backend_sample.input.json --run 6 60000
.venv/bin/python -m scheduling_engine.school_benchmark --full --run 6 60000
```

The full benchmark uses seed 11 to assign zero to four busy slots per phone, no teacher absences and no history. The inputs repeat, but solver timing and tied assignments can vary. Look for `passed: true`, `childrenChecked: 750` and `alteredScoreRejected: true` in the JSON. `elapsedMs` measures solving. `checkAndPrepareMs` measures validation. Neither includes DynamoDB or Lambda startup.

Repeat `--run WORKERS MS` to compare budgets in one process. Add `--save FILE` to write the aggregate report. Neither the local submission rehearsal in `daily_demo.py` nor the deployed app has a time window: inputs stay open until generation starts.

## Using the engine from the backend

- **Integration guide:** [contracts_v1/README.md](contracts_v1/README.md) covers the JSON formats, examples and the input digest.
- **Entry point:** call `exchange.solve(request)` to solve.
- **Checking:** call `exchange.check_and_prepare(request, output, checker.check)` before publishing. It runs the independent checker and builds the history row for that day.
- **Checker:** [checker.py](checker.py) rebuilds every outcome and total from the input and the timetable. It never calls the solver.
- **Samples:** [contracts_v1/backend_sample.input.json](contracts_v1/backend_sample.input.json) shows the school policy fields.

## Files

| File | What it does |
|---|---|
| `exchange.py`, `wire.py` | JSON in and out, input checks, status rules |
| `fair_solver.py` | Runs the five stages within one time budget |
| `specialist.py` | The main CP-SAT model: lessons, teachers, phones |
| `checker.py` | Independent recount used before publishing |
| `school.py`, `daily.py`, `subject_history.py` | Load and validate the school, the day and past results |
| `section_solver.py`, `fair_hint.py`, `free_day.py`, `secondary.py`, `frontier.py` | Speed-ups for large schools where every phone is free |
| `access_bounds.py`, `fair_bound.py`, `pattern_bound.py`, `slot_bound.py` | Lower and upper bounds, used to prove results are best |
| `precompute.py` | Optional cache to reuse work across requests in one process |
| `school_benchmark.py` | Times a request and checks the result |
| `access_demo.py`, `daily_demo.py`, `subject_demo.py`, `contract_examples.py` | Small demos and the saved JSON examples |

All school data in this folder is synthetic.
