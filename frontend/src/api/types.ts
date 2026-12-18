// Wire contract between the React app and the Python Lambda.
// Mirrors LLD §07 (routes) and §08 (role projections). Field names are the
// contract: if the backend renames one, change it here and tsc shows every use.

export type Role = "parent" | "teacher" | "coordinator";
export type SlotId = "S01" | "S02" | "S03" | "S04" | "S05" | "S06" | "S07" | "S08" | "S09" | "S10";
export type DayState = "collecting" | "ready" | "solving" | "checked" | "approved" | "published";
export type VariantId = "original" | "stagger" | "optimized";

export interface Scope {
  schoolId: string;
  copyId: string;
  /** Closure date, YYYY-MM-DD in Asia/Kolkata */
  date: string;
}

export interface Slot {
  id: SlotId;
  /** "09:00" IST */
  start: string;
  /** End of the 30-minute live lesson, "09:30" */
  liveEnd: string;
  /** End of the 45-minute reservation, "09:45" */
  reservedEnd: string;
}

export interface Child {
  id: string;
  name: string;
  sectionId: string; // "5C"
}

interface DayBase {
  scope: Scope;
  role: Role;
  schoolName: string;
  /** Display name of the signed-in person or household */
  displayName: string;
  inputVersion: number;
  state: DayState;
  publishedRunId: string | null;
  publishedAt: string | null; // ISO UTC
  /** Demo clock, "08:55" IST. Used to pick the next lesson. */
  now: string;
  slots: Slot[];
}

// ---------- Parent ----------
export interface ParentLesson {
  lessonId: string;
  childId: string;
  slot: SlotId;
  subject: string;
  sectionId: string;
  teacherName: string;
  /** Always present after publication, even in a clash or a busy block */
  joinUrl: string;
  /** The solver suggested this child for the phone in this block */
  suggested: boolean;
  /** After the family's private choice, this child holds the phone */
  holdsPhone: boolean;
  /** Other linked children with a lesson in the same block */
  clashWith: string[];
  /** The household marked this block busy */
  phoneBusy: boolean;
  /** Household can pick a different child here (free block, 2+ lessons) */
  canChoose: boolean;
  request: MissedWork | null;
}

export interface MissedWork {
  status: "requested" | "shared";
  requestedAt: string;
  material: { title: string; url: string } | null;
}

export interface NextUp {
  childId: string;
  lessonId: string;
  slot: SlotId;
  subject: string;
  joinUrl: string;
  /** The next block where a different child takes the phone */
  handover: { childId: string; slot: SlotId } | null;
}

export interface ParentDay extends DayBase {
  role: "parent";
  household: { id: string; name: string };
  /** Children the school linked to this household */
  children: Child[];
  confirmed: boolean;
  /** Children the parent ticked as theirs. Empty until confirmed. */
  linkedChildIds: string[];
  blockedSlots: SlotId[];
  freeCount: number;
  published: {
    lessons: ParentLesson[];
    next: NextUp | null;
    /** true after the last live lesson ended */
    finished: boolean;
    /** One sentence per clash, built only from this household's history */
    explanations: { slot: SlotId; text: string }[];
  } | null;
}

// ---------- Teacher ----------
export interface TeacherLesson {
  lessonId: string;
  slot: SlotId;
  subject: string;
  sectionId: string;
  joinUrl: string;
  requests: { childId: string; childLabel: string; requestedAt: string }[];
  material: { resourceId: string; title: string; url: string } | null;
  /** Pre-approved resources the teacher may share for this lesson */
  resources: { id: string; title: string }[];
}

export interface TeacherDay extends DayBase {
  role: "teacher";
  teacher: { id: string; name: string; sectionIds: string[] };
  /** Blocks the school allows for this teacher */
  presetSlots: SlotId[];
  excludedSlots: SlotId[];
  confirmed: boolean;
  permittedCount: number;
  published: { lessons: TeacherLesson[] } | null;
}

// ---------- Coordinator ----------
export interface HouseholdResponse {
  id: string;
  name: string;
  childCount: number;
  confirmed: boolean;
  freeCount: number;
}
export interface TeacherResponse {
  id: string;
  name: string;
  sectionIds: string[];
  confirmed: boolean;
  permittedCount: number;
}

export interface CoordinatorDay extends DayBase {
  role: "coordinator";
  responses: { households: HouseholdResponse[]; teachers: TeacherResponse[] };
  /** Display names of everyone who has not confirmed */
  missing: string[];
  activeRunId: string | null;
  reviewRunId: string | null;
  approval: { runId: string; inputVersion: number; approvedAt: string } | null;
  /** Earlier published closure dates that the next comparison will read */
  history: { date: string; runId: string }[];
}

export type DayView = ParentDay | TeacherDay | CoordinatorDay;

// ---------- Runs ----------
export interface Placement {
  lessonId: string;
  sectionId: string;
  subject: string;
  teacherName: string;
  slot: SlotId;
  originalSlot: SlotId;
}

export interface Clash {
  householdId: string;
  householdName: string;
  slot: SlotId;
  childIds: string[];
  /** null when the phone is busy in that block */
  suggestedChildId: string | null;
}

export interface ChildScore {
  childId: string;
  name: string;
  householdId: string;
  priorRequired: number;
  priorTurns: number;
  todayRequired: number;
  todayTurns: number;
  target: number;
  shortfall: number;
}

export interface Variant {
  variant: VariantId;
  available: boolean;
  /** Why an illegal baseline is unavailable, e.g. "Mr Khan: 390 minutes from first start to last end (limit 360)" */
  reason: string | null;
  access: number;
  required: number;
  shortfall: number;
  moved: { lessonId: string; from: SlotId; to: SlotId }[];
  clashes: Clash[];
  blockedMisses: { childId: string; lessonId: string; slot: SlotId }[];
  /** Turns gained (+) or lost (-) per household vs original. null when original is unavailable. */
  householdDeltas: { householdId: string; name: string; delta: number | null }[];
  placements: Placement[];
  turns: { childId: string; lessonId: string; slot: SlotId }[];
  children: ChildScore[];
  /** Other variants with exactly equal (access, shortfall, moved) */
  tiedWith: VariantId[];
}

export interface RunDetail {
  runId: string;
  inputVersion: number;
  createdAt: string;
  durationMs: number;
  /** false once inputs changed, a newer run exists or the day was published */
  actionable: boolean;
  checker: { status: "PASS" | "FAIL"; checks: number; violations: { code: string; message: string }[] };
  variants: Variant[];
  /** Household names for the phone lanes */
  households: { id: string; name: string; childIds: string[]; blockedSlots: SlotId[] }[];
  childNames: Record<string, string>;
  /** Source dates the fairness history came from */
  history: { date: string; runId: string }[];
}

// ---------- Requests ----------
export type AvailabilityBody =
  | { expectedInputVersion: number; confirmed: true; linkedChildIds: string[]; blockedSlots: SlotId[] }
  | { expectedInputVersion: number; confirmed: true; excludedSlots: SlotId[] };

export interface ApiErrorBody {
  code: string;
  message: string;
  traceId?: string;
  details?: unknown;
}

export interface Api {
  getDay(): Promise<DayView>;
  putAvailability(body: AvailabilityBody): Promise<{ inputVersion: number; freeCount?: number; permittedCount?: number }>;
  createRun(body: { requestId: string; expectedInputVersion: number }): Promise<RunDetail>;
  getRun(runId: string): Promise<RunDetail>;
  approve(runId: string, body: { expectedInputVersion: number }): Promise<{ runId: string; inputVersion: number; approvedAt: string }>;
  publish(runId: string, body: { expectedInputVersion: number; requestId: string }): Promise<{ publishedRunId: string; publishedAt: string }>;
  putTurn(slot: SlotId, body: { publishedRunId: string; childId: string }): Promise<{ slot: SlotId; childId: string }>;
  putRequest(lessonId: string, childId: string, body: { publishedRunId: string }): Promise<MissedWork>;
  putMaterial(lessonId: string, body: { publishedRunId: string; resourceId: string }): Promise<{ lessonId: string; shared: true }>;
}
