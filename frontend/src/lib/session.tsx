import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { getSession, setSession, subscribe, type Session } from "../api/session";
import { api, type DayView } from "../api";
import { useAsync, type Async } from "./useAsync";

const Ctx = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [s, set] = useState(getSession());
  useEffect(() => subscribe(() => set(getSession())), []);
  return <Ctx.Provider value={s}>{children}</Ctx.Provider>;
}

export const useSession = () => useContext(Ctx);

export function signOut() {
  // Private views live only in React state and the session object; dropping both clears them.
  setSession(null);
}

/** The day view for the current session. Reloads when copy or date changes. */
const DayCtx = createContext<Async<DayView> | null>(null);

export function DayProvider({ children }: { children: ReactNode }) {
  const s = useSession();
  // Families and teachers "refresh to see" a publication (no push service), so re-read every 30 s.
  const day = useAsync(() => api.getDay(), [s?.token, s?.copyId, s?.date], 30_000);
  const value = useMemo(() => day, [day]);
  return <DayCtx.Provider value={value}>{children}</DayCtx.Provider>;
}

export function useDay() {
  const v = useContext(DayCtx);
  if (!v) throw new Error("useDay outside DayProvider");
  return v;
}
