// Who is signed in, and which demo copy + closure date they are looking at.
// Kept in memory only (tokens never touch localStorage). sessionStorage keeps
// the copy/date choice across a page reload; signOut() wipes both.
export interface Session {
  token: string;
  /** Shown in the header menu. The role itself always comes from GET /day. */
  label: string;
  copyId: string;
  date: string;
}

export interface CopyOption {
  copyId: string;
  label: string;
  dates: string[];
}

const DEFAULT_COPIES = "A:Example A:2026-01-19,B1:Example B · history 1:2026-01-19|2026-01-21,B2:Example B · history 2:2026-01-19";

export const COPIES: CopyOption[] = (import.meta.env.VITE_DEMO_COPIES || DEFAULT_COPIES)
  .split(",")
  .map((s: string) => {
    const [copyId, label, dates] = s.split(":");
    return { copyId, label, dates: dates.split("|") };
  });

const listeners = new Set<() => void>();
const KEY = "ekphone.scope";
// Real Cognito tokens stay in memory only (HLD §02), so a browser reload signs out.
// The mock has no secrets, so it keeps the demo session across reloads in this tab.
const MOCK_KEY = "ekphone.mock-session";
const IS_MOCK = import.meta.env.VITE_MOCK === "1";
let current: Session | null = IS_MOCK ? readMock() : null;

function readMock(): Session | null {
  try {
    return JSON.parse(sessionStorage.getItem(MOCK_KEY) || "null");
  } catch {
    return null;
  }
}

export function getSession() {
  return current;
}

export function setSession(s: Session | null) {
  current = s;
  if (IS_MOCK) {
    if (s) sessionStorage.setItem(MOCK_KEY, JSON.stringify(s));
    else sessionStorage.removeItem(MOCK_KEY);
  }
  if (s) sessionStorage.setItem(KEY, JSON.stringify({ copyId: s.copyId, date: s.date }));
  listeners.forEach((l) => l());
}

export function setScope(copyId: string, date: string) {
  if (current) setSession({ ...current, copyId, date });
}

export function lastScope(): { copyId: string; date: string } {
  try {
    const v = JSON.parse(sessionStorage.getItem(KEY) || "null");
    if (v?.copyId && v?.date) return v;
  } catch {
    /* ignore */
  }
  return { copyId: COPIES[0].copyId, date: COPIES[0].dates[0] };
}

export function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => void listeners.delete(fn);
}
