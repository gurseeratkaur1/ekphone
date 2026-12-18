# EkPhone frontend | Integration guide for T1, T2 and T4

This is everything the backend needs to match so the React app works on the first deploy. The frontend already runs end to end against an in-browser mock that follows the same contract, so you can click through every screen today and compare it with what your Lambda returns.

**One rule:** the contract is [`frontend/src/api/types.ts`](../frontend/src/api/types.ts). If a field name or shape differs from what the Lambda sends, change one side, then run `npm run build` in `frontend/`: TypeScript lists every screen that breaks.

---

## 1. Run it

```powershell
cd frontend
npm install
npm run dev            # mock backend in the browser, http://localhost:5180
```

Sign-in shows every demo account. Pick the demo day first (Example A, B · history 1, B · history 2, and B · history 1 on 21 Jan for example C). **Reset demo data** at the bottom of the sign-in page wipes the mock.

Against the real backend:

```powershell
copy .env.example .env.local   # then fill in the values below
npm run dev:api
```

| Variable | Example | Owner |
|---|---|---|
| `VITE_MOCK` | `0` | T3 |
| `VITE_API_BASE` | `https://abc123.execute-api.ap-south-1.amazonaws.com` (no trailing slash) | T1 |
| `VITE_COGNITO_REGION` | `ap-south-1` | T1 |
| `VITE_COGNITO_CLIENT_ID` | app client id, **no client secret** | T1 |
| `VITE_DEMO_COPIES` | `A:Example A:2026-01-19,B1:Example B · history 1:2026-01-19\|2026-01-21,B2:Example B · history 2:2026-01-19` | T1/T4 |

`VITE_DEMO_COPIES` is `copyId:label:date1|date2`, comma separated. It only feeds the "Demo day" pickers. The server still decides which copies each account may read.

Other checks:

```powershell
npm run build            # typecheck + production build into dist/
npm run check:fixtures   # mock solver vs LLD §10 expected scores (A, B1, B2, S09 free, C)
```

---

## 2. How the frontend is wired

```
src/api/types.ts      the wire contract (read this first)
src/api/http.ts       real client: adds Bearer token + ?copyId=&date= to every call
src/api/cognito.ts    sign-in (InitiateAuth, USER_PASSWORD_AUTH), no SDK
src/api/mock/         in-browser backend with the same routes, guards and error codes
src/api/session.ts    token + current copy/date, memory only
src/lib/session.tsx   loads GET /day once per (account, copy, date) and shares it
src/screens/…         parent/, teacher/, coordinator/, SignIn.tsx
```

- Screens import `api` from `src/api` and nothing else. `VITE_MOCK=1` swaps in the mock.
- **The role always comes from `GET /day`**, never from the client. After sign-in the app calls `GET /day` and routes to `/parent`, `/teacher` or `/coordinator` based on `role`.
- After every write the screen re-reads `GET /day`. There is no client-side cache to invalidate and no websocket. The refresh icon in the header re-reads too.
- The access token lives in memory only (HLD §02). A browser reload signs the user out with the real backend. (The mock keeps its fake session across reloads for demo convenience.)

---

## 3. Auth (T1)

1. Cognito user pool with one app client: **no client secret**, `ALLOW_USER_PASSWORD_AUTH` and `ALLOW_REFRESH_TOKEN_AUTH` enabled.
2. Create the seeded users with permanent passwords, otherwise sign-in returns a `NEW_PASSWORD_REQUIRED` challenge the UI does not handle:
   ```powershell
   aws cognito-idp admin-set-user-password --user-pool-id <pool> --username parent.sharma --password <pw> --permanent
   ```
3. The app sends the **access token**: `Authorization: Bearer <AccessToken>`.
4. API Gateway JWT authorizer: issuer `https://cognito-idp.<region>.amazonaws.com/<poolId>`, audience = the app client id (access tokens carry `client_id`, not `aud`; API Gateway HTTP APIs check `client_id` for access tokens).
5. **Scope:** HLD §02 says "require an access-token scope". USER_PASSWORD_AUTH access tokens only carry `aws.cognito.signin.user.admin`. Either require that scope on the routes, or skip the scope check. A custom resource-server scope needs the Hosted UI / OAuth flow, which this UI does not use.
6. Lambda maps `sub` → `USER#sub / SCOPE#…` (LLD §05). Suggested demo users, matching the mock: `parent.sharma` (H1), `parent.verma` (H2, B copies only), `teacher.iyer` (T1), `teacher.khan` (T2), `teacher.rao` (T3), `coordinator.mehta`.

### CORS on the HTTP API

| Setting | Value |
|---|---|
| Allow origins | the Amplify URL and `http://localhost:5180` |
| Allow methods | `GET, PUT, POST, OPTIONS` |
| Allow headers | `authorization, content-type` |
| Expose headers | `retry-after` |
| Max age | `600` |

---

## 4. Routes the UI calls

Every request carries `?copyId=<id>&date=<YYYY-MM-DD>`. Bodies are JSON. Responses must be JSON (or empty with 204). Send `Cache-Control: no-store`.

| UI action | Method and path | Body | Success response |
|---|---|---|---|
| Any screen loads or refreshes | `GET /day` | – | `ParentDay`, `TeacherDay` or `CoordinatorDay` (§5) |
| Parent saves children + busy times | `PUT /availability` | `{expectedInputVersion, confirmed: true, linkedChildIds, blockedSlots}` | `{inputVersion, freeCount}` |
| Teacher confirms window | `PUT /availability` | `{expectedInputVersion, confirmed: true, excludedSlots}` | `{inputVersion, permittedCount}` |
| Coordinator clicks Compare | `POST /runs` | `{requestId, expectedInputVersion}` | `RunDetail` |
| Compare page reloads | `GET /runs/{runId}` | – | `RunDetail` |
| Approve | `POST /runs/{runId}/approve` | `{expectedInputVersion}` | `{runId, inputVersion, approvedAt}` |
| Publish (after a confirm sheet) | `POST /runs/{runId}/publish` | `{expectedInputVersion, requestId}` | `{publishedRunId, publishedAt}` |
| Parent picks another child | `PUT /turns/{slot}` | `{publishedRunId, childId}` | `{slot, childId}` |
| Parent requests missed work | `PUT /lessons/{lessonId}/requests/{childId}` | `{publishedRunId}` | `MissedWork` |
| Teacher shares material | `PUT /lessons/{lessonId}/material` | `{publishedRunId, resourceId}` | `{lessonId, shared: true}` |

Notes:

- `POST /runs` is **synchronous**: the UI shows a spinner with a timer ("usually under 5 s") until it returns. Returning **202 with `Retry-After`** is also handled: the client waits and replays the same request (same `requestId`).
- `requestId` is a fresh UUID per Compare click. For Publish the UI generates one UUID when the approval bar mounts and **reuses it on retries**, so a lost response replays instead of publishing twice.
- `RunDetail` from `POST /runs` should be the same shape as `GET /runs/{id}`.

---

## 5. Response shapes, field by field

Full types are in `types.ts`. Below: what each field drives on screen, and which fields **go beyond the LLD** (marked ★). Please add the ★ fields or tell T3 to drop them.

### Common to every `GET /day`

| Field | Used for |
|---|---|
| `scope {schoolId, copyId, date}` | header, page subtitles |
| `role` | routing. Must be `parent`, `teacher` or `coordinator` |
| `schoolName` ★, `displayName` ★ | header and account menu ("Sharma family", "Ms Iyer", "Mrs Mehta") |
| `inputVersion` | sent back as `expectedInputVersion` on every write |
| `state` | `collecting` · `ready` · `solving` · `checked` · `approved` · `published` |
| `publishedRunId`, `publishedAt` (ISO UTC) | switches parent/teacher to the after-publication screens |
| `now` ★ `"08:55"` | demo clock (IST) used to pick the "Next" lesson |
| `slots[]` ★ `{id, start, liveEnd, reservedEnd}` | every time label. `start "09:00"`, `liveEnd "09:30"`, `reservedEnd "09:45"`. The UI never hard-codes times. |

### Parent (`role: "parent"`)

| Field | Screen |
|---|---|
| `household {id, name}` | header |
| `children[] {id, name, sectionId}` | Step 1 list, names everywhere |
| `confirmed`, `linkedChildIds`, `blockedSlots`, `freeCount` | Step 1/2 initial state and the "You're all set" screen |
| `published` | `null` until published. Then: |
| `published.lessons[]` | All lessons list. One entry per linked child per lesson, **including clashes and busy blocks** |
| ↳ `lessonId, childId, slot, subject, sectionId, teacherName ★, joinUrl` | row text and Join link (always present) |
| ↳ `suggested` | "suggested" label in the choose sheet |
| ↳ `holdsPhone` ★ | yellow phone token. = private choice if any, else the suggestion; false in a busy block |
| ↳ `clashWith` ★ `childId[]` | "2 lessons at once" |
| ↳ `phoneBusy` ★ | "phone busy" label |
| ↳ `canChoose` ★ | shows **Choose another child** (free block and 2+ linked lessons) |
| ↳ `request` `{status: "requested"\|"shared", requestedAt, material {title, url} \| null}` | "Missed work asked/ready", Missed work tab |
| `published.next` `{childId, lessonId, slot, subject, joinUrl, handover {childId, slot} \| null}` | the Next card |
| `published.finished` ★ | "All lessons are over for today" |
| `published.explanations[]` ★ `{slot, text}` | one sentence under each clash, from **this household's** history only, e.g. "Kabir was offered fewer turns over the last four closure days." |

Easiest for T1: build `holdsPhone`, `canChoose`, `next`, `explanations` in `views.day()` exactly as LLD §08 describes. The mock's `parentView()` in `src/api/mock/index.ts` is a working reference (about 70 lines).

### Teacher (`role: "teacher"`)

| Field | Screen |
|---|---|
| `teacher {id, name, sectionIds}` | header |
| `presetSlots`, `excludedSlots`, `confirmed`, `permittedCount` | teaching window picker |
| `published.lessons[] {lessonId, slot, subject, sectionId, joinUrl, requests[] {childId, childLabel, requestedAt}, material {resourceId, title, url} \| null, resources[] {id, title}}` | Your lessons. `resources` ★ is the pre-approved list for that lesson; the teacher picks one, once |

No household availability, choices or history in this view.

### Coordinator (`role: "coordinator"`)

| Field | Screen |
|---|---|
| `responses.households[] {id, name, childCount, confirmed, freeCount}` | Responses table |
| `responses.teachers[] {id, name, sectionIds, confirmed, permittedCount}` | Responses table |
| `missing[]` ★ display names | "Waiting for …", disables Compare |
| `activeRunId`, `reviewRunId` | Compare page loads `GET /runs/{reviewRunId}` |
| `approval {runId, inputVersion, approvedAt} \| null` | switches Approve → Publish |
| `history[]` ★ `{date, runId}` | "Fairness history the next comparison reads" |

### `RunDetail`

| Field | Screen |
|---|---|
| `runId, inputVersion, createdAt, durationMs ★` | page subtitle. If `inputVersion` ≠ day's, the UI shows "A response changed after this comparison" and hides Approve |
| `actionable` | Approve only when true |
| `checker {status, checks, violations[] {code, message}}` | red banner when `FAIL`, Approve disabled |
| `variants[]` (always three: `original`, `stagger`, `optimized`) | the three cards |
| ↳ `available`, `reason` | "Not available. Mr Khan: 390 minutes from first start to last end (limit 360)" |
| ↳ `access`, `required`, `shortfall`, `moved[] {lessonId, from, to}` | card numbers |
| ↳ `clashes[] {householdId, householdName, slot, childIds, suggestedChildId}` | card count, grid outline, "What families face" |
| ↳ `blockedMisses[] {childId, lessonId, slot}` | "can't join: phone busy" lines |
| ↳ `householdDeltas[] {householdId, name, delta \| null}` | "Turns compared with original" |
| ↳ `placements[] {lessonId, sectionId, subject, teacherName, slot, originalSlot}` | timetable grid (moved lessons are dark, original time dashed) |
| ↳ `turns[] {childId, lessonId, slot}` | yellow phone tokens in each family lane |
| ↳ `children[]` ★ `{childId, name, householdId, priorRequired, priorTurns, todayRequired, todayTurns, target, shortfall}` | Fairness by child table. This is the checker's recomputed per-child data; it makes example C verifiable on screen |
| ↳ `tiedWith[]` ★ | "Tied with simple stagger" |
| `households[]` ★ `{id, name, childIds, blockedSlots}` | one phone lane per family in the grid |
| `childNames` ★ `{childId: name}` | labels |
| `history[]` ★ `{date, runId}` | "From 16 Jan, 12 Jan, …" |

Privacy note for T1: `children[]`, `households[].blockedSlots` and `childNames` are coordinator-only. Never put them in parent or teacher views.

---

## 6. Errors: what the UI does with each status

Send `{code, message, traceId?, details?}`. `message` should be short and human for 422; for other statuses the UI uses its own wording.

| Status | UI behaviour |
|---|---|
| 400 | shows `message` |
| 401 | "Your sign-in expired. Sign in again." |
| 403 / 404 | "You don't have access to this." |
| **409** | re-reads `GET /day` automatically, then shows "Something changed since you loaded this page. It has been refreshed." Use it for stale `expectedInputVersion`, closed edits after publication, stale `publishedRunId`, and material already shared |
| **422** | shows `message` verbatim. Use for `MISSING_RESPONSES` ("Waiting for Verma family.") and infeasible timetables |
| 500 | shows `message` |
| 503 | "The service is busy. Try again in a moment." |
| 504 | "The timetable took too long to compute. Try again." with a Run again button |
| network failure | "Can't reach the server. Check the connection." |

A checker rejection is **not** an HTTP error: return 200 with `checker.status: "FAIL"` and the violations, and do not set `reviewRunId`. The UI shows the plans, a red banner and no Approve button.

---

## 7. State → screen map

| `state` | Parent | Teacher | Coordinator |
|---|---|---|---|
| collecting | Step 1 → Step 2 → "You're all set" | Teaching window | Responses with "Waiting for …"; Compare disabled |
| ready | same, editable | same, editable | Compare enabled |
| solving | same | same | spinner (only while the request is open) |
| checked | same | same | three plans, Approve |
| approved | same | same | Publish (confirm sheet) |
| published | Today + Missed work tabs | Your lessons | Published plan, link to next closure date |

Any availability save before publication must clear `reviewRunId` and `approval` and bump `inputVersion` (LLD §06). The UI relies on that to hide stale results.

---

## 8. Acceptance checklist against the deployed API (T4)

Run each in the deployed app. The mock already passes all of them.

- [ ] **A**: Sharma family enters busy 10:30, 11:15, 12:00, 14:45 → free 6 of 10. Coordinator compares: Original 2 of 6, Stagger 6 of 6, Optimized 6 of 6, "Tied", 4 moved. Publish. Parent sees Meera 09:00 → handover Ananya 13:15 → Kabir 15:30.
- [ ] **B1**: Original 7/8 · shortfall 2 · 0 moved, Stagger 7/8 · 3 · 1, Optimized = Original. Clash at 09:00, suggest Kabir. Parent explanation: "Kabir was offered fewer turns…".
- [ ] **B2**: Original 7/8 · 3 · 0, Stagger 7/8 · 2 · 1, Optimized = Stagger (Maths 15:30). Verma family −1.
- [ ] **S09 free**: Verma parent frees 15:30 before publishing → Optimized 8/8. Restore and compare again.
- [ ] **Stale review**: compare, then change a parent's busy time → coordinator sees "A response changed…" and cannot approve.
- [ ] **C**: publish B1, retry publish (same result, no second history row), parent switches 09:00 to Meera, open 21 Jan: Fairness table shows Meera 7/8, Kabir 6/8, Riya 5/8 earlier turns, history "19 Jan, 16 Jan, 12 Jan, 7 Jan". Compare twice without publishing: totals unchanged.
- [ ] **Missed work**: parent requests Meera English → Ms Iyer sees it under 09:00, shares a worksheet → parent's Missed work shows Open.
- [ ] **Privacy**: a teacher's `GET /day` contains no blocked slots or choices; parent views contain no other household.
- [ ] Cold and warm Compare timings recorded (the page subtitle shows `durationMs`).

---

## 9. Deploy on Amplify Hosting (T1)

- App root: `frontend`
- Build: `npm ci && npm run build`, output `dist`
- Environment variables: the `VITE_*` values from §1 (`VITE_MOCK=0`)
- Rewrite for the single-page app: source `</^[^.]+$|\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp)$)([^.]+$)/>`, target `/index.html`, type `200 (Rewrite)`

---

## 10. Who does what

| Teammate | To do for the frontend to work |
|---|---|
| **T1** Cloud & backend | Cognito client + seeded users (§3), CORS, the 9 routes (§4), role views with ★ fields (§5), error codes (§6), Amplify (§9) |
| **T2** Scheduling engine | Produce the `Variant` fields in §5 from CP-SAT output; illegal baselines as `available: false` + a one-line `reason` naming teacher/lesson and rule; per-child `children[]` and `tiedWith` from the checker's recomputed numbers |
| **T4** Product & integration | Run §8 on the deployed URL, record timings, own `VITE_DEMO_COPIES` for the demo script |
| **T3** Frontend | Keep `types.ts` in sync with whatever T1 ships; fix UI issues from §8 |

The mock solver (`src/api/mock/solver.ts`) is a brute-force reference that reproduces LLD §10's scores. T2 and T4 can diff the real solver's output against it for the four fixtures.

## 11. Known limits

- Cognito: no forgotten-password or new-password challenge screens. Seed permanent passwords.
- Token refresh is not implemented; an expired token (1 h default) shows "Your sign-in expired".
- English only, per the brief. All strings are in the screen files, ready to extract.
- Mock-only failure switches for demos: add `?mockFail=timeout` or `?mockFail=checker` to the Compare URL.
