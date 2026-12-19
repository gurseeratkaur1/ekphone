# Our solver vs the backend branch · 750 pupils

We gave our solver and the solver on the `backend` branch ([commit b87bc266](https://github.com/gurseeratkaur1/ekphone/tree/b87bc266473b7b257b9c184f58dccad1a4e09dfa)) exactly the same requests and checked every answer with both checkers.

## The school

The school comes from the backend branch's own full roster:

- 750 pupils in 25 sections
- 453 family phones
- 20 teachers and 100 lessons
- 3,000 child-lessons to offer
- no past results

We tested two days:

- **Free day** ([free.input.json](free.input.json)): every phone is free all day.
- **Busy day** ([busy.input.json](busy.input.json)): each phone is busy for 0 to 4 random time slots, 921 slots in total, like the backend demo (random seed 42).

All data is synthetic.

## Results

"Offers" means child-lessons a child can join on the family phone. Higher is better. For fairness, subject penalty and lessons moved, lower is better.

### Free day

| Solver | Workers | Budget | Time | All 5 proven best? | Offers | Fairness | Subject | Moved |
|---|---:|---:|---:|---|---:|---:|---:|---:|
| **Ours** | 6 | 60 s | **20.6 s** | **Yes** | 2,914 | 14,319 | 86 | 0 |
| Backend | 6 | 60 s | 50.4 s | No | 2,914 | 14,319 | 86 | 0 |
| Backend | 16 | 60 s | 39.6 s | No | 2,914 | 14,319 | 86 | 0 |
| Backend | 16 | 120 s | 73.0 s | Yes | 2,914 | 14,319 | 86 | 0 |

Both solvers reach the same timetable quality. These values are the best possible:

- 43 families have three children in different sections. Each of these families needs 12 lessons in 10 slots, so at least 86 missed lessons can't be avoided.
- Fairness can't go below 14,319.

Ours proves all five goals in about 20 seconds on 6 workers. The backend needs 16 workers and a 120-second budget to prove the same.

### Busy day

| Solver | Workers | Budget | Time | Proven best | Offers | Blocked | Clashes | Fairness | Subject | Moved |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|
| **Ours** | 6 | 60 s | 59.7 s | ACCESS | **2,419** | 504 | 77 | **177,926** | **581** | 92 |
| **Ours** | 6 | 120 s | 119.4 s | ACCESS | **2,419** | 505 | 76 | **174,926** | **581** | 80 |
| Backend | 6 | 60 s | 60.5 s | none | 2,310 | 618 | 72 | 220,242 | 690 | 2 |
| Backend | 16 | 60 s | 60.0 s | none | 2,308 | 621 | 71 | 222,192 | 692 | 0 |
| Backend | 16 | 120 s | 122.4 s | none | 2,310 | 618 | 72 | 220,242 | 690 | 2 |

On the busy day our solver gives children **109 more lessons**: 80.6% access against 77.0%. It proves that 2,419 is the most any timetable can offer. Fairness is about 19% better and the repeat-subject penalty is about 16% better. All of this comes on 6 workers, inside the 60-second budget.

The cost is moving more lessons: 92 or 80, against 2. Moving lessons is the last of the five goals, so the solver accepts more moves in exchange for more offers. Most of the extra offers come from moving lessons out of the times when a family's phone is busy.

Neither solver proves FAIRNESS, SUBJECT or MOVES best on the busy day. Both return a valid, checked timetable.

## Checks

We ran every returned timetable through both checkers: ours ([scheduling_engine/checker.py](../../scheduling_engine/checker.py)) and the backend's. **All 9 timetables passed both checkers**, and the recounted totals matched the reported totals. Each check took under 0.1 seconds. The per-run details are in [results/](results/).

## Things to know

- **Proven best vs found.** A stage marked OPTIMAL is proven best. FEASIBLE means valid but not proven best. Once one stage is FEASIBLE, later stages are solved with that value locked, so they are marked FEASIBLE too. [Stages.csv](Stages.csv) lists each stage's value, the best bound the solver knew, and the gap between them.
- **Weak bounds.** A gap of 100% against a bound of 0 only means the solver had a weak bound. It doesn't mean the answer is 100% wrong.
- **Matching workers.** To compare on 6 workers, the backend was run with Python's `-X cpu_count=6`, because it picks workers from the CPU count. The other backend runs used all 16 logical CPUs.
- **Overrun.** The backend's 120-second busy run took 122.4 seconds.
- **Access floor.** On the busy day the backend didn't prove its ACCESS value. It set its 1% access floor from its own 2,310, which is lower than the 2,419 we proved is possible. Measured against the proven 2,419, the 1% floor would be 2,389, and the backend timetables fall below it.
- **Repeats may vary.** These were single local runs on Windows, Python 3.13.4, OR-Tools 9.15, one fresh process per run, run one after another.
- **Earlier backend runs.** The backend runs were recorded earlier on the same machine. The backend code hasn't changed since, so they weren't repeated. Our runs and all checks are from the current code.

## Repeat the runs

Get a copy of the backend branch and point `EKPHONE_BACKEND` at it. Then run from the repository root:

```powershell
git worktree add ..\ekphone-backend b87bc266473b7b257b9c184f58dccad1a4e09dfa
$env:EKPHONE_BACKEND = "..\ekphone-backend"
python benchmarks/backend-comparison/compare.py build              # remake free/busy inputs
python benchmarks/backend-comparison/compare.py local busy 60000   # our solver
python benchmarks/backend-comparison/compare.py backend busy 60000 # backend solver
python benchmarks/backend-comparison/compare.py check              # both checkers on every output
```

Full outputs are in [raw/](raw/).
