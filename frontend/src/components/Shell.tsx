import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, Navigate, Outlet, useNavigate } from "react-router-dom";
import { BookOpenCheck, CalendarDays, ChevronDown, ClipboardCheck, GitCompareArrows, LogOut, RefreshCw, Users } from "lucide-react";
import { COPIES, setScope } from "../api/session";
import { IS_MOCK, type DayView, type Role } from "../api";
import { cx, dayLabel } from "../lib/format";
import { signOut, useDay, useSession } from "../lib/session";
import { ErrorNote, PageSkeleton } from "./ui";

export function Logo({ compact }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2">
      <svg viewBox="0 0 32 32" className="size-7 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#1F3A5F" />
        <rect x="11" y="6" width="10" height="20" rx="2.5" fill="#F5C542" />
        <rect x="14" y="22" width="4" height="1.6" rx=".8" fill="#1F3A5F" />
      </svg>
      {!compact && <span className="text-[17px] font-bold tracking-[-0.01em] text-ink">EkPhone</span>}
    </span>
  );
}

/** Account + demo-copy menu. Copy and date are demo scope; the role always comes from the server. */
function AccountMenu({ day }: { day: DayView | undefined }) {
  const s = useSession();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  if (!s) return null;
  const copy = COPIES.find((c) => c.copyId === s.copyId);
  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label="Account and demo day"
        className="flex h-10 items-center gap-1.5 rounded-control px-2.5 text-[14px] font-medium text-ink-2 hover:bg-subtle hover:text-ink"
      >
        <span className="max-w-[9rem] truncate">{day?.displayName ?? s.label}</span>
        <ChevronDown className="size-4" aria-hidden />
      </button>
      {open && (
        <div role="menu" className="animate-rise absolute right-0 z-40 mt-1 w-72 rounded-card border border-line bg-surface p-1.5 shadow-pop">
          <div className="px-2.5 pt-1.5 pb-2 text-[13px] text-ink-3">
            Signed in as <span className="font-medium text-ink">{s.label}</span>
          </div>
          <div className="border-t border-line px-2.5 pt-2.5 pb-1 text-[12px] font-bold text-ink-3">Demo copy</div>
          {COPIES.map((c) =>
            c.dates.map((d, i) => {
              const on = c.copyId === s.copyId && d === s.date;
              return (
                <button
                  key={c.copyId + d}
                  role="menuitemradio"
                  aria-checked={on}
                  onClick={() => {
                    setOpen(false);
                    setScope(c.copyId, d);
                    nav("/");
                  }}
                  className={cx("flex w-full items-center justify-between rounded-control px-2.5 py-2 text-left text-[14px] hover:bg-subtle", on && "bg-subtle font-bold")}
                >
                  <span>
                    {c.label}
                    {i > 0 && <span className="block text-[12px] font-normal text-ink-3">Next closure day</span>}
                  </span>
                  <span className="num text-[13px] text-ink-3">{dayLabel(d)}</span>
                </button>
              );
            }),
          )}
          <div className="mt-1 border-t border-line pt-1">
            <button
              role="menuitem"
              onClick={() => {
                signOut();
                nav("/sign-in", { replace: true });
              }}
              className="flex w-full items-center gap-2 rounded-control px-2.5 py-2 text-left text-[14px] text-ink-2 hover:bg-subtle hover:text-ink"
            >
              <LogOut className="size-4" aria-hidden /> Sign out
            </button>
          </div>
          {copy && <p className="px-2.5 pt-1 pb-1.5 text-[12px] text-ink-3">{IS_MOCK ? "Synthetic data, runs in this browser" : "Synthetic data"}</p>}
        </div>
      )}
    </div>
  );
}

/** Loads the day once for the signed-in user and checks the role matches the route. */
export function RoleGate({ role, children }: { role: Role; children: ReactNode }) {
  const day = useDay();
  if (day.error && !day.data) return <Centered><ErrorNote message={day.error} onRetry={day.reload} /></Centered>;
  if (!day.data) return <Centered><PageSkeleton /></Centered>;
  if (day.data.role !== role) return <Navigate to={`/${day.data.role}`} replace />;
  return <>{children}</>;
}

function Centered({ children }: { children: ReactNode }) {
  return <div className="mx-auto max-w-md px-4 pt-16">{children}</div>;
}

/** After sign-in: send each person to their own area. */
export function RoleHome() {
  const day = useDay();
  if (day.error && !day.data) return <Centered><ErrorNote message={day.error} onRetry={day.reload} /></Centered>;
  if (!day.data) return <Centered><PageSkeleton /></Centered>;
  return <Navigate to={`/${day.data.role}`} replace />;
}

function RefreshButton() {
  const day = useDay();
  const [busy, setBusy] = useState(false);
  return (
    <button
      onClick={async () => {
        setBusy(true);
        await day.reload();
        setBusy(false);
      }}
      aria-label="Refresh"
      title="Refresh"
      className="grid size-10 place-items-center rounded-control text-ink-3 hover:bg-subtle hover:text-ink"
    >
      <RefreshCw className={cx("size-4.5", busy && "animate-spin")} aria-hidden />
    </button>
  );
}

// ---------- Parent: phone-width column, bottom tabs after publication ----------
export function ParentShell() {
  const day = useDay();
  const published = !!day.data?.publishedRunId;
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-30 border-b border-line bg-canvas/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-lg items-center justify-between px-4">
          <Logo />
          <div className="flex items-center">
            <RefreshButton />
            <AccountMenu day={day.data} />
          </div>
        </div>
      </header>
      <main className={cx("mx-auto max-w-lg px-4 pt-5", published ? "pb-28" : "pb-12")}>
        <RoleGate role="parent">
          <Outlet />
        </RoleGate>
      </main>
      {published && (
        <nav className="safe-bottom fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface" aria-label="Main">
          <div className="mx-auto grid h-16 max-w-lg grid-cols-2">
            <BottomTab to="/parent/today" label="Today" icon={CalendarDays} />
            <BottomTab to="/parent/missed" label="Missed work" icon={BookOpenCheck} />
          </div>
        </nav>
      )}
    </div>
  );
}

function BottomTab({ to, label, icon: I }: { to: string; label: string; icon: typeof CalendarDays }) {
  return (
    <NavLink to={to} className={({ isActive }) => cx("flex flex-col items-center justify-center gap-0.5 text-[13px] font-bold", isActive ? "text-accent" : "text-ink-3")}>
      <I className="size-5.5" strokeWidth={2} aria-hidden />
      {label}
    </NavLink>
  );
}

// ---------- Teacher: one column ----------
export function TeacherShell() {
  const day = useDay();
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-30 border-b border-line bg-canvas/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-2xl items-center justify-between px-4">
          <Logo />
          <div className="flex items-center">
            <RefreshButton />
            <AccountMenu day={day.data} />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-2xl px-4 pt-6 pb-16">
        <RoleGate role="teacher">
          <Outlet />
        </RoleGate>
      </main>
    </div>
  );
}

// ---------- Coordinator: sidebar on desktop, tabs on mobile ----------
const COORD_NAV = [
  { to: "/coordinator/responses", label: "Responses", icon: Users },
  { to: "/coordinator/compare", label: "Compare", icon: GitCompareArrows },
  { to: "/coordinator/published", label: "Published", icon: ClipboardCheck },
];

export function CoordinatorShell() {
  const day = useDay();
  const s = useSession();
  return (
    <div className="min-h-dvh md:pl-56">
      <aside className="fixed inset-y-0 left-0 hidden w-56 flex-col border-r border-line bg-surface md:flex">
        <div className="px-4 pt-5 pb-6">
          <Logo />
        </div>
        <nav className="flex flex-col gap-0.5 px-2.5" aria-label="Main">
          {COORD_NAV.map(({ to, label, icon: I }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                cx("flex h-10 items-center gap-2.5 rounded-control px-2.5 font-medium transition-colors", isActive ? "bg-subtle text-ink" : "text-ink-2 hover:bg-subtle/60 hover:text-ink")
              }
            >
              <I className="size-4.5" strokeWidth={1.9} aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto px-5 pb-5 text-[13px] text-ink-3">
          {s && (
            <>
              <div className="font-medium text-ink-2">{COPIES.find((c) => c.copyId === s.copyId)?.label}</div>
              <div>{dayLabel(s.date)}</div>
            </>
          )}
        </div>
      </aside>
      <header className="sticky top-0 z-30 border-b border-line bg-canvas/95 backdrop-blur">
        <div className="flex h-14 items-center justify-between px-4 md:px-8">
          <span className="md:hidden">
            <Logo />
          </span>
          <span className="hidden text-[14px] text-ink-3 md:block">{day.data?.schoolName}</span>
          <div className="flex items-center">
            <RefreshButton />
            <AccountMenu day={day.data} />
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-2 md:hidden" aria-label="Main">
          {COORD_NAV.map(({ to, label }) => (
            <NavLink key={to} to={to} className={({ isActive }) => cx("h-9 shrink-0 rounded-control px-3 text-[14px] leading-9 font-medium", isActive ? "bg-surface text-ink shadow-[inset_0_0_0_1px_var(--color-line)]" : "text-ink-3")}>
              {label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main className="mx-auto w-full max-w-[1120px] px-4 pt-6 pb-16 md:px-8">
        <RoleGate role="coordinator">
          <Outlet />
        </RoleGate>
      </main>
    </div>
  );
}
