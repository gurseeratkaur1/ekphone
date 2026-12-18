import type { Api } from "./types";
import { ApiError } from "./errors";
import { getSession } from "./session";

const BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

/** Calls API Gateway with the Cognito access token and the copyId/date query that every route requires. */
async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const s = getSession();
  if (!s) throw new ApiError(401, { code: "NO_SESSION", message: "Not signed in" });
  const q = new URLSearchParams({ copyId: s.copyId, date: s.date });
  const res = await fetch(`${BASE}${path}?${q}`, {
    method,
    headers: {
      Authorization: `Bearer ${s.token}`,
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : undefined;
  if (!res.ok) throw new ApiError(res.status, data ?? {});
  // 202 = a comparison with this requestId is still running. Wait and replay.
  if (res.status === 202) {
    const wait = Number(res.headers.get("Retry-After") || "1") * 1000;
    await new Promise((r) => setTimeout(r, wait));
    return req<T>(method, path, body);
  }
  return data as T;
}

const enc = encodeURIComponent;

export const httpApi: Api = {
  getDay: () => req("GET", "/day"),
  putAvailability: (body) => req("PUT", "/availability", body),
  createRun: (body) => req("POST", "/runs", body),
  getRun: (id) => req("GET", `/runs/${enc(id)}`),
  approve: (id, body) => req("POST", `/runs/${enc(id)}/approve`, body),
  publish: (id, body) => req("POST", `/runs/${enc(id)}/publish`, body),
  putTurn: (slot, body) => req("PUT", `/turns/${enc(slot)}`, body),
  putRequest: (lessonId, childId, body) => req("PUT", `/lessons/${enc(lessonId)}/requests/${enc(childId)}`, body),
  putMaterial: (lessonId, body) => req("PUT", `/lessons/${enc(lessonId)}/material`, body),
};
