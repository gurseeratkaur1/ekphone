# EkPhone | Wireframes and user workflows (T3)

The built screens live in `frontend/`. Run `npm run dev` there and open the URL; the sign-in page lists every demo account, so each screen below is two clicks away. This file is the map.

## Design language in one page

| Decision | Choice | Why |
|---|---|---|
| Type | Atkinson Hyperlegible Next (400/500/700) | Designed for low-vision legibility. Parents read this on small, cheap phones. Distinct 0/O, 1/l/I. |
| Canvas | `#F4F4F1` warm grey, white surfaces, 1px borders, no card shadows | Calm, same feel as the AP Desk app. Shadow only on things that float (sheet, toast). |
| Accent | Ink navy `#1F3A5F`: primary button, links, selected nav | One accent. Never decoration. |
| Phone token | Yellow `#F5C542` chip with a phone glyph | The single signature element. It marks *who holds the phone* in a block. Nothing else is yellow. |
| Status | ok green, warn ochre, risk red, always with icon + words | Colour never carries meaning alone. |
| Signature component | **Day strip**: ten blocks S01–S10 left to right, a gap for lunch | The same strip is the parent's availability picker, the teacher's window, and each row of the coordinator's timetable. Learn it once. |
| Times | Parents and teachers see `09:00`, never `S01`. Coordinator sees both. | Block codes are internal. |
| Copy | Sentence case, verbs on buttons, no exclamation marks, no emoji | Same voice as AP Desk. |

## Roles and routes

```
/sign-in                      all
/parent                       parent  → redirects to the right step for the day state
/parent/children              parent  step 1  confirm linked children
/parent/phone                 parent  step 2  mark when the phone is busy
/parent/today                 parent  after publication  (home)
/parent/missed                parent  after publication  missed work
/teacher                      teacher → window (before) or lessons (after)
/teacher/window               teacher  confirm / exclude blocks
/teacher/lessons              teacher  timetable + requests + share material
/coordinator                  coordinator  responses (who has confirmed)
/coordinator/compare          coordinator  three timetables, approve, publish
/coordinator/published        coordinator  read-only published plan
```

Day state drives every screen: `collecting → ready → solving → checked → approved → published`.

## Workflow 1 · Parent before publication (mobile)

```
Sign in ─► Confirm children ─► Mark busy blocks ─► Saved, waiting for school
              (tick each)       (tap day strip)     (can still edit until publish)
```

### P1 Confirm children
```
┌──────────────────────────────┐
│ EkPhone            Sharma ▾  │
│ Step 1 of 2                  │
│ Are these your children?     │
│ ┌──────────────────────────┐ │
│ │ (M) Meera     Class 1A  ☑│ │
│ │ (A) Ananya    Class 3B  ☑│ │
│ │ (K) Kabir     Class 5C  ☑│ │
│ └──────────────────────────┘ │
│ Someone missing? Tell the    │
│ school office.               │
│ [        Yes, continue     ] │
└──────────────────────────────┘
```

### P2 When is the phone busy?
```
┌──────────────────────────────┐
│ ← Step 2 of 2                │
│ When is the phone busy?      │
│ Tap a time if no one at home │
│ can use the phone then.      │
│                              │
│  Morning                     │
│  [09:00 Free ] [09:45 Free ] │
│  [10:30 Busy▨] [11:15 Busy▨] │
│  [12:00 Busy▨]               │
│  — Lunch 12:45 –13:15 —      │
│  Afternoon                   │
│  [13:15 Free ] [14:00 Free ] │
│  [14:45 Busy▨] [15:30 Free ] │
│  [16:15 Free ]               │
│                              │
│ 6 of 10 times free           │
│ [ Phone is busy all day ]    │
│ [          Save          ]   │
└──────────────────────────────┘
```
Large two-column buttons (56px). The free count updates before saving, as the brief asks.

### P3 Waiting (saved, not yet published)
```
  ✓ Saved. 6 of 10 times free.
  The school will share today's timetable
  here once it is ready.
  [ Change busy times ]   [ Refresh ]
```

## Workflow 2 · Parent after publication (mobile, home)

```
Today ─► Next up (child, time, subject, Join) ─► handover line
      ├► Clash row ─► Choose another child (sheet) ─► saved privately
      └► Lesson row ─► Request missed work ─► Missed work tab shows link when shared
```

### P4 Today
```
┌──────────────────────────────┐
│ Today · Mon 19 Jan           │
│ ┌──────────────────────────┐ │
│ │ NEXT                      │ │
│ │ ▣ Kabir has the phone     │ │  ← yellow phone token
│ │ 09:00  Maths · 5C         │ │
│ │ [        Join lesson    ] │ │
│ │ Then: Meera at 09:45      │ │  ← handover
│ └──────────────────────────┘ │
│ All lessons                  │
│ 09:00 ▣Kabir  Maths      Join│
│       Meera  English  ⚠ same │
│       time · Choose another  │
│       child · Request work   │
│ 09:45 ▣Meera  Maths      Join│
│ 13:15 ▣Ananya Maths      Join│
│ ...                          │
│ Why Kabir? He was offered    │
│ fewer turns over the last    │
│ four closure days.           │
│ [Today]          [Missed work]│ ← bottom tabs
└──────────────────────────────┘
```
Every lesson keeps its Join link, even in a clash. The explanation uses only this family's data.

### P5 Missed work
```
  Meera · English · 09:00      Requested
                               Waiting for teacher
  Kabir · Maths · 09:00        Material ready → Open
```

## Workflow 3 · Teacher

```
Before: Sign in ─► Teaching window (tap to exclude) ─► Confirm
After:  Sign in ─► My lessons ─► requests under each lesson ─► Share material (pick approved resource)
```

### T1 Teaching window
```
  Your teaching window today
  Tap a time you cannot teach.
  [09:00 ✓] [09:45 ✓]   …   [15:30 ✓] [16:15 ✓]
  Greyed = outside the school's preset window.
  4 times you can teach        [ Confirm ]
```

### T2 My lessons (published)
```
  5C · Ms Rao
  ┌ 09:00  Maths ────────────────────────────┐
  │ Join link                                │
  │ 1 missed-work request: Meera             │
  │ [ Share material ▾ ]  (approved list)    │
  └──────────────────────────────────────────┘
  ┌ 12:00  Environmental Studies ────────────┐
  │ No requests                              │
  └──────────────────────────────────────────┘
```
No household phone schedules are ever shown to teachers.

## Workflow 4 · Coordinator (desktop first)

```
Responses ─► Compare (3 timetables) ─► Approve optimized ─► Publish ─► Published view
   ▲              │ checker FAIL / timeout → error banner + Run again
   └── a saved edit by any parent/teacher clears review + approval (banner)
```

### C1 Responses
```
┌Sidebar────┐ Responses · Mon 19 Jan · Copy B1
│ Responses │ ┌──────────────────────────────────────────┐
│ Compare   │ │ 2 of 3 households · 3 of 3 teachers       │
│ Published │ ├──────────────────────────────────────────┤
│           │ │ Sharma household  3 children  ✓ 10 free  │
│ Copy  B1▾ │ │ Verma household   1 child     ○ waiting  │
│           │ │ Ms Iyer  1A       ✓ 2 blocks             │
│           │ │ ...                                      │
│           │ └──────────────────────────────────────────┘
│           │ [ Compare timetables ] (disabled: 1 waiting)
```

### C2 Compare
```
 Compare · run r-8f2c · checked ✓
 ┌ Original ───────┐┌ Stagger ────────┐┌ Optimized  Recommended ┐
 │ 7 / 8 turns     ││ 7 / 8           ││ 7 / 8                  │
 │ shortfall 2     ││ shortfall 3     ││ shortfall 2            │
 │ 0 moved         ││ 1 moved         ││ 0 moved                │
 │ 1 clash         ││ 0 clashes       ││ 1 clash                │
 └─────────────────┘└─────────────────┘└────────────────────────┘
 Timetable (selected plan)        09:00 09:45 … 13:15 … 15:30 16:15
   1A Ms Iyer                     [Eng] [Mat]
   3B Mr Khan                                  [Mat][Eng]
   5C Ms Rao                      [Mat]       [EVS]
 Clashes:  Sharma · 09:00 · Meera and Kabir → suggest Kabir
 Families: Sharma −1 · Verma 0  (vs original)
 Checker: PASS · 14 checks
                                     [ Approve ]  then  [ Publish ]
```
Equal scores are labelled "Tied". Only Optimized can be approved. Illegal baselines show "Not available" plus the rule broken.

### C3 Published
Read-only version of C2 with publish time and run ID. Families and teachers refresh to see it.

## Error and edge states (all built)

| State | Where | Shows |
|---|---|---|
| Missing responses | Compare | Button disabled, list of who is waiting |
| Stale version (409) | Any save/approve/publish | "Someone changed the inputs. Reloaded." banner |
| Solver timeout / checker fail | Compare | Red note with reason, Run again |
| Baseline illegal | Compare column | "Not available" + rule ("T2 span 390 min > 360") |
| Not published yet | Parent/teacher after views | Waiting panel, never a draft |
| Phone busy all day | Parent P2 | 0 of 10 free, lessons still listed after publish |
| Sign out | all | Clears in-memory data |
