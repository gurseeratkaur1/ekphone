import { useLocation } from "react-router-dom";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, Check, Info, Loader2, OctagonAlert, X } from "lucide-react";
import { cx } from "../lib/format";

// ---------- Button ----------
type Variant = "primary" | "secondary" | "ghost" | "danger";
interface BtnProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: "sm" | "md" | "lg" | "xl";
  busy?: boolean;
  icon?: ReactNode;
}
const VARIANT: Record<Variant, string> = {
  primary: "bg-accent text-white hover:bg-accent-hover border-transparent",
  secondary: "bg-surface text-ink border-line-strong hover:bg-subtle",
  ghost: "bg-transparent text-ink-2 border-transparent hover:bg-subtle hover:text-ink",
  danger: "bg-surface text-risk border-line-strong hover:bg-risk-soft",
};
const SIZE = {
  sm: "h-8 px-2.5 text-[13px] gap-1.5",
  md: "h-10 px-4 gap-2",
  lg: "h-12 px-5 text-base gap-2",
  /** Family screens: 56px, full width by default */
  xl: "h-14 px-5 text-[17px] gap-2.5 w-full",
};

export function Button({ variant = "secondary", size = "md", busy, icon, children, className, disabled, ...rest }: BtnProps) {
  return (
    <button
      {...rest}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={cx(
        "inline-flex shrink-0 items-center justify-center rounded-control border font-medium whitespace-nowrap transition-colors disabled:opacity-45",
        VARIANT[variant],
        SIZE[size],
        className,
      )}
    >
      {busy ? <Loader2 className="size-4.5 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
}

/** A link styled as a button. Used for Join and Open material. */
export function LinkButton({ href, children, variant = "primary", size = "md", icon, className }: { href: string; children: ReactNode; variant?: Variant; size?: BtnProps["size"]; icon?: ReactNode; className?: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className={cx("inline-flex shrink-0 items-center justify-center rounded-control border font-medium whitespace-nowrap transition-colors", VARIANT[variant], SIZE[size], className)}
    >
      {icon}
      {children}
    </a>
  );
}

// ---------- Containers ----------
export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cx("rounded-card border border-line bg-surface", className)}>{children}</section>;
}

export function PageTitle({ title, sub, right }: { title: ReactNode; sub?: ReactNode; right?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[22px] leading-tight font-bold tracking-[-0.01em] text-ink">{title}</h1>
        {sub && <p className="mt-1 text-ink-3">{sub}</p>}
      </div>
      {right}
    </header>
  );
}

export function SectionLabel({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-2 flex items-center justify-between gap-3">
      <h2 className="text-[13px] font-bold text-ink-2">{children}</h2>
      {right}
    </div>
  );
}

// ---------- Status ----------
export type Tone = "neutral" | "ok" | "warn" | "risk" | "accent";
export const TONE: Record<Tone, { text: string; bg: string }> = {
  neutral: { text: "text-ink-2", bg: "bg-subtle" },
  ok: { text: "text-ok", bg: "bg-ok-soft" },
  warn: { text: "text-warn", bg: "bg-warn-soft" },
  risk: { text: "text-risk", bg: "bg-risk-soft" },
  accent: { text: "text-accent", bg: "bg-accent-soft" },
};
const TONE_ICON: Record<Tone, typeof Check | null> = { neutral: null, ok: Check, warn: AlertTriangle, risk: OctagonAlert, accent: null };

export function Pill({ tone = "neutral", children, icon = true }: { tone?: Tone; children: ReactNode; icon?: boolean }) {
  const t = TONE[tone];
  const I = icon ? TONE_ICON[tone] : null;
  return (
    <span className={cx("inline-flex h-6 items-center gap-1 rounded-full px-2 text-[13px] font-medium whitespace-nowrap", t.bg, t.text)}>
      {I && <I className="size-3.5" strokeWidth={2.4} aria-hidden />}
      {children}
    </span>
  );
}

/** Inline banner for state changes and errors. Not dismissible: it goes away when the state does. */
export function Banner({ tone, title, children, action }: { tone: "ok" | "warn" | "risk" | "info"; title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  const map = {
    ok: { box: "border-ok/25 bg-ok-soft text-ok", I: Check },
    warn: { box: "border-warn/25 bg-warn-soft text-warn", I: AlertTriangle },
    risk: { box: "border-risk/25 bg-risk-soft text-risk", I: OctagonAlert },
    info: { box: "border-line bg-surface text-ink-2", I: Info },
  }[tone];
  return (
    <div role={tone === "risk" ? "alert" : "status"} className={cx("animate-rise flex items-start gap-3 rounded-card border px-4 py-3", map.box)}>
      <map.I className="mt-0.5 size-4.5 shrink-0" strokeWidth={2.2} aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="font-bold">{title}</p>
        {children && <div className="mt-0.5 text-[14px] opacity-90">{children}</div>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

// ---------- Feedback ----------
export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("animate-pulse rounded-control bg-subtle", className)} />;
}

export function PageSkeleton() {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-7 w-48" />
      <Skeleton className="h-4 w-64" />
      <Skeleton className="mt-6 h-36 w-full" />
      <Skeleton className="h-20 w-full" />
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <Banner tone="risk" title="Couldn't load this" action={onRetry && <Button size="sm" variant="secondary" onClick={onRetry}>Try again</Button>}>
      {message}
    </Banner>
  );
}

// ---------- Sheet (bottom on mobile, centred on desktop) ----------
export function Sheet({ open, onClose, title, children, footer }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeRef.current();
      if (e.key === "Tab" && ref.current) {
        const f = ref.current.querySelectorAll<HTMLElement>("button:not(:disabled), a[href], input, [tabindex='0']");
        if (!f.length) return;
        const first = f[0];
        const last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    ref.current?.querySelector<HTMLElement>("[data-autofocus], button:not([data-close])")?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
      prev?.focus?.();
    };
  }, [open]);
  if (!open) return null;
  // Portal: a parent with backdrop-filter or transform would otherwise trap a fixed overlay.
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center md:items-center md:p-6" role="dialog" aria-modal="true" aria-label={title}>
      <div className="animate-fade absolute inset-0 bg-ink/40" onClick={onClose} />
      <div ref={ref} className="animate-sheet md:animate-rise relative flex max-h-[92dvh] w-full flex-col rounded-t-2xl bg-surface shadow-pop md:max-w-md md:rounded-card">
        <header className="flex items-center justify-between gap-3 px-5 pt-4 pb-2">
          <h2 className="text-[17px] font-bold">{title}</h2>
          <button data-close onClick={onClose} aria-label="Close" className="-mr-2 grid size-10 place-items-center rounded-control text-ink-3 hover:bg-subtle hover:text-ink">
            <X className="size-5" />
          </button>
        </header>
        <div className="overflow-y-auto px-5 pb-4">{children}</div>
        {footer && <footer className="border-t border-line px-5 pt-3.5 pb-[max(16px,env(safe-area-inset-bottom))]">{footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}

// ---------- Toasts ----------
interface ToastMsg {
  id: number;
  text: string;
  tone: "ok" | "risk";
}
const ToastCtx = createContext<(text: string, tone?: "ok" | "risk") => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastMsg[]>([]);
  const { pathname } = useLocation();
  useEffect(() => setItems([]), [pathname]);
  const push = useCallback((text: string, tone: "ok" | "risk" = "ok") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x.slice(-2), { id, text, tone }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), 3600);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-20 z-[60] flex flex-col items-center gap-2 px-4 md:bottom-6" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className="animate-rise pointer-events-auto flex items-center gap-2 rounded-control bg-ink px-4 py-3 text-[14px] font-medium text-white shadow-pop">
            {t.tone === "ok" ? <Check className="size-4 text-[#8fd0ad]" /> : <AlertTriangle className="size-4 text-[#f0a595]" />}
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
