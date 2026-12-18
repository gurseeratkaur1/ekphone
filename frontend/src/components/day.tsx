// Domain pieces shared by every role: the phone token, child marks and the day strip.
import type { ReactNode } from "react";
import { Ban, Smartphone } from "lucide-react";
import type { Slot, SlotId } from "../api";
import { AFTERNOON, MORNING, cx } from "../lib/format";

/** The one yellow element in the product: who holds the phone. */
export function PhoneToken({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full bg-phone font-bold whitespace-nowrap text-phone-ink",
        size === "sm" && "h-6 px-2 text-[13px]",
        size === "md" && "h-7 px-2.5 text-[14px]",
        size === "lg" && "h-9 px-3.5 text-[16px]",
      )}
    >
      <Smartphone className={size === "lg" ? "size-4.5" : "size-3.5"} strokeWidth={2.4} aria-hidden />
      {name}
    </span>
  );
}

/** Neutral initial mark for a child. Children are told apart by name, never by colour. */
export function ChildMark({ name, size = 36, holding }: { name: string; size?: number; holding?: boolean }) {
  return (
    <span
      aria-hidden
      style={{ width: size, height: size, fontSize: size * 0.42 }}
      className={cx("grid shrink-0 place-items-center rounded-full font-bold", holding ? "bg-phone text-phone-ink" : "border border-line-strong bg-surface text-ink-2")}
    >
      {name.charAt(0)}
    </span>
  );
}

/**
 * Big two-column time picker for parents and teachers.
 * Parents mark busy blocks. Teachers mark blocks they cannot teach.
 */
export function TimePicker({
  slots,
  marked,
  onToggle,
  disabled,
  markedLabel,
  freeLabel,
  outside = [],
}: {
  slots: Slot[];
  marked: SlotId[];
  onToggle: (s: SlotId) => void;
  disabled?: boolean;
  markedLabel: string;
  freeLabel: string;
  /** Blocks that cannot be changed (outside the teacher's window) */
  outside?: SlotId[];
}) {
  const group = (title: string, ids: SlotId[]) => (
    <fieldset>
      <legend className="mb-2 text-[13px] font-bold text-ink-2">{title}</legend>
      <div className="grid grid-cols-2 gap-2">
        {ids.map((id) => {
          const s = slots.find((x) => x.id === id)!;
          const out = outside.includes(id);
          const on = marked.includes(id);
          return (
            <button
              key={id}
              type="button"
              aria-pressed={out ? undefined : on}
              aria-label={`${s.start}, ${out ? "not in window" : on ? markedLabel : freeLabel}`}
              disabled={disabled || out}
              onClick={() => onToggle(id)}
              className={cx(
                "flex h-15 items-center justify-between rounded-control border px-3.5 text-left transition-colors",
                out && "border-dashed border-line bg-transparent text-ink-3",
                !out && on && "border-ink bg-ink text-white",
                !out && !on && "border-line-strong bg-surface text-ink hover:border-ink/40",
                disabled && !out && "opacity-60",
              )}
            >
              <span>
                <span className="num block text-[17px] leading-tight font-bold">{s.start}</span>
                <span className={cx("block text-[13px]", on && !out ? "font-bold text-white/85" : "text-ink-3")}>{out ? "Not in window" : on ? markedLabel : freeLabel}</span>
              </span>
              {!out && on && <Ban className="size-5 text-white" strokeWidth={2.2} aria-hidden />}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
  return (
    <div className="space-y-4">
      {group("Morning", MORNING)}
      <p className="flex items-center gap-3 text-[13px] text-ink-3">
        <span className="h-px flex-1 bg-line" />
        Lunch 12:45 – 13:15
        <span className="h-px flex-1 bg-line" />
      </p>
      {group("Afternoon", AFTERNOON)}
    </div>
  );
}

/**
 * Horizontal day strip: ten blocks with a lunch gap. Used for each row of the
 * coordinator timetable. `cell` renders the contents of one block.
 */
export function StripHeader({ slots }: { slots: Slot[] }) {
  return (
    <div className="grid grid-cols-[repeat(5,minmax(0,1fr))_12px_repeat(5,minmax(0,1fr))] gap-1">
      {slots.map((s, i) => (
        <Frag key={s.id} gap={i === 5}>
          <div className="num text-center text-[13px] font-medium text-ink-2">{s.start}</div>
        </Frag>
      ))}
    </div>
  );
}

export function Strip({ slots, cell }: { slots: Slot[]; cell: (s: Slot) => ReactNode }) {
  return (
    <div className="grid grid-cols-[repeat(5,minmax(0,1fr))_12px_repeat(5,minmax(0,1fr))] gap-1">
      {slots.map((s, i) => (
        <Frag key={s.id} gap={i === 5}>
          <div className="min-h-9">{cell(s)}</div>
        </Frag>
      ))}
    </div>
  );
}

function Frag({ gap, children }: { gap: boolean; children: ReactNode }) {
  return (
    <>
      {gap && <div aria-hidden className="mx-auto w-px bg-line" />}
      {children}
    </>
  );
}
