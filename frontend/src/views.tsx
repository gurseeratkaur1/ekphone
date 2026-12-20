import { Fragment, useState, type ReactNode } from "react";
import { Check, CircleCheck, CircleX, LockKeyhole, Video, VideoOff } from "lucide-react";
import { childName } from "./names";
import { classEnd, putAttendance, putAvailability, slotTime, SLOTS, type DayResponse, type Lesson, type Outcome, type ParentDay, type Subject } from "./api";
import { at, Dialog, formatDay, isoDay, Kid, now } from "./components/ui";
import { clock, period, slotClock, slotRange, subject, t } from "./i18n";

export interface Actions {
  live?: string;
  disabled: boolean;
  saving: boolean;
  submit: (write: () => Promise<DayResponse>) => void;
}

type Who = { name: string; color: number };
type Entry = Lesson & { subject: Subject; outcome: Outcome | null; joinUrl: string | null; who: Who[] };

const names = (who: Who[]) => who.map(w => w.name).join(" & ");
const startsAt = (date: string, slot: string) => at(date, slotTime(slot));
const endsAt = (date: string, slot: string) => at(date, classEnd(slotTime(slot)));

function meetingLink(url: string | null) {
  if (!url) return null;
  let link: URL;
  try { link = new URL(url); } catch { return null; }
  const { protocol, hostname } = link;
  if (protocol !== "https:" || /(^|\.)(example\.(com|org|net)|invalid|example)\.?$/i.test(hostname)) return null;
  return url;
}

// Opens the class link, or a classroom preview for sample and placeholder hosts.
function Join({ slotId, sectionId, joinUrl, title, who, children, className = "join" }: {
  slotId: string; sectionId: string; joinUrl: string | null; title: string; who: string; children: ReactNode; className?: string;
}) {
  const [open, setOpen] = useState(false);
  const url = meetingLink(joinUrl);
  const label = t("joinLabel", { subject: title, time: slotClock(slotId), who });
  if (url) return <a className={className} href={url} target="_blank" rel="noreferrer noopener" aria-label={label} title={label}>{children}</a>;
  return <>
    <button className={className} aria-label={label} aria-haspopup="dialog" onClick={() => setOpen(true)}>{children}</button>
    {open && <Dialog title={`${title} · ${t("classSection", { section: sectionId })}`} close={() => setOpen(false)}>
      <div className="classroom">
        <VideoOff />
        <strong className="time">{slotRange(slotId)}</strong>
        <p>{t("classroomText")}</p>
        <button className="primary" onClick={() => setOpen(false)}>{t("leave")}</button>
      </div>
    </Dialog>}
  </>;
}

function joinFor(e: Entry, text = t("join"), className?: string) {
  return e.slotId && <Join slotId={e.slotId} sectionId={e.sectionId} joinUrl={e.joinUrl} title={subject(e.subject)} who={names(e.who)} className={className}>
    <Video />{text}
  </Join>;
}

function Time({ slot }: { slot: string }) {
  return <span className="t">{slotClock(slot)}<small>{period(slotTime(slot))}</small></span>;
}

function Row({ e, end, note, children }: { e: Entry; end?: boolean; note?: string; children?: ReactNode }) {
  const together = e.who.length > 1 ? ` · ${t("together")}` : "";
  return <li className={end ? "done" : undefined}>
    {e.slotId && <Time slot={e.slotId} />}
    <Kid name={e.who[0].name} color={e.who[0].color} />
    <div className="what"><b>{subject(e.subject)}</b><span>{names(e.who)} · {e.sectionId}{together}{note && ` · ${note}`}</span></div>
    {children}
  </li>;
}

// Rows in time order, with lunch between the morning and afternoon blocks.
function Day({ items }: { items: { slot: string | null; node: ReactNode }[] }) {
  return <ul className="day-list">{items.map((item, i) => {
    const prev = items[i - 1]?.slot;
    const lunch = prev && item.slot && prev <= "S05" && item.slot >= "S06";
    return <Fragment key={i}>
      {lunch && <li className="lunch">{t("lunch", { time: `${clock("12:45")} – ${clock("13:15")}` })}</li>}
      {item.node}
    </Fragment>;
  })}</ul>;
}

function entries(data: ParentDay) {
  const kids = new Map(data.children.map((c, i) => [c.childId, { name: childName(c), color: i }]));
  const byLesson = new Map<string, Entry>();
  for (const row of data.lessons) {
    const who = kids.get(row.childId) ?? { name: row.childId, color: 0 };
    const shared = byLesson.get(row.lessonId);
    if (shared) shared.who.push(who);
    else byLesson.set(row.lessonId, { ...row, who: [who] });
  }
  return [...byLesson.values()].sort((a, b) => (a.slotId ?? "Z").localeCompare(b.slotId ?? "Z"));
}

function PlannedDay({ data, date, live }: { data: ParentDay; date: string; live?: string }) {
  const all = entries(data);
  const offered = all.filter(e => e.slotId && e.status !== "CANCELLED" && e.outcome === "OFFERED");
  const missed = all.filter(e => !offered.includes(e));
  const time = now();
  const isToday = isoDay(time) === date;
  const nowEntry = live ? offered.find(e => e.slotId === live) : undefined;
  const card = nowEntry ?? (isToday ? offered.find(e => startsAt(date, e.slotId!) > time) : undefined);
  const clashed = [...new Set(missed.filter(e => e.outcome === "CLASH").flatMap(e => e.who.map(w => w.name)))];

  function reason(e: Entry) {
    if (e.status === "CANCELLED" || !e.slotId) return t("reasonCancelled");
    if (e.outcome === "BLOCKED") return t("reasonAway");
    const owner = offered.find(o => o.slotId === e.slotId);
    return owner ? t("reasonClash", { name: names(owner.who), subject: subject(owner.subject) }) : t("reasonClashAny");
  }

  return <>
    {card && <section className="now" aria-live="polite">
      <p className="when">{nowEntry && <i />}{nowEntry
        ? t("nowUntil", { time: clock(classEnd(slotTime(card.slotId!))) })
        : t("nextAt", { time: `${slotClock(card.slotId!)} ${period(slotTime(card.slotId!))}` })}</p>
      <div className="who">
        <Kid name={card.who[0].name} color={card.who[0].color} size="big" />
        <div><b>{names(card.who)}</b><span>{t("classOf", { subject: subject(card.subject), section: card.sectionId })}</span></div>
      </div>
      {joinFor(card, t("joinChild", { name: names(card.who) }), "primary")}
    </section>}
    <Day items={offered.filter(e => e !== card).map(e => ({
      slot: e.slotId,
      node: <Row e={e} end={isToday && endsAt(date, e.slotId!) <= time}>{joinFor(e)}</Row>,
    }))} />
    {missed.length > 0 && <section className="missed">
      <h2>{t("cantJoin", { n: missed.length })}</h2>
      {missed.some(e => e.slotId) && <p className="hint">{t("anywayHint")}</p>}
      <ul>{missed.map(e => <li key={e.lessonId}>
        <Kid name={e.who[0].name} color={e.who[0].color} size="small" />
        <div>
          <b>{e.slotId && `${slotClock(e.slotId)} · `}{subject(e.subject)} · {names(e.who)}</b>
          <span>{reason(e)}</span>
          {e.slotId && e.status !== "CANCELLED" && joinFor(e, t("joinAnyway"), "anyway")}
        </div>
      </li>)}</ul>
      {clashed.length > 0 && <p className="fair">{t("fairness", { names: clashed.join(" & ") })}</p>}
    </section>}
  </>;
}

// No plan by 9 am: the usual timetable, and the parent chooses at a clash.
function UsualDay({ data }: { data: ParentDay }) {
  const all = entries(data);
  const slots = [...new Set(all.map(e => e.slotId))];
  const away = (e: Entry) => e.slotId && data.phone.blockedSlots.includes(e.slotId) ? t("awayNote") : undefined;
  const row = (e: Entry) => <Row key={e.lessonId} e={e} note={away(e)}>
    {e.status === "CANCELLED" || !e.slotId ? <span className="muted">{t("cancelled")}</span> : joinFor(e)}
  </Row>;
  return <>
    <div className="notice"><b>{t("fallbackTitle")}</b>{t("fallbackText")}</div>
    <Day items={slots.map(slot => {
      const here = all.filter(e => e.slotId === slot);
      return {
        slot, node: here.length > 1 && slot
          ? <li className="same"><p>{t("sameTime", { time: slotClock(slot) })}</p><ul>{here.map(row)}</ul></li>
          : here.map(row),
      };
    })} />
  </>;
}

function BusyForm({ day, draft, onDraft, submit, disabled, saving }: Actions & {
  day: Extract<DayResponse, { role: "PARENT" }>; draft: string[] | null; onDraft: (slots: string[] | null) => void;
}) {
  const { date, data } = day;
  const { phone } = data;
  const busy = draft ?? phone.blockedSlots;
  const today = isoDay(now());
  const title = date === today ? t("busyToday") : date === isoDay(now() + 86400000) ? t("busyTomorrow") : t("busyDate", { date: formatDay(date) });
  const opens = at(date, "08:00") - 14 * 3600000;
  const kids = <div className="kids">{data.children.map((c, i) => <span key={c.childId}>
    <Kid name={childName(c)} color={i} />{childName(c)} <small>{c.sectionId}</small>
  </span>)}</div>;
  function toggle(id: string) {
    const slots = busy.includes(id) ? busy.filter(s => s !== id) : [...busy, id].sort();
    onDraft(slots.join() === phone.blockedSlots.join() ? null : slots);
  }

  if (!phone.editable) return <section className="ask">
    <h2>{t("busyLocked")}</h2>
    {kids}
    {!day.runStatus && now() < opens ? <p>{t("opensAt", { date: formatDay(isoDay(opens)) })}</p> : <>
      <p className="row"><LockKeyhole />{phone.confirmed ? t("lockedSaved") : t("lockedNone")}</p>
      <p className="mt-2">{busy.length ? t("busyAt", { times: busy.map(slotRange).join(", ") }) : t("freeAllDay")}</p>
    </>}
  </section>;

  return <section className="ask">
    <h2>{title}</h2>
    <p>{t("busyHelp")}</p>
    {kids}
    {(["morning", "afternoon"] as const).map((part, i) => <fieldset key={part} className="period">
      <legend>{t(part)}</legend>
      <div className="tiles">{SLOTS.slice(i * 5, i * 5 + 5).map(([id]) => <label key={id} className="tile">
        <input type="checkbox" checked={busy.includes(id)} disabled={disabled} onChange={() => toggle(id)} />
        <b>{slotRange(id)}</b><span>{busy.includes(id) ? t("away") : t("free")}</span>
      </label>)}</div>
    </fieldset>)}
    <div className="form-actions">
      <p role="status"><span className="count">{busy.length === 1 ? t("awayOne") : busy.length ? t("awayMany", { n: busy.length }) : t("freeAllDay")}</span>
        {draft && <span>{t("unsaved")}</span>}</p>
      <button className="primary" disabled={disabled || (phone.confirmed && !draft)}
        onClick={() => submit(async () => ({ ...day, data: { ...data, phone: await putAvailability(date, busy) } }))}>
        {saving ? t("saving") : phone.confirmed && !draft ? <><Check />{t("saved")}</> : busy.length ? t("save") : t("saveFree")}
      </button>
    </div>
    <small>{t("saveBy")}</small>
  </section>;
}

export function ParentView(props: Actions & {
  day: Extract<DayResponse, { role: "PARENT" }>;
  draft: string[] | null;
  onDraft: (slots: string[] | null) => void;
}) {
  const { day, live } = props;
  if (!day.data.children.length) return <p className="empty">{t("noChildren")}</p>;
  if (!day.data.lessons.length) return <BusyForm {...props} />;
  // Unpublished lessons are the usual timetable: FALLBACK, or a late plan still generating.
  return day.phase === "PUBLISHED" ? <PlannedDay data={day.data} date={day.date} live={live} /> : <UsualDay data={day.data} />;
}

export function TeacherView({ day, live, submit, saving, disabled }: Actions & { day: Extract<DayResponse, { role: "TEACHER" }> }) {
  const { date, data } = day;
  const { attendance } = data;
  const mark = t(`mark${attendance.mark}` as const);
  const title = subject(data.subject);
  const choices = [
    ["PRESENT", t("yesTeaching"), t("yesSub"), <CircleCheck />],
    ["ABSENT", t("noAbsent"), t("noSub"), <CircleX />],
  ] as const;
  return <>
    {attendance.editable ? <section className="ask">
      <h2>{date === isoDay(now()) ? t("teachToday") : t("teachDate", { date: formatDay(date) })}</h2>
      <div className="choice">{choices.map(([value, label, hint, icon]) => <button key={value} data-mark={value}
        aria-pressed={attendance.mark === value} disabled={disabled}
        onClick={() => attendance.mark !== value && submit(async () => ({ ...day, data: { ...data, attendance: await putAttendance(date, value) } }))}>
        {icon}<span>{label}<small>{hint}</small></span>
      </button>)}</div>
      <p className="saved" role="status">{saving ? t("saving") : attendance.mark !== "UNCONFIRMED" && <><Check />{t("savedChange")}</>}</p>
    </section> : data.lessons.length === 0 ? <section className="ask">
      <h2>{t("attendanceLine", { mark })}</h2>
      <p className="mt-2">{!day.runStatus && now() < at(date, "00:00") ? t("confirmWindow") :
        attendance.mark === "UNCONFIRMED" ? t("unconfirmedCounted") : t("attendanceLocked")}</p>
    </section> : <p className="teacher-status">{t("attendanceLine", { mark })}</p>}
    {data.lessons.length > 0 && <>
      <h2 className="list-title">{t("yourClasses", { subject: title })}</h2>
      <ul className="day-list">{data.lessons.map(l => <li key={l.lessonId} className={l.slotId && live === l.slotId ? "live-row" : undefined}>
        {l.slotId ? <Time slot={l.slotId} /> : <span className="t" />}
        <div className="what"><b>{t("classSection", { section: l.sectionId })}</b></div>
        {l.slotId ? <Join slotId={l.slotId} sectionId={l.sectionId} joinUrl={l.joinUrl} title={title} who={t("classSection", { section: l.sectionId })}>
          <Video />{t("start")}
        </Join> : <span className="muted">{t("cancelled")}</span>}
      </li>)}</ul>
    </>}
  </>;
}
