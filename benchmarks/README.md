# Benchmarks

There are two tests, both on 750-pupil schools with synthetic data.

| Folder | What it shows |
|---|---|
| [school-750](school-750/README.md) | A stress test. We made the starting timetable deliberately bad for families who share a phone. The solver raises access from 80.73% to 97.13% (492 more lesson offers), and both checkers pass. |
| [backend-comparison](backend-comparison/README.md) | Our solver against the `backend` branch solver on the same requests. On the free day both reach the best possible timetable, but ours proves it in 20.6 s on 6 workers. On the busy day ours offers 109 more lessons (2,419 vs 2,310) and is fairer, but moves more lessons. All 9 timetables pass both checkers. |

All runs were done locally on Windows with Python 3.13.4 and OR-Tools 9.15. Times will differ on other machines.
