import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { ArrowRight, Check, Circle, Loader2, Play, Smartphone } from "lucide-react";
import { api, ApiError, describe, type CoordinatorDay, type RunDetail, type Slot, type Variant, type VariantId } from "../../api";
import { COPIES, setScope } from "../../api/session";
import { Strip, StripHeader } from "../../components/day";
import { Banner, Button, ErrorNote, PageTitle, Pill, SectionLabel, Sheet, Skeleton, useToast } from "../../components/ui";
import { cx, dayLabel, istTime, plural, shortDate, uuid } from "../../lib/format";
import { useDay, useSession } from "../../lib/session";
import { useAsync } from "../../lib/useAsync";

function useCoordDay() {
  const day = useDay();
  return { day: day.data as CoordinatorDay, reload: day.reload };
}

const VARIANT_LABEL: Record<VariantId, string> = { original: "Original", stagger: "Simple stagger", optimized: "Optimized" };
const VARIANT_HINT: Record<VariantId, string> = {
  original: "Today's lesson times, unchanged",
  stagger: "Classes spread across the day",
  optimized: "Moves lessons only where it helps families",
};

// ---------- Responses ----------
export function Responses() {
  const { day } = useCoordDay();
  const nav = useNavigate();
  const { households, teachers } = day.responses;
  const hDone = households.filter((h) => h.confirmed).length;
  const tDone = teachers.filter((t) => t.confirmed).length;
  const ready = day.missing.length === 0;
  const published = day.state === "published";
  return (
    <div className="animate-rise">
      <PageTitle
        title="Responses"
        sub={`${dayLabel(day.scope.date)} · ${hDone} of ${households.length} families · ${tDone} of ${teachers.length} teachers`}
        right={
          published ? (
            <Button onClick={() => nav("/coordinator/published")}>View published plan</Button>
          ) : (
            <Button variant="primary" disabled={!ready} onClick={() => nav("/coordinator/compare")} icon={<ArrowRight className="size-4" aria-hidden />}>
              Compare timetables
            </Button>
          )
        }
      />
      {!published && (
        <div className="mb-6">
          {ready ? (
            <Banner tone="ok" title="Everyone has answered. Ready to compare." />
          ) : (
            <Banner tone="warn" title={`Waiting for ${day.missing.join(", ")}`}>Comparison opens when everyone has confirmed.</Banner>
          )}
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <section>
          <SectionLabel>Families</SectionLabel>
          <Table
            head={["Family", "Children", "Phone free", "Status"]}
            rows={households.map((h) => [
              <span className="font-medium">{h.name}</span>,
              <span className="num">{h.childCount}</span>,
              <span className="num">{h.confirmed ? `${h.freeCount} of 10 times` : "–"}</span>,
              <Status ok={h.confirmed} />,
            ])}
          />
        </section>
        <section>
          <SectionLabel>Teachers</SectionLabel>
          <Table
            head={["Teacher", "Class", "Can teach", "Status"]}
            rows={teachers.map((t) => [
              <span className="font-medium">{t.name}</span>,
              t.sectionIds.join(", "),
              <span className="num">{t.confirmed ? plural(t.permittedCount, "time") : "–"}</span>,
              <Status ok={t.confirmed} />,
            ])}
          />
        </section>
      </div>
      <p className="mt-8 text-ink-2">
        <span className="font-bold text-ink">Fairness looks back at </span>
        {day.history.length ? day.history.map((h) => shortDate(h.date)).join(" · ") : "no earlier published days, so only today counts."}
      </p>
    </div>
  );
}

function Status({ ok }: { ok: boolean }) {
  return ok ? (
    <Pill tone="ok">Confirmed</Pill>
  ) : (
    <span className="inline-flex items-center gap-1.5 text-[14px] text-ink-3">
      <Circle className="size-3" aria-hidden /> Waiting
    </span>
  );
}

function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="overflow-x-auto rounded-card border border-line bg-surface">
      <table className="w-full text-left text-[14px]">
        <thead>
          <tr className="border-b border-line text-[13px] text-ink-3">
            {head.map((h) => (
              <th key={h} className="px-4 py-2.5 font-medium whitespace-nowrap">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((c, j) => (
                <td key={j} className="px-4 py-3 whitespace-nowrap">
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------- Compare ----------
export function Compare() {
  const { day, reload } = useCoordDay();
  const [run, setRun] = useState<RunDetail | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  // Remember the last run per day in this tab, so a reload after someone edits
  // their answers still shows the old run marked out of date (not a blank page).
  const lastKey = `ekphone.lastRun.${day.scope.copyId}.${day.scope.date}`;
  const runToLoad = day.reviewRunId ?? sessionStorage.getItem(lastKey);
  const loaded = useAsync(() => (runToLoad ? api.getRun(runToLoad).catch(() => null) : Promise.resolve(null)), [runToLoad, day.inputVersion]);
  const autoStarted = useRef(false);

  useEffect(() => {
    if (run) sessionStorage.setItem(lastKey, run.runId);
  }, [run, lastKey]);

  useEffect(() => {
    if (loaded.data) setRun(loaded.data);
  }, [loaded.data]);

  useEffect(() => {
    if (!running) return;
    const t0 = Date.now();
    const id = setInterval(() => setElapsed((Date.now() - t0) / 1000), 100);
    return () => clearInterval(id);
  }, [running]);

  const compare = async () => {
    setRunning(true);
    setElapsed(0);
    setError(null);
    try {
      const r = await api.createRun({ requestId: uuid(), expectedInputVersion: day.inputVersion });
      setRun(r);
      await reload();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await reload();
      setError(describe(e));
    } finally {
      setRunning(false);
    }
  };

  // Arriving with everyone confirmed and nothing compared yet: start straight away.
  const canAutoStart = !runToLoad && day.state === "ready" && !error && !running;
  useEffect(() => {
    if (canAutoStart && !autoStarted.current) {
      autoStarted.current = true;
      void compare();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canAutoStart]);

  if (day.state === "published") return <Navigate to="/coordinator/published" replace />;

  const stale = run && run.inputVersion !== day.inputVersion;

  return (
    <div className="animate-rise">
      <PageTitle
        title="Compare timetables"
        sub={dayLabel(day.scope.date)}
        right={
          run && !running && day.missing.length === 0 ? (
            <Button onClick={compare} icon={<Play className="size-4" aria-hidden />}>
              Compare again
            </Button>
          ) : null
        }
      />
      <div className="mb-5 space-y-3 empty:hidden">
        {error && (
          <Banner tone="risk" title="Comparison failed" action={<Button size="sm" onClick={compare} disabled={running || day.missing.length > 0}>Run again</Button>}>
            {error}
          </Banner>
        )}
        {stale && !running && (
          <Banner tone="warn" title="A response changed after this comparison" action={<Button size="sm" variant="primary" onClick={compare} disabled={day.missing.length > 0}>Compare again</Button>}>
            The results below are out of date and can't be approved.
          </Banner>
        )}
        {loaded.error && <ErrorNote message={loaded.error} onRetry={loaded.reload} />}
      </div>

      {running ? (
        <Solving elapsed={elapsed} />
      ) : run ? (
        <RunView run={run} day={day} stale={!!stale} onChanged={reload} />
      ) : runToLoad && loaded.loading ? (
        <Skeleton className="h-64 w-full" />
      ) : day.missing.length > 0 ? (
        <p className="text-ink-2">
          Waiting for {day.missing.join(", ")}.{" "}
          <Link to="/coordinator/responses" className="font-bold text-accent underline-offset-4 hover:underline">
            See responses
          </Link>
        </p>
      ) : (
        !error && (
          <Button variant="primary" size="lg" onClick={compare} icon={<Play className="size-4" aria-hidden />}>
            Compare
          </Button>
        )
      )}
    </div>
  );
}

function Solving({ elapsed }: { elapsed: number }) {
  return (
    <section className="flex items-center gap-4 py-10" role="status">
      <Loader2 className="size-6 animate-spin text-accent" aria-hidden />
      <div>
        <p className="font-bold">Comparing three timetables and checking the result</p>
        <p className="num text-[14px] text-ink-3">{elapsed.toFixed(1)} s · usually under 5 s</p>
      </div>
    </section>
  );
}

/** Lexicographic order the solver uses: more turns, then less shortfall, then fewer moves. */
function verdict(v: Variant, all: Variant[]): string {
  if (!v.available) return "";
  const opt = all.find((x) => x.variant === "optimized")!;
  if (v.variant !== "optimized") {
    if (!opt.available) return "";
    if (v.tiedWith.includes("optimized")) return "Same result as Optimized";
    if (v.access !== opt.access) return `${plural(Math.abs(opt.access - v.access), "turn")} ${v.access < opt.access ? "fewer" : "more"} than Optimized`;
    if (v.shortfall !== opt.shortfall) return `${plural(v.shortfall - opt.shortfall, "lesson")} more below fair share`;
    return `${plural(v.moved.length - opt.moved.length, "more lesson")} moved`;
  }
  const others = all.filter((x) => x.available && x.variant !== "optimized");
  if (v.tiedWith.length) return `Same result as ${v.tiedWith.map((t) => VARIANT_LABEL[t].toLowerCase()).join(" and ")}`;
  if (others.some((o) => o.access < v.access)) return "Most children can join";
  if (others.some((o) => o.shortfall > v.shortfall)) return "Fairest over recent closure days";
  return "Fewest lessons moved";
}

function RunView({ run, day, stale, onChanged }: { run: RunDetail; day: CoordinatorDay; stale: boolean; onChanged: () => Promise<void> }) {
  const [sel, setSel] = useState<VariantId>("optimized");
  const v = run.variants.find((x) => x.variant === sel)!;
  const failed = run.checker.status === "FAIL";
  return (
    <>
      {failed && (
        <div className="mb-5">
          <Banner tone="risk" title="The independent checker rejected this plan">
            <ul className="list-disc pl-5">
              {run.checker.violations.map((x) => (
                <li key={x.code}>{x.message}</li>
              ))}
            </ul>
          </Banner>
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-3" role="radiogroup" aria-label="Choose a timetable to inspect">
        {run.variants.map((x) => (
          <VariantCard key={x.variant} v={x} text={verdict(x, run.variants)} selected={sel === x.variant} onSelect={() => setSel(x.variant)} />
        ))}
      </div>
      <VariantDetail run={run} v={v} slots={day.slots} />
      <RunDetails run={run} />
      {!stale && <ApprovalBar run={run} day={day} onChanged={onChanged} />}
    </>
  );
}

function VariantCard({ v, text, selected, onSelect }: { v: Variant; text: string; selected: boolean; onSelect: () => void }) {
  return (
    <button
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      className={cx(
        "flex flex-col rounded-card border-2 p-4 text-left transition-colors",
        selected ? "border-accent bg-accent-soft/50" : "border-line bg-surface hover:border-line-strong",
      )}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="font-bold">{VARIANT_LABEL[v.variant]}</span>
        {v.variant === "optimized" && v.available ? (
          <span className="rounded-full bg-accent px-2 py-0.5 text-[12px] font-bold text-white">Proposed</span>
        ) : (
          selected && <span className="text-[12px] font-bold text-accent">Showing</span>
        )}
      </span>
      <span className="mt-0.5 text-[13px] text-ink-3">{VARIANT_HINT[v.variant]}</span>
      {!v.available ? (
        <span className="mt-3 text-[14px] text-risk">
          <span className="font-bold">Not possible.</span> {v.reason}
        </span>
      ) : (
        <>
          <span className="mt-3 text-[15px]">
            <span className="num text-[20px] font-bold">{v.access}</span> <span className="text-ink-2">of {v.required} lessons can be joined</span>
          </span>
          <span className="mt-1 text-[14px] text-ink-2">
            {v.clashes.length ? plural(v.clashes.length, "clash", "clashes") : "No clash"} · {v.shortfall} below fair share · {plural(v.moved.length, "lesson")} moved
          </span>
          {text && <span className={cx("mt-3 border-t pt-2.5 text-[13px] font-bold", selected ? "border-accent/20" : "border-line", v.variant === "optimized" ? "text-accent" : "text-ink-2")}>{text}</span>}
        </>
      )}
    </button>
  );
}

/** Section timetable plus one phone lane per family, on the same day strip. */
export function VariantDetail({ run, v, slots }: { run: RunDetail; v: Variant; slots: Slot[] }) {
  if (!v.available) return null;
  const name = (id: string) => run.childNames[id] ?? id;
  const sections = [...new Set(v.placements.map((p) => p.sectionId))];
  const time = (id: string) => slots.find((s) => s.id === id)?.start ?? id;
  const short = (subject: string) => (subject === "Environmental Studies" ? "EVS" : subject);
  const fair = v.children[0];
  return (
    <div className="mt-8 space-y-8">
      <section>
        <SectionLabel>{VARIANT_LABEL[v.variant]} timetable</SectionLabel>
        <div className="overflow-x-auto rounded-card border border-line bg-surface">
          <div className="min-w-[880px] py-3 pr-4">
            <Row label="">
              <StripHeader slots={slots} />
            </Row>
            {sections.map((sec) => {
              const ps = v.placements.filter((p) => p.sectionId === sec);
              return (
                <Row key={sec} label={<><span className="font-bold">{sec}</span> <span className="text-ink-3">{ps[0].teacherName}</span></>}>
                  <Strip
                    slots={slots}
                    cell={(s) => {
                      const p = ps.find((x) => x.slot === s.id);
                      const ghost = ps.find((x) => x.originalSlot === s.id && x.slot !== s.id);
                      if (p) {
                        const moved = p.slot !== p.originalSlot;
                        return (
                          <div className={cx("flex h-11 flex-col items-center justify-center rounded-md px-1 leading-tight", moved ? "bg-accent text-white" : "bg-accent-soft text-accent")}>
                            <span className="max-w-full truncate text-[13px] font-bold">{short(p.subject)}</span>
                            {moved && <span className="num text-[11px] text-white/80">from {time(p.originalSlot)}</span>}
                          </div>
                        );
                      }
                      if (ghost) {
                        return (
                          <div title={`${ghost.subject} moved to ${time(ghost.slot)}`} className="num flex h-11 items-center justify-center rounded-md border-[1.5px] border-dashed border-ink-3/60 text-[11px] text-ink-3">
                            → {time(ghost.slot)}
                          </div>
                        );
                      }
                      return <div className="h-11" />;
                    }}
                  />
                </Row>
              );
            })}
            <div className="my-2 ml-[140px] border-t border-line" />
            {run.households.map((h) => (
              <Row key={h.id} label={<span className="inline-flex items-center gap-1.5 text-ink-2"><Smartphone className="size-3.5" aria-hidden />{h.name.replace(" family", "")}</span>}>
                <Strip
                  slots={slots}
                  cell={(s) => {
                    const turn = v.turns.find((t) => t.slot === s.id && h.childIds.includes(t.childId));
                    const clash = v.clashes.find((c) => c.householdId === h.id && c.slot === s.id);
                    const missed = v.blockedMisses.filter((m) => m.slot === s.id && h.childIds.includes(m.childId));
                    const busy = h.blockedSlots.includes(s.id);
                    const others = clash ? clash.childIds.filter((c) => c !== turn?.childId) : [];
                    return (
                      <div
                        className={cx(
                          "flex h-11 flex-col items-center justify-center gap-0.5 rounded-md px-1",
                          busy && "hatch bg-subtle",
                          clash && !busy && "bg-warn-soft ring-1 ring-warn/50 ring-inset",
                        )}
                        title={busy ? "Phone busy" : undefined}
                      >
                        {turn && (
                          <span className="flex h-5 max-w-full min-w-0 items-center gap-1 rounded-full bg-phone px-1.5 text-[12px] font-bold text-phone-ink">
                            <Smartphone className="size-3 shrink-0" strokeWidth={2.4} aria-hidden />
                            <span className="truncate">{name(turn.childId)}</span>
                          </span>
                        )}
                        {others.length > 0 && !busy && <span className="max-w-full truncate text-[11px] font-bold text-warn">also {others.map(name).join(", ")}</span>}
                        {missed.length > 0 && (
                          <span className="max-w-full truncate rounded bg-surface px-1 text-[11px] font-bold text-risk">{missed.map((m) => name(m.childId)).join(", ")} missed</span>
                        )}
                      </div>
                    );
                  }}
                />
              </Row>
            ))}
          </div>
          <div className="flex flex-wrap gap-x-5 gap-y-1 border-t border-line px-4 py-2.5 text-[13px] text-ink-3">
            <Legend swatch="bg-accent-soft" label="Lesson" />
            <Legend swatch="bg-accent" label="Moved lesson" />
            <Legend swatch="border-[1.5px] border-dashed border-ink-3/60" label="Where it was" />
            <Legend swatch="bg-phone" label="Has the phone" />
            <Legend swatch="bg-warn-soft ring-1 ring-warn/50 ring-inset" label="Two lessons at once" />
            <Legend swatch="hatch bg-subtle" label="Phone busy" />
          </div>
        </div>
      </section>

      <div className="grid gap-8 lg:grid-cols-2">
        <section>
          <SectionLabel>What families face</SectionLabel>
          <ul className="divide-y divide-line border-y border-line text-[14px]">
            {v.clashes.map((c) => (
              <li key={c.householdId + c.slot} className="py-3">
                <span className="num font-bold">{time(c.slot)}</span> · {c.householdName}: {c.childIds.map(name).join(" and ")} at the same time.{" "}
                {c.suggestedChildId ? <>Suggest <span className="font-bold">{name(c.suggestedChildId)}</span>.</> : "Phone busy."}
              </li>
            ))}
            {v.blockedMisses.map((m) => (
              <li key={m.childId + m.lessonId} className="py-3">
                <span className="num font-bold">{time(m.slot)}</span> · {name(m.childId)} can't join: phone busy.
              </li>
            ))}
            {v.moved.map((m) => {
              const p = v.placements.find((x) => x.lessonId === m.lessonId)!;
              return (
                <li key={m.lessonId} className="py-3 text-ink-2">
                  {p.sectionId} {p.subject} moves <span className="num">{time(m.from)} → {time(m.to)}</span>
                </li>
              );
            })}
            {!v.clashes.length && !v.blockedMisses.length && !v.moved.length && <li className="py-3 text-ink-3">No clashes, no missed lessons, nothing moved.</li>}
          </ul>
          {v.variant !== "original" && v.householdDeltas.some((d) => d.delta !== null) && (
            <p className="mt-4 text-[14px] text-ink-2">
              <span className="font-bold text-ink">Compared with original: </span>
              {v.householdDeltas.map((d, i) => (
                <span key={d.householdId}>
                  {i > 0 && " · "}
                  {d.name}{" "}
                  <span className={cx("num font-bold", d.delta! > 0 ? "text-ok" : d.delta! < 0 ? "text-risk" : "text-ink-2")}>
                    {d.delta! > 0 ? `+${d.delta} ${d.delta === 1 ? "turn" : "turns"}` : d.delta! < 0 ? `−${-d.delta!} ${d.delta === -1 ? "turn" : "turns"}` : "no change"}
                  </span>
                </span>
              ))}
            </p>
          )}
        </section>
        <section>
          <SectionLabel right={fair && <span className="text-[13px] text-ink-3">Fair share: {fair.target} of {fair.priorRequired + fair.todayRequired} lessons</span>}>
            Fairness by child
          </SectionLabel>
          <div className="overflow-x-auto rounded-card border border-line bg-surface">
            <table className="w-full text-[14px]">
              <thead>
                <tr className="border-b border-line text-left text-[13px] text-ink-3">
                  <th className="px-4 py-2.5 font-medium">Child</th>
                  <th className="px-3 py-2.5 font-medium">Last {run.history.length || ""} days</th>
                  <th className="px-3 py-2.5 font-medium">Today</th>
                  <th className="px-4 py-2.5 font-medium">After today</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {v.children.map((c) => (
                  <tr key={c.childId} className={cx(c.shortfall > 0 && "bg-warn-soft/60")}>
                    <td className="px-4 py-2.5 font-medium">{c.name}</td>
                    <td className="num px-3 py-2.5">{c.priorTurns} of {c.priorRequired}</td>
                    <td className="num px-3 py-2.5">{c.todayTurns} of {c.todayRequired}</td>
                    <td className={cx("px-4 py-2.5", c.shortfall > 0 ? "font-bold text-warn" : "text-ok")}>
                      {c.shortfall > 0 ? `${plural(c.shortfall, "lesson")} short` : "Fair share met"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}

function RunDetails({ run }: { run: RunDetail }) {
  return (
    <details className="mt-8 text-[13px] text-ink-3">
      <summary className="inline-flex h-9 items-center font-medium hover:text-ink">Run details</summary>
      <dl className="mt-1 grid max-w-md grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt>Run</dt>
        <dd className="num">{run.runId}</dd>
        <dt>Computed in</dt>
        <dd className="num">{(run.durationMs / 1000).toFixed(1)} s</dd>
        <dt>Checker</dt>
        <dd>{run.checker.status === "PASS" ? `Passed ${run.checker.checks} checks` : "Rejected"}</dd>
        <dt>History from</dt>
        <dd className="num">{run.history.length ? run.history.map((h) => shortDate(h.date)).join(", ") : "None"}</dd>
        <dt>Inputs version</dt>
        <dd className="num">{run.inputVersion}</dd>
      </dl>
    </details>
  );
}

function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[140px_1fr] items-center gap-2 py-0.5 text-[14px]">
      <div className="sticky left-0 z-10 truncate bg-surface py-2 pl-4">{label}</div>
      {children}
    </div>
  );
}

function Legend({ swatch, label }: { swatch: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={cx("inline-block h-3 w-4 rounded-[3px]", swatch)} aria-hidden />
      {label}
    </span>
  );
}

function ApprovalBar({ run, day, onChanged }: { run: RunDetail; day: CoordinatorDay; onChanged: () => Promise<void> }) {
  const toast = useToast();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // One request ID per publish attempt, reused on retry so the server can deduplicate.
  const publishKey = useRef(uuid());
  const opt = run.variants.find((v) => v.variant === "optimized")!;
  const approved = day.approval?.runId === run.runId;
  const canApprove = run.actionable && run.checker.status === "PASS" && opt.available;

  const act = async (fn: () => Promise<unknown>, ok: string, after?: () => void) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await onChanged();
      toast(ok);
      after?.();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await onChanged();
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="sticky bottom-0 z-20 -mx-4 mt-8 border-t border-line bg-surface px-4 py-3 md:-mx-8 md:px-8">
      {error && <p className="mb-2 text-[14px] text-risk" role="alert">{error}</p>}
      <div className="flex items-center justify-between gap-3">
        <p className="hidden text-[14px] text-ink-2 md:block">
          {approved ? (
            <span className="inline-flex items-center gap-1.5">
              <Check className="size-4 text-ok" aria-hidden /> Approved at {istTime(day.approval!.approvedAt)}. Families see nothing until you publish.
            </span>
          ) : canApprove ? (
            "Families and teachers see nothing until you approve and then publish."
          ) : (
            "This plan can't be approved."
          )}
        </p>
        {approved ? (
          <Button variant="primary" size="lg" className="w-full md:w-auto" busy={busy} onClick={() => setConfirm(true)}>
            Publish
          </Button>
        ) : (
          <Button variant="primary" size="lg" className="w-full md:w-auto" busy={busy} disabled={!canApprove} onClick={() => act(() => api.approve(run.runId, { expectedInputVersion: day.inputVersion }), "Approved")}>
            Approve optimized plan
          </Button>
        )}
      </div>
      <Sheet
        open={confirm}
        onClose={() => setConfirm(false)}
        title="Publish today's timetable?"
        footer={
          <div className="flex justify-end gap-2">
            <Button onClick={() => setConfirm(false)}>Cancel</Button>
            <Button
              variant="primary"
              busy={busy}
              onClick={() =>
                act(
                  () => api.publish(run.runId, { expectedInputVersion: day.inputVersion, requestId: publishKey.current }),
                  "Published",
                  () => {
                    setConfirm(false);
                    nav("/coordinator/published");
                  },
                )
              }
            >
              Publish
            </Button>
          </div>
        }
      >
        <p className="text-ink-2">Families and teachers will see this plan. Responses close and today's turns go into the fairness history. This can't be undone.</p>
        <p className="mt-3 text-[14px] text-ink-3">
          {opt.access} of {opt.required} lessons can be joined · {plural(opt.moved.length, "lesson")} moved · {opt.clashes.length ? plural(opt.clashes.length, "clash", "clashes") : "no clash"}
        </p>
      </Sheet>
    </div>
  );
}

// ---------- Published ----------
export function Published() {
  const { day } = useCoordDay();
  const s = useSession();
  const nav = useNavigate();
  const run = useAsync(() => (day.publishedRunId ? api.getRun(day.publishedRunId) : Promise.resolve(null)), [day.publishedRunId]);
  const copy = COPIES.find((c) => c.copyId === s?.copyId);
  const next = copy?.dates.find((d) => d > day.scope.date);

  if (!day.publishedRunId) {
    return (
      <div className="animate-rise">
        <PageTitle title="Published plan" sub={dayLabel(day.scope.date)} />
        <Banner tone="info" title="Nothing published yet" action={<Link to="/coordinator/compare" className="font-bold text-accent underline-offset-4 hover:underline">Go to compare</Link>}>
          Families and teachers see only a published plan.
        </Banner>
      </div>
    );
  }
  const opt = run.data?.variants.find((v) => v.variant === "optimized");
  return (
    <div className="animate-rise">
      <PageTitle
        title="Published plan"
        sub={`${dayLabel(day.scope.date)} · published ${istTime(day.publishedAt!)}`}
        right={
          next && (
            <Button
              onClick={() => {
                setScope(copy!.copyId, next);
                nav("/coordinator/responses");
              }}
              icon={<ArrowRight className="size-4" aria-hidden />}
            >
              Next closure day · {shortDate(next)}
            </Button>
          )
        }
      />
      <Banner tone="ok" title="Live for families and teachers">
        Responses are closed. Parents can still choose another child in a clash and ask for missed work.
      </Banner>
      {run.error && (
        <div className="mt-4">
          <ErrorNote message={run.error} onRetry={run.reload} />
        </div>
      )}
      {!run.data && !run.error && <Skeleton className="mt-6 h-64 w-full" />}
      {run.data && opt && (
        <>
          <p className="mt-6 text-[15px] text-ink-2">
            <span className="num font-bold text-ink">{opt.access} of {opt.required}</span> lessons can be joined · {opt.shortfall} below fair share · {plural(opt.moved.length, "lesson")} moved
          </p>
          <VariantDetail run={run.data} v={opt} slots={day.slots} />
          <RunDetails run={run.data} />
        </>
      )}
    </div>
  );
}
