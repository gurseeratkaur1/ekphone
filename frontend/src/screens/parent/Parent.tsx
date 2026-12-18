import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, BookOpen, Check, Clock, Video } from "lucide-react";
import { api, ApiError, describe, type ParentDay, type ParentLesson, type SlotId } from "../../api";
import { ChildMark, PhoneToken, TimePicker } from "../../components/day";
import { Banner, Button, LinkButton, PageTitle, SectionLabel, Sheet, useToast } from "../../components/ui";
import { cx, dayLabel, plural, slotStart } from "../../lib/format";
import { useDay } from "../../lib/session";

function useParentDay() {
  const day = useDay();
  return { day: day.data as ParentDay, reload: day.reload };
}

const nameOf = (d: ParentDay, id: string) => d.children.find((c) => c.id === id)?.name ?? id;

// ---------- /parent ----------
export function ParentIndex() {
  const { day } = useParentDay();
  if (day.published) return <Navigate to="/parent/today" replace />;
  if (!day.confirmed) return <Navigate to="/parent/children" replace />;
  return <Waiting day={day} />;
}

function Waiting({ day }: { day: ParentDay }) {
  const { reload } = useParentDay();
  const [checking, setChecking] = useState(false);
  const busy = day.slots.filter((s) => day.blockedSlots.includes(s.id));
  return (
    <div className="animate-rise">
      <PageTitle title="You're all set" sub={`${day.household.name} · ${dayLabel(day.scope.date)}`} />
      <Banner tone="ok" title={`Saved. The phone is free at ${plural(day.freeCount, "time")}.`}>
        The school will share today's timetable here. This page checks every 30 seconds.
      </Banner>
      <dl className="mt-6 divide-y divide-line rounded-card border border-line bg-surface">
        <div className="flex items-start justify-between gap-4 px-4 py-3.5">
          <dt className="text-ink-3">Children</dt>
          <dd className="text-right font-medium">{day.children.filter((c) => day.linkedChildIds.includes(c.id)).map((c) => c.name).join(", ")}</dd>
        </div>
        <div className="flex items-start justify-between gap-4 px-4 py-3.5">
          <dt className="text-ink-3">Phone busy</dt>
          <dd className="num text-right font-medium">{busy.length ? busy.map((s) => s.start).join(", ") : "Never"}</dd>
        </div>
      </dl>
      <div className="mt-6 space-y-2">
        <Button
          size="xl"
          busy={checking}
          onClick={async () => {
            setChecking(true);
            await reload();
            setChecking(false);
          }}
        >
          Check for the timetable now
        </Button>
        <Link to="/parent/children" className="flex h-12 items-center justify-center font-bold text-accent underline-offset-4 hover:underline">
          Change these answers
        </Link>
      </div>
    </div>
  );
}

// ---------- Step 1 ----------
export function ParentChildren() {
  const { day } = useParentDay();
  const nav = useNavigate();
  const [ticked, setTicked] = useState<string[]>(day.confirmed ? day.linkedChildIds : day.children.map((c) => c.id));
  if (day.published) return <Navigate to="/parent/today" replace />;
  const toggle = (id: string) => setTicked((t) => (t.includes(id) ? t.filter((x) => x !== id) : [...t, id]));
  return (
    <div className="animate-rise">
      <p className="mb-1 text-[14px] font-bold text-ink-3">Step 1 of 2</p>
      <PageTitle title="Are these your children?" sub="Untick anyone who isn't in your home." />
      <ul className="space-y-2">
        {day.children.map((c) => {
          const on = ticked.includes(c.id);
          return (
            <li key={c.id}>
              <button
                role="checkbox"
                aria-checked={on}
                onClick={() => toggle(c.id)}
                className={cx("flex h-18 w-full items-center gap-3.5 rounded-card border bg-surface px-4 text-left transition-colors", on ? "border-ink/35" : "border-line")}
              >
                <ChildMark name={c.name} size={40} />
                <span className="flex-1">
                  <span className="block text-[17px] font-bold">{c.name}</span>
                  <span className="block text-[14px] text-ink-3">Class {c.sectionId}</span>
                </span>
                <span className={cx("grid size-7 place-items-center rounded-md border-2", on ? "border-accent bg-accent text-white" : "border-line-strong")}>
                  {on && <Check className="size-4.5" strokeWidth={3} aria-hidden />}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      <p className="mt-4 text-[14px] text-ink-3">Someone missing? Tell the school office.</p>
      <div className="mt-6">
        <Button variant="primary" size="xl" disabled={!ticked.length} onClick={() => nav("/parent/phone", { state: { linked: ticked } })}>
          {ticked.length ? "Yes, continue" : "Tick at least one child"}
        </Button>
      </div>
    </div>
  );
}

// ---------- Step 2 ----------
export function ParentPhone() {
  const { day, reload } = useParentDay();
  const nav = useNavigate();
  const loc = useLocation() as { state: { linked?: string[] } | null };
  const linked = loc.state?.linked ?? (day.confirmed ? day.linkedChildIds : null);
  const [blocked, setBlocked] = useState<SlotId[]>(day.blockedSlots);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (day.published) return <Navigate to="/parent/today" replace />;
  if (!linked) return <Navigate to="/parent/children" replace />;

  const free = day.slots.length - blocked.length;
  const allBusy = blocked.length === day.slots.length;
  const toggle = (s: SlotId) => setBlocked((b) => (b.includes(s) ? b.filter((x) => x !== s) : [...b, s]));

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.putAvailability({ expectedInputVersion: day.inputVersion, confirmed: true, linkedChildIds: linked, blockedSlots: blocked });
      await reload();
      nav("/parent", { replace: true });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await reload();
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="animate-rise">
      <Link to="/parent/children" className="-ml-1 mb-1 inline-flex h-9 items-center gap-1 text-[14px] font-bold text-ink-3 hover:text-ink">
        <ArrowLeft className="size-4" aria-hidden /> Step 2 of 2
      </Link>
      <PageTitle title="When is the phone busy?" sub="Tap a time when no one at home can use the phone." />
      {error && <div className="mb-4"><Banner tone="risk" title="Not saved">{error}</Banner></div>}
      <TimePicker slots={day.slots} marked={blocked} onToggle={toggle} markedLabel="Busy" freeLabel="Free" disabled={busy} />
      <Button className="mt-4 w-full" size="lg" onClick={() => setBlocked(allBusy ? [] : day.slots.map((s) => s.id))} disabled={busy}>
        {allBusy ? "Undo: the phone is free all day" : "Mark the whole day busy"}
      </Button>
      <div className="safe-bottom sticky bottom-0 -mx-4 mt-4 border-t border-line bg-canvas/95 px-4 pt-3 pb-4 backdrop-blur">
        <p className="mb-2.5 text-center text-[15px]" aria-live="polite">
          Free at <span className="num font-bold">{free}</span> of {day.slots.length} times
        </p>
        <Button variant="primary" size="xl" busy={busy} onClick={save}>
          Save
        </Button>
      </div>
    </div>
  );
}

// ---------- Today (after publication) ----------
export function ParentToday() {
  const { day, reload } = useParentDay();
  const [choose, setChoose] = useState<SlotId | null>(null);
  if (!day.published) return <Navigate to="/parent" replace />;
  const p = day.published;
  const bySlot = day.slots.map((s) => ({ slot: s, lessons: p.lessons.filter((l) => l.slot === s.id) })).filter((g) => g.lessons.length);

  return (
    <div className="animate-rise">
      <PageTitle title="Today" sub={`${dayLabel(day.scope.date)} · ${day.household.name}`} />
      <NextCard day={day} />

      <div className="mt-8">
        <SectionLabel>All lessons</SectionLabel>
        <ol className="divide-y divide-line border-y border-line">
          {bySlot.map(({ slot, lessons }) => {
            const why = p.explanations.find((e) => e.slot === slot.id);
            return (
              <li key={slot.id} className="py-4">
                <div className="mb-2 flex items-center gap-2">
                  <span className="num text-[17px] font-bold">{slot.start}</span>
                  {lessons[0].phoneBusy && <span className="text-[14px] text-ink-3">· phone busy</span>}
                  {lessons.length > 1 && !lessons[0].phoneBusy && <span className="text-[14px] font-bold text-warn">· {lessons.length} lessons at once</span>}
                </div>
                <ul className="space-y-3">
                  {lessons.map((l) => (
                    <LessonLine key={l.lessonId + l.childId} day={day} l={l} onReload={reload} />
                  ))}
                </ul>
                {why && <p className="mt-3 text-[14px] text-ink-2">{why.text}</p>}
                {lessons[0].canChoose && (
                  <Button className="mt-3 h-11" size="md" onClick={() => setChoose(slot.id)}>
                    Choose another child
                  </Button>
                )}
              </li>
            );
          })}
        </ol>
      </div>
      <p className="mt-4 text-[13px] text-ink-3">A turn is a suggestion. Every lesson link works for every child.</p>
      {choose && <ChooseSheet day={day} slot={choose} onClose={() => setChoose(null)} onSaved={reload} />}
    </div>
  );
}

function NextCard({ day }: { day: ParentDay }) {
  const p = day.published!;
  if (!p.next) {
    return (
      <section className="rounded-card border border-line bg-surface p-5">
        <p className="text-[18px] font-bold">{p.finished ? "All lessons are over for today." : "No phone turns today."}</p>
        <p className="mt-1 text-ink-2">{p.finished ? "Missed something? Ask for missed work." : "Every lesson link is below. You can ask teachers for missed work."}</p>
      </section>
    );
  }
  const n = p.next;
  const start = slotStart(day, n.slot);
  const end = day.slots.find((s) => s.id === n.slot)?.liveEnd;
  return (
    <section className="rounded-card border border-ink/15 bg-surface p-5" aria-label="Next lesson">
      <p className="text-[13px] font-bold text-ink-3">Next</p>
      <div className="mt-2 flex items-center gap-3">
        <ChildMark name={nameOf(day, n.childId)} size={44} holding />
        <div>
          <p className="text-[20px] leading-tight font-bold">{nameOf(day, n.childId)} has the phone</p>
          <p className="num mt-0.5 text-ink-2">
            {start} – {end} · {n.subject}
          </p>
        </div>
      </div>
      <LinkButton href={n.joinUrl} size="xl" className="mt-5" icon={<Video className="size-5" aria-hidden />}>
        Join lesson
      </LinkButton>
      {n.handover ? (
        <p className="mt-4 flex items-center gap-2 border-t border-line pt-3.5 text-[15px] text-ink-2">
          <Clock className="size-4 text-ink-3" aria-hidden />
          Then the phone goes to <span className="font-bold text-ink">{nameOf(day, n.handover.childId)}</span> at <span className="num font-bold text-ink">{slotStart(day, n.handover.slot)}</span>
        </p>
      ) : (
        <p className="mt-4 border-t border-line pt-3.5 text-[15px] text-ink-3">No handover after this.</p>
      )}
    </section>
  );
}

function LessonLine({ day, l, onReload }: { day: ParentDay; l: ParentLesson; onReload: () => Promise<void> }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const request = async () => {
    setBusy(true);
    try {
      await api.putRequest(l.lessonId, l.childId, { publishedRunId: day.publishedRunId! });
      await onReload();
      toast(`Asked ${l.teacherName} for ${l.subject}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await onReload();
      toast(describe(e), "risk");
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="flex items-start gap-3">
      <ChildMark name={nameOf(day, l.childId)} size={34} holding={l.holdsPhone} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-bold">{nameOf(day, l.childId)}</span>
          <span className="text-ink-2">{l.subject}</span>
          {l.clashWith.length > 0 && l.holdsPhone && <PhoneToken name="Has the phone" size="sm" />}
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[14px]">
          <LinkButton href={l.joinUrl} variant="secondary" className="h-11" icon={<Video className="size-4" aria-hidden />}>
            Join
          </LinkButton>
          {l.request ? (
            <Link to="/parent/missed" className="inline-flex h-11 items-center gap-1 px-2 text-ink-3 hover:text-ink">
              <BookOpen className="size-3.5" aria-hidden />
              {l.request.status === "shared" ? "Missed work ready" : "Missed work asked"}
            </Link>
          ) : (
            <button onClick={request} disabled={busy} className="inline-flex h-11 items-center px-2 text-ink-2 underline underline-offset-4 hover:text-ink disabled:opacity-50">
              {busy ? "Asking…" : "Ask for missed work"}
            </button>
          )}
        </div>
      </div>
    </li>
  );
}

function ChooseSheet({ day, slot, onClose, onSaved }: { day: ParentDay; slot: SlotId; onClose: () => void; onSaved: () => Promise<void> }) {
  const toast = useToast();
  const lessons = day.published!.lessons.filter((l) => l.slot === slot);
  const current = lessons.find((l) => l.holdsPhone)?.childId ?? null;
  const [pick, setPick] = useState<string | null>(current);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!pick) return;
    setBusy(true);
    try {
      await api.putTurn(slot, { publishedRunId: day.publishedRunId!, childId: pick });
      await onSaved();
      toast(`${nameOf(day, pick)} has the phone at ${slotStart(day, slot)}`);
      onClose();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await onSaved();
      toast(describe(e), "risk");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Sheet
      open
      onClose={onClose}
      title={`Who uses the phone at ${slotStart(day, slot)}?`}
      footer={
        <Button variant="primary" size="xl" busy={busy} disabled={!pick || pick === current} onClick={save}>
          Save
        </Button>
      }
    >
      <p className="mb-4 text-ink-2">Only your family sees this. The other lesson link keeps working.</p>
      <div className="space-y-2" role="radiogroup">
        {lessons.map((l) => (
          <button
            key={l.childId}
            role="radio"
            aria-checked={pick === l.childId}
            data-autofocus={pick === l.childId || undefined}
            onClick={() => setPick(l.childId)}
            className={cx("flex h-16 w-full items-center gap-3 rounded-card border px-4 text-left", pick === l.childId ? "border-accent bg-accent-soft" : "border-line-strong bg-surface")}
          >
            <ChildMark name={nameOf(day, l.childId)} size={36} />
            <span className="flex-1">
              <span className="block font-bold">{nameOf(day, l.childId)}</span>
              <span className="block text-[14px] text-ink-3">
                {l.subject}
                {l.suggested && " · suggested"}
              </span>
            </span>
            <span className={cx("size-5 rounded-full border-2", pick === l.childId ? "border-[6px] border-accent" : "border-line-strong")} aria-hidden />
          </button>
        ))}
      </div>
    </Sheet>
  );
}

// ---------- Missed work ----------
export function ParentMissed() {
  const { day } = useParentDay();
  if (!day.published) return <Navigate to="/parent" replace />;
  const asked = day.published.lessons.filter((l) => l.request);
  return (
    <div className="animate-rise">
      <PageTitle title="Missed work" sub="Material your teachers shared after a lesson." />
      {!asked.length ? (
        <div className="rounded-card border border-dashed border-line-strong px-5 py-10 text-center">
          <p className="font-bold">Nothing asked for yet</p>
          <p className="mx-auto mt-1 max-w-xs text-[14px] text-ink-3">On Today, tap Ask for missed work under any lesson.</p>
          <Link to="/parent/today" className="mt-4 inline-flex h-11 items-center font-bold text-accent underline-offset-4 hover:underline">
            Go to Today
          </Link>
        </div>
      ) : (
        <ul className="divide-y divide-line rounded-card border border-line bg-surface">
          {asked.map((l) => (
            <li key={l.lessonId + l.childId} className="flex items-center gap-3 px-4 py-4">
              <ChildMark name={nameOf(day, l.childId)} size={34} />
              <div className="min-w-0 flex-1">
                <p className="font-bold">
                  {nameOf(day, l.childId)} · {l.subject}
                </p>
                <p className="num text-[14px] text-ink-3">
                  {slotStart(day, l.slot)} · {l.request!.status === "shared" ? l.request!.material!.title : `Waiting for ${l.teacherName}`}
                </p>
              </div>
              {l.request!.status === "shared" && (
                <LinkButton href={l.request!.material!.url} variant="secondary" size="md">
                  Open
                </LinkButton>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
