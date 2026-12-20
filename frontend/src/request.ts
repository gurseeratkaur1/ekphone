import type { DayResponse, Mark } from "./api";

export async function fetchJson(url: string, options: RequestInit, timeoutMs = 15_000) {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  const caller = options.signal;
  caller?.throwIfAborted();
  const timer = setTimeout(cancel, timeoutMs);
  caller?.addEventListener("abort", cancel, { once: true });
  try {
    const res = await fetch(url, { ...options, signal: controller.signal });
    const data = await res.json().catch(error => {
      if (error instanceof SyntaxError) return null;
      throw error;
    });
    return { res, data };
  } finally {
    clearTimeout(timer);
    caller?.removeEventListener("abort", cancel);
  }
}

export type Pending = { blockedSlots: string[] } | { mark: Mark } | { previousRun: string | undefined };

export function confirmed(day: DayResponse, pending: Pending) {
  if ("blockedSlots" in pending) {
    return day.role === "PARENT" && day.data.phone.confirmed &&
      [...day.data.phone.blockedSlots].sort().join() === [...pending.blockedSlots].sort().join();
  }
  if ("mark" in pending) return day.role === "TEACHER" && day.data.attendance.mark === pending.mark;
  return day.role === "COORDINATOR" && !!day.runStatus && day.runStatus.runId !== pending.previousRun;
}
