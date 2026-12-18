// In-browser mock of the Python Lambda. Same routes, same guards, same error
// codes as LLD §06–§08, so the UI behaves identically against the real API.
// State lives in localStorage so a reload keeps the demo; "Reset demo data"
// on the sign-in page wipes it.
import type {
  Api, AvailabilityBody, CoordinatorDay, DayState, DayView, MissedWork, ParentDay, ParentLesson,
  RunDetail, SlotId, TeacherDay, TeacherLesson, Variant,
} from "../types";
import { ApiError } from "../errors";
import { getSession } from "../session";
import {
  ACCOUNTS, COPY_SEEDS, DAILY, H2_BLOCKED, HISTORY_DATES, SCHOOL, SLOT_IDS, START_MIN, hhmm, startOf, type Account, type Rules,
} from "./fixtures";
import { compare, domain } from "./solver";

// ---------- storage ----------
interface Day {
  inputVersion: number;
  households: Record<string, { confirmed: boolean; linkedChildIds: string[]; blocked: SlotId[] }>;
  teachers: Record<string, { confirmed: boolean; excluded: SlotId[] }>;
  activeRunId: string | null;
  reviewRunId: string | null;
  approval: { runId: string; inputVersion: number; approvedAt: string } | null;
  publishedRunId: string | null;
  publishedAt: string | null;
  choices: Record<string, Record<string, string>>; // household → slot → childId
  requests: Record<string, Record<string, string>>; // lesson → child → at
  materials: Record<string, string>; // lesson → resourceId
  receipts: Record<string, string>; // requestId → runId
  runCounter: number;
}
interface Copy {
  rules: Rules;
  days: Record<string, Day>;
  history: Record<string, { runId: string; counts: Record<string, { required: number; suggested: number }> }>;
  runs: Record<string, RunDetail>;
}
interface Db {
  copies: Record<string, Copy>;
}

const KEY = "ekphone.mockdb.v1";
let db: Db = load();

function seedCopy(copyId: string): Copy {
  const seed = COPY_SEEDS[copyId];
  const history: Copy["history"] = {};
  HISTORY_DATES.forEach((date, i) => {
    const counts: Copy["history"][string]["counts"] = {};
    for (const c of seed.rules.children) counts[c.id] = { required: 2, suggested: DAILY[seed.priorTotals[c.id]][i] };
    history[date] = { runId: `seed-${copyId}-${date}`, counts };
  });
  return { rules: seed.rules, days: {}, history, runs: {} };
}

function seedDay(copyId: string, rules: Rules): Day {
  const h1 = COPY_SEEDS[copyId]?.h1Confirmed ?? true;
  const households: Day["households"] = {};
  for (const h of rules.households) {
    const confirmed = h.id === "H1" ? h1 : true;
    households[h.id] = { confirmed, linkedChildIds: confirmed ? h.childIds : [], blocked: h.id === "H2" ? H2_BLOCKED : [] };
  }
  const teachers: Day["teachers"] = {};
  for (const t of rules.teachers) teachers[t.id] = { confirmed: true, excluded: [] };
  return {
    inputVersion: 1, households, teachers, activeRunId: null, reviewRunId: null, approval: null,
    publishedRunId: null, publishedAt: null, choices: {}, requests: {}, materials: {}, receipts: {}, runCounter: 0,
  };
}

function load(): Db {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "null");
    if (v?.copies) return v;
  } catch {
    /* fresh */
  }
  return { copies: {} };
}
const save = () => localStorage.setItem(KEY, JSON.stringify(db));

export function resetMock() {
  db = { copies: {} };
  save();
}

// ---------- auth + scope ----------
export const MOCK_ACCOUNTS = ACCOUNTS;

interface Ctx {
  acc: Account;
  copyId: string;
  date: string;
  copy: Copy;
  day: Day;
}

function ctx(): Ctx {
  const s = getSession();
  const acc = ACCOUNTS.find((a) => a.token === s?.token);
  if (!s || !acc) throw new ApiError(401, { code: "UNAUTHENTICATED", message: "Sign in again." });
  if (!acc.copies.includes(s.copyId) || !COPY_SEEDS[s.copyId]) throw new ApiError(403, { code: "FORBIDDEN", message: "No access to this copy." });
  db.copies[s.copyId] ??= seedCopy(s.copyId);
  const copy = db.copies[s.copyId];
  copy.days[s.date] ??= seedDay(s.copyId, copy.rules);
  return { acc, copyId: s.copyId, date: s.date, copy, day: copy.days[s.date] };
}

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));
const now = () => new Date().toISOString();
const need = (cond: unknown, status: number, code: string, message: string) => {
  if (!cond) throw new ApiError(status, { code, message, traceId: `mock-${Math.random().toString(36).slice(2, 8)}` });
};
const role = (c: Ctx, r: Account["role"]) => need(c.acc.role === r, 403, "FORBIDDEN", "Not allowed for this role.");
const failMode = () => new URLSearchParams(location.search).get("mockFail");

// ---------- derived ----------
function stateOf(d: Day): DayState {
  if (d.publishedRunId) return "published";
  if (d.approval) return "approved";
  if (d.reviewRunId) return "checked";
  if (d.activeRunId) return "solving";
  const all = Object.values(d.households).every((h) => h.confirmed) && Object.values(d.teachers).every((t) => t.confirmed);
  return all ? "ready" : "collecting";
}

function priorRows(c: Ctx) {
  return Object.entries(c.copy.history)
    .filter(([date]) => date < c.date)
    .sort(([a], [b]) => (a < b ? 1 : -1))
    .slice(0, 4);
}

function priorTotals(c: Ctx) {
  const out: Record<string, { required: number; suggested: number }> = {};
  for (const ch of c.copy.rules.children) out[ch.id] = { required: 0, suggested: 0 };
  for (const [, row] of priorRows(c)) {
    for (const [cid, v] of Object.entries(row.counts)) {
      if (!out[cid]) continue;
      out[cid].required += v.required;
      out[cid].suggested += v.suggested;
    }
  }
  return out;
}

function slotsView() {
  return SLOT_IDS.map((id, i) => ({ id, start: hhmm(START_MIN[i]), liveEnd: hhmm(START_MIN[i] + 30), reservedEnd: hhmm(START_MIN[i] + 45) }));
}

function base(c: Ctx, displayName: string) {
  return {
    scope: { schoolId: SCHOOL.id, copyId: c.copyId, date: c.date },
    schoolName: SCHOOL.name,
    displayName,
    inputVersion: c.day.inputVersion,
    state: stateOf(c.day),
    publishedRunId: c.day.publishedRunId,
    publishedAt: c.day.publishedAt,
    now: "08:55",
    slots: slotsView(),
  };
}

function publishedOptimized(c: Ctx): Variant | null {
  if (!c.day.publishedRunId) return null;
  const run = c.copy.runs[c.day.publishedRunId];
  need(run, 500, "PUBLISHED_RUN_MISSING", "Published plan could not be read.");
  return run.variants.find((v) => v.variant === "optimized")!;
}

const joinUrl = (lessonId: string, date: string) => `https://meet.example.org/ekphone/${date}/${lessonId}`;
const resourcesFor = (lessonId: string, subject: string, sectionId: string) => [
  { id: `${lessonId}-WS`, title: `${subject} worksheet · ${sectionId}` },
  { id: `${lessonId}-REC`, title: `Recorded lesson · ${subject}` },
];
const resourceUrl = (resourceId: string) => `https://resources.example.org/${resourceId.toLowerCase()}`;
function resourceTitle(c: Ctx, resourceId: string) {
  for (const l of c.copy.rules.lessons) {
    const r = resourcesFor(l.id, l.subject, l.sectionId).find((x) => x.id === resourceId);
    if (r) return r.title;
  }
  return resourceId;
}

function missedWork(c: Ctx, lessonId: string, childId: string): MissedWork | null {
  const at = c.day.requests[lessonId]?.[childId];
  if (!at) return null;
  const rid = c.day.materials[lessonId];
  return { status: rid ? "shared" : "requested", requestedAt: at, material: rid ? { title: resourceTitle(c, rid), url: resourceUrl(rid) } : null };
}

// ---------- views ----------
function parentView(c: Ctx): ParentDay {
  const hid = c.acc.assignedId!;
  const home = c.copy.rules.households.find((h) => h.id === hid);
  need(home, 403, "FORBIDDEN", "This household is not part of this copy.");
  const resp = c.day.households[hid];
  const children = c.copy.rules.children.filter((ch) => ch.householdId === hid).map(({ id, name, sectionId }) => ({ id, name, sectionId }));
  const v: ParentDay = {
    ...base(c, home!.name),
    role: "parent",
    household: { id: hid, name: home!.name },
    children,
    confirmed: resp.confirmed,
    linkedChildIds: resp.linkedChildIds,
    blockedSlots: resp.blocked,
    freeCount: SLOT_IDS.length - resp.blocked.length,
    published: null,
  };
  const opt = publishedOptimized(c);
  if (!opt) return v;

  const linked = new Set(resp.linkedChildIds);
  const choices = c.day.choices[hid] ?? {};
  const lessons: ParentLesson[] = [];
  for (const ch of children.filter((x) => linked.has(x.id))) {
    for (const p of opt.placements.filter((x) => x.sectionId === ch.sectionId)) {
      lessons.push({
        lessonId: p.lessonId, childId: ch.id, slot: p.slot, subject: p.subject, sectionId: p.sectionId, teacherName: p.teacherName,
        joinUrl: joinUrl(p.lessonId, c.date),
        suggested: opt.turns.some((t) => t.childId === ch.id && t.lessonId === p.lessonId),
        holdsPhone: false, clashWith: [], phoneBusy: resp.blocked.includes(p.slot), canChoose: false,
        request: missedWork(c, p.lessonId, ch.id),
      });
    }
  }
  lessons.sort((a, b) => a.slot.localeCompare(b.slot) || a.childId.localeCompare(b.childId));
  for (const l of lessons) {
    const same = lessons.filter((x) => x.slot === l.slot);
    l.clashWith = same.filter((x) => x.childId !== l.childId).map((x) => x.childId);
    l.canChoose = !l.phoneBusy && same.length > 1;
    const holder = l.phoneBusy ? null : choices[l.slot] ?? same.find((x) => x.suggested)?.childId ?? null;
    l.holdsPhone = holder === l.childId;
  }
  const nowMin = 8 * 60 + 55;
  const holders = SLOT_IDS.map((s) => lessons.find((l) => l.slot === s && l.holdsPhone)).filter(Boolean) as ParentLesson[];
  const upcoming = holders.filter((l) => startOf(l.slot) + 30 > nowMin);
  const nx = upcoming[0];
  const hand = nx ? upcoming.find((l) => l.childId !== nx.childId) : undefined;

  const prior = priorTotals(c);
  const name = (id: string) => children.find((x) => x.id === id)?.name ?? id;
  const explanations: { slot: SlotId; text: string }[] = [];
  for (const s of SLOT_IDS) {
    const here = lessons.filter((l) => l.slot === s);
    if (here.length < 2) continue;
    if (here[0].phoneBusy) {
      explanations.push({ slot: s, text: `The phone is busy at ${hhmm(startOf(s))}. Every lesson link still works, and you can ask for missed work.` });
      continue;
    }
    const sug = here.find((l) => l.suggested);
    if (!sug) continue;
    const others = here.filter((l) => l.childId !== sug.childId);
    const fewer = others.every((o) => prior[sug.childId].suggested < prior[o.childId].suggested);
    explanations.push({
      slot: s,
      text: fewer
        ? `${name(sug.childId)} was offered fewer turns over the last four closure days.`
        : `${name(sug.childId)} needs this turn to stay on track for 8 in 10 lessons.`,
    });
  }
  v.published = {
    lessons,
    next: nx ? { childId: nx.childId, lessonId: nx.lessonId, slot: nx.slot, subject: nx.subject, joinUrl: nx.joinUrl, handover: hand ? { childId: hand.childId, slot: hand.slot } : null } : null,
    finished: holders.length > 0 && upcoming.length === 0,
    explanations,
  };
  return v;
}

function teacherView(c: Ctx): TeacherDay {
  const t = c.copy.rules.teachers.find((x) => x.id === c.acc.assignedId)!;
  const resp = c.day.teachers[t.id];
  const preset = [...t.preset];
  const v: TeacherDay = {
    ...base(c, t.name),
    role: "teacher",
    teacher: { id: t.id, name: t.name, sectionIds: t.sectionIds },
    presetSlots: preset,
    excludedSlots: resp.excluded,
    confirmed: resp.confirmed,
    permittedCount: preset.filter((s) => !resp.excluded.includes(s)).length,
    published: null,
  };
  const opt = publishedOptimized(c);
  if (!opt) return v;
  const lessons: TeacherLesson[] = opt.placements
    .filter((p) => t.sectionIds.includes(p.sectionId))
    .sort((a, b) => a.slot.localeCompare(b.slot))
    .map((p) => {
      const rid = c.day.materials[p.lessonId];
      return {
        lessonId: p.lessonId, slot: p.slot, subject: p.subject, sectionId: p.sectionId, joinUrl: joinUrl(p.lessonId, c.date),
        requests: Object.entries(c.day.requests[p.lessonId] ?? {}).map(([cid, at]) => {
          const ch = c.copy.rules.children.find((x) => x.id === cid)!;
          return { childId: cid, childLabel: `${ch.name} · ${ch.sectionId}`, requestedAt: at };
        }),
        material: rid ? { resourceId: rid, title: resourceTitle(c, rid), url: resourceUrl(rid) } : null,
        resources: resourcesFor(p.lessonId, p.subject, p.sectionId),
      };
    });
  v.published = { lessons };
  return v;
}

function coordinatorView(c: Ctx): CoordinatorDay {
  const { rules } = c.copy;
  const households = rules.households.map((h) => {
    const r = c.day.households[h.id];
    return { id: h.id, name: h.name, childCount: h.childIds.length, confirmed: r.confirmed, freeCount: SLOT_IDS.length - r.blocked.length };
  });
  const teachers = rules.teachers.map((t) => {
    const r = c.day.teachers[t.id];
    return { id: t.id, name: t.name, sectionIds: t.sectionIds, confirmed: r.confirmed, permittedCount: t.preset.filter((s) => !r.excluded.includes(s)).length };
  });
  return {
    ...base(c, "Mrs Mehta"),
    role: "coordinator",
    responses: { households, teachers },
    missing: [...households.filter((h) => !h.confirmed).map((h) => h.name), ...teachers.filter((t) => !t.confirmed).map((t) => t.name)],
    activeRunId: c.day.activeRunId,
    reviewRunId: c.day.reviewRunId,
    approval: c.day.approval,
    history: priorRows(c).map(([date, r]) => ({ date, runId: r.runId })),
  };
}

// ---------- API ----------
export const mockApi: Api = {
  async getDay(): Promise<DayView> {
    await delay(220);
    const c = ctx();
    save();
    if (c.acc.role === "parent") return parentView(c);
    if (c.acc.role === "teacher") return teacherView(c);
    return coordinatorView(c);
  },

  async putAvailability(body: AvailabilityBody) {
    await delay(350);
    const c = ctx();
    need(c.acc.role !== "coordinator", 403, "FORBIDDEN", "Coordinators do not enter availability.");
    need(!c.day.publishedRunId, 409, "DAY_PUBLISHED", "Today's timetable is already published.");
    need(body.expectedInputVersion === c.day.inputVersion, 409, "STALE_VERSION", "Inputs changed. Reload.");
    need(body.confirmed === true, 400, "BAD_REQUEST", "confirmed must be true.");
    let out: { inputVersion: number; freeCount?: number; permittedCount?: number };
    if (c.acc.role === "parent") {
      need("blockedSlots" in body, 400, "BAD_REQUEST", "blockedSlots required.");
      const b = body as Extract<AvailabilityBody, { blockedSlots: SlotId[] }>;
      const home = c.copy.rules.households.find((h) => h.id === c.acc.assignedId)!;
      need(b.linkedChildIds.every((id) => home.childIds.includes(id)), 400, "BAD_CHILD", "Unknown child.");
      need(b.blockedSlots.every((s) => SLOT_IDS.includes(s)), 400, "BAD_SLOT", "Unknown block.");
      c.day.households[home.id] = { confirmed: true, linkedChildIds: [...b.linkedChildIds].sort(), blocked: [...new Set(b.blockedSlots)].sort() };
      out = { inputVersion: c.day.inputVersion + 1, freeCount: SLOT_IDS.length - new Set(b.blockedSlots).size };
    } else {
      need("excludedSlots" in body, 400, "BAD_REQUEST", "excludedSlots required.");
      const b = body as Extract<AvailabilityBody, { excludedSlots: SlotId[] }>;
      const t = c.copy.rules.teachers.find((x) => x.id === c.acc.assignedId)!;
      need(b.excludedSlots.every((s) => t.preset.includes(s)), 400, "BAD_SLOT", "You can only exclude blocks inside your window.");
      c.day.teachers[t.id] = { confirmed: true, excluded: [...new Set(b.excludedSlots)].sort() };
      out = { inputVersion: c.day.inputVersion + 1, permittedCount: t.preset.length - new Set(b.excludedSlots).size };
    }
    c.day.inputVersion += 1;
    c.day.activeRunId = null;
    c.day.reviewRunId = null;
    c.day.approval = null;
    save();
    return out;
  },

  async createRun({ requestId, expectedInputVersion }) {
    const c = ctx();
    role(c, "coordinator");
    const replay = c.day.receipts[requestId];
    if (replay && c.copy.runs[replay]) return c.copy.runs[replay];
    need(!c.day.publishedRunId, 409, "DAY_PUBLISHED", "Already published.");
    need(expectedInputVersion === c.day.inputVersion, 409, "STALE_VERSION", "Inputs changed. Reload.");
    const missing = coordinatorView(c).missing;
    need(!missing.length, 422, "MISSING_RESPONSES", `Waiting for ${missing.join(", ")}.`);
    const runId = `run-${c.copyId.toLowerCase()}-${c.date.slice(5).replace("-", "")}-${String(++c.day.runCounter).padStart(2, "0")}`;
    c.day.activeRunId = runId;
    c.day.reviewRunId = null;
    c.day.approval = null;
    save();
    const t0 = performance.now();
    await delay(900 + Math.random() * 500);
    const mode = failMode();
    if (mode === "timeout") {
      c.day.activeRunId = null;
      save();
      throw new ApiError(504, { code: "SOLVER_TIMEOUT", message: "Solver deadline reached." });
    }
    const blocked: Record<string, SlotId[]> = {};
    for (const [h, r] of Object.entries(c.day.households)) blocked[h] = r.blocked;
    const excluded: Record<string, SlotId[]> = {};
    for (const [t, r] of Object.entries(c.day.teachers)) excluded[t] = r.excluded;
    const inp = { rules: c.copy.rules, blocked, excluded, prior: priorTotals(c) };
    const variants = compare(inp);
    const opt = variants.find((v) => v.variant === "optimized")!;
    const fail = mode === "checker" || !opt.available;
    const run: RunDetail = {
      runId, inputVersion: c.day.inputVersion, createdAt: now(), durationMs: Math.round(performance.now() - t0), actionable: true,
      checker: fail
        ? {
            status: "FAIL", checks: 14,
            violations: opt.available
              ? [{ code: "SCORE_MISMATCH", message: "Shortfall reported 2, recomputed 3." }]
              : [{ code: "INFEASIBLE", message: opt.reason ?? "No legal timetable." }],
          }
        : { status: "PASS", checks: 14, violations: [] },
      variants,
      households: c.copy.rules.households.map((h) => ({ id: h.id, name: h.name, childIds: h.childIds, blockedSlots: c.day.households[h.id].blocked })),
      childNames: Object.fromEntries(c.copy.rules.children.map((ch) => [ch.id, ch.name])),
      history: priorRows(c).map(([date, r]) => ({ date, runId: r.runId })),
    };
    c.copy.runs[runId] = run;
    c.day.receipts[requestId] = runId;
    // A superseded or stale solve never becomes the review.
    if (c.day.activeRunId === runId && c.day.inputVersion === run.inputVersion) {
      c.day.activeRunId = null;
      c.day.reviewRunId = fail ? null : runId;
    }
    save();
    if (fail && !opt.available) throw new ApiError(422, { code: "INFEASIBLE", message: opt.reason ?? "No legal timetable." });
    return withActionable(c, run);
  },

  async getRun(runId) {
    await delay(150);
    const c = ctx();
    role(c, "coordinator");
    const run = c.copy.runs[runId];
    need(run, 404, "NOT_FOUND", "Run not found.");
    return withActionable(c, run);
  },

  async approve(runId, { expectedInputVersion }) {
    await delay(300);
    const c = ctx();
    role(c, "coordinator");
    const run = c.copy.runs[runId];
    need(run, 404, "NOT_FOUND", "Run not found.");
    need(!c.day.publishedRunId, 409, "DAY_PUBLISHED", "Already published.");
    need(expectedInputVersion === c.day.inputVersion && run.inputVersion === c.day.inputVersion, 409, "STALE_VERSION", "Inputs changed. Compare again.");
    need(c.day.reviewRunId === runId, 409, "NOT_CURRENT", "This is not the current comparison.");
    need(run.checker.status === "PASS", 422, "CHECK_FAILED", "The checker rejected this plan.");
    if (c.day.approval?.runId === runId) return { runId, inputVersion: c.day.approval.inputVersion, approvedAt: c.day.approval.approvedAt };
    c.day.approval = { runId, inputVersion: c.day.inputVersion, approvedAt: now() };
    save();
    return { runId, inputVersion: c.day.inputVersion, approvedAt: c.day.approval.approvedAt };
  },

  async publish(runId, { expectedInputVersion, requestId }) {
    await delay(450);
    const c = ctx();
    role(c, "coordinator");
    // Retry of a publish that already committed returns the stored publication.
    if (c.day.publishedRunId === runId) return { publishedRunId: runId, publishedAt: c.day.publishedAt! };
    need(!c.day.publishedRunId, 409, "DAY_PUBLISHED", "A different plan is already published.");
    need(expectedInputVersion === c.day.inputVersion, 409, "STALE_VERSION", "Inputs changed. Compare again.");
    need(c.day.approval?.runId === runId && c.day.approval.inputVersion === c.day.inputVersion, 409, "NOT_APPROVED", "Approve this plan first.");
    const run = c.copy.runs[runId];
    const opt = run.variants.find((v) => v.variant === "optimized")!;
    const counts: Record<string, { required: number; suggested: number }> = {};
    for (const ch of opt.children) counts[ch.childId] = { required: ch.todayRequired, suggested: ch.todayTurns };
    c.copy.history[c.date] ??= { runId, counts };
    c.day.publishedRunId = runId;
    c.day.publishedAt = now();
    c.day.receipts[requestId] = runId;
    save();
    return { publishedRunId: runId, publishedAt: c.day.publishedAt };
  },

  async putTurn(slot, { publishedRunId, childId }) {
    await delay(250);
    const c = ctx();
    role(c, "parent");
    need(c.day.publishedRunId && c.day.publishedRunId === publishedRunId, 409, "STALE_PUBLICATION", "The timetable changed. Reload.");
    const v = parentView(c);
    const here = v.published!.lessons.filter((l) => l.slot === slot);
    need(here.length > 1 && !here[0].phoneBusy, 409, "NOT_CHOOSABLE", "There is no choice to make at this time.");
    need(here.some((l) => l.childId === childId), 400, "BAD_CHILD", "That child has no lesson then.");
    const hid = c.acc.assignedId!;
    c.day.choices[hid] = { ...(c.day.choices[hid] ?? {}), [slot]: childId };
    save();
    return { slot, childId };
  },

  async putRequest(lessonId, childId, { publishedRunId }) {
    await delay(250);
    const c = ctx();
    role(c, "parent");
    need(c.day.publishedRunId && c.day.publishedRunId === publishedRunId, 409, "STALE_PUBLICATION", "The timetable changed. Reload.");
    const ch = c.copy.rules.children.find((x) => x.id === childId);
    const l = c.copy.rules.lessons.find((x) => x.id === lessonId);
    need(ch && l && ch.householdId === c.acc.assignedId && ch.sectionId === l.sectionId, 404, "NOT_FOUND", "Lesson not found.");
    c.day.requests[lessonId] = { ...(c.day.requests[lessonId] ?? {}) };
    c.day.requests[lessonId][childId] ??= now();
    save();
    return missedWork(c, lessonId, childId)!;
  },

  async putMaterial(lessonId, { publishedRunId, resourceId }) {
    await delay(250);
    const c = ctx();
    role(c, "teacher");
    need(c.day.publishedRunId && c.day.publishedRunId === publishedRunId, 409, "STALE_PUBLICATION", "The timetable changed. Reload.");
    const l = c.copy.rules.lessons.find((x) => x.id === lessonId);
    need(l && l.teacherId === c.acc.assignedId, 404, "NOT_FOUND", "Lesson not found.");
    need(Object.keys(c.day.requests[lessonId] ?? {}).length > 0, 409, "NO_REQUESTS", "No family has asked for this lesson yet.");
    need(resourcesFor(l!.id, l!.subject, l!.sectionId).some((r) => r.id === resourceId), 400, "BAD_RESOURCE", "Not an approved resource.");
    const existing = c.day.materials[lessonId];
    need(!existing || existing === resourceId, 409, "ALREADY_SHARED", "Material was already shared for this lesson.");
    c.day.materials[lessonId] = resourceId;
    save();
    return { lessonId, shared: true as const };
  },
};

function withActionable(c: Ctx, run: RunDetail): RunDetail {
  return { ...run, actionable: !c.day.publishedRunId && c.day.reviewRunId === run.runId && c.day.inputVersion === run.inputVersion };
}

/** Exposed for tests: blocks the solver may use for a lesson. */
export const _domain = domain;
