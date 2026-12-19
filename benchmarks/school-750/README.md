# 750-pupil stress test

Open [Demo.html](Demo.html) in a browser to see the timetable before and after. It works offline.

## What we changed in the dataset

We started from the backend branch's full 750-pupil roster ([commit b87bc266](https://github.com/gurseeratkaur1/ekphone/tree/b87bc266473b7b257b9c184f58dccad1a4e09dfa)). In every grade we swapped the starting lesson times between sections:

| Section | Now uses the original times of |
|---|---|
| A | A |
| B | C |
| C | E |
| D | B |
| E | D |

This puts more brothers and sisters in class at the same time, so the starting timetable is harder on families that share a phone. Teachers' days stay valid. Only the starting times (`originalSlot`) and the scenario IDs changed. Pupils, families, phones, teachers and lessons are the same.

This is a **deliberately difficult starting point**. The backend's unchanged timetable already reaches 2,914 offers. So the gain below shows what the solver can recover from a bad timetable. It isn't a gain over the backend's own timetable.

- [school-750.json](school-750.json): the changed school records, in the backend's format. Links are example.org placeholders.
- [SolveInput-750.json](SolveInput-750.json): the solver request for that school. Every phone is free, every teacher is present, there is no history, and the budget is 60 seconds.

## Result

| | Starting timetable | After the solver |
|---|---:|---:|
| Child-lessons offered (of 3,000) | 2,422 (80.73%) | **2,914 (97.13%)** |
| Missed | 578 | **86** |
| Families missing 4 lessons | 43 | 0 |
| Families missing 2 lessons | 203 | 43 |
| Families missing none | 207 | **410** |
| Fairness penalty (lower is better) | 129,919 | **14,319** |

The solver adds **492 lesson offers** by moving 50 of the 100 lessons.

The 86 remaining misses can't be avoided. 43 families have three children in different sections, and each of these families needs 12 lessons in 10 time slots.

Source: [Comparison.json](Comparison.json).

## Runs with the current solver

We used 6 workers and a 60-second budget, with no advance preparation. We ran it twice:

| Run | Time | Proven best | Values | Both checkers |
|---|---:|---|---|---|
| [Benchmark.json](Benchmark.json) | 52.4 s | all five | 2,914 · 14,319 · 86 · 2,914 · 50 | passed |
| [Repeat.json](Repeat.json) | 43.1 s | ACCESS only | 2,914 · 14,319 · 86 · 2,914 · 50 | passed |

Both runs found the same timetable quality. In the second run, the fairness proof ran out of its ~15-second time limit, so the later stages are marked FEASIBLE. 14,319 and 86 are still the best possible values, as explained above. Proving them takes the solver close to its time limit, so expect the "proven" label to vary between runs.

The saved timetable is [SolveOutput-750.json](SolveOutput-750.json), from the 52.4-second run, which is also the run shown in the demo. Its check reports are [CheckReport-750.json](CheckReport-750.json) (our checker) and [BackendCheck-750.json](BackendCheck-750.json) (the backend checker).

## Run it yourself

From the repository root:

```powershell
python benchmarks/school-750/run.py
```

To also run the backend checker, first set `EKPHONE_BACKEND` to a copy of the backend branch.
