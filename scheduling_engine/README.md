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

Every stage ends as either:

- **OPTIMAL**: the solver proved this is the best possible value.
- **FEASIBLE**: a valid timetable was found in time, but it isn't proven to be the best.

If the solver finds a complete timetable in time, it returns it, even if some stages are only FEASIBLE. The independent checker recounts everything, and a checked timetable can be published. If no complete timetable is found in time, the response is `TIMEOUT` or `INCOMPLETE` and contains no timetable.

- **Backend format:** the response status is `OPTIMAL` when all five stages are proven and `FEASIBLE` otherwise, the same as the extended format. The backend worker accepts both.
- **Extended format:** the status is `OPTIMAL` only when all five stages are proven, and `FEASIBLE` otherwise.

In both formats, `output.proven_optimal` and the stage statuses tell you exactly what was proven.

The time budget is shared by all five stages. You can send up to 120,000 ms. We recommend 60,000 ms with six workers.

## Run it

Use Python 3.11 or newer. These commands were tested with Python 3.13 on Windows. Run them from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r scheduling_engine/requirements-dev.txt
.\.venv\Scripts\python.exe -m scheduling_engine                 # small six-child demo
.\.venv\Scripts\python.exe -m scheduling_engine.exchange scheduling_engine/contracts_v1/all_present.input.json
.\.venv\Scripts\python.exe -m pytest -q scheduling_engine/tests
```

To time a big request and check its result:

```powershell
.\.venv\Scripts\python.exe -m scheduling_engine.school_benchmark benchmarks/school-750/SolveInput-750.json --run 6 60000
```

The [benchmarks folder](../benchmarks/README.md) has the 750-pupil results and the comparison with the backend branch.

## For the backend and checker teams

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
