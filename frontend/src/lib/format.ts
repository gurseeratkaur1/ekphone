import type { DayView, SlotId } from "../api";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

/** "Mon 19 Jan" from "2026-01-19" (no timezone shift: the date is already IST) */
export function dayLabel(date: string) {
  const [y, m, d] = date.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
}

/** "19 Jan" */
export function shortDate(date: string) {
  const [y, m, d] = date.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
}

/** ISO UTC → "14:32 IST" */
export function istTime(iso: string) {
  return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" }) + " IST";
}

export function slotStart(day: Pick<DayView, "slots">, s: SlotId) {
  return day.slots.find((x) => x.id === s)?.start ?? s;
}

export const plural = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;

export const uuid = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) => (Number(c) ^ (Math.random() * 16) >> (Number(c) / 4)).toString(16));

export const LUNCH_AFTER: SlotId = "S05";
export const MORNING: SlotId[] = ["S01", "S02", "S03", "S04", "S05"];
export const AFTERNOON: SlotId[] = ["S06", "S07", "S08", "S09", "S10"];
