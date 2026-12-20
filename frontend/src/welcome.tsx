import { useState } from "react";
import { ArrowRight, CircleHelp, Clock3, GraduationCap, Smartphone } from "lucide-react";
import { signIn, type ParentDay } from "./api";
import { Dialog, Logo } from "./components/ui";
import { FamilySchedule } from "./views";

const sample: ParentDay = {
  children: [
    { childId: "a", displayName: "Asha", sectionId: "3A" },
    { childId: "k", displayName: "Kabir", sectionId: "5B" },
  ],
  phone: { confirmed: true, editable: false, blockedSlots: ["S05"] },
  lessons: ([
    ["a", "S01", "MATHS"], ["k", "S02", "ENGLISH"], ["a", "S02", "HINDI", "CLASH"],
    ["k", "S03", "MATHS"], ["a", "S04", "ENGLISH"], ["k", "S05", "HINDI", "BLOCKED"],
    ["a", "S06", "ENVIRONMENTAL_STUDIES"], ["k", "S07", "ENVIRONMENTAL_STUDIES"],
  ] as const).map(([childId, slotId, subject, outcome], i) => ({
    childId, slotId, lessonId: String(i), sectionId: childId === "a" ? "3A" : "5B",
    subject, status: "SCHEDULED", outcome: outcome ?? "OFFERED", joinUrl: null,
  })),
};

export function Welcome({ error }: { error?: string }) {
  const [help, setHelp] = useState(false);
  const [message, setMessage] = useState(error);
  const [busy, setBusy] = useState(false);
  async function login() {
    setBusy(true);
    try { await signIn(); } catch { setBusy(false); setMessage("Couldn’t open sign-in. Check your connection and try again."); }
  }

  return (
    <div className="welcome">
      <header className="mast">
        <Logo />
        <button className="quiet" onClick={() => setHelp(true)} aria-haspopup="dialog"><CircleHelp /> How it works</button>
      </header>
      <main className="intro">
        <div className="intro-copy">
          <img className="siblings" src="/siblings.svg" width="600" height="476" alt="" />
          <h1>One phone.<br /><span>A fair turn for all.</span></h1>
          <p>Plan online classes around one shared phone so every child can attend more lessons.</p>
          {message && <div role="alert" className="error mb-4">{message}</div>}
          <button className="primary" disabled={busy} onClick={login}>{busy ? "Signing in…" : "Sign in with your school"} <ArrowRight /></button>
          <a className="sample-link" href="#sample">Explore a sample day</a>
        </div>
        <section id="sample" className="sample" aria-labelledby="sample-title">
          <div className="row justify-between mb-4">
            <h2 id="sample-title">Sample schedule</h2><span>Times in IST</span>
          </div>
          <FamilySchedule data={sample} live="S02" />
        </section>
      </main>
      {help && <Dialog title="How EkPhone works" close={() => setHelp(false)}>
        <div className="instructions">
          <Clock3 /><p><strong>Parents mark busy times</strong>From 18:00 IST the evening before class, select when your children can’t use the phone.</p>
          <GraduationCap /><p><strong>Teachers confirm attendance</strong>Mark yourself present or absent from midnight. Both forms close at 08:00 IST or when planning starts, whichever comes first.</p>
          <Smartphone /><p><strong>Families share a schedule</strong>Tap Join next to a class to open the classroom. If the school hasn’t published a plan by 09:00 IST, the original timetable appears.</p>
        </div>
      </Dialog>}
    </div>
  );
}
