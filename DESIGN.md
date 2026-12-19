# EkPhone backend implementation design

Hackathon MVP · 19 December 2026 · Asia/Kolkata

Build the backend for 1,000 students in 25 sections sharing 703 household phones. Publish one independently checked schedule for each school date. If there is no publication at 09:00 IST, serve the original timetable with absent teachers’ lessons cancelled.

**Implementation scope.** The backend owns the four HTTP routes, the asynchronous worker, DynamoDB storage, the solver adapter, publication and role-specific responses. The solver teammate supplies `scheduling_engine`. The checker teammate supplies `check(request, output)`. Use their interfaces as described here. Full-scale solving and end-to-end performance remain unverified. See [solver and checker dependencies](#solver-and-checker-dependencies) before integration.

## Architecture at a glance

One Python container image provides two Lambda handlers. The `api` handler accepts a run and returns HTTP 202 after handing it off. The app polls `GET /v1/days/{date}`. The `runWorker` handler loads the data, invokes the solver and checker in process, stages results and publishes. No separate queue or workflow engine is required.

### Implementation guide

1. [Permanent school data](#stage-1-permanent-school-data)
2. [Daily inputs](#stage-2-daily-inputs)
3. [Run creation and input locking](#stage-3-start-the-run-and-freeze-inputs)
4. [Solver request, constraints and scoring](#stage-4-build-the-solver-request-and-solve)
5. [Independent check](#stage-5-independent-check)
6. [Publication and role views](#stage-6-publish-and-derive-views)
7. [Fairness history](#stage-7-derive-fairness-history)

[API and worker](#api-and-run-worker) · [DynamoDB](#dynamodb-layout-and-access-patterns) · [Failures](#failure-handling) · [Household example](#household-example) · [Tests and runtime](#acceptance-tests-runtime-and-dependencies)

### School fixtures

| Benchmark property | Full-scale test | Small debug fixture |
| --- | --- | --- |
| Students | 1,000 | 6 |
| Sections | 25 × 40 | 3 |
| Households / phones | 703 | 3 |
| Subject lessons | 100 (all present) | 12 (all present) |
| Required child-lesson opportunities | 4,000 (all present) | 24 (all present) |
| Blocks / lunch | 10 / 12:45–13:15 | Same |
| Prior published school days | Up to 4 | Same |

The full fixture has 449 single-child households, 203 two-child households in different sections, eight two-child households in the same section and 43 three-child households in different sections. Together they account for `449 + 406 + 16 + 129 = 1,000` children. Five or six specialists per subject teach four or five sections each.

With all teachers present and every phone free, each three-child household needs 12 distinct lessons across ten slots. Those 43 households alone incur at least 86 clashes.

### Data flow

![Seven backend stages from roster setup through publication and fairness history, including the 09:00 fallback](diagrams/data-flow.png)

The five optimization objectives run inside stage 4. Stage 7 describes how a later run reconstructs its input history from earlier publications. No separate history job runs after publication.

### Entity relationships

![Twelve stored record types across the Account, Config, Days, Inputs and Runs key patterns](diagrams/entity-relationships.png)

Arrows point from the record holding a reference to the referenced record. A drawer is a group of items sharing a DynamoDB partition key. The [key layout](#dynamodb-layout-and-access-patterns) lists all 12 stored record types. Nested fields, request bodies, role views and checker reports do not create additional record types.

### AWS services and boundaries

| Service | Responsibility |
| --- | --- |
| Amazon Cognito | Sign-in and access tokens; account subject is trusted only after JWT validation. |
| Amazon API Gateway | HTTPS HTTP API; JWT issuer/client/scope validation before any request reaches Lambda. |
| AWS Lambda (Python container) | One image, two handlers. **api**: authorize, check windows, write inputs, start runs, build role views and the 09:00 fallback. **runWorker**: invoked asynchronously per run; builds the solver request, runs the solver and checker, saves results and publishes. |
| Amazon DynamoDB | One table, five drawers: accounts, fixed dataset, days, daily inputs, and one drawer per run (Run item plus Household Results). No secondary indexes. |
| Amazon ECR | Pinned container image: backend code, the `scheduling_engine` solver package with its pinned dependencies (ortools 9.15.6755, pydantic 2.14.4, tzdata), and the checker module. |

### Contract notation

- `ID` is a stable string of 1–64 ASCII letters, digits, underscores or hyphens. Use UUIDs for run IDs and worker invocation IDs.
- `Date` is the local school date in `YYYY-MM-DD` format. `Instant` is a UTC ISO-8601 timestamp with milliseconds and a trailing `Z`.
- `Int` is nonnegative unless stated otherwise. `Bool` and `Text` are booleans and strings. `[]` marks a list. A trailing `?` means the field is present with `null` when unavailable.
- JSON field names and enum values are case-sensitive. Resolve all IDs within the verified dataset. Carry the dataset in keys and the verified account without duplicating it in every nested object.

## Stage 1 Permanent school data

Generate the fixture once, validate its relationships and baseline timetable, then freeze it. Use a new dataset if enrollment or policy needs to change. Use `joinedOn` for planned enrollment dates within the fixture.

### Roster and settings

| Entity / record | Exact fields (name : type) | Meaning / relationship |
| --- | --- | --- |
| `Dataset` | `datasetId: ID; timeZone: Text; blocks: Block[]; policy: Policy` | Immutable per fixture. Asia/Kolkata. datasetId is chosen by us (DynamoDB does not generate IDs) and appears in every key, keeping each synthetic school separate. |
| `Account` | `subject: Text; datasetId: ID; role: PARENT \| TEACHER \| COORDINATOR; householdId: ID?; teacherId: ID?` | Maps verified Cognito subject to dataset and role. Parent exactly one household, teacher exactly one teacher, coordinator neither. |
| `Section` | `sectionId: ID; grade: Int; letter: Text` | Grades 1–5; A–E. sectionId such as 3B. 25 sections. |
| `Household` | `householdId: ID` | Exactly one shared phone; no separate phone record. 703 households in the full fixture. |
| `Child` | `childId: ID; displayName: Text; householdId: ID; sectionId: ID; joinedOn: Date` | Siblings = same householdId; classmates = same sectionId. Active if joinedOn ≤ date. |
| `Teacher` | `teacherId: ID; displayName: Text; subject: Subject` | One subject; assigned sections derived from Lesson. |
| `Lesson` | `lessonId: ID; sectionId: ID; teacherId: ID; subject: Subject; originalSlot: Slot; joinUrl: Text` | Unique section/subject; teacher subject matches; stable lessonId after moving. joinUrl is HTTPS on a permitted host, returned only after the role check and **never copied into solver input**. |
| `Block` | `slotId: Slot; startMinute: Int; endMinute: Int` | Minutes since local midnight. endMinute is the end of the full 45-minute block (30 live + 15 rest). Live end = startMinute + 30. S01–S10 only. |
| `Policy` | `maxConsecutive: Int; accessLossBps: Int` | maxConsecutive = 2: a teacher may teach at most 2 blocks in a row. accessLossBps = 100: the fairness stages may give up at most this share of today's required child-lessons, in basis points (100 = 1%), below the maximum access. Both are passed to the solver in every request, so solver and checker use the same values. |

The subject values are `ENGLISH`, `HINDI`, `MATHS` and `ENVIRONMENTAL_STUDIES`. Validate roster IDs, teacher subjects and exactly one lesson per section and subject. Store `Block` and `Policy` inside `Dataset`.

### Field mappings

| Source fields | Destination fields | Mapping / rule |
| --- | --- | --- |
| Cognito JWT subject | Account.subject → datasetId, role, householdId or teacherId | Verify issuer/client/access-token use and API scope; ownership always derived on the backend. |
| Child.householdId / sectionId | Household→children; Section→children | Group the roster; never store sibling lists or membership. |
| Lesson.sectionId / teacherId | Section→lessons; Teacher→sections | Derive on demand. |
| Lesson.originalSlot | Dataset.blocks[slotId] | Usual time of the lesson; base for moved-lesson counts and the 09:00 fallback. |
| Lesson.joinUrl | Role responses only | Added to a response after authorizing the exact lesson and role; excluded from solver input and logs. |
| Dataset.datasetId + school date | Day key | During setup, create a Day with runId = null for every scheduled school date. Skip holidays and non-school days. Create only missing rows so setup cannot reset a lock. |

### School calendar

Create the permitted `Day` rows during setup. All four routes look up the requested date in the account’s dataset. Return 400 for a malformed date and 404 `NOT_FOUND` for a valid date without a row. Requests never create calendar entries.

For any date, select children with `joinedOn ≤ date`. The set of distinct `householdId` values on those children defines the active households. Compute this set for the relevant date wherever the backend counts households, builds phones or verifies results.

### School day

| Slot | Start (startMinute) | Live class ends (derived) | Block end (endMinute) |
| --- | --- | --- | --- |
| S01 | 09:00 (540) | 09:30 | 09:45 (585) |
| S02 | 09:45 (585) | 10:15 | 10:30 (630) |
| S03 | 10:30 (630) | 11:00 | 11:15 (675) |
| S04 | 11:15 (675) | 11:45 | 12:00 (720) |
| S05 | 12:00 (720) | 12:30 | 12:45 (765) |
| S06 | 13:15 (795) | 13:45 | 14:00 (840) |
| S07 | 14:00 (840) | 14:30 | 14:45 (885) |
| S08 | 14:45 (885) | 15:15 | 15:30 (930) |
| S09 | 15:30 (930) | 16:00 | 16:15 (975) |
| S10 | 16:15 (975) | 16:45 | 17:00 (1020) |

The school day runs from 09:00 to 17:00 IST. Each teacher, section and phone reserves all 45 minutes of a block, including 30 minutes live and 15 minutes for rest or handover. Lunch runs from 12:45 to 13:15 between S05 and S06. It has no slot ID.

A teacher may teach at most two consecutive blocks. Lunch or any free block resets the count. The school model allows S01 and S10 on the same teacher’s timetable. The [current solver](#solver-and-checker-dependencies) still enforces a 360-minute span.

## Stage 2 Daily inputs

Keep one current submission per household or teacher for the date. A PUT replaces the full value. Derive ownership from the verified account and use the service clock.

### Records and request bodies

| Entity / record | Exact fields (name : type) | Meaning / relationship |
| --- | --- | --- |
| `Day` | `datasetId: ID; date: Date; runId: ID?` | runId is null until a run starts, then points to the latest run for the date. It is the input lock (saves need it null) and the visibility gate (results show only if that Run is PUBLISHED). |
| `Availability` | `householdId: ID; blockedSlots: Slot[]; updatedAt: Instant` | One per dataset/date/household. Row existence distinguishes a submitted empty list from no response. |
| `Attendance` | `teacherId: ID; mark: PRESENT \| ABSENT; updatedAt: Instant` | One per dataset/date/teacher. No stored UNCONFIRMED mark. |
| `AvailabilityRequest` | `blockedSlots: Slot[]` | Entire replacement list. Not stored. |
| `AttendanceRequest` | `mark: PRESENT \| ABSENT` | Entire replacement mark. Not stored. |

### Submission rules

| Source fields | Destination fields | Mapping / rule |
| --- | --- | --- |
| PUT availability.blockedSlots + Account.householdId | Availability.blockedSlots, householdId, updatedAt | Reject duplicate/invalid slots; [] confirms all free; ten slots blocks the full day. |
| PUT attendance.mark + Account.teacherId | Attendance.mark, teacherId, updatedAt | PRESENT or ABSENT; no marking on another teacher's behalf. |
| Verified account, date, service clock | Window check (Lambda code) | Lambda rejects saves outside the window using the server clock: WINDOW_CLOSED or TOO_EARLY. |
| Day.runId | TransactWriteItems | ConditionCheck on the existing Day with runId equal to DynamoDB NULL, plus a Put of the caller’s Availability or Attendance item. Both actions succeed together or neither takes effect. |
| Missing Availability | Phone free all day (DEFAULT) | No database write. Explicit [] means the same free slots but shows the parent confirmed. |
| Missing Attendance | Official mark UNCONFIRMED; scheduled as present | No database write. ABSENT cancels every assigned lesson; PRESENT schedules normally. |

### Time windows

| Operation | Window in IST (end excluded unless stated) | Behavior outside |
| --- | --- | --- |
| Parent save | Previous day 18:00 → school day 08:00 | Reject late/early save. |
| Teacher save | School day 00:00 → 08:00 | Reject late/early save. |
| Coordinator run start | 08:00 through 08:57:00 IST, inclusive | At least 180 seconds must remain before 09:00. The same limit applies to retries. |
| Reads | Any time for a known school date | If unpublished, show empty results before 09:00 and FALLBACK from 09:00. |

Recheck the window just before the transaction. A save must either commit before run start and become part of the frozen inputs, or fail. After a conflict, read `Day` again and return 409 `WINDOW_CLOSED` if locked. After an uncertain PUT, refresh with GET and repeat only if still editable. Failed runs leave the inputs locked.

### Demo clock

Use the same signed `DEMO_OFFSET_SECONDS` value in both handlers. Default to zero. In the demo deployment, add the offset to real UTC and convert to Asia/Kolkata for school rules. The clock keeps advancing.

Use this clock for dates, application timestamps, submission windows, run deadlines and fallback. Keep the offset fixed throughout a run. Clients cannot set it. Token validation and elapsed execution budgets use real time.

## Stage 3 Start the run and freeze inputs

Allow one active run per dataset and date. The existing `Day.runId` both locks inputs and points to the latest attempt. Keeping the inputs unchanged avoids copying them.

### Run records

| Entity / record | Exact fields (name : type) | Meaning / relationship |
| --- | --- | --- |
| `Run` | `runId: ID; datasetId: ID; date: Date; state: RUNNING \| PUBLISHED \| FAILED; workerId: ID?; startedAt: Instant; expiresAt: Instant; finishedAt: Instant?; failureReason: Text?; priorPublishedRuns: PublishedRunRef[]; placements: Placement[]; totals: Totals?` | One per accepted attempt. workerId starts as null and identifies the one invocation that claims this run. It stays internal. A date may have several runs (failures and retries); Day points only to the latest. placements and totals are empty until publication; finishedAt of a PUBLISHED run is the publication time. |
| `PublishedRunRef` | `date: Date; runId: ID` | Up to four, strictly earlier than the run's date, newest first, same dataset, state PUBLISHED only. |

### Run creation rules

| Source fields | Destination fields | Mapping / rule |
| --- | --- | --- |
| POST /runs, coordinator, Day, service time | Run RUNNING and Day.runId | From 08:00 with at least three minutes left, create the Run and update Day in one transaction. Invoke runWorker asynchronously after commit and return 202 on acceptance. |
| GET day or POST /runs with RUNNING and now ≥ expiresAt | Run.state = FAILED | Conditionally set failureReason = EXPIRED and finishedAt = now if still RUNNING and expired. Re-read if the condition loses a race. Keep Day.runId set. |
| Days drawer, newest first, before date; each Day's Run | Run.priorPublishedRuns | Skip days with no run or a non-PUBLISHED run; follow pages until four. Kept on Run for debugging even though closed days always give the same answer. |
| startedAt / 09:00 | Run.expiresAt | min(startedAt + 14 minutes, 09:00 IST), inside the worker's 15-minute Lambda limit. The worker keeps 60 seconds of it for checking, saving and publishing. |
| Previous FAILED run on same date | New Run | Retry uses the same frozen inputs and the same prior published days; new unique runId. |

### Atomic start and retry

1. Read the existing `Day` and its current `Run` consistently. Apply [expiry recovery](#expiry-recovery-on-get-and-post) before deciding whether another attempt is allowed.
2. For a first attempt, select up to four [earlier published runs](#stage-7-derive-fairness-history). On retry, copy the failed attempt’s `priorPublishedRuns`. Reuse the same frozen daily inputs.
3. Create a fresh UUID for the attempt. Initialize `state = RUNNING`, `workerId = null`, `finishedAt = null`, `failureReason = null`, `placements = []` and `totals = null`. Set the dataset, date, timestamps and prior references as specified above.
4. Use one `TransactWriteItems` call. Put the unique new Run and update the existing Day only if its pointer still matches the value read, including null on first use. For a retry, include a `ConditionCheck` that the exact previous Run is `FAILED`.
5. On conflict, read the current state again. Invoke the worker only after a committed start. For an uncertain POST response, the app reads GET day. Keep each attempt’s results under its own run ID.

## Stage 4 Build the solver request and solve

After the [exclusive worker claim](#run-worker-and-exclusive-claim), load the records and construct a Python dictionary. Call `scheduling_engine.exchange.solve(request)` in the same process. The OR-Tools CP-SAT solver returns a `SolveOutput` model. Keep the candidate in memory until the independent check passes.

Use the solver package’s `contracts_v1/SolveInput.schema.json` and `contracts_v1/SolveOutput.schema.json`. Construct adapter-only fields when solving. Do not persist the complete input or output.

### SolveInput v1

| SolveInput field | Value | Source / rule |
| --- | --- | --- |
| `schemaVersion` | `1` | Constant. |
| `runId` | `Run.runId (UUID string)` | The accepted run. |
| `scope` | `{ schoolId: datasetId, copyId: datasetId }` | The solver's school and copy IDs both carry the datasetId. |
| `date` | `Day.date (YYYY-MM-DD)` | The school date being planned. |
| `revision` | `1` | Constant; a dataset never changes. |
| `blocks` | `10 × { slotId, startMinute, liveEndMinute: startMinute + 30, reservedEndMinute: endMinute }` | Dataset.blocks, S01–S10 in time order. The solver checks the exact standard grid. |
| `pupils` | `{ childId, householdId, sectionId, joinedOn }` | Children with joinedOn ≤ date, sorted by childId. No displayName. |
| `phones` | `{ householdId, blockedSlots, source, version }` | One per household with an active pupil, sorted by householdId. Availability row exists → blockedSlots sorted, source "SUBMITTED", version 1. No row → blockedSlots [], source "DEFAULT", version 0. |
| `teachers` | `{ teacherId, subject, officialMark, scheduled, version }` | Every teacher, sorted by teacherId. Attendance row → officialMark = mark, version 1. No row → "UNCONFIRMED", version 0. scheduled = officialMark ≠ "ABSENT". |
| `lessons` | `{ lessonId, sectionId, teacherId, subject, originalSlot, cancelled }` | Every lesson, sorted by lessonId; cancelled = the teacher's mark is ABSENT. **No joinUrl.** |
| `history` | `HistoryDay[] (up to 4, newest first)` | Built from the Household Results of Run.priorPublishedRuns (stage 7). |
| `policy` | `{ policyId: "specialist", version: 1, accessLossBps, scoringRevision: "squared_v1", seed: 1, workers: 1, maxConsecutive, maxSpanMinutes: 360 }` | accessLossBps and maxConsecutive from Dataset.policy; the other values are constants the current solver requires. maxSpanMinutes 360 is required by the current solver (see [solver dependencies](#solver-and-checker-dependencies)). |
| `budgetMs` | `min(SOLVER_MAX_BUDGET_MS, expiresAt − now − RESERVE_MS)` | SOLVER_MAX_BUDGET_MS is the solver's current cap, 15,000. RESERVE_MS = 60,000 for checking, saving and publishing. If ≤ 0, fail the run with SOLVER_TIMEOUT without calling the solver. |
| `inputDigest` | `scheduling_engine.wire.input_digest(request)` | Computed last, over everything except runId, inputDigest and budgetMs. |

Canonical input requires exact fields, sorted lists, integer values and explicit nulls. Compute the digest last. The solver rejects noncanonical input with `NON_CANONICAL_FIELDS`. An unreadable run identity raises `EnvelopeError`. Map it to `INVALID_INPUT` on the accepted run.

### Reference adapter

**DynamoDB numbers.** Boto3 reads DynamoDB numbers as [`Decimal`](https://docs.aws.amazon.com/boto3/latest/_modules/boto3/dynamodb/types.html#TypeDeserializer). Convert whole values recursively to Python `int` before computing `inputDigest`, validating the request or serializing JSON. Reject fractional and non-finite values as invalid data. Never round or stringify them. The adapter below handles the numeric fields from storage. Use the same helper on role responses before JSON encoding, including published totals.

Use `availability` as a mapping from household ID to blocked slots and `attendance` as a mapping from teacher ID to mark. Include submitted rows only. Supply the [rebuilt history](#stage-7-derive-fairness-history) and the remaining budget in milliseconds.

```python
from decimal import Decimal

from scheduling_engine.exchange import solve
from scheduling_engine.wire import input_digest

def normalize_numbers(value):
    if isinstance(value, Decimal):
        if not value.is_finite() or value != value.to_integral_value():
            raise ValueError("Expected a whole DynamoDB number")
        return int(value)
    if isinstance(value, float):
        raise ValueError("Expected an integer, received a float")
    if isinstance(value, dict):
        return {k: normalize_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_numbers(v) for v in value]
    return value

def build_request(run, dataset, children, teachers, lessons, availability, attendance, history, budget_ms):
    dataset = normalize_numbers(dataset)
    history = normalize_numbers(history)
    date = run["date"]
    pupils = sorted(({k: c[k] for k in ("childId", "householdId", "sectionId", "joinedOn")}
                     for c in children if c["joinedOn"] <= date), key=lambda p: p["childId"])
    homes = sorted({p["householdId"] for p in pupils})
    phones = [{"householdId": h, "blockedSlots": sorted(availability[h]), "source": "SUBMITTED", "version": 1}
              if h in availability else
              {"householdId": h, "blockedSlots": [], "source": "DEFAULT", "version": 0} for h in homes]
    duties = [{"teacherId": t["teacherId"], "subject": t["subject"],
               "officialMark": attendance.get(t["teacherId"], "UNCONFIRMED"),
               "scheduled": attendance.get(t["teacherId"]) != "ABSENT",
               "version": 1 if t["teacherId"] in attendance else 0}
              for t in sorted(teachers, key=lambda t: t["teacherId"])]
    absent = {t for t, mark in attendance.items() if mark == "ABSENT"}
    tasks = [{k: l[k] for k in ("lessonId", "sectionId", "teacherId", "subject", "originalSlot")}
             | {"cancelled": l["teacherId"] in absent}
             for l in sorted(lessons, key=lambda l: l["lessonId"])]
    p = dataset["policy"]
    request = {
        "schemaVersion": 1, "runId": run["runId"], "date": date, "revision": 1,
        "scope": {"schoolId": dataset["datasetId"], "copyId": dataset["datasetId"]},
        "blocks": [{"slotId": b["slotId"], "startMinute": b["startMinute"],
                    "liveEndMinute": b["startMinute"] + 30, "reservedEndMinute": b["endMinute"]}
                   for b in dataset["blocks"]],
        "pupils": pupils, "phones": phones, "teachers": duties, "lessons": tasks, "history": history,
        "policy": {"policyId": "specialist", "version": 1, "accessLossBps": p["accessLossBps"],
                   "scoringRevision": "squared_v1", "seed": 1, "workers": 1,
                   "maxConsecutive": p["maxConsecutive"], "maxSpanMinutes": 360},
        "budgetMs": budget_ms}
    request["inputDigest"] = input_digest(request)
    return request

output = solve(build_request(...))   # SolveOutput model; output.status, output.outcomes, ...
```

The final line illustrates the call. Pass the actual arguments listed in `build_request`. The current solver contract requires `maxSpanMinutes = 360` and `workers = 1`. See [solver dependencies](#solver-and-checker-dependencies) before changing either field.

### SolveOutput v1

| Field | Type | Use in the backend |
| --- | --- | --- |
| `status` | `OPTIMAL \| INFEASIBLE \| INCOMPLETE \| TIMEOUT \| INVALID` | Only OPTIMAL goes on to the checker. Otherwise the run fails (failure reason mapping in [API](#run-failure-reasons)). |
| `runId, inputDigest, scoringRevision` | `UUID; hex; "squared_v1"` | Must match the request; checked by the check adapter in stage 5. |
| `stages` | `{ name, solverStatus, optimum, elapsedMs }[]` | ACCESS, FAIRNESS, SUBJECT, RECOVER, MOVES. Read by the checker; elapsedMs goes to logs. |
| `placements` | `{ lessonId, slotId }[]` | Active lessons only. Cancelled lessons are added by the backend in stage 6. |
| `allocations` | `{ lessonId, slotId, householdId, childIds }[]` | Who gets each phone, per slot. Used by the checker; not stored (rebuilt from outcomes when needed). |
| `outcomes` | `{ childId, lessonId, outcome, reasonCode }[]` | One per active child per assigned lesson, including CANCELLED. Stored per household in stage 6; reasonCode is not stored. |
| `totals` | `{ required, accessible, maxAccessible, minAccessible, blocked, clashLosses, cancelledLessons, movedLessons, fairnessPenalty, subjectPenalty } \| null` | Six of these become Run.totals (stage 6). All ten are recounted by the checker. |
| `failure` | `{ code, phase, retryable, violations[] } \| null` | Present when status ≠ OPTIMAL. Map the failure to Run.failureReason using the [failure table](#run-failure-reasons). Log only safe violation details. |

Only `OPTIMAL` proceeds. Use the [failure mapping](#run-failure-reasons) for other statuses. A failed solve never provides a publishable timetable.

### Child outcomes in priority order

| Outcome (decided in this order) | Rule |
| --- | --- |
| 1 · CANCELLED | Teacher absent; not required, no phone allocation. |
| 2 · BLOCKED | Lesson's slot is in the household's blockedSlots; required but not accessible; no clash. |
| 3 · OFFERED | Phone free and the household's allocation in that slot selected this lesson; required and accessible. |
| 4 · CLASH | Phone free but another lesson was selected; required, clash loss. |

### Fixed constraints

- Place every active lesson exactly once; never change section or teacher assignment.
- At most one lesson per teacher and per section in a block.
- Teacher maximum two consecutive blocks; the count restarts after lunch or a free block. No teacher span limit (the current solver still applies 360 minutes; see [solver dependencies](#solver-and-checker-dependencies)).
- For a household with a free phone and at least one live lesson in a block, select exactly one lesson. Same-section siblings attending that lesson all earn access credit; different sections are distinct even for the same subject.
- Full-day blocked household receives no offers but stays in the required count. Cancelled lessons excluded from required, moves and fairness.

### Objective order and scoring

The solver applies these objectives sequentially under `squared_v1`. The checker recomputes the scores using the same policy.

| Stage | Objective | Carried forward |
| --- | --- | --- |
| `ACCESS` | Maximize offered child–lesson pairs. | Maximum Amax. |
| `FAIRNESS` | Minimize fairnessPenalty (below). | Access ≥ floor = max(0, Amax − (required × accessLossBps) // 10000). With accessLossBps 100 and 4,000 required, fairness may give up at most 40 offers. |
| `SUBJECT` | Minimize subjectPenalty. | Fairness optimum and floor locked. |
| `RECOVER` | Maximize offered pairs again. | Both penalties and the floor locked; wins back offers that fairness did not need. |
| `MOVES` | Minimize active lessons placed away from originalSlot. | Recovered access and both penalties locked. |

Use integer arithmetic throughout. For a child, let `p` be prior clashes and `m` be today’s required lessons with outcome `CLASH` or `BLOCKED`. Earlier blocked slots do not carry forward. For a household of `n` enrolled children, `P` and `M` are the sums of their respective `p` and `m` values.

```text
child_cost = 100 × ((p + m)² − p²)
home_cost = (100 × ((P + M)² − P²) + n // 2) // n
fairnessPenalty = Σ child_cost + Σ home_cost
```

For each child and subject, let `q` be earlier clashes in that subject. Set `u = 1` for a clash or block in that subject today and `u = 0` otherwise.

```text
subjectPenalty = Σ (2q + 1) × u
```

The solver package documents these rules in `SCORING.md`. Different schedules can tie on all scores. Compare objective values in tests and allow different tied timetables.

## Stage 5 Independent check

Pass the same request and result to the independent checker in the same worker invocation. The checker must reconstruct the schedule’s effects from the underlying data. Copying solver totals does not validate them.

### Checker interface

| Piece | Interface | Rule |
| --- | --- | --- |
| Checker module | `check(request: dict, output: dict) -> dict` returning a CheckReport | Owned by the checker teammate. Same container image. Receives copies of the exact request and result dicts. |
| CheckReport | `passed: Bool; checkerRevision: ID; resultDigest: hex; recounted: Totals (10 fields)?; violations: Violation[]; checkedAt: Instant (UTC, milliseconds, Z)` | Format in the solver's `contracts_v1/CheckReport.schema.json`. |
| Check adapter | `scheduling_engine.exchange.check_and_prepare(SolveInput.model_validate(request), output, check)` | Binds the report to this run: run ID, input digest, scoring revision, result digest and recounted totals must match, passed = true and no violations. Raises ValueError otherwise. Its returned history row is not used (history comes from Household Results). |
| Outcome | `Pass → stage 6. ValueError, checker exception or missing checker → Run FAILED, failureReason VALIDATION_FAILED.` | Nothing about the check is stored. Log only safe status, timing and rule names. |

### Required checks

| What the checker verifies | Rule |
| --- | --- |
| Identity and completeness | All referenced IDs exist; every active lesson placed exactly once; no extra, missing or duplicate placement, allocation or outcome. |
| Collisions | No teacher or section has two lessons in one block; only S01–S10 exist, so nothing is placed in lunch. |
| Consecutive blocks | No teacher teaches more than maxConsecutive (2) blocks in a row; the count restarts after lunch or a free block. |
| Phone rules | Each phone serves at most one lesson per slot, never in a blocked slot, and exactly one when free with a live lesson; same-section siblings share credit. |
| Cancellations | Lessons with cancelled = true are absent from placements and appear as CANCELLED outcomes. |
| Recount | Rebuild every outcome from raw inputs, placements and allocations; recount all ten totals; required = accessible + blocked + clashLosses. |
| Scores and stages | Recompute the access floor, fairnessPenalty and subjectPenalty with squared_v1; the five stage optima equal maxAccessible, fairnessPenalty, subjectPenalty, accessible and movedLessons; accessible ≥ minAccessible. |

A run that reaches this stage without a real checker fails with `VALIDATION_FAILED`. A stub is permitted only behind a local development flag that stays disabled in deployed environments. Always block publication on failed validation.

## Stage 6 Publish and derive views

Store the school placements and six totals on the Run. Store each active household’s child outcomes under that run’s partition key. Readers see a generated schedule only when the current Run is `PUBLISHED`.

### Stored result fields

| Entity / record | Exact fields (name : type) | Meaning / relationship |
| --- | --- | --- |
| `Run.placements` | `Placement[] = { lessonId: ID; slotId: Slot? }` | Every school lesson. Cancelled lessons included with slotId null (Lambda adds them, since they are not in solver output). A null slot means cancelled. |
| `HouseholdResult` | `runId: ID; householdId: ID; outcomes: HouseholdOutcome[]` | One per distinct household in request.pupils, including households with zero offers. The full fixture has 703. Store no names or links. |
| `HouseholdOutcome` | `childId: ID; lessonId: ID; outcome: Outcome` | Every linked active child's assigned lessons. Join lessonId to Lesson.subject for fairness. |
| `Run.totals` | `required: Int; offered: Int; blocked: Int; clashes: Int; cancelledLessons: Int; movedLessons: Int` | School scorecard. required = 4,000 only when all teachers present (one absent teacher with 4 sections → 3,840). |
| `Run final update` | `state = PUBLISHED \| FAILED; finishedAt: Instant; failureReason: Text?` | Final state of every run. |

### School totals

| Total | Meaning |
| --- | --- |
| `required` | Child-lessons that should happen, cancelled excluded. |
| `offered` | Children who got the phone for their lesson. |
| `blocked` | Lost because the phone was busy. |
| `clashes` | Lost because another lesson in the household got the phone. |
| `cancelledLessons` | School lessons cancelled because the teacher was absent. |
| `movedLessons` | Active lessons placed in a slot other than originalSlot. |

After mapping the solver fields, the stored counts must satisfy `required = offered + blocked + clashes`. Cancelled school lessons are counted separately from child-level outcomes.

### Result mappings

| Source fields | Destination fields | Mapping / rule |
| --- | --- | --- |
| SolveOutput.outcomes + request pupils' householdId | HouseholdResult.outcomes | Group by household; keep childId, lessonId, outcome (drop reasonCode); sort by childId then lessonId. Every active household gets one record. |
| HouseholdResult.outcomes (OFFERED) + Run.placements | Allocation (rebuilt when needed) | Group OFFERED outcomes by lessonId; slot from placements. Exactly the solver's allocation. |
| SolveOutput.placements + request lessons | Run.placements | One entry per request lesson in lessonId order: slotId from the solver for active lessons, null for cancelled ones. |
| SolveOutput.totals (checked) | Run.totals | required = required; offered = accessible; blocked = blocked; clashes = clashLosses; cancelledLessons = cancelledLessons; movedLessons = movedLessons. |
| Verified household set + claimed, unexpired Run | Run.state = PUBLISHED, placements, totals, finishedAt | One conditional Run update requires RUNNING, the matching workerId and now < expiresAt. |
| Day.runId → PUBLISHED Run + Account | ParentDay / TeacherDay / CoordinatorDay | Built on each read; never stored. |

### Publication sequence and recovery

1. Derive the expected household IDs from `request.pupils`. Build one result for each ID from the checked outcomes, including cancellations. Verify every active child has exactly the assigned lessons. Keep each serialized item below the 350 KiB target.
2. Write the results under this run ID with `BatchWriteItem`, at most 25 per batch. The full fixture needs 29 initial batches. Retry only unprocessed items with backoff while time remains.
3. Read all `HOUSEHOLD#` pages for the run with `ConsistentRead = true`. Match the exact household IDs, run IDs and outcomes against the prepared results. A missing, extra or mismatched result blocks publication.
4. Check time again and conditionally update the claimed Run as specified above. Write PUBLISHED, placements, totals and finishedAt together. This is the only visibility change.
5. If the response is uncertain, read the Run consistently. PUBLISHED confirms success with its original finishedAt. If storage is unavailable, return a temporary failure. Failed and expired attempts remain invisible to readers and future history.

### Read response contracts

| Entity / record | Exact fields (name : type) | Meaning / relationship |
| --- | --- | --- |
| `DayResponse` | `date: Date; role: Role; phase: OPEN \| GENERATING \| PUBLISHED \| FALLBACK; runStatus: RunStatus?; data: ParentDay \| TeacherDay \| CoordinatorDay` | One role payload. Blocks and time zone are built into the app. |
| `ChildLabel` | `childId: ID; displayName: Text; sectionId: ID` | From roster. |
| `PhoneResponse` | `blockedSlots: Slot[]; confirmed: Bool; editable: Bool` | Missing record → [], false. Free count derived by the app. |
| `TeacherMark` | `mark: PRESENT \| ABSENT \| UNCONFIRMED; editable: Bool` | Official mark. |
| `ParentDay` | `children: ChildLabel[]; phone: PhoneResponse; lessons: ChildLesson[]` | One household only. Next turn and handovers derived by the app. |
| `ChildLesson` | `childId: ID; lessonId: ID; subject: Subject; sectionId: ID; slotId: Slot?; status: SCHEDULED \| CANCELLED; outcome: Outcome?; joinUrl: Text?` | One per child per subject. outcome null in the fallback. Cancelled → no link. |
| `TeacherDay` | `attendance: TeacherMark; subject: Subject; lessons: TeacherLesson[]` | Own teacher only; no household data. |
| `TeacherLesson` | `lessonId: ID; sectionId: ID; slotId: Slot?; status: SCHEDULED \| CANCELLED; joinUrl: Text?` | Cancelled → no link. |
| `CoordinatorDay` | `submittedHouseholds: Int; totalHouseholds: Int; presentTeacherIds: ID[]; absentTeacherIds: ID[]; unconfirmedTeacherIds: ID[]; timetable: SchoolLesson[]; totals: Totals?` | Aggregates and school schedule; no join links or household data. |
| `SchoolLesson` | `lessonId: ID; sectionId: ID; subject: Subject; teacherId: ID; slotId: Slot?; status: SCHEDULED \| CANCELLED` | Time ordered, cancellations last. |
| `RunStatus` | `runId: ID; state: RUNNING \| PUBLISHED \| FAILED; startedAt: Instant; finishedAt: Instant?; failureReason: Text?` | Latest run for the date. FALLBACK is a day phase only. A date with no attempt has runStatus = null. |

### Role and phase mappings

| Source fields | Destination fields | Mapping / rule |
| --- | --- | --- |
| Account.householdId + active Child rows + Availability | ParentDay.children / phone | Own active children only. Availability is editable for an active household within its window while Day.runId is null. |
| Own HouseholdResult.outcomes + Run.placements + Lesson.joinUrl | ParentDay.lessons | Join childId/lessonId; every active lesson gets its link, even BLOCKED/CLASH. Cancelled → no link. |
| Account.teacherId + Attendance + own Lessons + Run.placements | TeacherDay | Own mark and lessons only. |
| Inputs + roster + published Run | CoordinatorDay | Count active households and their submitted rows, including explicit empty lists. Include official teacher marks. Use the original timetable in FALLBACK. Only PUBLISHED supplies totals. |
| Day.runId + Run.state + service time | DayResponse.phase | Resolve expiry first. Apply the four cases below in order. OPEN never overrides the input lock or a closed window. |

### GET day phases

Resolve expiry first. Evaluate the following rows in order. The phase is independent of whether a particular user may edit an input.

| Phase and condition | What GET day returns |
| --- | --- |
| PUBLISHED · current Run published | Return the checked result for the caller’s role, including after 09:00. |
| FALLBACK · unpublished at or after 09:00 | Use originalSlot. Cancel lessons of absent teachers with null slot and link. Give active links only to authorized parents and teachers. Outcomes and totals are null. Families choose who uses the phone. Nothing is published or added to history. |
| GENERATING · unexpired RUNNING attempt | Return the current run status. Lessons and timetable are empty, totals null. Poll GET day. |
| OPEN · all other cases before 09:00 | Return empty lessons and timetable with null totals. A coordinator may start or retry only in the start window. A failed attempt keeps inputs locked. |

Never log tokens, names, URLs, availability or full solver input or output. An offer records suggested access. It does not establish actual classroom attendance.

## Stage 7 Derive fairness history

Build the next solver request’s history in memory. Only the references in `Run.priorPublishedRuns` and the published results are stored.

| Source fields | Destination fields | Mapping / rule |
| --- | --- | --- |
| Days drawer (newest first, before date) + each Day's Run | Run.priorPublishedRuns | Keep a day only if its Run state is PUBLISHED; skip gaps, failed runs and fallback dates; stop at four. |
| Each priorPublishedRuns entry | HistoryDay { date, publishedRunId, children } | date and publishedRunId = the entry's date and runId. Newest first, at most four. |
| That run's HouseholdResult.outcomes + Lesson.subject | children[childId] = { householdId, required, suggested, outcomes } | outcomes maps each of the four subjects to that child's outcome (subject looked up from the lesson). required = number of non-CANCELLED outcomes; suggested = number of OFFERED outcomes. |
| Child.joinedOn | Children per HistoryDay | The solver requires each HistoryDay to list exactly the children enrolled on that date. A day's Household Results already contain exactly those children, so a late joiner is simply absent from earlier days. A child with no history starts at zero. |
| history + today's timetable | Fairness and subject scores | Computed by the solver and recomputed by the checker (squared_v1, stage 4). Only clashes carry forward; BLOCKED does not. |

Use strongly consistent reads. Read each candidate Day’s Run when a pointer exists. Stop after four earlier publications or the end of the available dates. Reject duplicates, wrong run IDs or missing eligible children. Reads, retries and fallback timetables never create history entries.

## API and run worker

All four routes require HTTPS and a Cognito access token. Verify the token, resolve the account, enforce the role and derive the dataset and ownership from that account. The path contains an Asia/Kolkata school date. PUT accepts JSON. POST takes no body. The app polls the same GET route for the latest attempt.

| Method + route | Role | Request | Success |
| --- | --- | --- | --- |
| `GET /v1/days/{date}` | All roles | No body; token in header | 200 DayResponse (includes the latest run's status) |
| `PUT /v1/days/{date}/availability` | Parent | `{"blockedSlots":["S03","S04"]}` | 200 PhoneResponse |
| `PUT /v1/days/{date}/attendance` | Teacher | `{"mark":"PRESENT"}` | 200 TeacherMark |
| `POST /v1/days/{date}/runs` | Coordinator | No body | 202 RunStatus (state RUNNING); the app then polls GET day |

### GET day flow

1. Verify the token, resolve Account and read the pre-created Day. Use strong reads for Day, Run and published household results.
2. If the current run has expired, apply [expiry recovery](#expiry-recovery-on-get-and-post) even after 09:00. Derive the [day phase](#get-day-phases) from the refreshed state.
3. Build the role view. Parents see their active children and phone, teachers see their attendance and lessons, and coordinators see counts and marks. Add the published or fallback timetable only as the phase allows. Missing required published data is an integrity error.

### Submission flow for PUT

1. Verify the token, role, existing Day, body and service window. For availability, require at least one active child in the caller’s household.
2. Use the [Day check and input Put transaction](#stage-2-daily-inputs). A locked Day rejects both types of save.
3. Return the saved value and editable state. Refresh with GET after an uncertain response.

### Run start in the API handler

1. Verify the coordinator and school date. Apply [expiry recovery](#expiry-recovery-on-get-and-post) before the start-window check, even if no new start is allowed.
2. Return 409 ALREADY_PUBLISHED for a publication or 409 RUN_ACTIVE for a live run. Otherwise require 08:00 or later and at least 180,000 ms until 09:00 IST. Recheck immediately before the [start transaction](#atomic-start-and-retry).
3. After commit, invoke runWorker with `InvocationType = Event` and `{ datasetId, date, runId }`. Return 202 with the accepted RUNNING status. On a definite invocation failure, mark the unclaimed RUNNING attempt FAILED with STAGING_FAILED and return 503. If delivery is uncertain, read the current state and let the claim or expiry resolve it.

### Run worker and exclusive claim

1. Read Day and Run consistently. Verify dataset, date and current run ID. Use one conditional Run update to set `workerId` to a fresh invocation UUID only if state is RUNNING, workerId is null and now < expiresAt. A losing invocation exits without writing results or changing the run state.
2. Load all pages of the fixed data, daily inputs and earlier published results. Build the canonical solver request in memory.
3. Call `solve`. Only OPTIMAL continues. Map other statuses using the table below.
4. Run the independent check. Missing or failed validation ends the attempt with VALIDATION_FAILED.
5. Follow the [publication sequence](#publication-sequence-and-recovery). Only the owner writes results and may publish. Failed staging returns STAGING_FAILED while the run is live.

Worker failure updates require `RUNNING` and the worker’s own `workerId`. Set `FAILED`, `finishedAt` and `failureReason` together. If the deadline has passed, apply expiry recovery. Each retry receives a new run ID.

### Expiry recovery on GET and POST

When `now ≥ expiresAt`, conditionally change the current expired `RUNNING` attempt to `FAILED` with `failureReason = EXPIRED` and `finishedAt = now`. This applies whether or not a worker claimed the run. Preserve a publication or recovery that committed first.

Read Day and Run again before continuing. GET refreshes the state and returns the appropriate view. Only POST may start a new attempt within the window. Recovery needs no background timer.

### Run failure reasons

| Solver result | Run.failureReason |
| --- | --- |
| TIMEOUT, or no time left to call the solver | `SOLVER_TIMEOUT` |
| INFEASIBLE | `INFEASIBLE` |
| INCOMPLETE | `INCOMPLETE` |
| INVALID, or EnvelopeError | `INVALID_INPUT` |
| Checker failure or missing checker | `VALIDATION_FAILED` |
| Household Result writes failed, or worker invoke failed | `STAGING_FAILED` |
| Deadline passed while RUNNING (crash recovery) | `EXPIRED` |

### HTTP errors

| Entity / record | Exact fields (name : type) | Meaning / relationship |
| --- | --- | --- |
| `Error` | `code: Text; message: Text; runId: ID?` | Safe, actionable code/message; runId only for the coordinator. Optional correlation ID in response/logs. |

| HTTP | Example safe codes / handling |
| --- | --- |
| `400` | INVALID_INPUT: malformed date, unknown fields, duplicate/invalid slots or mark. |
| `401 / 403` | UNAUTHENTICATED / FORBIDDEN: authenticate or correct role. |
| `404` | NOT_FOUND: unknown date; no unrelated data disclosed. |
| `409` | WINDOW_CLOSED / TOO_EARLY / RUN_ACTIVE / ALREADY_PUBLISHED: refresh with GET day. |
| `429 / 503` | TEMPORARY_FAILURE: retry after refresh. |
| `500` | INTEGRITY_ERROR: do not publish; investigate. |

GET day returns a failed attempt as `RunStatus` with state `FAILED` and its failure reason. Only the coordinator may retry while the start window permits it. Use the server-provided phase for every role. Set `Cache-Control: no-store` on private responses.

## DynamoDB layout and access patterns

Use one physical table with string partition and sort keys. Get a single item with both keys. Query one partition, optionally restricting the sort key. Group related IDs in Lambda memory. The design uses no secondary indexes or table scans.

### Keys

| Drawer | Record | PK | SK |
| --- | --- | --- | --- |
| 1 · Account | `Account` | `ACCOUNT#subject` | `ACCESS (fixed label)` |
| 2 · Config | `Dataset` | `CONFIG#datasetId` | `SETTINGS` |
| 2 · Config | `Section` | `CONFIG#datasetId` | `SECTION#sectionId` |
| 2 · Config | `Household` | `CONFIG#datasetId` | `HOUSEHOLD#householdId` |
| 2 · Config | `Child` | `CONFIG#datasetId` | `CHILD#childId` |
| 2 · Config | `Teacher` | `CONFIG#datasetId` | `TEACHER#teacherId` |
| 2 · Config | `Lesson` | `CONFIG#datasetId` | `LESSON#lessonId` |
| 3 · Days | `Day` | `DAYS#datasetId` | `date` |
| 4 · Inputs | `Availability` | `INPUT#datasetId#date` | `PHONE#householdId` |
| 4 · Inputs | `Attendance` | `INPUT#datasetId#date` | `MARK#teacherId` |
| 5 · Runs | `Run` | `RUN#datasetId#runId` | `RUN` |
| 5 · Runs | `HouseholdResult` | `RUN#datasetId#runId` | `HOUSEHOLD#householdId` |

In the access patterns below, `D` means `datasetId` and `R` means `runId`. Locate runs through `Day.runId` or `priorPublishedRuns`. Read the Days partition in descending date order for history.

### Reads and writes

| Read/write pattern | How |
| --- | --- |
| Login | Get ACCOUNT#subject / ACCESS. |
| Parent daily submission | TransactWriteItems checks the unlocked, existing Day and puts INPUT#D#date / PHONE#householdId. |
| Teacher daily submission | The same transaction checks Day and puts INPUT#D#date / MARK#teacherId. |
| Run start | TransactWriteItems puts the new Run and conditionally updates Day.runId. A retry also checks the previous Run is FAILED. |
| Worker claim | Conditionally set RUN#D#R / RUN.workerId once while RUNNING and unexpired. Only the winning invocation stages results. |
| Load inputs | Query CONFIG#D and INPUT#D#date with pagination; strong reads. |
| Earlier published history | Query DAYS#D descending, SK < date; get each Day's Run until four PUBLISHED; query their RUN#D#R drawers for HOUSEHOLD# items. |
| Publish | Batch-write up to 25 household results at a time. Read back all pages consistently and verify the exact set. Conditionally publish the claimed Run. |
| Parent read | Day → Run → own HOUSEHOLD#id for PUBLISHED. Get Availability from Inputs and active children and lessons from Config. |
| Teacher read | Day → Run (placements); own Attendance and lessons; never household results. |
| Coordinator read | Day → Run (placements, totals); query INPUT#D#date for counts and marks. |

Pass `LastEvaluatedKey` back as `ExclusiveStartKey` on each Query until no key remains or the requested history window is full. Read every page of each selected run’s household results. Measure serialized items against the 350 KiB target and DynamoDB’s 400 KB limit. Measure performance on the full fixture.

## Failure handling

| Case | What happens |
| --- | --- |
| Clean failure | The worker marks its RUNNING attempt FAILED with a short reason. Retry within the start window with a new runId, the same frozen inputs and the same prior publications. |
| Worker crash or Lambda timeout | The next GET or POST at or after expiry conditionally records FAILED with reason EXPIRED. Earlier partial results stay invisible. GET returns OPEN before 09:00 or FALLBACK from 09:00 if still unpublished. |
| Worker never starts | On definite invocation failure, fail the unclaimed run with STAGING_FAILED. A crash between commit and invocation, or a lost event, is resolved by expiry on GET or POST. |
| Duplicate worker delivery | Even if two workers read RUNNING at once, only one can set workerId from null. The other exits before solving or staging. |
| Lost POST reply | Read GET day. Wait if GENERATING. Stop if PUBLISHED or FALLBACK. If OPEN, only start or retry when the server window permits it. |
| Unpublished at 09:00 | Every role gets FALLBACK with the original timetable, absent teachers’ lessons cancelled and no phone plan. |

## Household example

The example uses short labels for readability. The actual run ID is a UUID. These placements illustrate the data flow without claiming a solver optimum.

| Stage | Data trace |
| --- | --- |
| 1 Permanent data | H1 contains C1 (1A) and C2 (3B); L1 is ENGLISH in 1A (joinUrl on L1), L2 MATHS in 3B. Account subject → PARENT, H1, dataset D1. |
| 2 Daily inputs | Parent PUT {"blockedSlots":["S03"]} at 19:30 the day before; Availability(H1,[S03],updatedAt) stored at INPUT#D1#date / PHONE#H1 because Day.runId was null. Both teachers PRESENT. |
| 3 Start run | At 08:05 one transaction creates R1 with workerId null and sets Day.runId = R1. The coordinator gets 202 after handoff. One worker claims R1. Later saves are refused. |
| 4 Solve | Request: pupils C1/C2 with joinedOn; phone { H1, [S03], SUBMITTED, version 1 }; lessons L1, L2 with cancelled = false (no links); history from earlier Household Results; policy maxConsecutive 2, accessLossBps 100. Suppose the solver places L1 and L2 at S01: allocation(H1, S01, L1, [C1]); outcomes C1/L1 OFFERED, C2/L2 CLASH. |
| 5 Check | Checker independently rebuilds one selected lesson and one clash, verifies the full schedule and recounts totals. |
| 6 Publish & read | Store all eight outcomes for H1, including the two shown, under RUN#D1#R1 / HOUSEHOLD#H1. Once every active household result is verified, the owner publishes R1 with placements and totals. The parent sees both links. Teachers see only their lessons. The coordinator sees the timetable and totals. |
| 7 History | On a later date, R1 is among the latest published runs. Its HistoryDay lists C1 with ENGLISH OFFERED and C2 with MATHS CLASH (plus their other subjects). Nothing extra is stored for history. |

If siblings share the selected section lesson, credit both children. If S01 is blocked, both outcomes are `BLOCKED` with no allocation or clash. If a teacher is absent, that lesson is `CANCELLED` and excluded from required opportunities. At 09:00 without publication, H1 receives `FALLBACK` with the original slots and authorized links for active lessons, and null outcomes.

## Acceptance tests, runtime and dependencies

### Acceptance tests

| Test | Expected |
| --- | --- |
| Full benchmark fixture | 25 × 40 pupils, 703 households, 100 lessons, 4,000 required child-lessons all present. Validate relationship counts. |
| Small fixture | The solver's demo school (3 sections, 4 teachers, 6 pupils, 3 phones, 12 lessons) loaded as a dataset. All present and all phones free: 22 of 24 offered, 6 moves. Maths teacher absent and H1 blocking S03 and S08: 17 of 18 offered, 3 lessons cancelled, 4 moves. |
| Adapter request | Built request is accepted by `solve` with no INVALID_INPUT or NON_CANONICAL_FIELDS; DEFAULT phone and UNCONFIRMED teacher mapped with version 0; ABSENT teacher's lessons sent with cancelled = true; no displayName or joinUrl anywhere in the request. |
| DynamoDB numbers | Build the same request with integer and DynamoDB `Decimal` values in blocks, policy and history. Require identical JSON and digest. Verify published totals serialize as numbers, booleans stay booleans and fractional values fail before hashing. |
| Adapter history | A day's history built from the previous day's stored Household Results is accepted; late joiners are absent from earlier days; four days maximum, newest first. |
| Adapter result | Run.placements contains every lesson with cancelled ones at null slot; Household Results hold every active child's outcomes without reasonCode; Run.totals equals the mapped six counts. |
| Access floor | With accessLossBps 100: floor = Amax − (required × 100) // 10000; final offered ≥ floor. |
| Boundary input windows | Parent opens at 18:00 on the previous date, teacher at midnight. Reject both at 08:00. Allow starts at 08:00 and 08:57:00 exactly. Reject at 08:57:00.001 and later. |
| Calendar and demo clock | Unknown school dates return 404 on all routes. Test a configured time offset across midnight, 08:00 and 09:00. Both handlers must agree. Zero offset restores real time. |
| Save vs start race | Compete a save against run creation. Either the save commits before the lock and enters the frozen inputs, or it fails. No orphan Run or pointer is possible. |
| Missing/explicit values | Missing and explicit [] both free, confirmed differs. Missing teacher UNCONFIRMED, scheduled as present. |
| Absent specialist | Full fixture removes 160 or 200 child opportunities. Cancelled lessons appear in Run.placements with null slot. |
| Phone and same-section siblings | Two credits for one shared selected lesson; full-day blocked gets no access or clashes. |
| Teacher constraints and lunch | S04, S05, S06, S07 allowed (lunch breaks the run); reject S03–S05 or S06–S08. No lunch slot. |
| Async run | POST returns 202 RUNNING. Race two invocations before either has claimed the run. Exactly one obtains workerId and solves. The other writes nothing. |
| Frozen inputs and retries | Inputs unchanged after start; retry uses the same inputs and prior published runs with a new runId. |
| Concurrent POST / lost response | One active run (409 RUN_ACTIVE); refresh with GET day for an uncertain result; no start after publication. |
| Checker | Missing checker, failing report, digest mismatch or totals mismatch → FAILED VALIDATION_FAILED; nothing published. |
| Timeout / crash / partial save | Exercise GET and POST independently at expiry, including an unclaimed attempt and a crash after partial saves. Expect FAILED with EXPIRED once recovered. No partial results enter views or history. |
| Publication | Require the exact active household set and matching outcomes. Commit placements, totals and finishedAt in the same conditional update. Resolve an uncertain reply by reading the Run. |
| Batch and page boundaries | For 703 households, expect 29 initial batches. Force pagination and unprocessed items. A missing household blocks publication even if another ID keeps the count at 703. |
| Active enrollment | The small fixture needs three results. If the only child of one full-fixture household has yet to join, expect 702. Include households with zero offers. |
| 09:00 fallback | At 09:00 without a publication, return FALLBACK and the original timetable. Cancel absent teachers’ lessons and omit their links. Keep normal role restrictions. No allocations, outcomes, totals or history entry. |
| Phase | Return OPEN, GENERATING, PUBLISHED or FALLBACK. A published schedule remains authoritative after 09:00. OPEN after failure never reopens submissions. |
| Privacy | Parent cannot read another household; teacher only own lessons; coordinator no links or household data; joinUrl and names never in solver input or logs. |
| Full-scale sizing and performance | Measure largest item, Household Result writes, history reads, solver time per stage, checker and publish against expiresAt; document actual results. |

### Runtime settings

| Setting | Value |
| --- | --- |
| `api handler` | Timeout 29 seconds (under API Gateway's 30-second limit); default memory. |
| `runWorker handler` | Timeout 900 seconds; memory 10,240 MB (6 vCPUs); asynchronous retries 0. |
| `DEMO_OFFSET_SECONDS` | Signed integer, default 0. Configure the same value on api and runWorker in the demo environment only. |
| `expiresAt` | min(startedAt + 14 minutes, 09:00 IST). |
| `MIN_RUN_MS` | 180,000: no start when less than this remains before 09:00. |
| `RESERVE_MS` | 60,000: time kept after solving for checking, saving and publishing. |
| `SOLVER_MAX_BUDGET_MS` | 15,000 today (the solver's cap); raise to match the solver once it accepts longer budgets. |
| `Dataset.policy` | maxConsecutive 2; accessLossBps 100. |

### Solver and checker dependencies

These are integration dependencies owned by the solver and checker teammates. The current package constraints affect what the backend can demonstrate. Preserve the documented publication checks while those dependencies are outstanding.

| Dependency | Today | Needed |
| --- | --- | --- |
| More than one teacher per subject | The solver accepts exactly four teachers (one per subject), so the full-scale dataset is rejected as INVALID_INPUT. | Accept five or six teachers per subject (`school.py`, `specialist._validate`). |
| No teacher span limit | The solver enforces a 360-minute span and requires maxSpanMinutes = 360 in the policy. | Remove the span rule and the field; then drop maxSpanMinutes from the adapter. |
| Full-scale solve time | In a probe with 1,000 pupils, the first stage alone was not proven within 8 minutes (best 3,594 offers against a bound of 3,914), so a run would end SOLVER_TIMEOUT. | Stage timing that returns a usable result within the worker's budget; accept budgets above 15,000 ms; allow more than one worker to use the 6 vCPUs. |
| Checker module | Not delivered; runs fail closed with VALIDATION_FAILED. | `check(request, output)` returning a CheckReport as in stage 5. |

### Implementation checklist

- [ ] Load the small and full-scale fixtures; measure item sizes and timings, including prior-four-day reads and partial write handling.
- [ ] Implement the api and runWorker handlers in one container image with the solver package, plus DynamoDB, Cognito and API Gateway.
- [ ] Implement and test the adapter against the solver package using the small fixture's expected results.
- [ ] Test all authorization paths, cutoffs, the save/start race, concurrency, retries, expiry, async worker behaviour, publication visibility and the 09:00 fallback.

**Publication rule.** Only the worker that claims the run may stage its results. Publish only after independent validation and verification of every active household. If nothing is published at 09:00 IST, return `FALLBACK`. Only published outcomes feed future fairness scores.
