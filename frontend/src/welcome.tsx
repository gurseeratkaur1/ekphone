import { Fragment, useState } from "react";
import { ArrowRight, Video } from "lucide-react";
import { signIn, slotTime, type Subject } from "./api";
import { Kid, LangToggle, Logo } from "./components/ui";
import { clock, period, slotClock, subject, t, useLang } from "./i18n";

// A picture of the parent's school-day screen: nothing in it can be tapped, and it never follows the real clock.
const kids = ["Asha", "Kabir"];
const sections = ["3A", "5B"];
const planned: [string, number, Subject][] = [["S01", 0, "MATHS"], ["S03", 1, "MATHS"], ["S04", 0, "ENGLISH"], ["S06", 0, "ENVIRONMENTAL_STUDIES"], ["S07", 1, "ENVIRONMENTAL_STUDIES"]];

function Pill({ text }: { text: string }) {
  return <span className="join" aria-hidden="true"><Video />{text}</span>;
}

function SampleTimetable() {
  return <section className="sample" aria-labelledby="sample-title">
    <h2 id="sample-title">{t("sampleTitle")}</h2>
    <p>{t("sampleSub")}</p>
    <div className="now">
      <p className="when">{t("sampleTurn", { time: `${slotClock("S02")} – ${clock("10:30")}`, name: kids[1] })}</p>
      <div className="who"><Kid name={kids[1]} color={1} size="big" /><div><b>{kids[1]}</b><span>{t("classOf", { subject: subject("ENGLISH"), section: sections[1] })}</span></div></div>
      <span className="primary" aria-hidden="true"><Video />{t("joinChild", { name: kids[1] })}</span>
    </div>
    <ul className="day-list">{planned.map(([slot, kid, lesson], i) => <Fragment key={slot}>
      {slot === "S06" && <li className="lunch">{t("lunch", { time: `${clock("12:45")} – ${clock("13:15")}` })}</li>}
      <li className={i === 0 ? "done" : undefined}>
        <span className="t">{slotClock(slot)}<small>{period(slotTime(slot))}</small></span>
        <Kid name={kids[kid]} color={kid} />
        <span className="what"><b>{subject(lesson)}</b><span>{kids[kid]} · {sections[kid]}</span></span>
        <Pill text={t("join")} />
      </li>
    </Fragment>)}</ul>
    <div className="missed">
      <h2>{t("cantJoin", { n: 2 })}</h2>
      <ul>
        <li><Kid name={kids[0]} color={0} size="small" /><div>
          <b>{slotClock("S02")} · {subject("HINDI")} · {kids[0]}</b>
          <span>{t("reasonClash", { name: kids[1], subject: subject("ENGLISH") })}</span>
        </div></li>
        <li><Kid name={kids[1]} color={1} size="small" /><div>
          <b>{slotClock("S05")} · {subject("HINDI")} · {kids[1]}</b>
          <span>{t("reasonAway")}</span>
        </div></li>
      </ul>
    </div>
  </section>;
}

export function Welcome({ error }: { error?: Parameters<typeof t>[0] }) {
  useLang();
  const [message, setMessage] = useState(error);
  const [busy, setBusy] = useState(false);
  async function login() {
    setBusy(true);
    try { await signIn(); } catch { setBusy(false); setMessage("signInFailed"); }
  }

  return (
    <div className="welcome">
      <header className="mast"><Logo /><LangToggle /></header>
      <main className="intro">
        <div className="intro-copy">
          <img className="siblings" src="/siblings.svg" width="600" height="476" alt="" />
          <h1>{t("heroTitle1")}<br /><span>{t("heroTitle2")}</span></h1>
          <p>{t("heroText")}</p>
          {message && <div role="alert" className="error mb-4">{t(message)}</div>}
          <button className="primary" disabled={busy} onClick={login}>{busy ? t("signingIn") : t("signIn")}</button>
          <a className="sample-link" href="/?example">{t("exampleLink")} <ArrowRight /></a>
        </div>
        <SampleTimetable />
        <ol className="steps">
          <li><span>{t("step1Time")}</span><p><b>{t("step1")}</b>{t("step1Sub")}</p></li>
          <li><span>{t("step2Time")}</span><p><b>{t("step2")}</b>{t("step2Sub")}</p></li>
          <li><span>{t("step3Time")}</span><p><b>{t("step3")}</b></p></li>
        </ol>
      </main>
    </div>
  );
}
