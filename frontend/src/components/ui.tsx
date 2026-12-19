import type { ButtonHTMLAttributes, ReactNode } from "react";
import { AlertTriangle, Check, Info, Loader2, OctagonAlert } from "lucide-react";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

type Variant = "primary" | "secondary" | "ghost";
const VARIANT: Record<Variant, string> = {
  primary: "bg-accent text-white hover:bg-accent-hover border-transparent",
  secondary: "bg-surface text-ink border-line-strong hover:bg-subtle",
  ghost: "bg-transparent text-ink-2 border-transparent hover:bg-subtle hover:text-ink",
};

export function Button({ variant = "secondary", busy, children, className, disabled, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      {...rest}
      disabled={disabled || busy}
      className={cx("inline-flex h-10 items-center justify-center gap-2 rounded-control border px-4 font-medium whitespace-nowrap transition-colors disabled:opacity-45", VARIANT[variant], className)}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Card({ title, right, children }: { title?: ReactNode; right?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-card border border-line bg-surface p-4">
      {title && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-bold">{title}</h2>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export type Tone = "neutral" | "ok" | "warn" | "risk" | "accent";
const PILL: Record<Tone, string> = {
  neutral: "bg-subtle text-ink-2",
  ok: "bg-ok-soft text-ok",
  warn: "bg-warn-soft text-warn",
  risk: "bg-risk-soft text-risk",
  accent: "bg-accent-soft text-accent",
};

export function Pill({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={cx("inline-flex h-6 items-center rounded-full px-2 text-[13px] font-medium whitespace-nowrap", PILL[tone])}>{children}</span>;
}

export function Banner({ tone, title, children }: { tone: "ok" | "warn" | "risk" | "info"; title: ReactNode; children?: ReactNode }) {
  const { box, I } = {
    ok: { box: "border-ok/25 bg-ok-soft text-ok", I: Check },
    warn: { box: "border-warn/25 bg-warn-soft text-warn", I: AlertTriangle },
    risk: { box: "border-risk/25 bg-risk-soft text-risk", I: OctagonAlert },
    info: { box: "border-line bg-surface text-ink-2", I: Info },
  }[tone];
  return (
    <div role={tone === "risk" ? "alert" : "status"} className={cx("flex items-start gap-3 rounded-card border px-4 py-3", box)}>
      <I className="mt-0.5 size-4.5 shrink-0" aria-hidden />
      <div className="min-w-0">
        <p className="font-bold">{title}</p>
        {children && <div className="mt-0.5 text-[14px] opacity-90">{children}</div>}
      </div>
    </div>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2">
      <svg viewBox="0 0 32 32" className="size-7 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#1F3A5F" />
        <rect x="11" y="6" width="10" height="20" rx="2.5" fill="#F5C542" />
        <rect x="14" y="22" width="4" height="1.6" rx=".8" fill="#1F3A5F" />
      </svg>
      <span className="text-[17px] font-bold tracking-[-0.01em]">EkPhone</span>
    </span>
  );
}

export function JoinLink({ href }: { href: string | null }) {
  if (!href) return null;
  return (
    <a href={href} target="_blank" rel="noreferrer noopener" className="font-medium text-accent underline underline-offset-2">
      Join
    </a>
  );
}
