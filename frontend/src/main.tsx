import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/atkinson-hyperlegible-next/400.css";
import "@fontsource/atkinson-hyperlegible-next/700.css";
import "./index.css";
import { ApiError, finishSignIn, getDay, signIn, switchAccount, token, type DayResponse } from "./api";
import { Banner, Button, Logo } from "./components/ui";
import { CoordinatorView, ParentView, TeacherView } from "./views";

const offset = Number(import.meta.env.VITE_DEMO_OFFSET_SECONDS || 0) * 1000;
const now = () => Date.now() + offset;
const todayIST = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(now());

function App() {
  const [date, setDate] = useState(todayIST);
  const [day, setDay] = useState<DayResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  function refresh(message: string | null = null) {
    setLoading(true);
    setError(message);
    setTick((t) => t + 1);
  }

  useEffect(() => {
    let live = true;
    getDay(date).then(
      (result) => {
        if (live) setDay(result);
      },
      (e) => {
        if (!live) return;
        setDay(null);
        setError(e instanceof ApiError && e.code === "NOT_FOUND" ? "No school day on this date." : e.message);
      },
    ).finally(() => {
      if (live) {
        setLoading(false);
        setSaving(false);
      }
    });
    return () => { live = false; };
  }, [date, tick]);

  // Re-read the server's saved values and run status before allowing another submission.
  async function submit(action: () => Promise<unknown>) {
    setSaving(true);
    setError(null);
    try {
      await action();
      refresh();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setSaving(false);
        return;
      }
      refresh(e instanceof ApiError ? e.message : "Connection interrupted. Check the latest status before retrying.");
    }
  }

  const start = Date.parse(date + "T08:00:00+05:30");
  const current = now();
  const canStart = day?.phase === "OPEN" || day?.phase === "FALLBACK";

  useEffect(() => {
    if (!day || loading || saving) return;
    if (day.phase === "GENERATING") {
      const timer = setTimeout(refresh, 3000);
      return () => clearTimeout(timer);
    }
    if (day.phase !== "OPEN") return;
    // Parent window opens at 18:00 the previous day, teacher window at midnight.
    const opens = start - (day.role === "PARENT" ? 14 : day.role === "TEACHER" ? 8 : 0) * 3_600_000;
    const next = [opens, start, start + 3_600_000].find((time) => time > current);
    if (!next || next - current > 2_147_483_647) return;
    const timer = setTimeout(refresh, next - current);
    return () => clearTimeout(timer);
  }, [day, loading, saving, start, current]);

  if (!token()) return <Login error="Your session expired. Sign in again." />;
  const action = { submit, saving, disabled: loading || saving };
  return (
    <div className="mx-auto max-w-5xl px-4 pb-16">
      <header className="flex flex-wrap items-center justify-between gap-3 py-4">
        <Logo />
        <div className="flex max-w-full flex-wrap items-center gap-2">
          <input
            type="date"
            aria-label="School date"
            value={date}
            disabled={saving}
            onChange={(e) => {
              if (!e.target.value) return;
              setDay(null);
              setDate(e.target.value);
              refresh();
            }}
            className="h-10 min-w-0 max-w-full rounded-control border border-line-strong bg-surface px-3"
          />
          <Button variant="ghost" disabled={action.disabled} onClick={() => refresh()}>Refresh</Button>
          <Button variant="ghost" disabled={saving} onClick={switchAccount}>Switch account</Button>
        </div>
      </header>
      {error && <Banner tone="risk" title={error} />}
      {loading && !day && <p role="status">Loading school day…</p>}
      {day && (
        <div className="space-y-4">
          <PhaseBanner day={day} />
          {day.role === "PARENT" && <ParentView date={date} data={day.data} {...action} />}
          {day.role === "TEACHER" && <TeacherView date={date} data={day.data} {...action} />}
          {day.role === "COORDINATOR" && <CoordinatorView date={date} run={day.runStatus} data={day.data} canStart={canStart} {...action} />}
        </div>
      )}
    </div>
  );
}

function PhaseBanner({ day }: { day: DayResponse }) {
  const failed = day.runStatus?.state === "FAILED" ? ` Last run failed: ${day.runStatus.failureReason}.` : "";
  switch (day.phase) {
    case "OPEN":
      return <Banner tone="info" title="Phone plan pending.">Parents can mark busy times from 18:00 the previous day and teachers can confirm attendance from midnight. Both close at 08:00 IST, or earlier if the coordinator makes the plan first.{failed}</Banner>;
    case "GENERATING":
      return <Banner tone="warn" title="Making the phone plan…">This page refreshes by itself.</Banner>;
    case "PUBLISHED":
      return <Banner tone="ok" title="Phone plan published." />;
    case "FALLBACK":
      return <Banner tone="warn" title="No plan was published by 09:00.">The original timetable applies. Lessons of absent teachers are cancelled.{failed}</Banner>;
  }
}

function Login({ error }: { error?: string }) {
  return (
    <main className="mx-auto mt-24 max-w-sm space-y-6 px-4 text-center">
      <div className="flex justify-center"><Logo /></div>
      <p className="text-ink-2">One phone per home. Sign in with the account your school gave you.</p>
      {error && <Banner tone="risk" title={error} />}
      <Button variant="primary" className="w-full" onClick={signIn}>Sign in</Button>
    </main>
  );
}

const root = createRoot(document.getElementById("root")!);
async function startApp() {
  if (location.pathname === "/callback") {
    // Logout returns without a code. Start a fresh sign-in with a new verifier.
    if (!location.search) return signIn();
    const params = new URLSearchParams(location.search);
    history.replaceState(null, "", "/");
    await finishSignIn(params);
  }
  root.render(<StrictMode>{token() ? <App /> : <Login />}</StrictMode>);
}
startApp().catch((e) => root.render(<Login error={e.message} />));
