# Specialist school scoring · squared_v1

The worker uses the `squared_v1` scoring rules. The local [policy](fixtures/specialist_policy.json) uses one worker, seed 1, two consecutive lessons maximum, an inclusive 480-minute teacher span and zero allowed access loss. There is no fixed access target. All five stages share one nonnegative budget in milliseconds. Choose 1 to 6 CP-SAT workers. The large school uses 100 basis points of access tolerance.

## What to count

Use one school and data copy. Take the four latest published school dates strictly before today, newest first. Skip calendar gaps. Skip a pupil's pre-enrollment dates without bringing in older rows. Each enrolled pupil has one outcome per subject per date. Count a shared stream once per participating child. Only successful publications enter history.

| Outcome | Required | Suggested | Available | Counts as a loss today | Adds priority on future days |
|---|---|---|---|---|---|
| OFFERED | 1 | 1 | 1 | No | No |
| CLASH | 1 | 0 | 1 | Yes | Yes |
| BLOCKED | 1 | 0 | 0 | Yes | No |
| CANCELLED | 0 | 0 | 0 | No | No |

Calculate each child's prior required, suggested and available counts separately. The prior clash count is available minus suggested. Blocked time reflects phone availability, so only actual clash losses carry forward. Both blocked and clash losses cost the same **today** to prevent the solver from improving either score by moving a missed lesson to a blocked time.

## Objective order

1. **ACCESS.** Maximize suggested child-lesson pairs. A free phone must select exactly one lesson when any eligible lesson is live. Everyone in that household enrolled in the selected lesson gets credit. A household with k free blocks can receive at most the sum of the k largest sibling group sizes across its distinct active lessons. Each lesson contributes its group size once. This is an upper bound. Actual capacity also depends on placements.
2. **FAIRNESS.** Compute the floor below. Minimize the sum of child and household penalties while respecting the floor. Then require equality to this minimum.
3. **SUBJECT.** Minimize repeated losses by pupil and subject. Lock that minimum too.
4. **RECOVER.** Maximize access subject to both exact scores and the floor. Lock this access count.
5. **MOVES.** Minimize active lessons whose slot differs from the reference slot. Count a lesson once regardless of enrollment. Never count cancelled lessons.

Each stage is either **OPTIMAL** (proven best) or **FEASIBLE** (a valid answer found in time, but not proven best). Once one stage is only FEASIBLE, every later stage is also marked FEASIBLE, because it was solved with that earlier value locked in. A FEASIBLE timetable can still be checked and published. If the solver finds no complete timetable in time, or the input is invalid, it returns no timetable. Timing fields can differ between runs.

Search reserves 5% of the budget up to three seconds for shutdown and recounting. A complete assignment carried into a later stage must satisfy all earlier locked values. If that stage ends without proving its optimum, report the achieved value as FEASIBLE. A partial assignment or an expired hard budget cannot produce a publishable plan.

If ACCESS itself is not proven, the solver keeps the best access it found and does not trade any of it away for fairness.

## Integer formulas for the checker

For maximum access A, today's required count N and permitted basis points b from 0 to 10000, use integer division.

```text
allowance = (N * b) // 10000
minimum_access = max(0, A - allowance)
```

For each child, let p be prior clashes and m be today's active required lessons minus suggestions. Use the incremental squared loss to penalize repeated losses more heavily. Subtracting the historical constant leaves the best assignment unchanged. The scale of 100 preserves precision for the household term.

```text
child_cost = 100 * ((p + m)^2 - p^2)
```

Here ^2 denotes squaring. For a household, let P and M be the sums of p and m for its enrolled pupils, and n the number of those pupils. Divide by n to keep the household term on the same scale as the sum of the individual costs. Round once per household, half up.

```text
home_cost = (100 * ((P + M)^2 - P^2) + n // 2) // n
fairnessPenalty = sum(child_cost) + sum(home_cost)
```

Skip empty households. A pupil with no history starts at p = 0. A pupil with no active lessons has m = 0. Fully blocked phones can incur today's losses even when no phone opportunity exists. Their blocked losses carry no priority into tomorrow. These formulas never divide by a pupil's available count.

For every pupil and subject let q be earlier clashes in that subject and u be 1 if today's subject was lost to CLASH or BLOCKED, otherwise 0. All four subjects have equal weight.

```text
subjectPenalty = sum((2 * q + 1) * u)
```

## Worked check for the all-present fixture

H1's three pupils start with 3, 2 and 3 prior clashes. In the saved optimum their new losses are 1, 1 and 0. The individual cost increases are 700, 500 and 0. The H1 household contributes 100 × (10² − 8²) / 3 = 1200. The other homes add zero. Total fairness penalty is 2400. Two first-time subject losses give a subject penalty of 2. The five stage optima are 22, 2400, 2, 22 and 6.
