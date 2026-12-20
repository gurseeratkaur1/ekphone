import { useState } from "react";
import { Check, ChevronDown, LockKeyhole, Video, VideoOff } from "lucide-react";
import { childName } from "./names";
import { classEnd, classTime, putAttendance, putAvailability, slotTime, SLOTS, SUBJECT, type DayResponse, type Lesson, type Outcome, type ParentDay } from "./api";
import { at, Dialog, formatDay, isoDay, now } from "./components/ui";

export interface Actions {
  live?: string;
  disabled: boolean;
  saving: boolean;
  submit: (write: () => Promise<DayResponse>) => void;
}

type Entry = Lesson & {
  title: string;
  color?: number;
  who: string[];
  outcome: Outcome | null;
  joinUrl: string | null;
};

function meetingLink(url: string | null) {
  if (!url) return null;
  let link: URL;
  try { link = new URL(url); } catch { return null; }
  const { protocol, hostname } = link;
  if (protocol !== "https:" || /(^|\.)(example\.(com|org|net)|invalid|example)\.?$/i.test(hostname)) return null;
  return url;
}

function Join({ entry }: { entry: Entry }) {
  const [open, setOpen] = useState(false);
  const { slotId, title, who, sectionId } = entry;
  if (!slotId) return null;
  const url = meetingLink(entry.joinUrl);
  const time = classTime(slotId);
  const label = `Join ${title} at ${time} for ${who.join(" & ")}`;
  const content = <><Video />Join</>;
  if (url) return <a className="join" href={url} target="_blank" rel="noreferrer noopener"
    aria-label={label} title={label}>{content}</a>;
  return <>
    <button className="join" aria-label={label} aria-haspopup="dialog" onClick={() => setOpen(true)}>{content}</button>
    {open && <Dialog title={`${title} · Section ${sectionId}`} close={() => setOpen(false)}>
      <div className="classroom">
        <VideoOff />
        <strong className="time">{time} IST</strong>
        <p>Classroom preview. Your camera and microphone are off.</p>
        <button className="primary" onClick={() => setOpen(false)}>Leave classroom</button>
      </div>
    </Dialog>}
  </>;
}

function Agenda({ entries, live, filter }: { entries: Entry[]; live?: string; filter?: Set<string> }) {
  const owner = new Map(entries.filter(e => e.outcome === "OFFERED").map(e => [e.slotId, e.who.join(" & ")]));
  const available: Entry[] = [];
  const unavailable: Entry[] = [];
  for (const entry of entries) {
    if (filter && !filter.has(entry.lessonId)) continue;
    if (entry.status === "CANCELLED" || entry.outcome === "BLOCKED" || entry.outcome === "CLASH") unavailable.push(entry);
    else available.push(entry);
  }

  function list(items: Entry[], label: string) {
    const groups = new Map<string | null, Entry[]>();
    for (const entry of items) {
      if (!groups.has(entry.slotId)) groups.set(entry.slotId, []);
      groups.get(entry.slotId)!.push(entry);
    }
    return <ol className="agenda" aria-label={label}>
      {[...groups].map(([slot, lessons]) => {
        const time = slotTime(slot);
        return <li key={slot ?? "cancelled"} aria-current={slot === live ? "time" : undefined}>
          <div className="time">{time}
            {slot && <span className="end">{classEnd(time)}</span>}
            {slot === live && <span className="live">Live</span>}
          </div>
          <div className="classes">{lessons.map(e => {
            const cancelled = e.status === "CANCELLED";
            const reason = cancelled ? "Cancelled" : e.outcome === "BLOCKED" ? "Phone busy" :
              e.outcome === "CLASH" ? `Phone with ${owner.get(slot) || "a sibling"}` : "";
            return <div className="class-row" key={e.lessonId}>
              <div className="agenda-lesson" data-color={e.color}>
                <strong>{e.title}</strong>
                {(!filter || e.who.length > 1) && <span>{e.who.join(" & ")}{e.who.length > 1 && !reason && " · Together"}</span>}
              </div>
              {reason && <span className="reason">{reason}</span>}
              {!cancelled && <Join entry={e} />}
            </div>;
          })}</div>
        </li>;
      })}
    </ol>;
  }

  return <>
    {available.length > 0 && list(available, "Class schedule")}
    {unavailable.length > 0 && <details className="unavailable" open={!available.length}>
      <summary className="row">Unavailable <span>{unavailable.length}</span><ChevronDown /></summary>
      {list(unavailable, "Unavailable classes")}
    </details>}
  </>;
}

export function FamilySchedule({ data, live }: { data: ParentDay; live?: string }) {
  const [child, select] = useState("");
  const names = new Map(data.children.map((c, i) => [c.childId, { name: childName(c), color: i }]));
  const lessons = new Map<string, Entry>();
  for (const row of data.lessons) {
    const person = names.get(row.childId);
    const who = person?.name ?? row.childId;
    const shared = lessons.get(row.lessonId);
    if (shared) shared.who.push(who);
    else lessons.set(row.lessonId, { ...row, title: SUBJECT[row.subject], who: [who], color: person?.color });
  }
  const entries = [...lessons.values()].sort((a, b) => (a.slotId ?? "Z").localeCompare(b.slotId ?? "Z"));
  const ids = child ? new Set(data.lessons.filter(l => l.childId === child).map(l => l.lessonId)) : undefined;
  return <>
    {data.children.length > 1 && <div className="tabs children" role="group" aria-label="Filter by child">
      <button aria-pressed={!child} onClick={() => select("")}><span className="everyone">Everyone</span><span className="all">All</span></button>
      {data.children.map((c, i) => <button key={c.childId} aria-pressed={child === c.childId}
        onClick={() => select(c.childId)}><span className="child-name"><i data-color={i} />{childName(c)}</span><span className="section-id">{c.sectionId}</span></button>)}
    </div>}
    <Agenda key={child} entries={entries} filter={ids} live={live} />
  </>;
}

export function ParentView({ day, live, submit, disabled, saving, draft, onDraft }: Actions & {
  day: Extract<DayResponse, { role: "PARENT" }>;
  draft: string[] | null;
  onDraft: (slots: string[] | null) => void;
}) {
  const { date, data } = day;
  const { phone } = data;
  const busy = draft ?? phone.blockedSlots;
  if (!data.children.length) return <p className="empty">No children are enrolled for this date.</p>;
  if (data.lessons.length) return <FamilySchedule data={data} live={live} />;
  const opens = at(date, "08:00") - 14 * 3600000;
  const early = !day.runStatus && now() < opens;
  function toggle(id: string) {
    const slots = busy.includes(id) ? busy.filter(s => s !== id) : [...busy, id].sort();
    onDraft(slots.join() === phone.blockedSlots.join() ? null : slots);
  }
  return <section className="response">
    <h2>{phone.editable ? "When is the phone busy?" : "Phone availability"}</h2>
    <p className="roster">{data.children.map(c => <span key={c.childId}>{childName(c)} · {c.sectionId}</span>)}</p>
    {phone.editable ? <>
      <p>Select times when your children can’t use the phone.</p>
      <div className="slots">
        {["Before lunch", "After lunch"].map((period, i) => <fieldset key={period}>
          <legend>{period} · IST</legend>
          {SLOTS.slice(i * 5, i * 5 + 5).map(([id]) => <label key={id}>
            <input type="checkbox" checked={busy.includes(id)} disabled={disabled} onChange={() => toggle(id)} />
            {classTime(id)}
          </label>)}
        </fieldset>)}
      </div>
      <div className="form-actions">
        <p role="status">{draft && "Unsaved · "}{busy.length ? `${busy.length} busy ${busy.length === 1 ? "period" : "periods"}` : (draft || phone.confirmed) && "Free all day"}</p>
        <button className="primary" disabled={disabled || (phone.confirmed && !draft)}
          onClick={() => submit(async () => ({ ...day, data: { ...data, phone: await putAvailability(date, busy) } }))}>
          {saving ? "Saving…" : phone.confirmed && !draft ? <><Check />Saved</> : busy.length ? "Save busy times" : "Confirm free all day"}
        </button>
      </div>
      <small>Save by 08:00 IST. The form closes earlier if planning starts.</small>
    </> : early ? <p>Mark busy times from 18:00 IST on {formatDay(isoDay(opens))}.</p> : <>
      <p className="row"><LockKeyhole />{phone.confirmed ? "Saved and locked" : "Locked without a response"}</p>
      <p className="mt-2">{busy.length ? "Busy at " + busy.map(classTime).join(", ") + " IST" : "Phone free all day"}</p>
    </>}
  </section>;
}

export function TeacherView({ day, live, submit, saving, disabled }: Actions & { day: Extract<DayResponse, { role: "TEACHER" }> }) {
  const { date, data } = day;
  const { attendance } = data;
  const label = attendance.mark === "ABSENT" ? "Absent" : attendance.mark === "PRESENT" ? "Present" : "Unconfirmed";
  return <>
    {attendance.editable ? <section className="response">
      <h2>Are you teaching on {formatDay(date)}?</h2>
      <p className="mt-2">Marking absent cancels your classes for this day.</p>
      <div className="row mt-5 flex-wrap attendance">
        {(["PRESENT", "ABSENT"] as const).map(mark => <button key={mark}
          className="secondary" aria-pressed={attendance.mark === mark}
          disabled={disabled || attendance.mark === mark}
          onClick={() => submit(async () => ({ ...day, data: { ...data, attendance: await putAttendance(date, mark) } }))}>
          {attendance.mark === mark && <Check />}{mark === "PRESENT" ? "Present" : "Absent"}
        </button>)}
        <span role="status">{saving ? "Saving…" : attendance.mark !== "UNCONFIRMED" && "Saved"}</span>
      </div>
      <small>Confirm by 08:00 IST. The form closes earlier if planning starts.</small>
    </section> : data.lessons.length === 0 ? <section className="response">
      <h2>Attendance · {label}</h2>
      <p className="mt-2">{!day.runStatus && now() < at(date, "00:00") ? "Confirm between midnight and 08:00 IST on this date." :
        attendance.mark === "UNCONFIRMED" ? "The school schedules unconfirmed teachers as present." : "Attendance is locked."}</p>
    </section> : <p className="teacher-status">Attendance · <strong>{label}</strong></p>}
    {data.lessons.length > 0 && <Agenda live={live} entries={data.lessons.map(l => ({
      ...l, title: SUBJECT[data.subject], who: [`Section ${l.sectionId}`], outcome: l.slotId ? "OFFERED" : "CANCELLED",
    }))} />}
  </>;
}
