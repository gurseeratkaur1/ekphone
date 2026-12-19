import { useEffect, useState } from "react";
import {
  putAttendance, putAvailability, slotTime, startRun, SLOTS, SUBJECT,
  type CoordinatorDay, type RunStatus, type Mark, type Outcome, type ParentDay, type TeacherDay,
} from "./api";
import { Button, Card, cx, JoinLink, Pill, type Tone } from "./components/ui";

interface Actions {
  date: string;
  submit: (action: () => Promise<unknown>) => Promise<void>;
  saving: boolean;
  disabled: boolean;
}

// ---------- Parent ----------
const OUTCOME: Record<Outcome, [Tone, string]> = {
  OFFERED: ["ok", "Use the phone"],
  CLASH: ["warn", "Phone with a sibling"],
  BLOCKED: ["neutral", "Phone busy"],
  CANCELLED: ["risk", "Cancelled"],
};

export function ParentView({ date, data, submit, saving, disabled }: Actions & { data: ParentDay }) {
  const { phone } = data;
  const [busy, setBusySlots] = useState(new Set(phone.blockedSlots));
  useEffect(() => setBusySlots(new Set(phone.blockedSlots)), [phone]);
  const changed = busy.size !== phone.blockedSlots.length || phone.blockedSlots.some((slot) => !busy.has(slot));
  const names = Object.fromEntries(data.children.map((c) => [c.childId, c.displayName]));
  const toggle = (slot: string) =>
    setBusySlots((s) => {
      const next = new Set(s);
      if (!next.delete(slot)) next.add(slot);
      return next;
    });

  return (
    <>
      <Card title="Children">
        <ul className="flex flex-wrap gap-2">
          {data.children.map((c) => (
            <li key={c.childId}><Pill tone="accent">{c.displayName} · {c.sectionId}</Pill></li>
          ))}
        </ul>
      </Card>

      <Card title="When is the phone busy?" right={<Pill tone={phone.confirmed && !changed ? "ok" : "neutral"}>{changed ? "Unsaved changes" : phone.confirmed ? "Saved" : "Not sent: free all day"}</Pill>}>
        <div className="grid grid-cols-5 gap-2 sm:grid-cols-10">
          {SLOTS.map(([slot, time]) => (
            <button
              key={slot}
              disabled={disabled || !phone.editable}
              aria-pressed={busy.has(slot)}
              onClick={() => toggle(slot)}
              className={cx("num h-12 rounded-control border text-[14px] font-medium disabled:opacity-60", busy.has(slot) ? "hatch border-ink-3 bg-subtle" : "border-line-strong bg-surface")}
            >
              {time}
            </button>
          ))}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button
            variant="primary"
            busy={saving}
            disabled={disabled || !phone.editable}
            onClick={() => submit(() => putAvailability(date, [...busy].sort()))}
          >
            Save busy times
          </Button>
          {!phone.editable && <span className="text-ink-3">Editing is closed for this date.</span>}
        </div>
      </Card>

      <Card title="Lessons">
        {data.lessons.length === 0 ? (
          <p className="text-ink-3">Lessons appear here once the plan is published, or at 09:00.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <tbody>
                {data.lessons.map((l) => (
                  <tr key={l.childId + l.lessonId} className="border-t border-line">
                    <td className="num py-2 pr-3 font-bold">{slotTime(l.slotId)}</td>
                    <td className="py-2 pr-3">{names[l.childId]}</td>
                    <td className="py-2 pr-3">{SUBJECT[l.subject]}</td>
                    <td className="py-2 pr-3">
                      {l.outcome ? <Pill tone={OUTCOME[l.outcome][0]}>{OUTCOME[l.outcome][1]}</Pill> : l.status === "CANCELLED" && <Pill tone="risk">Cancelled</Pill>}
                    </td>
                    <td className="py-2 text-right"><JoinLink href={l.joinUrl} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

// ---------- Teacher ----------
export function TeacherView({ date, data, submit, saving, disabled }: Actions & { data: TeacherDay }) {
  const { attendance } = data;
  const mark = (m: Mark) => submit(() => putAttendance(date, m));

  return (
    <>
      <Card title="Are you teaching on this date?" right={<Pill tone={attendance.mark === "PRESENT" ? "ok" : attendance.mark === "ABSENT" ? "risk" : "neutral"}>{attendance.mark === "UNCONFIRMED" ? "Not confirmed" : attendance.mark === "PRESENT" ? "Present" : "Absent"}</Pill>}>
        <div className="flex flex-wrap gap-2">
          <Button variant={attendance.mark === "PRESENT" ? "primary" : "secondary"} disabled={disabled || !attendance.editable} busy={saving} onClick={() => mark("PRESENT")}>Present</Button>
          <Button variant={attendance.mark === "ABSENT" ? "primary" : "secondary"} disabled={disabled || !attendance.editable} busy={saving} onClick={() => mark("ABSENT")}>Absent</Button>
        </div>
        {!attendance.editable && <p className="mt-2 text-ink-3">Attendance is open from 00:00 to 08:00 IST.</p>}
      </Card>

      <Card title={`${SUBJECT[data.subject]} lessons`}>
        {data.lessons.length === 0 ? (
          <p className="text-ink-3">Your lessons appear here once the plan is published, or at 09:00.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <tbody>
                {data.lessons.map((l) => (
                  <tr key={l.lessonId} className="border-t border-line">
                    <td className="num py-2 pr-3 font-bold">{slotTime(l.slotId)}</td>
                    <td className="py-2 pr-3">Section {l.sectionId}</td>
                    <td className="py-2 pr-3">{l.status === "CANCELLED" && <Pill tone="risk">Cancelled</Pill>}</td>
                    <td className="py-2 text-right"><JoinLink href={l.joinUrl} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

// ---------- Coordinator ----------
const SHORT = { ENGLISH: "EN", HINDI: "HI", MATHS: "MA", ENVIRONMENTAL_STUDIES: "EVS" } as const;

export function CoordinatorView({ date, run, data, canStart, submit, saving, disabled }: Actions & {
  run: RunStatus | null;
  data: CoordinatorDay;
  canStart: boolean;
}) {
  const sections = [...new Set(data.timetable.map((l) => l.sectionId))].sort();
  const cell = new Map(data.timetable.map((l) => [`${l.sectionId}/${l.slotId}`, l]));
  const cancelled = data.timetable.filter((l) => l.status === "CANCELLED");

  return (
    <>
      <Card
        title="Phone plan"
        right={
          canStart && (
            <Button variant="primary" busy={saving} disabled={disabled} onClick={() => submit(() => startRun(date))}>
              {run?.state === "FAILED" ? "Try again" : "Make the plan"}
            </Button>
          )
        }
      >
        <p className="text-ink-2">
          {run ? <>Last run <span className="font-medium">{run.state.toLowerCase()}</span>{run.failureReason && ` (${run.failureReason})`}.</> : "No run yet."} Making the plan closes parent and teacher input for this date.
        </p>
        {data.totals && (
          <dl className="mt-4 grid grid-cols-3 gap-3 sm:grid-cols-6">
            {([["Required", data.totals.required], ["Offered", data.totals.offered], ["Phone busy", data.totals.blocked], ["Clashes", data.totals.clashes], ["Cancelled lessons", data.totals.cancelledLessons], ["Moved lessons", data.totals.movedLessons]] as const).map(([k, v]) => (
              <div key={k} className="rounded-control bg-subtle p-3">
                <dt className="text-[13px] text-ink-3">{k}</dt>
                <dd className="num text-[20px] font-bold">{v}</dd>
              </div>
            ))}
          </dl>
        )}
      </Card>

      <Card title="Inputs">
        <p className="num">Households that sent busy times: <b>{data.submittedHouseholds}</b> of {data.totalHouseholds}</p>
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          {([["Present", "ok", data.presentTeacherIds], ["Absent", "risk", data.absentTeacherIds], ["Not confirmed", "neutral", data.unconfirmedTeacherIds]] as const).map(([label, tone, ids]) => (
            <div key={label}>
              <p className="mb-1 text-[13px] font-bold text-ink-2">{label} ({ids.length})</p>
              <div className="flex flex-wrap gap-1">{ids.map((id) => <Pill key={id} tone={tone}>{id}</Pill>)}</div>
            </div>
          ))}
        </div>
      </Card>

      {sections.length > 0 && (
        <Card title="Timetable">
          <div className="overflow-x-auto">
            <table className="num w-full text-center text-[13px]">
              <thead>
                <tr>
                  <th className="p-1 text-left">Section</th>
                  {SLOTS.map(([slot, time]) => <th key={slot} className="p-1 font-medium text-ink-3">{time}</th>)}
                </tr>
              </thead>
              <tbody>
                {sections.map((s) => (
                  <tr key={s} className="border-t border-line">
                    <td className="p-1 text-left font-bold">{s}</td>
                    {SLOTS.map(([slot]) => {
                      const l = cell.get(`${s}/${slot}`);
                      return <td key={slot} className="p-1" title={l && `${SUBJECT[l.subject]} · ${l.teacherId}`}>{l && SHORT[l.subject]}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {cancelled.length > 0 && (
            <p className="mt-3 text-ink-2">Cancelled: {cancelled.map((l) => `${l.sectionId} ${SUBJECT[l.subject]}`).join(", ")}</p>
          )}
        </Card>
      )}
    </>
  );
}
