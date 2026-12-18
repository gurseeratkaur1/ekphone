import { useState } from "react";
import { Navigate } from "react-router-dom";
import { ExternalLink, FileText, Video } from "lucide-react";
import { api, ApiError, describe, type SlotId, type TeacherDay, type TeacherLesson } from "../../api";
import { TimePicker } from "../../components/day";
import { Banner, Button, LinkButton, PageTitle, SectionLabel, useToast } from "../../components/ui";
import { cx, dayLabel, plural } from "../../lib/format";
import { useDay } from "../../lib/session";

function useTeacherDay() {
  const day = useDay();
  return { day: day.data as TeacherDay, reload: day.reload };
}

export function TeacherIndex() {
  const { day } = useTeacherDay();
  return <Navigate to={day.published ? "/teacher/lessons" : "/teacher/window"} replace />;
}

export function TeacherWindow() {
  const { day, reload } = useTeacherDay();
  const [excluded, setExcluded] = useState<SlotId[]>(day.excludedSlots);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (day.published) return <Navigate to="/teacher/lessons" replace />;
  const outside = day.slots.map((s) => s.id).filter((s) => !day.presetSlots.includes(s));
  const can = day.presetSlots.filter((s) => !excluded.includes(s)).length;
  const dirty = !day.confirmed || excluded.slice().sort().join() !== day.excludedSlots.slice().sort().join();

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.putAvailability({ expectedInputVersion: day.inputVersion, confirmed: true, excludedSlots: excluded });
      await reload();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await reload();
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="animate-rise">
      <PageTitle title="Your teaching window" sub={`${day.teacher.name} · Class ${day.teacher.sectionIds.join(", ")} · ${dayLabel(day.scope.date)}`} />
      <div className="mb-5 space-y-3">
        {error && <Banner tone="risk" title="Not saved">{error}</Banner>}
        {day.confirmed && !dirty && (
          <Banner tone="ok" title={`Confirmed. You can teach at ${plural(day.permittedCount, "time")}.`}>
            You can change this until the school publishes the timetable.
          </Banner>
        )}
      </div>
      <p className="mb-4 text-ink-2">Tap a time you cannot teach. Dashed times are outside the school's window for you.</p>
      <TimePicker slots={day.slots} marked={excluded} outside={outside} onToggle={(s) => setExcluded((x) => (x.includes(s) ? x.filter((y) => y !== s) : [...x, s]))} markedLabel="Can't teach" freeLabel="Available" disabled={busy} />
      <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
        <p className="text-ink-2" aria-live="polite">
          <span className="num font-bold text-ink">{can}</span> of {day.presetSlots.length} times available
        </p>
        <Button variant="primary" size="lg" busy={busy} disabled={!dirty || can === 0} onClick={save}>
          {day.confirmed ? "Save changes" : "Confirm"}
        </Button>
      </div>
      {can === 0 && <p className="mt-2 text-right text-[14px] text-warn">Keep at least one time so your lessons can run.</p>}
    </div>
  );
}

export function TeacherLessons() {
  const { day, reload } = useTeacherDay();
  if (!day.published) {
    return (
      <div className="animate-rise">
        <PageTitle title="Your lessons" sub={dayLabel(day.scope.date)} />
        <Banner tone="info" title="Not published yet">The school hasn't published today's timetable. Refresh to check again.</Banner>
      </div>
    );
  }
  const asked = day.published.lessons.reduce((a, l) => a + l.requests.length, 0);
  return (
    <div className="animate-rise">
      <PageTitle
        title="Your lessons"
        sub={`${day.teacher.name} · ${dayLabel(day.scope.date)} · ${asked ? plural(asked, "missed-work request") : "no missed-work requests"}`}
      />
      <ol className="space-y-3">
        {day.published.lessons.map((l) => (
          <LessonCard key={l.lessonId} day={day} l={l} onReload={reload} />
        ))}
      </ol>
    </div>
  );
}

function LessonCard({ day, l, onReload }: { day: TeacherDay; l: TeacherLesson; onReload: () => Promise<void> }) {
  const toast = useToast();
  const [pick, setPick] = useState(l.resources[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const slot = day.slots.find((s) => s.id === l.slot)!;
  const share = async () => {
    setBusy(true);
    try {
      await api.putMaterial(l.lessonId, { publishedRunId: day.publishedRunId!, resourceId: pick });
      await onReload();
      toast(`Shared with ${plural(l.requests.length, "family", "families")}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await onReload();
      toast(describe(e), "risk");
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="rounded-card border border-line bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-4 pb-3">
        <div>
          <p className="num text-[15px] font-bold text-ink">
            {slot.start} – {slot.liveEnd}
          </p>
          <p className="text-[18px] font-bold">
            {l.subject} <span className="font-normal text-ink-3">· {l.sectionId}</span>
          </p>
        </div>
        <LinkButton href={l.joinUrl} variant="secondary" icon={<Video className="size-4" aria-hidden />}>
          Start lesson
        </LinkButton>
      </div>
      {l.requests.length > 0 && (
      <div className="border-t border-line px-5 py-4">
          <>
            <SectionLabel>Asked for missed work</SectionLabel>
            <ul className="mb-4 flex flex-wrap gap-2">
              {l.requests.map((r) => (
                <li key={r.childId} className="rounded-full border border-line px-3 py-1 text-[14px]">
                  {r.childLabel}
                </li>
              ))}
            </ul>
            {l.material ? (
              <div className="flex items-center gap-2 text-[15px]">
                <FileText className="size-4 text-ok" aria-hidden />
                <span>Shared:</span>
                <a href={l.material.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 font-bold text-accent underline-offset-4 hover:underline">
                  {l.material.title} <ExternalLink className="size-3.5" aria-hidden />
                </a>
              </div>
            ) : (
              <fieldset>
                <legend className="mb-2 text-[13px] font-bold text-ink-2">Share one approved resource</legend>
                <div className="space-y-2">
                  {l.resources.map((r) => (
                    <label key={r.id} className={cx("flex h-12 items-center gap-3 rounded-control border px-3.5", pick === r.id ? "border-accent bg-accent-soft" : "border-line-strong")}>
                      <input type="radio" name={`res-${l.lessonId}`} checked={pick === r.id} onChange={() => setPick(r.id)} className="size-4 accent-[var(--color-accent)]" />
                      <span>{r.title}</span>
                    </label>
                  ))}
                </div>
                <div className="mt-3 flex items-center justify-between gap-3">
                  <p className="text-[13px] text-ink-3">You can share once. Families who ask later see it too.</p>
                  <Button variant="primary" busy={busy} disabled={!pick} onClick={share}>
                    Share
                  </Button>
                </div>
              </fieldset>
            )}
          </>
      </div>
      )}
    </li>
  );
}

