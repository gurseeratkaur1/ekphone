import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { CLASS_MINUTES, SLOTS } from "../api";

export function Logo() {
  return <span className="brand"><img width="39" height="39" src="/favicon.svg" alt="" /><span>EkPhone</span></span>;
}

export function Dialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} onCancel={close} aria-labelledby="dialog-title"
      onClick={(e) => { if (e.target === ref.current) close(); }}>
      <div className="dialog-body">
        <div className="row justify-between mb-4 items-start">
          <h2 id="dialog-title">{title}</h2>
          <button className="icon" aria-label="Close" onClick={close}><X /></button>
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
const schoolDate = new Intl.DateTimeFormat("en-GB", {
  weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata",
});
export const formatDay = (date: string) => schoolDate.format(at(date, "12:00"));
