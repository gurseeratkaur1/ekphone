import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import { CalendarOff, LoaderCircle, LogOut, RefreshCw } from "lucide-react";
import { accountName, ApiError, finishSignIn, getDay, signOut, token, type DayResponse } from "./api";
import { at, formatDay, isoDay, LangToggle, liveSlot, Logo, now } from "./components/ui";
import { setLang, t, useLang, type Key } from "./i18n";
import { Dates } from "./components/Dates";
import { ParentView, TeacherView } from "./views";
import { CoordinatorView } from "./coordinator";
import { Welcome } from "./welcome";

function RunProgress() {
  return <section className="progress" role="status">
    <h2 className="row"><LoaderCircle className="spin" />{t("generatingTitle")}</h2>
    <p className="mt-2">{t("generatingText")}</p>
  </section>;
}

type Msg = "" | Key | { text: string };
const show = (m: Msg) => typeof m === "string" ? (m && t(m)) : m.text;

function status(day: DayResponse) {
  if (day.phase === "PUBLISHED") return t(day.role === "COORDINATOR" ? "statusShared" : "statusPublished");
  if (day.phase === "FALLBACK") return t("statusFallback");
  if (day.phase === "GENERATING") return t("statusGenerating");
  if (day.role === "COORDINATOR") return t("statusClose");
  const editable = day.role === "PARENT" ? day.data.phone.editable : day.data.attendance.editable;
  return t(editable ? "statusAnswer" : "statusWaiting");
}

function App() {
  useLang();
  const [date, setDate] = useState(() => sessionStorage.getItem("ekphone.date") || isoDay(now()));
  const [dates, setDates] = useState<string[]>();
  const [result, setDay] = useState<DayResponse | null>(null);
  const day = result?.date === date ? result : null;
  const role = result?.role;
  // A translation key, or a server message shown as it came.
  const [error, setError] = useState<Msg>("");
  const [notice, setNotice] = useState<Msg>("");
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
          setNotice("lockedBeforeSave");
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
        if (e instanceof ApiError && (e.status === 401 || e.status === 403)) setDay(null);
        setError(e instanceof ApiError ? { text: e.message } : "connection");
      }
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [date, tick]);

  useEffect(() => {
    if (!day || disabled || day.phase === "PUBLISHED") return;
    const running = day.phase === "GENERATING";
    const start = at(date, "08:00");
    const current = now();
    const opens = start - (day.role === "PARENT" ? 14 : 8) * 3600000;
    const next = [opens, start, start + 3600000].find(t => t > current);
    // While families wait after today's cutoff, including FALLBACK, check for publication once a minute.
    const wait = current >= start && date === isoDay(current) && day.role !== "COORDINATOR" ? 60000 : Infinity;
    const delay = running ? 3000 : Math.min(next ? next - current + 150 : Infinity, wait);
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
    if (next === date || (dirty && !confirm(t("discard")))) return;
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
      setNotice(e instanceof ApiError ? { text: e.message } : "notConfirmed");
      refresh();
    } finally {
      setSaving(false);
    }
  }

  if (!token()) return <Welcome error="sessionEnded" />;
  const actions = { disabled: disabled || !!error, submit, saving, live: liveSlot(date, time) };
  const nearby = dates?.find(d => d > date) ?? dates?.at(-1);
  return (
    <>
      <header className="mast">
        <Logo />
        <div className="row account">
          <LangToggle />
          <button className="icon" aria-label={t("refresh")} title={t("refresh")} disabled={disabled} onClick={() => { setNotice(""); refresh(); }}>
            <RefreshCw className={loading ? "spin" : ""} />
          </button>
          <div className="identity"><strong title={name}>{name}</strong>{role && <span>{t(role)}</span>}</div>
          <button className="quiet" disabled={saving} aria-label={t("signOut")} title={t("signOut")}
            onClick={() => { if (!dirty || confirm(t("discardSignOut"))) signOut(); }}>
            <LogOut /><span>{t("signOut")}</span>
          </button>
        </div>
      </header>
      <main className={role === "COORDINATOR" ? "shell school" : "shell"}>
        <div className="page-head">
          <div>
            <h1 className={role === "COORDINATOR" ? undefined : "sr-only"}>{t(role ? `title${role}` : "titlePARENT")}</h1>
            {day && <p className="status">{day.phase === "PUBLISHED" && <span />}{status(day)}</p>}
          </div>
          <Dates today={isoDay(time)} date={date} dates={dates} change={change} disabled={saving} />
        </div>
        {error && <div role="alert" className="error mb-5">{show(error)} <button className="underline" onClick={refresh}>{t("retry")}</button></div>}
        {notice && !loading && !error && <p role="alert" className="notice">{show(notice)}</p>}
        {loading && !day && <p role="status" className="row empty"><LoaderCircle className="spin" /> {t("loading")}</p>}
        {missing && !loading && <section className="empty">
          <CalendarOff />
          <h2>{t("noSchool", { date: formatDay(date) })}</h2>
          {nearby && <button className="secondary mt-5" onClick={() => change(nearby)}>{t("viewDate", { date: formatDay(nearby) })}</button>}
        </section>}
        {day && <>
          {day.phase === "GENERATING" && <RunProgress />}
          {day.runStatus?.state === "FAILED" && <p className="error mb-4" role="alert">{t(day.runStatus.failureReason === "SOLVER_TIMEOUT" ? "failedTimeout" : "failedOther")} {t("failedLocked")} {role !== "COORDINATOR" && t("failedRetry")}</p>}
          {day.role === "PARENT" && <ParentView day={day} draft={draft} onDraft={setDraft} {...actions} />}
          {day.role === "TEACHER" && <TeacherView day={day} {...actions} />}
          {day.role === "COORDINATOR" && <CoordinatorView day={day} {...actions} />}
          {day.phase === "OPEN" && ((day.role === "TEACHER" && !day.data.attendance.editable) ||
            (day.role === "PARENT" && !day.data.phone.editable && day.data.children.length > 0)) &&
            <p className="waiting">{t("waitingFallback")}</p>}
        </>}
      </main>
    </>
  );
}

const root = createRoot(document.getElementById("root")!);
async function startApp() {
  const params = new URLSearchParams(location.search);
  if (location.pathname === "/" && params.has("example")) {
    try {
      setLang("en", false); // The three-family example is written in English only.
      const { default: Showcase } = await import("./showcase");
      return root.render(<Showcase />);
    } catch {
      return root.render(<Welcome error="exampleFailed" />);
    }
  }
  if (location.pathname === "/callback") {
    history.replaceState(null, "", "/");
    if (params.size) {
      root.render(<main className="shell empty" role="status"><Logo /><p className="row mt-5"><LoaderCircle className="spin" />{t("signingIn")}</p></main>);
      await finishSignIn(params);
    }
  }
  root.render(token() ? <App /> : <Welcome />);
}
startApp().catch(() => root.render(<Welcome error="signInError" />));
