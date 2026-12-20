import { useState } from "react";
import { ChevronDown, LockKeyhole } from "lucide-react";
import { classEnd, SLOTS, startRun, type CoordinatorDay, type DayResponse } from "./api";
import { Dialog, formatDay } from "./components/ui";
import { teacherName } from "./names";
import { clock, period, slotRange, subject, t } from "./i18n";
import type { Actions } from "./views";

const n = (x: number) => x.toLocaleString("en-IN");

function Summary({ totals }: { totals: NonNullable<CoordinatorDay["totals"]> }) {
  const { required, offered, blocked, clashes, cancelledLessons } = totals;
  return <section className="summary">
    <p className="big">{n(offered)} <small>{t("ofTotal", { n: n(required) })}</small></p>
    <p className="big-label">{t("canJoin")}</p>
    {required > 0 && <div className="split" aria-hidden="true">
      <span style={{ flex: offered }} /><span style={{ flex: blocked }} /><span style={{ flex: clashes }} />
    </div>}
    <ul className="key">
      <li><i />{t("keyJoin")}<b>{n(offered)}</b></li>
      <li><i />{t("keyAway")}<b>{n(blocked)}</b></li>
      <li><i />{t("keyClash")}<b>{n(clashes)}</b></li>
    </ul>
    {cancelledLessons > 0 && <p className="note">{cancelledLessons === 1 ? t("cancelledOne") : t("cancelledMany", { n: cancelledLessons })}</p>}
  </section>;
}

function Timetable({ data, live }: { data: CoordinatorDay; live?: string }) {
  const lessons = data.timetable;
  const sections = [...new Set(lessons.map(l => l.sectionId))].sort();
  const gradeOf = (id: string) => id.match(/^\d+/)?.[0] ?? "All";
  const grades = [...new Set(sections.map(gradeOf))];
  const [grade, setGrade] = useState(grades[0]);
  const [section, setSection] = useState("");
  const [teacher, setTeacher] = useState("");
  const inGrade = sections.filter(id => gradeOf(id) === grade);
  const columns = section ? [section] : inGrade;
  const cells = new Map(lessons.map(l => [l.sectionId + "/" + l.slotId, l]));
  const cancelled = lessons.filter(l => !l.slotId && columns.includes(l.sectionId));
  const assigned = lessons.filter(l => l.teacherId === teacher);
  function chooseGrade(next: string) {
    setGrade(next);
    setSection("");
  }
  return <section aria-label={t("titleCOORDINATOR")}>
    <div className="schedule-tools">
      {grades.length > 1 && <>
        <div className="tabs grades" role="group" aria-label={t("filterGrade")}>
          {grades.map(g => <button key={g} aria-pressed={grade === g} onClick={() => chooseGrade(g)}>{t("grade", { g })}</button>)}
        </div>
        <div className="picker grade-picker">
          <select value={grade} aria-label={t("filterGrade")} onChange={e => chooseGrade(e.target.value)}>
            {grades.map(g => <option key={g} value={g}>{t("grade", { g })}</option>)}
          </select>
          <ChevronDown />
        </div>
      </>}
      <div className="picker">
        <select value={section} aria-label={t("filterSection")} onChange={e => setSection(e.target.value)}>
          <option value="">{t("allSections")}</option>
          {inGrade.map(id => <option key={id} value={id}>{t("section", { id })}</option>)}
        </select>
        <ChevronDown />
      </div>
    </div>
    {cancelled.length > 0 && <details className="cancellations">
      <summary className="row">{t("seeCancelled", { n: cancelled.length })}<ChevronDown /></summary>
      <ul>{cancelled.map(l => <li key={l.lessonId}>{t("section", { id: l.sectionId })} · {subject(l.subject)} · {teacherName(data.teacherNames, l.teacherId)}</li>)}</ul>
    </details>}
    <div className="timetable" key={grade + section}>
      <table aria-label={t("titleCOORDINATOR")}>
        <thead><tr><th scope="col">{t("time")}</th>{columns.map(id => <th scope="col" key={id}>{id}</th>)}</tr></thead>
        <tbody>{SLOTS.map(([slot, time]) => {
          const occupied = columns.some(id => cells.has(id + "/" + slot));
          if (section && !occupied) return null;
          const active = slot === live && occupied;
          return <tr key={slot} className={occupied ? undefined : "free"} aria-current={active ? "time" : undefined}>
            <th scope="row">{clock(time)} <span className="end">{period(time)} · {clock(classEnd(time))}</span></th>
            {columns.map(id => {
              const lesson = cells.get(id + "/" + slot);
              const name = lesson && teacherName(data.teacherNames, lesson.teacherId);
              return <td key={id}>{lesson && <button data-subject={lesson.subject}
                onClick={() => setTeacher(lesson.teacherId)} aria-haspopup="dialog"
                aria-label={t("viewTeacher", { time: slotRange(slot), id, subject: subject(lesson.subject), teacher: name! })}>
                <b className="lesson-section">{id}</b>
                <strong>{subject(lesson.subject)}</strong>
                <span>{name}</span>
              </button>}</td>;
            })}
          </tr>;
        })}</tbody>
      </table>
    </div>
    <small>{t("selectClass")}</small>
    {assigned.length > 0 && <Dialog title={teacherName(data.teacherNames, teacher)} close={() => setTeacher("")}>
      <p>{subject(assigned[0].subject)}</p>
      <ol className="mt-4">{assigned.map(l => <li className="row border-t py-3 justify-between" key={l.lessonId} aria-current={l.slotId === live ? "time" : undefined}>
        {t("section", { id: l.sectionId })}<strong className="time">{l.slotId ? slotRange(l.slotId) : t("cancelled")}</strong>
      </li>)}</ol>
    </Dialog>}
  </section>;
}

function Responses({ data }: { data: CoordinatorDay }) {
  const { submittedHouseholds: replied, totalHouseholds: total, presentTeacherIds, absentTeacherIds, unconfirmedTeacherIds } = data;
  const teachers = presentTeacherIds.length + absentTeacherIds.length + unconfirmedTeacherIds.length;
  const answered = teachers - unconfirmedTeacherIds.length;
  const meter = (part: number, whole: number) => <div className="meter" aria-hidden="true"><i style={{ width: `${whole ? 100 * part / whole : 0}%` }} /></div>;
  return <div className="check">
    <div>
      <p className="row justify-between"><span>{t("familiesReplied")}</span><b>{n(replied)} <small>{t("ofTotal", { n: n(total) })}</small></b></p>
      {meter(replied, total)}
      <p>{replied < total ? t("notReplied", { n: n(total - replied) }) : t("allReplied")}</p>
    </div>
    <div>
      <p className="row justify-between"><span>{t("teachersAnswered")}</span><b>{answered} <small>{t("ofTotal", { n: teachers })}</small></b></p>
      {meter(answered, teachers)}
      <p>{t("teacherBreakdown", { p: presentTeacherIds.length, a: absentTeacherIds.length, u: unconfirmedTeacherIds.length })}</p>
      <details>
        <summary className="row">{t("seeNames")}<ChevronDown /></summary>
        {([["markPRESENT", presentTeacherIds], ["markABSENT", absentTeacherIds], ["markUNCONFIRMED", unconfirmedTeacherIds]] as const).map(
          ([label, ids]) => ids.length > 0 && <div className="roster-list" key={label}><strong>{t(label)}</strong>
            <ul>{ids.map(id => <li key={id}>{teacherName(data.teacherNames, id)}</li>)}</ul>
          </div>
        )}
      </details>
    </div>
  </div>;
}

export function CoordinatorView({ day, live, disabled, submit, saving }: Actions & { day: Extract<DayResponse, { role: "COORDINATOR" }> }) {
  const [review, setReview] = useState(false);
  const { data, runStatus: run, date } = day;
  const missing = data.totalHouseholds - data.submittedHouseholds;
  const pending = data.unconfirmedTeacherIds.length;
  const canStart = day.phase === "OPEN" || day.phase === "FALLBACK";
  const retry = run?.state === "FAILED";
  return <>
    {data.totals ? <Summary totals={data.totals} /> : <section className="plan-start">
      <h2>{t("makePlan")}</h2>
      <Responses data={data} />
      {canStart && <>
        <button className="primary" disabled={disabled} aria-haspopup="dialog" onClick={() => setReview(true)}>
          {saving ? t("starting") : retry ? t("retryPlan") : t("createPlan")}
        </button>
        <p className="note">{t("planNote")}</p>
        {day.phase === "OPEN" && <p className="note">{t("fallbackNote")}</p>}
      </>}
    </section>}
    {data.timetable.length > 0 && <Timetable data={data} live={live} />}
    {review && canStart && <Dialog title={t(retry ? "confirmRetry" : "confirmCreate", { date: formatDay(date) })} close={() => setReview(false)}>
      <p>{retry ? t("retryText") : t("confirmText")}</p>
      {missing > 0 && <p className="mt-3">{t("missingFamilies", { n: n(missing) })}</p>}
      {pending > 0 && <p className="mt-3">{t("pendingTeachers", { n: pending })}</p>}
      <div className="confirm-actions row justify-end mt-6">
        <button className="secondary" onClick={() => setReview(false)}>{t("cancel")}</button>
        <button disabled={disabled} className="primary" onClick={() => {
          setReview(false);
          submit(async () => ({ ...day, phase: "GENERATING", runStatus: await startRun(date), data: { ...data, timetable: [] } }));
        }}><LockKeyhole />{retry ? t("tryAgain") : t("lockCreate")}</button>
      </div>
    </Dialog>}
  </>;
}
