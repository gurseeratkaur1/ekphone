import { useState } from "react";
import { ArrowLeft, ArrowRight, Check, RotateCcw } from "lucide-react";
import { classEnd, SLOTS, slotTime, SUBJECT, type Subject } from "./api";
import { Dates } from "./components/Dates";
import { isoDay, Logo } from "./components/ui";
import examples from "./showcase.json";
import "./showcase.css";

const homes = ["H1", "H2", "H3"] as const;
type Home = typeof homes[number];
type Plan = {
  slots: Record<string, string>;
  offered: Record<Home, string[]>;
  required: number;
  accessible: number;
  moved: number;
};
const plans: Record<string, Plan> = examples.cases;
const labels = { H1: "Siblings", H2: "Twins", H3: "Riya" };
const reasons = { H1: "A parent needs the phone for work calls", H2: "A parent takes the phone to the market", H3: "A parent takes the phone on a delivery" };
const subject = (id: string) => SUBJECT[id as Subject];

function family(home: Home, plan: Plan, busy: string[]) {
  const children = examples.children.filter(c => c.householdId === home);
  const lessons = examples.lessons.flatMap(l => {
    const pupils = children.filter(c => c.sectionId === l.sectionId);
    return pupils.length && plan.slots[l.lessonId] ? [{
      ...l, size: pupils.length, names: pupils.map(c => c.displayName).join(" & "),
      offered: plan.offered[home].includes(l.lessonId),
    }] : [];
  });
  const rows = SLOTS.map(([slot, start]) => ({
    slot, start, blocked: busy.includes(slot),
    before: lessons.filter(l => l.originalSlot === slot),
    after: lessons.filter(l => plan.slots[l.lessonId] === slot),
  }));
  // A phone can show one stream. Everyone in its section can watch together.
  const before = rows.reduce((sum, r) => sum + (r.blocked ? 0 : Math.max(0, ...r.before.map(l => l.size))), 0);
  return { home, children, lessons, rows, before, after: plan.offered[home].length, busy };
}

type Family = ReturnType<typeof family>;

function Comparison({ group }: { group: Family }) {
  const free = SLOTS.length - group.busy.length;
  const count = group.lessons.length;
  const remaining = count - group.after;
  return <>
    <h2>{group.children.map(c => c.displayName).join(", ")}</h2>
    <p className="family-math">{group.home === "H1"
      ? `Originally, ${count} classes overlap in ${group.before} slots. Spreading them across ${free} free phone slots lets the siblings join ${group.after}. ${remaining === 0 ? "All classes fit." : remaining === 1 ? "One class must be missed." : `${remaining} misses are unavoidable.`}`
      : group.home === "H2"
        ? `Both children are in 3B. They watch each class together, so ${count} phone slots cover ${2 * count} lessons.`
        : "Riya is in 5C with Kabir. Moving a class changes the schedule for both families."}</p>
    <table className="comparison">
      <caption className="sr-only">Phone schedule for {labels[group.home]} before and after planning</caption>
      <thead><tr><th scope="col">IST</th><th scope="col">Original</th><th scope="col">EkPhone</th></tr></thead>
      <tbody>{group.rows.map(({ slot, start, blocked, before, after }) =>
        <tr key={slot}>
          <th scope="row">{start}<span>{classEnd(start)}</span></th>
          {[before, after].map((items, i) => <td key={i}>
            {blocked && <b className="miss">Phone busy</b>}
            {!blocked && i === 0 && items.length > 1 && <b className="miss">Choose 1 of {items.length}</b>}
            {!blocked && !items.length && <span className="free-slot">—</span>}
            {items.map(l => {
              const missed = blocked || (i === 1 && !l.offered);
              return <div key={l.lessonId} className={missed ? "miss" : ""}>
                {missed && <span className="sr-only">Missed </span>}
                {i === 1 && !missed && <Check aria-hidden="true" />}
                {subject(l.subject)}<span>{l.names}</span>
              </div>;
            })}
          </td>)}
        </tr>)}</tbody>
    </table>
  </>;
}

function lossHistory(group: Family) {
  const past: Record<string, string[]>[] = examples.history;
  return group.children.map(c => {
    const prior = past.map(day => day[c.childId]);
    const missed = group.lessons.filter(l => l.sectionId === c.sectionId && !l.offered).map(l => l.subject);
    return { name: c.displayName, days: [...prior, missed], count: prior.flat().length + missed.length };
  });
}

function History({ records, date, enabled }: { records: ReturnType<typeof lossHistory>; date: string; enabled: boolean }) {
  const shortDate = (days: number) => new Date(Date.parse(date) - days * 86400000)
    .toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  return <section className="history-panel" id="history">
    <h2>Who misses a lesson?</h2>
    <p>The last two days each had two sibling clashes. {enabled
      ? "EkPhone gives priority to children who lost a turn and tries to avoid repeated misses in the same subject."
      : "The plan ignores earlier clashes. Turn on history to compare."}</p>
    <table className="history-grid">
      <thead><tr><th>Child</th><th>{shortDate(2)}</th><th>{shortDate(1)}</th><th>Selected day</th><th>Total</th></tr></thead>
      <tbody>{records.map(row => <tr key={row.name}>
        <th scope="row">{row.name}</th>
        {row.days.map((misses, i) => <td key={i}>{misses.map(subject).join(", ") || "—"}</td>)}
        <td>{row.count}</td>
      </tr>)}</tbody>
    </table>
    <p>A dash means every active subject was offered. Only sibling clashes carry forward. Busy times and cancellations don’t create priority.</p>
  </section>;
}

export default function Showcase() {
  const today = isoDay(Date.now());
  const [date, setDate] = useState(today);
  const [flags, setFlags] = useState([false, false, false, false, true]);
  const [index, setIndex] = useState(0);
  const plan = plans[flags.map(Number).join("")];
  const groups = homes.map((h, i) => family(h, plan, flags[i] ? examples.busy[h] : []));
  const before = groups.reduce((n, g) => n + g.before, 0);
  const records = lossHistory(groups[0]);
  const options = [
    ...homes.map(h => [reasons[h], `${labels[h]} · ${examples.busy[h].map(slotTime).join(" and ")} IST`]),
    ["Maths teacher is absent", "3 classes cancelled across 3 sections"],
    ["Use two days of history", "Share unavoidable clashes more fairly"],
  ];
  return <>
    <header className="mast"><Logo /><a className="quiet" href="/"><ArrowLeft />Back to EkPhone</a></header>
    <main className="shell school showcase">
      <div className="page-head">
        <div><h1>Three families, three phones</h1></div>
        <Dates today={today} date={date} change={setDate} disabled={false} />
      </div>
      <p>Six children have four subjects each. A phone can play one class at a time. Children in the same class can watch together.</p>
      <section className="impact" aria-live="polite" aria-label="Lessons children can join">
        <div>Original<strong>{before} / {plan.required}</strong></div>
        <ArrowRight />
        <div>EkPhone<strong>{plan.accessible} / {plan.required}</strong></div>
        <div><b>Children can join {plan.accessible - before} more lessons</b>
          <span>{plan.moved} classes moved. Each child who can join counts once per lesson.</span>
        </div>
      </section>
      <div className="example-grid">
        <div>
          <section className="choices">
            <div className="row justify-between"><h2>Change the day</h2>
              <button className="quiet" onClick={() => { setFlags([false, false, false, false, true]); setIndex(0); }}><RotateCcw />Reset</button>
            </div>
            {options.map(([label, hint], i) => <label key={label}>
              <input type="checkbox" checked={flags[i]} onChange={() => {
                setFlags(flags.map((v, j) => i === j ? !v : v));
                setIndex(i < 3 ? i : 0);
              }} />
              <span>{label}<small>{hint}</small></span>
            </label>)}
          </section>
          <div className="example-note" aria-live="polite">
            <strong>Three days of missed lessons</strong>
            <div>{records.map(r => <span key={r.name}>{r.name} <b>{r.count}</b></span>)}</div>
            <a href="#history">See missed subjects <ArrowRight /></a>
          </div>
          <History records={records} date={date} enabled={flags[4]} />
          <details className="rules">
            <summary>How the plan works</summary>
            <p>One teacher per subject teaches three sections. Teachers and sections can’t be double-booked. Teachers can teach at most two consecutive classes before a break. Lunch runs from 12:45 to 13:15 IST.</p>
            <p>The original column counts the most children who could watch without moving any classes. EkPhone moves whole classes to improve access, then balances missed turns and limits timetable changes.</p>
            <p>These 32 examples were solved and independently checked in advance. Pick any date, including weekends, to replay the same two prior days and test a plan. Changes stay on this page.</p>
          </details>
        </div>
        <section className="family-example">
          <div className="tabs" role="group" aria-label="Compare family schedules">
            {groups.map((g, i) => <button key={g.home} aria-pressed={i === index} onClick={() => setIndex(i)}>
              {labels[g.home]}<span>{g.before} → {g.after}</span>
            </button>)}
          </div>
          <Comparison group={groups[index]} />
        </section>
      </div>
    </main>
  </>;
}
