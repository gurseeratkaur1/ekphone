import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import { CalendarOff, LoaderCircle, LogOut, RefreshCw } from "lucide-react";
import { accountName, ApiError, finishSignIn, getDay, signOut, token, type DayResponse } from "./api";
import { at, formatDay, isoDay, liveSlot, Logo, now } from "./components/ui";
import { Dates } from "./components/Dates";
import { ParentView, TeacherView } from "./views";
import { CoordinatorView } from "./coordinator";
import { Welcome } from "./welcome";

const roles = { PARENT: "Parent", TEACHER: "Teacher", COORDINATOR: "Coordinator" };
const titles = { PARENT: "Family schedule", TEACHER: "My classes", COORDINATOR: "School schedule" };

function RunProgress({ started }: { started: string }) {
  const [time, setTime] = useState(now);
  useEffect(() => {
    const timer = setInterval(() => setTime(now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((time - Date.parse(started)) / 1000));
  return <section className="progress">
    <h2 className="row"><LoaderCircle className="spin" />Creating schedule <span className="time ml-auto">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}</span></h2>
    <p role="status" className="mt-2">Responses are locked. Your schedule will update automatically.</p>
  </section>;
}

function App() {
  const [date, setDate] = useState(() => sessionStorage.getItem("ekphone.date") || isoDay(now()));
  const [dates, setDates] = useState<string[]>();
  const [result, setDay] = useState<DayResponse | null>(null);
  const day = result?.date === date ? result : null;
  const role = result?.role;
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [missing, setMissing] = useState(false);
  const [name] = useState(accountName);
  const [draft, setDraft] = useState<string[] | null>(null);
  const [tick, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [time, setTime] = useState(now);
  const refresh = () => setTick(t => t + 1);
  const disabled = saving || loading;
  const dirty = !!draft && day?.role === "PARENT" && day.data.phone.editable;

  useEffect(() => {
    const update = () => setTime(now());
    const timer = setTimeout(update, 60000 - time % 60000);
    document.addEventListener("visibilitychange", update);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", update);
    };
  }, [time]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    getDay(date, !dates, controller.signal).then(result => {
      if (controller.signal.aborted) return;
      if (result.schoolDates) setDates(result.schoolDates);
      setDay(result);
      setError("");
      setMissing(false);
      if (draft && result.role === "PARENT") {
        const phone = result.data.phone;
        if (phone.blockedSlots.join() === draft.join()) setDraft(null);
        else if (!phone.editable) {
          setDraft(null);
          setNotice("The school locked this date before your changes were saved.");
        }
      }
    }).catch(e => {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError && e.code === "NOT_FOUND") {
        if (e.schoolDates) setDates(e.schoolDates);
        setMissing(true);
        setError("");
        setDay(null);
      } else {
        setError(e instanceof ApiError ? e.message : "Connection interrupted. Refresh to get the latest plan.");
      }
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [date, tick]);

  useEffect(() => {
    if (!day || disabled || day.phase === "PUBLISHED") return;
    const running = day.phase === "GENERATING";
    const pending = day.phase === "OPEN";
    const start = at(date, "08:00");
    const current = now();
    const opens = start - (day.role === "PARENT" ? 14 : 8) * 3600000;
    const next = [opens, start, start + 3600000].find(t => t > current);
    // While families wait after the cutoff, check for publication once a minute.
    const wait = current >= start && day.role !== "COORDINATOR" ? 60000 : Infinity;
    const delay = running ? 3000 : pending && next ? Math.min(next - current + 150, wait) : Infinity;
    const onFocus = () => { if (!document.hidden) refresh(); };
    const timer = delay < 2147483647 ? setTimeout(onFocus, delay) : undefined;
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [date, day, disabled]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { if (token()) event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function change(next: string) {
    if (next === date || (dirty && !confirm("Discard your unsaved busy times?"))) return;
    setDraft(null);
    setNotice("");
    setError("");
    setMissing(false);
    setLoading(true);
    sessionStorage.setItem("ekphone.date", next);
    setDate(next);
  }

  async function submit(write: () => Promise<DayResponse>) {
    setNotice("");
    setSaving(true);
    try {
      setDay(await write());
      setDraft(null);
      setError("");
    } catch (e) {
      setNotice(e instanceof ApiError ? e.message : "We couldn’t confirm your change. Check the updated schedule before trying again.");
      refresh();
    } finally {
      setSaving(false);
    }
  }

  if (!token()) return <Welcome error="Your session ended. Sign in again to see your schedule." />;
  const actions = { disabled: disabled || !!error, submit, saving, live: liveSlot(date, time) };
  const nearby = dates?.find(d => d > date) ?? dates?.at(-1);
  return (
    <>
      <header className="mast">
        <Logo />
        <div className="row account">
          <button className="icon" aria-label="Refresh schedule" title="Refresh schedule" disabled={disabled} onClick={() => { setNotice(""); refresh(); }}>
            <RefreshCw className={loading ? "spin" : ""} />
          </button>
          <div className="identity"><strong title={name}>{name}</strong>{role && <span>{roles[role]}</span>}</div>
          <button className="quiet" disabled={saving} aria-label="Sign out" title="Sign out of all tabs"
            onClick={() => { if (!dirty || confirm("Discard your unsaved busy times and sign out?")) signOut(); }}>
            <LogOut /><span>Sign out</span>
          </button>
        </div>
      </header>
      <main className={role === "COORDINATOR" ? "shell school" : "shell"}>
        <div className="page-head">
          <div>
            <h1>{role ? titles[role] : "School day"}</h1>
            {day?.phase === "PUBLISHED" && <div className="status"><span />Published · IST</div>}
          </div>
          <Dates today={isoDay(time)} date={date} dates={dates} change={change} disabled={saving} />
        </div>
        {error && <div role="alert" className="error mb-5">{error} <button className="underline" onClick={refresh}>Retry</button></div>}
        {notice && !loading && !error && <p role="alert" className="notice">{notice}</p>}
        {loading && !day && <p role="status" className="row empty"><LoaderCircle className="spin" /> Loading schedule…</p>}
        {missing && !loading && <section className="empty">
          <CalendarOff />
          <h2>No school on {formatDay(date)}</h2>
          {nearby && <button className="secondary mt-5" onClick={() => change(nearby)}>View {formatDay(nearby)}</button>}
        </section>}
        {day && <>
          {day.phase === "GENERATING" && day.runStatus && <RunProgress started={day.runStatus.startedAt} />}
          {day.phase === "FALLBACK" && <p className="notice">Original timetable · No plan was published by 09:00 IST. {role === "PARENT" && "Choose who uses the phone if classes overlap."}</p>}
          {day.runStatus?.state === "FAILED" && <p className="error mb-4" role="alert">The plan {day.runStatus.failureReason === "SOLVER_TIMEOUT" ? "took too long" : "couldn’t be completed"}. Responses are still locked. {role !== "COORDINATOR" && "Your coordinator can try again."}</p>}
          {day.role === "PARENT" && <ParentView day={day} draft={draft} onDraft={setDraft} {...actions} />}
          {day.role === "TEACHER" && <TeacherView day={day} {...actions} />}
          {day.role === "COORDINATOR" && <CoordinatorView day={day} {...actions} />}
          {day.phase === "OPEN" && ((day.role === "TEACHER" && !day.data.attendance.editable) ||
            (day.role === "PARENT" && !day.data.phone.editable && day.data.children.length > 0)) &&
            <p className="waiting">If the school hasn’t published a plan by 09:00 IST, the original timetable will appear here.</p>}
        </>}
      </main>
    </>
  );
}

const root = createRoot(document.getElementById("root")!);
async function startApp() {
  const params = new URLSearchParams(location.search);
  if (location.pathname === "/callback") {
    history.replaceState(null, "", "/");
    if (params.size) {
      root.render(<main className="shell empty" role="status"><Logo /><p className="row mt-5"><LoaderCircle className="spin" />Signing in…</p></main>);
      await finishSignIn(params);
    }
  }
  root.render(token() ? <App /> : <Welcome />);
}
startApp().catch(() => root.render(<Welcome error="Couldn’t sign in. Please try again." />));
