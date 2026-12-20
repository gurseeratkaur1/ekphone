import { useEffect, useRef, useState } from "react";
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { formatDay, isoDay } from "./ui";
import { getLang, t } from "../i18n";

interface Props {
  date: string;
  today: string;
  change: (day: string) => void;
  disabled: boolean;
}

// Work in whole calendar days so the browser's time zone never changes the grid.
const shift = (date: string, days: number) => isoDay(Date.parse(date) + days * 86400000);
const weekdays = { en: ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"], hi: ["सो", "मं", "बु", "गु", "शु", "श", "र"] };

function Month({ date, today, change }: Omit<Props, "disabled">) {
  const [cursor, setCursor] = useState(date);
  const active = useRef<HTMLButtonElement>(null);
  const first = cursor.slice(0, 8) + "01";
  const month = new Date(first);
  const offset = (month.getUTCDay() + 6) % 7;
  const count = new Date(Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + 1, 0)).getUTCDate();
  const before = shift(first, -1);
  const after = shift(first, count);

  useEffect(() => { active.current?.focus(); }, [cursor]);

  return <>
    <div className="row justify-between">
      <h2 aria-live="polite">{month.toLocaleDateString(getLang() === "hi" ? "hi-IN" : "en-GB", { month: "long", year: "numeric", timeZone: "UTC" })}</h2>
      <div className="row gap-0">
        <button className="icon" aria-label={t("prevMonth")} onClick={() => setCursor(before)}><ChevronLeft /></button>
        <button className="icon" aria-label={t("nextMonth")} onClick={() => setCursor(after)}><ChevronRight /></button>
      </div>
    </div>
    <div className="month-grid" onKeyDown={event => {
      const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key];
      if (!step) return;
      event.preventDefault();
      setCursor(shift(cursor, step));
    }}>
      {weekdays[getLang()].map(day => <span key={day} aria-hidden="true">{day}</span>)}
      {Array.from({ length: count }, (_, i) => {
        const day = shift(first, i);
        return <button key={day} ref={cursor === day ? active : null} tabIndex={cursor === day ? 0 : -1}
          style={i === 0 ? { gridColumnStart: offset + 1 } : undefined}
          aria-label={formatDay(day)} aria-pressed={day === date} aria-current={day === today ? "date" : undefined}
          onClick={() => change(day)}>{i + 1}</button>;
      })}
    </div>
    <button className="calendar-today" onClick={() => change(today)}>
      <CalendarDays /> {t("today")} · {formatDay(today)}
    </button>
  </>;
}

export function Dates({ date, today, change, disabled }: Props) {
  const [open, setOpen] = useState(false);
  const popup = useRef<HTMLDivElement>(null);
  const previous = shift(date, -1);
  const next = shift(date, 1);
  return <div className="date-nav">
    <button className="icon" aria-label={t("prevDay")} disabled={disabled} onClick={() => change(previous)}><ChevronLeft /></button>
    <button className="date-trigger" popoverTarget="school-calendar" aria-haspopup="dialog" disabled={disabled}>
      <CalendarDays /><span>{date === today ? `${t("today")} · ${formatDay(date)}` : date === shift(today, 1) ? `${t("tomorrow")} · ${formatDay(date)}` : formatDay(date)}</span><ChevronDown />
    </button>
    <div id="school-calendar" ref={popup} className="calendar" popover="auto" role="dialog" aria-label={t("schoolDate")}
      onToggle={e => setOpen(e.newState === "open")}>
      {open && <Month date={date} today={today} change={day => {
        popup.current?.hidePopover();
        change(day);
      }} />}
    </div>
    <button className="icon" aria-label={t("nextDay")} disabled={disabled} onClick={() => change(next)}><ChevronRight /></button>
  </div>;
}
