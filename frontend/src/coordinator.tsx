import { useState } from "react";
import { ArrowRight, ChevronDown, ChevronRight, LockKeyhole } from "lucide-react";
import { classEnd, classTime, SLOTS, startRun, SUBJECT, type CoordinatorDay, type DayResponse } from "./api";
import { Dialog, formatDay } from "./components/ui";
import { teacherName } from "./names";
import type { Actions } from "./views";

function Summary({ totals }: { totals: NonNullable<CoordinatorDay["totals"]> }) {
  const { required, offered, blocked, clashes, movedLessons, cancelledLessons } = totals;
  const percent = (n: number) => required ? (100 * n / required).toFixed(1) + "%" : "—";
  return <section>
    <div className="row justify-between flex-wrap">
      <div><h2>Student access</h2><p>{offered.toLocaleString()} of {required.toLocaleString()} student lessons offered</p></div>
      <strong className="metric">{percent(offered)}</strong>
    </div>
    {required > 0 && <div className="bar" aria-hidden="true">
      <span style={{ flex: offered }} /><span style={{ flex: blocked }} /><span style={{ flex: clashes }} />
    </div>}
    <div className="legend">
      <span>{offered.toLocaleString()} offered</span><span>{blocked} phone busy</span><span>{clashes} sibling clashes</span>
    </div>
    <p className="mt-4 border-t pt-4">Class timetable · {movedLessons} moved · {cancelledLessons} cancelled</p>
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
  return <section aria-label="Class timetable">
    <div className="schedule-tools">
      {grades.length > 1 && <>
        <div className="tabs grades" role="group" aria-label="Grade">
          {grades.map(g => <button key={g} aria-pressed={grade === g} onClick={() => chooseGrade(g)}>Grade {g}</button>)}
        </div>
        <div className="picker grade-picker">
          <select value={grade} aria-label="Filter by grade" onChange={e => chooseGrade(e.target.value)}>
            {grades.map(g => <option key={g} value={g}>Grade {g}</option>)}
          </select>
          <ChevronDown />
        </div>
      </>}
      <div className="picker">
        <select value={section} aria-label="Filter by section" onChange={e => setSection(e.target.value)}>
          <option value="">All sections</option>
          {inGrade.map(id => <option key={id} value={id}>Section {id}</option>)}
        </select>
        <ChevronDown />
      </div>
    </div>
    {cancelled.length > 0 && <details className="cancellations">
      <summary className="row">{cancelled.length} cancelled {cancelled.length === 1 ? "class" : "classes"}<ChevronDown /></summary>
      <ul>{cancelled.map(l => <li key={l.lessonId}>Section {l.sectionId} · {SUBJECT[l.subject]} · {teacherName(data.teacherNames, l.teacherId)}</li>)}</ul>
    </details>}
    <div className="timetable" key={grade + section}>
      <table aria-label="Class timetable">
        <thead><tr><th scope="col">IST</th>{columns.map(id => <th scope="col" key={id}>{id}</th>)}</tr></thead>
        <tbody>{SLOTS.map(([slot, time]) => {
          const occupied = columns.some(id => cells.has(id + "/" + slot));
          if (section && !occupied) return null;
          const active = slot === live && occupied;
          return <tr key={slot} className={occupied ? undefined : "free"} aria-current={active ? "time" : undefined}>
            <th scope="row">{time}<span className="end">{classEnd(time)}</span>{active && <span className="live">Live</span>}</th>
            {columns.map(id => {
              const lesson = cells.get(id + "/" + slot);
              return <td key={id}>{lesson && <button data-subject={lesson.subject}
                onClick={() => setTeacher(lesson.teacherId)} aria-haspopup="dialog"
                aria-label={`${classTime(slot)}, section ${id}, ${SUBJECT[lesson.subject]}. View ${teacherName(data.teacherNames, lesson.teacherId)}’s day`}>
                <b className="lesson-section">{id}</b>
                <strong>{SUBJECT[lesson.subject]}</strong>
                <span>{teacherName(data.teacherNames, lesson.teacherId)}</span>
              </button>}</td>;
            })}
          </tr>;
        })}</tbody>
      </table>
    </div>
    <small>Select a class to see the teacher’s schedule.</small>
    {assigned.length > 0 && <Dialog title={teacherName(data.teacherNames, teacher)} close={() => setTeacher("")}>
      <p>{SUBJECT[assigned[0].subject]} · Times in IST</p>
      <ol className="mt-4">{assigned.map(l => <li className="row border-t py-3 justify-between" key={l.lessonId} aria-current={l.slotId === live ? "time" : undefined}>
        Section {l.sectionId}{l.slotId === live && <span className="live">Live</span>}<strong className="time">{l.slotId ? classTime(l.slotId) : "Cancelled"}</strong>
      </li>)}</ol>
    </Dialog>}
  </section>;
}

export function CoordinatorView({ day, live, disabled, submit, saving }: Actions & { day: Extract<DayResponse, { role: "COORDINATOR" }> }) {
  const [details, setDetails] = useState(false);
  const [review, setReview] = useState(false);
  const { data, runStatus: run, date } = day;
  const { submittedHouseholds, totalHouseholds, presentTeacherIds, absentTeacherIds, unconfirmedTeacherIds } = data;
  const missing = totalHouseholds - submittedHouseholds;
  const pending = unconfirmedTeacherIds.length;
  const canStart = day.phase === "OPEN" || day.phase === "FALLBACK";
  const retry = run?.state === "FAILED";
  const responses = <section className="responses">
      <div className="row justify-between flex-wrap">
        <h2>School responses</h2>
        {canStart && <button className="primary" disabled={disabled} aria-haspopup="dialog" onClick={() => setReview(true)}>
          {saving ? "Starting…" : retry ? "Retry plan" : "Create plan"} <ArrowRight />
        </button>}
      </div>
      <div className="response-line"><span>Families who replied</span><strong>{submittedHouseholds} of {totalHouseholds}</strong></div>
      <details>
        <summary className="row"><span>Teachers</span><strong>{presentTeacherIds.length} present · {absentTeacherIds.length} absent · {pending} unconfirmed</strong><ChevronDown /></summary>
        {([["Present", presentTeacherIds], ["Absent", absentTeacherIds], ["Unconfirmed", unconfirmedTeacherIds]] as const).map(
          ([label, ids]) => ids.length > 0 && <div className="roster-list" key={label}><strong>{label}</strong>
            <ul>{ids.map(id => <li key={id}>{teacherName(data.teacherNames, id)}</li>)}</ul>
          </div>
        )}
      </details>
    </section>;
  const totals = data.totals;
  return <>
    {totals ? <div className="plan-info">
      <span><strong>{totals.offered.toLocaleString()}</strong> of {totals.required.toLocaleString()} lessons offered</span>
      <button className="quiet" aria-haspopup="dialog" onClick={() => setDetails(true)}>Plan details <ChevronRight /></button>
      {details && <Dialog title="Plan details" close={() => setDetails(false)}>
        <Summary totals={totals} />
        <div className="mt-5 border-t pt-5">{responses}</div>
      </Dialog>}
    </div> : responses}
    {data.timetable.length > 0 && <Timetable data={data} live={live} />}
    {review && canStart && <Dialog title={`${retry ? "Retry" : "Create"} the plan for ${formatDay(date)}?`} close={() => setReview(false)}>
      <p>{retry ? "This will reuse the responses locked on the first attempt." :
        "Creating a plan locks responses immediately, even if planning fails. Published plans are final."}</p>
      {missing > 0 && <p className="mt-3"><strong>{missing} households</strong> haven’t replied. Their phones will count as free all day.</p>}
      {pending > 0 && <p className="mt-3"><strong>{pending} unconfirmed teachers</strong> will be scheduled as present.</p>}
      <div className="confirm-actions row justify-end mt-6">
        <button className="secondary" onClick={() => setReview(false)}>Cancel</button>
        <button disabled={disabled} className="primary" onClick={() => {
          setReview(false);
          submit(async () => ({ ...day, phase: "GENERATING", runStatus: await startRun(date), data: { ...data, timetable: [] } }));
        }}><LockKeyhole />{retry ? "Retry" : "Lock & create"}</button>
      </div>
    </Dialog>}
  </>;
}
