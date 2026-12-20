import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Maximize2, RotateCcw, Smartphone } from "lucide-react";
import { SLOTS, SUBJECT, type Subject } from "./api";
import { Kid, Logo } from "./components/ui";
import examples from "./showcase.json";
import "./demo.css";

// A five-scene replay of one family's day. Every plan shown was solved and checked in advance (showcase.py).
type Plan = { slots: Record<string, string>; offered: Record<string, string[]>; required: number; accessible: number };
type Lesson = { lessonId: string; sectionId: string; originalSlot: string; subject: string };

const cases = examples.cases as Record<string, Plan>;
const history = examples.history as Record<string, string[]>[];
const kids = examples.children.filter(c => c.householdId === "H1");
const lessons: Lesson[] = examples.lessons;
const label = (s: string) => SUBJECT[s as Subject];
const clockOf = (slot: string) => SLOTS.find(([id]) => id === slot)?.[1] ?? slot;
const meera = kids.find(c => c.displayName === "Meera")!;
const meeraTurns = lessons.filter(l => l.sectionId === meera.sectionId && (l.subject === "HINDI" || l.subject === "ENGLISH"))
  .map(l => l.lessonId);

const tabs = ["One phone", "Make room", "Remember yesterday", "The phone is away", "A teacher is absent"];
const titles = ["Three siblings. One phone.", "Same phone. Six more lessons.", "Ten lessons. Who gets to join?",
  "What if Mum needs the phone?", "What if the Maths teacher is absent?"];
const intros = ["Twelve lessons arrive in just four periods. The family has to choose.",
  "Move whole classes into free periods. Twelve lessons still have to share ten turns.",
  "Keep today’s access high, while taking earlier missed turns into account.",
  "Two work calls take away two periods. Watch the timetable adapt.",
  "Cancel their classes and rearrange the lessons that remain."];
const rules = ["No teacher double-booked", "No class double-booked", "Phone-away times respected",
  "At most two consecutive teaching periods", "Lunch stays 12:45–13:15"];

function misses(plan: Plan) {
  return kids.map(child => {
    const past = history.map(day => day[child.childId] ?? []);
    const today = lessons.filter(l => l.sectionId === child.sectionId && plan.slots[l.lessonId]
      && !plan.offered.H1.includes(l.lessonId)).map(l => l.subject);
    return { ...child, past, today, total: past.flat().length + today.length };
  });
}

function History({ plan, title }: { plan: Plan; title: string }) {
  return <div className="vd-history">
    <div className="vd-history-title"><h3>{title}</h3><span>{plan.offered.H1.length} lessons today</span></div>
    <table>
      <thead><tr><th>Child</th><th>Two days ago</th><th>Yesterday</th><th>Today</th><th>Missed</th></tr></thead>
      <tbody>{misses(plan).map((row, i) => <tr key={row.childId}>
        <th><span className="vd-who"><Kid name={row.displayName} color={i} size="small" />{row.displayName}</span></th>
        {[...row.past, row.today].map((day, j) => <td key={j}>
          {day.length ? day.map(label).join(", ") : <span className="vd-none">None</span>}
        </td>)}
        <td><b>{row.total}</b></td>
      </tr>)}</tbody>
    </table>
  </div>;
}

export default function Demo() {
  const [intro, setIntro] = useState(() => new URLSearchParams(location.search).has("intro"));
  const [scene, setScene] = useState(0);
  const [useHistory, setUseHistory] = useState(false);
  const [calls, setCalls] = useState(false);
  const [absent, setAbsent] = useState(false);
  const [clean, setClean] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [compare, setCompare] = useState(false);
  const [showPlan, setShowPlan] = useState(true);

  useEffect(() => {
    if (!intro) return;
    const timer = setTimeout(() => setIntro(false), 5800);
    return () => clearTimeout(timer);
  }, [intro]);

  const plan = cases[[calls, false, false, absent, useHistory].map(Number).join("")];
  const noCalls = cases[[false, false, false, absent, useHistory].map(Number).join("")];
  const active = lessons.filter(l => plan.slots[l.lessonId]);
  const away = calls ? examples.busy.H1 : [];
  const original = scene === 0 || !showPlan;
  const slotOf: Record<string, string> = Object.fromEntries(active.map(l => [l.lessonId, original ? l.originalSlot : plan.slots[l.lessonId]]));
  const usualCount = SLOTS.filter(([id]) => !away.includes(id) && active.some(l => l.originalSlot === id)).length;
  // In the usual timetable one class per free period can use the phone.
  const usual = SLOTS.flatMap(([id]) => away.includes(id) ? [] : active.filter(l => l.originalSlot === id).slice(0, 1).map(l => l.lessonId));
  const joined = original ? usual : plan.offered.H1;

  function go(next: number) {
    const n = Math.max(0, Math.min(4, next));
    setScene(n);
    setSelected(null);
    setCompare(false);
    setShowPlan(true);
    setUseHistory(n > 0 && n !== 2);
    setCalls(false);
    setAbsent(false);
  }

  useEffect(() => {
    const keys = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement) return;
      if (e.key === "ArrowRight") go(scene + 1);
      if (e.key === "ArrowLeft") go(scene - 1);
      if (e.key.toLowerCase() === "h") setClean(c => !c);
      if (e.key.toLowerCase() === "r") go(0);
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [scene]);

  const toggles = [
    null,
    [showPlan, () => setShowPlan(v => !v), showPlan ? "✓ EkPhone plan" : "Original timetable"],
    [useHistory, () => setUseHistory(v => !v), useHistory ? "✓ Use earlier clashes" : "Use earlier clashes"],
    [calls, () => setCalls(v => !v), calls ? "Phone away for work" : "Add work calls"],
    [absent, () => setAbsent(v => !v), absent ? "Maths teacher absent" : "Mark teacher absent"],
  ] as const;
  const toggle = toggles[scene];
  const picked = lessons.find(l => l.lessonId === selected);

  return <div className={"vd-app" + (clean ? " vd-clean" : "")}>
    {intro && <div className="vd-intro" aria-label="EkPhone opening">
      <div className="vd-intro-lockup">
        <img src="/favicon.svg" width="144" height="144" alt="EkPhone phone and star logo" />
        <h2>EkPhone</h2>
        <p>One phone. A fair turn for all.</p>
      </div>
    </div>}
    <header className="vd-header">
      <a href="/" className="vd-brand"><Logo /></a>
      <span className="vd-replay"><i />Synthetic family · replay of solved and checked plans</span>
      <button className="icon" aria-label="Enter recording view"
        onClick={() => { document.documentElement.requestFullscreen?.(); setClean(true); }}><Maximize2 /></button>
    </header>
    {!clean && <nav className="vd-scenes-wrap" aria-label="Story scenes">
      <div className="tabs vd-scenes">{tabs.map((name, i) =>
        <button key={name} onClick={() => go(i)} aria-current={scene === i ? "step" : undefined}
          ref={el => { if (el && scene === i) el.scrollIntoView({ block: "nearest", inline: "nearest" }); }}>{name}</button>)}</div>
    </nav>}
    <main className="vd-main">
      <div className="vd-title">
        <div><h1>{titles[scene]}</h1><p>{intros[scene]}</p></div>
        <div className="vd-score" aria-live="polite">
          <span className="vd-when"><i />Lessons the siblings can join</span>
          <div>
            {!original && <><s>{usualCount}</s><ArrowRight /></>}
            <strong>{joined.length}</strong><small>/ {active.length}</small>
          </div>
          <p>{original ? "Original timetable" : joined.length === active.length ? "Every remaining lesson fits" : `${active.length - joined.length} lessons still missed`}</p>
          <p className="vd-rule"><Smartphone />One phone · one class at a time</p>
        </div>
      </div>
      <div className="vd-tools">
        <div className="vd-legend">{kids.map((c, i) => <span key={c.childId}>
          <Kid name={c.displayName} color={i} />{c.displayName}<small>Class {c.sectionId}</small>
        </span>)}</div>
        {toggle && <button className="secondary vd-toggle" aria-pressed={toggle[0]} onClick={toggle[1]}>
          {toggle[2]}<span className="vd-switch" />
        </button>}
      </div>
      <div className="vd-board">
        <div className="vd-grid">
          <div className="vd-rowname">IST</div>
          {SLOTS.map(([id, time], i) => <div key={id} className={"vd-time" + (i === 5 ? " vd-lunch" : "")}>
            {time}{i === 5 && <small>after lunch</small>}
          </div>)}
          {kids.map((c, i) => <div key={c.childId} className="vd-grid-row">
            <div className="vd-rowname"><Kid name={c.displayName} color={i} size="small" /><span>{c.displayName}<small>{c.sectionId}</small></span></div>
            {SLOTS.map(([id]) => <div key={id} className={"vd-cell" + (away.includes(id) ? " vd-blocked" : "")}>
              {away.includes(id) && <small>Phone away</small>}
            </div>)}
          </div>)}
          {lessons.map(l => {
            const row = kids.findIndex(c => c.sectionId === l.sectionId);
            const slot = slotOf[l.lessonId];
            if (!slot) return null;
            const col = SLOTS.findIndex(([id]) => id === slot);
            const missed = !joined.includes(l.lessonId);
            const moved = scene === 1 && !original && plan.slots[l.lessonId] !== l.originalSlot;
            const turn = scene === 2 && meeraTurns.includes(l.lessonId);
            const tag = moved ? `From ${clockOf(l.originalSlot)}`
              : turn && useHistory ? (l.subject === "HINDI" ? "Her turn" : `Now ${clockOf(plan.slots[l.lessonId])}`) : null;
            const classes = ["vd-lesson", !original && missed && "vd-missed", (moved || turn) && "vd-marked",
              scene === 2 && !turn && "vd-dim", selected === l.lessonId && "vd-selected"].filter(Boolean).join(" ");
            return <button key={l.lessonId} data-subject={l.subject} className={classes}
              style={{ left: `calc(var(--name) + (100% - var(--name)) * ${col}/10 + 5px)`, top: 76 + row * 99, width: "calc((100% - var(--name))/10 - 10px)" }}
              onClick={() => setSelected(selected === l.lessonId ? null : l.lessonId)}
              aria-label={`${kids[row].displayName} ${label(l.subject)} at ${SLOTS[col][1]}`}>
              <b>{label(l.subject)}</b>
              <span>{original ? l.sectionId : missed ? (away.includes(slot) ? "Phone away" : "Missed · clash") : "✓ Can join"}</span>
              {tag && <small>{tag}</small>}
            </button>;
          })}
        </div>
      </div>
      {scene === 0 && <div className="vd-caption"><b>Three classes at nine.</b> One phone means one child can join. Two miss a turn.</div>}
      {scene === 1 && <>
        <div className="vd-caption">
          <b>{showPlan ? "Six classes moved. Six additional lessons." : "Twelve lessons compete for four phone turns."}</b> Every move keeps the teacher and class together.
        </div>
        <div className="vd-constraints">{rules.map(r => <div key={r}><Check /><span>{r}</span></div>)}</div>
      </>}
      {picked && <div className="vd-detail">
        <b>{label(picked.subject)} · Class {picked.sectionId}</b>
        <span>Original {clockOf(picked.originalSlot)} → This plan {clockOf(slotOf[picked.lessonId])}</span>
        <span>Whole class moves together</span>
      </div>}
      {scene === 2 && <>
        <div className="vd-history-wrap" aria-live="polite">{compare
          ? <><History plan={cases["00000"]} title="Without history" /><History plan={cases["00001"]} title="With history" /></>
          : <History plan={plan} title={useHistory ? "With history · a fairer turn" : "Without history · Meera misses again"} />}
        </div>
        <div className="vd-history-footer">
          <p>Only earlier sibling clashes create priority. A busy phone or a cancelled lesson does not.</p>
          <button className="secondary" onClick={() => setCompare(v => !v)}>{compare ? "Show selected plan" : "Compare both results"}</button>
        </div>
      </>}
      {scene === 3 && <div className="vd-caption">
        <b>{calls ? "Eight free periods. Eight lessons the siblings can join." : "Ten free periods. Ten lessons the siblings can join."}</b>{" "}
        {calls ? "10:30 and 14:45 are reserved for work calls." : "Add the work calls to see the timetable change."}{" "}
        <span>Without calls {noCalls.offered.H1.length}/{active.length}</span>
      </div>}
      {scene === 4 && <div className="vd-caption">
        <b>{absent ? "Three Maths classes cancelled across the school." : "All teachers present."}</b>{" "}
        {absent ? "Nine remaining lessons for these siblings. All nine can be joined." : "Mark the teacher absent to rearrange the remaining lessons."}{" "}
        <span>School {plan.accessible}/{plan.required}</span>
      </div>}
    </main>
    {!clean && <footer className="vd-footer"><div>
      <button className="quiet" onClick={() => go(0)}><RotateCcw />Reset</button>
      <button className="secondary" disabled={scene === 0} onClick={() => go(scene - 1)}><ArrowLeft />Back</button>
      <button className="primary" disabled={scene === 4} onClick={() => go(scene + 1)}>Next scene<ArrowRight /></button>
    </div></footer>}
    {clean && <button className="vd-restore" onClick={() => setClean(false)}>Show controls</button>}
  </div>;
}
