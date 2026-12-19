// The backend contract (DESIGN.md, "API"): four routes under /v1/days/{date}, a Cognito
// access token as Bearer, and the role always comes from the server.

export type Role = "PARENT" | "TEACHER" | "COORDINATOR";
export type Phase = "OPEN" | "GENERATING" | "PUBLISHED" | "FALLBACK";
export type Subject = "ENGLISH" | "HINDI" | "MATHS" | "ENVIRONMENTAL_STUDIES";
export type Outcome = "CANCELLED" | "BLOCKED" | "OFFERED" | "CLASH";
export type Mark = "PRESENT" | "ABSENT";

export interface RunStatus {
  runId: string;
  state: "RUNNING" | "PUBLISHED" | "FAILED";
  startedAt: string;
  finishedAt: string | null;
  failureReason: string | null;
}
export interface Phone { blockedSlots: string[]; confirmed: boolean; editable: boolean }
export interface Lesson { lessonId: string; sectionId: string; slotId: string | null; status: "SCHEDULED" | "CANCELLED" }
export interface ParentDay {
  children: { childId: string; displayName: string; sectionId: string }[];
  phone: Phone;
  lessons: (Lesson & { childId: string; subject: Subject; outcome: Outcome | null; joinUrl: string | null })[];
}
export interface TeacherDay {
  attendance: { mark: Mark | "UNCONFIRMED"; editable: boolean };
  subject: Subject;
  lessons: (Lesson & { joinUrl: string | null })[];
}
export interface Totals { required: number; offered: number; blocked: number; clashes: number; cancelledLessons: number; movedLessons: number }
export interface CoordinatorDay {
  submittedHouseholds: number;
  totalHouseholds: number;
  presentTeacherIds: string[];
  absentTeacherIds: string[];
  unconfirmedTeacherIds: string[];
  timetable: (Lesson & { subject: Subject; teacherId: string })[];
  totals: Totals | null;
}
export type DayResponse = { date: string; phase: Phase; runStatus: RunStatus | null } & (
  | { role: "PARENT"; data: ParentDay }
  | { role: "TEACHER"; data: TeacherDay }
  | { role: "COORDINATOR"; data: CoordinatorDay }
);

// backend/domain.py BLOCKS: ten 45-minute blocks, lunch 12:45-13:15.
export const SLOTS: [string, string][] = [
  ["S01", "09:00"], ["S02", "09:45"], ["S03", "10:30"], ["S04", "11:15"], ["S05", "12:00"],
  ["S06", "13:15"], ["S07", "14:00"], ["S08", "14:45"], ["S09", "15:30"], ["S10", "16:15"],
];
export const slotTime = (slot: string | null) => SLOTS.find(([id]) => id === slot)?.[1] ?? "—";
export const SUBJECT: Record<Subject, string> = { ENGLISH: "English", HINDI: "Hindi", MATHS: "Maths", ENVIRONMENTAL_STUDIES: "EVS" };

// ---------- Sign-in: Cognito Hosted UI, authorization code + PKCE ----------
const DOMAIN = import.meta.env.VITE_COGNITO_DOMAIN;
const CLIENT = import.meta.env.VITE_COGNITO_CLIENT_ID;
const REDIRECT = `${location.origin}/callback`;
const TOKEN = "ekphone.token";
const PKCE = "ekphone.pkce";

const b64url = (bytes: Uint8Array) =>
  btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const random = () => b64url(crypto.getRandomValues(new Uint8Array(32)));

export function token(): string | null {
  const saved = JSON.parse(sessionStorage.getItem(TOKEN) || "null");
  return saved && saved.expiresAt > Date.now() ? saved.value : null;
}

export function switchAccount() {
  sessionStorage.removeItem(TOKEN);
  sessionStorage.removeItem(PKCE);
  const q = new URLSearchParams({ client_id: CLIENT, logout_uri: REDIRECT });
  location.assign(`${DOMAIN}/logout?${q}`);
}

export async function signIn() {
  sessionStorage.removeItem(TOKEN);
  const verifier = random();
  const state = random();
  const q = new URLSearchParams({ response_type: "code", client_id: CLIENT, redirect_uri: REDIRECT, scope: "openid ekphone/access", state });
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  q.set("code_challenge_method", "S256");
  q.set("code_challenge", b64url(new Uint8Array(digest)));
  sessionStorage.setItem(PKCE, JSON.stringify({ verifier, state }));
  location.assign(`${DOMAIN}/oauth2/authorize?${q}`);
}

export async function finishSignIn(params: URLSearchParams) {
  const saved = JSON.parse(sessionStorage.getItem(PKCE) || "null");
  sessionStorage.removeItem(PKCE);
  const code = params.get("code");
  if (!code || !saved?.verifier || params.get("state") !== saved.state) throw new Error("Sign-in did not complete. Try again.");
  const body = new URLSearchParams({ grant_type: "authorization_code", client_id: CLIENT, code, redirect_uri: REDIRECT, code_verifier: saved.verifier });
  const res = await fetch(`${DOMAIN}/oauth2/token`, { method: "POST", body });
  const data = await res.json().catch(() => null);
  if (!res.ok || !data?.access_token) throw new Error("Sign-in did not complete. Try again.");
  sessionStorage.setItem(TOKEN, JSON.stringify({ value: data.access_token, expiresAt: Date.now() + (data.expires_in - 60) * 1000 }));
}

// ---------- API ----------
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

async function call<T>(method: string, date: string, path = "", body?: unknown): Promise<T> {
  const bearer = token();
  if (!bearer) {
    sessionStorage.removeItem(TOKEN);
    throw new ApiError(401, "UNAUTHENTICATED", "Sign in again.");
  }
  const res = await fetch(`/v1/days/${date}${path}`, {
    method,
    cache: "no-store",
    headers: { Authorization: `Bearer ${bearer}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) {
    if (res.status === 401) sessionStorage.removeItem(TOKEN);
    throw new ApiError(res.status, data?.code ?? "UNKNOWN", data?.code ? data.message : `Request failed (${res.status}).`);
  }
  return data as T;
}

export const getDay = (date: string) => call<DayResponse>("GET", date);
export const putAvailability = (date: string, blockedSlots: string[]) => call<Phone>("PUT", date, "/availability", { blockedSlots });
export const putAttendance = (date: string, mark: Mark) => call<TeacherDay["attendance"]>("PUT", date, "/attendance", { mark });
export const startRun = (date: string) => call<RunStatus>("POST", date, "/runs");
