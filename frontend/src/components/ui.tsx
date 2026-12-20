import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { CLASS_MINUTES, SLOTS } from "../api";
import { getLang, setLang, t } from "../i18n";

export function Logo() {
  return <span className="brand"><img width="39" height="39" src="/favicon.svg" alt="" /><span>EkPhone</span></span>;
}

export function Dialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    const opener = document.activeElement as HTMLElement | null;
    dialog.showModal();
    // The dialog unmounts as it closes, so return focus to whatever opened it.
    return () => { dialog.close(); opener?.focus(); };
  }, []);
  return (
    <dialog ref={ref} onCancel={close} aria-labelledby="dialog-title"
      onClick={(e) => { if (e.target === ref.current) close(); }}>
      <div className="dialog-body">
        <div className="row justify-between mb-4 items-start">
          <h2 id="dialog-title">{title}</h2>
          <button className="icon" aria-label={t("close")} onClick={close}><X /></button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

const demoOffset = Number(import.meta.env.VITE_DEMO_OFFSET_SECONDS || 0) * 1000;
export const now = () => Date.now() + demoOffset;
export const at = (date: string, time: string) => Date.parse(`${date}T${time}:00+05:30`);
export function liveSlot(date: string, time: number) {
  return SLOTS.find(([, start]) => {
    const elapsed = time - at(date, start);
    return elapsed >= 0 && elapsed < CLASS_MINUTES * 60000;
  })?.[0];
}

export const isoDay = (ms: number) => new Date(ms + 330 * 60000).toISOString().slice(0, 10);
const formats = Object.fromEntries((["en", "hi"] as const).map(l => [l, new Intl.DateTimeFormat(l === "hi" ? "hi-IN" : "en-GB", {
  weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Kolkata",
})]));
export const formatDay = (date: string) => formats[getLang()].format(at(date, "12:00")).replace(",", "");

export function LangToggle() {
  const lang = getLang();
  return <div className="lang" role="group" aria-label={t("language")}>
    <button lang="en" aria-pressed={lang === "en"} onClick={() => setLang("en")}>English</button>
    <button lang="hi" aria-pressed={lang === "hi"} onClick={() => setLang("hi")}>हिंदी</button>
  </div>;
}

// A child is a colour plus a first letter everywhere, so parents can follow without reading much.
export function Kid({ name, color, size }: { name: string; color: number; size?: "big" | "small" }) {
  return <i className={size ? `kid ${size}` : "kid"} data-kid={color % 4} aria-hidden="true">{name.trim().charAt(0).toUpperCase()}</i>;
}
