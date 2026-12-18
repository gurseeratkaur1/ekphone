# EkPhone T2 · Specialist scheduling engine

## Run the demo

Extract the ZIP and open PowerShell in the folder containing `scheduling_engine`. The examples use synthetic data and run locally. These commands were tested with Python 3.13.4 on Windows.

```powershell
python -m venv .\tmp\ekphone-t2-env
.\tmp\ekphone-t2-env\Scripts\python.exe -m pip install -r scheduling_engine/requirements-dev.txt
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine --daily
.\tmp\ekphone-t2-env\Scripts\python.exe -m pytest -q scheduling_engine/tests
```

The first demo should offer 22 out of 24 child-lessons. The second should offer 17 out of 18 after one teacher calls in absent and a household blocks two slots. An offer means a child could follow a lesson on the household phone. It does not measure actual attendance.

T1 and T4 can start with the [JSON examples and integration guide](contracts_v1/README.md) and [scoring rules](SCORING.md). T3 should use the backend's role-specific views. The ZIP contains the specialist model only. In the original development workspace, the earlier demo is available as `python -m scheduling_engine.legacy_demo` with instructions in `LEGACY.md`.

## December 18 update · Step 1 · School setup

The [new school records](fixtures/school.json) use one specialist each for English, Hindi, Maths and Environmental Studies. Each specialist teaches sections 1A, 3B and 5C. The six children need four lessons each, giving 24 child-lesson pairs across 12 school lessons when all teachers are present.

Run these commands from the project root after setting up the environment above.

```powershell
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.school
.\tmp\ekphone-t2-env\Scripts\python.exe -m pytest -q scheduling_engine/tests/test_school.py
```

The [school loader](school.py) validates the roster and starting timetable. It derives household membership from the children. H1 has three pupils in different sections, H2 has two in 3B and H3 has one in 5C. The names, join dates, IDs and starting slots are synthetic examples. The starting slots are reference times for counting moves. They impose no subject order.

## December 18 update · Step 2 · Attendance and phone availability

Run the [daily demo](daily_demo.py) or inspect its [saved inputs](fixtures/daily_inputs.json).

```powershell
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.daily_demo
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.daily_demo --json
.\tmp\ekphone-t2-env\Scripts\python.exe -m pytest -q scheduling_engine/tests/test_daily.py
```

The demo uses a simulated service clock. H1 blocks S03 and S08, H2 confirms all ten slots free, and H3 does not reply. H3 defaults to ten free slots with version zero. The Maths specialist is absent, so the school keeps all twelve lesson IDs but cancels three. Nine lessons and eighteen child-lesson pairs remain. The EVS teacher's mark stays unconfirmed and their lessons remain active.

The [daily module](daily.py) exposes two entry points.

- `prepare_day(school, day, phones, duties)` builds the immutable daily inputs from the latest validated records for a single school, copy, revision and date. Use `active_lessons` and `required_pairs` for active demand. Use `lessons` for the complete list, including cancelled records with a derived `reason` of `TEACHER_ABSENT`. A blocked phone never reduces required demand.
- `LocalDay` rehearses submissions in memory. Parents can replace blocked slots starting at 18:00 the previous day. Teachers can mark or correct attendance starting at midnight. Both windows end at 08:00 IST, when the generation window opens. Generation starts close at 09:00. The default clock uses the current time. Tests inject a timezone-aware clock.

T1 must authenticate callers, resolve assignments, scope reads, persist submissions and receipts and enforce the cutoff and run state atomically. The local example uses the assigned teacher or household as the identity for retries. The daily JSON omits identifying display names, link references and submission metadata. It is only the daily portion of the future solver input.

## December 18 update · Step 3 · Specialist scheduling and shared lessons

Run the [access demo](access_demo.py) from the project root. The first case has all teachers present and all phones free. The second uses Step 2's absence and phone blocks. Add `--json` to print the ACCESS result for either case.

```powershell
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.access_demo
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.access_demo --daily
.\tmp\ekphone-t2-env\Scripts\python.exe -m pytest -q scheduling_engine/tests/test_specialist.py
```

| Example output | Reference times | Best access | Why a perfect score is impossible |
|---|---:|---:|---|
| [All present](fixtures/access_all_present.json) | 16/24 | 22/24 | H1 needs 12 distinct lessons on one phone in 10 blocks. |
| [Daily example](fixtures/access_daily.json) | 13/18 | 17/18 | With Maths cancelled, H1 needs nine different lessons but has eight free blocks. |

The [specialist solver](specialist.py) places every active lesson once. It keeps teacher assignments fixed, prevents overlapping lessons for sections and teachers, and enforces the teacher workload limits. Each free household phone streams one eligible lesson whenever possible. Two siblings in the same lesson receive two offers from one phone session. The model uses lesson IDs, so matching subjects from different sections do not count as the same lesson.

Call `solve_access(day)` on the prepared daily inputs. The optional `fixed_reference=True` pins the sample times solely for the local comparison. In both modes, each enrolled child and lesson has one outcome. Cancelled lessons are outside the required count. A blocked phone causes a blocked outcome even if lessons overlap. A clash occurs only when a free phone was allocated to another lesson. The totals obey `required = accessible + blocked + clashLosses`.

The Step 3 result proves maximum access only, with one CP-SAT worker and seed 1. Its default local budget is 15 seconds. An `AccessFailure` returns no partial schedule. The example outputs show one optimum each. Ties, which children miss lessons, and the number of moves may change under Step 4's fairness and move objectives.

## December 18 update · Step 4 · Fairness and subject protection

The [five-stage solver](fair_solver.py) uses the specialist model and [per-subject history](subject_history.py). The [scoring rules](SCORING.md) define the exact calculations for independent checking. These are local results before backend integration or publication.

```powershell
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.subject_demo
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.subject_demo --daily
.\tmp\ekphone-t2-env\Scripts\python.exe -m pytest -q scheduling_engine/tests/test_fair_solver.py
```

Both demos compare the same day with and without [four previous synthetic publications](fixtures/subject_history.json). Use `--json` to print the result with history. The [demo policy](fixtures/specialist_policy.json) requires maximum access. Each later stage must preserve earlier optima except for the explicit access tolerance.

| Saved result | Offers | Step 3 moves | Step 4 moves |
|---|---:|---:|---:|
| [All teachers present](fixtures/fair_all_present.json) | 22/24 | 11 | 6 |
| [Maths absent, H1 blocks S03 and S08](fixtures/fair_daily.json) | 17/18 | 8 | 4 |

In the all-present example, Ananya, Kabir and Meera previously lost 3, 2 and 3 lessons to clashes. The saved result puts today's two clashes on Ananya's Hindi and Kabir's EVS. Neither pupil had a prior clash in that subject. Five-day totals become 4, 3 and 3. Other assignments may tie. Check the scores and constraints rather than requiring a particular tied schedule.

## December 18 update · Step 5 · Backend and checker handoff

Start with the [version 1 integration guide](contracts_v1/README.md). It describes the new specialist solver's JSON records, local examples, fingerprints and independent checker boundary. The [exchange module](exchange.py) runs in the same Python process as the backend or from the command line. It never writes to the database.

```powershell
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.exchange scheduling_engine/contracts_v1/all_present.input.json
.\tmp\ekphone-t2-env\Scripts\python.exe -m pytest -q scheduling_engine/tests/test_exchange.py
```

## December 18 update · Step 6 · Regression tests and local timings

The specialist suite contains 186 tests. The full development workspace also runs 93 earlier-model tests. The [new regression tests](tests/test_specialist_release.py) exercise all 16 combinations of four teachers present or absent through the JSON interface. They also check a day when every phone is blocked. All 12 school lessons must still be scheduled, and all 24 child-lesson offers are blocked.

To repeat the local benchmark, run this from the same folder.

```powershell
.\tmp\ekphone-t2-env\Scripts\python.exe -m scheduling_engine.specialist_benchmark
```

The [saved measurements](fixtures/specialist_timings.json) cover three fresh Python processes per demo. Each process makes one initial request and five more requests. The exchange includes JSON validation, five optimization stages and output serialization. The startup row includes the first exchange, so the table represents 36 requests in total.

| Local measurement | Samples | Median | Slowest |
|---|---:|---:|---:|
| Launch through first result | 6 | 2.448 s | 10.256 s |
| First exchange after loading | 6 | 0.212 s | 0.440 s |
| Later exchanges | 30 | 0.286 s | 1.794 s |

All 36 requests returned the expected optimal access and move counts. One fresh launch exceeded the five-second end-to-end target. T1 should reuse a loaded solver process where possible and time both startup and repeat requests on the deployed service. This small local benchmark excludes the backend, T4's independent checker, publication, network and browser. The solver's 15-second budget is a separate limit.
