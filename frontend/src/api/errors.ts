import type { ApiErrorBody } from "./types";

/** Every failed call throws this. `status` follows LLD §07 (400/401/403/404/409/422/500/503/504). */
export class ApiError extends Error {
  status: number;
  code: string;
  traceId?: string;
  details?: unknown;
  constructor(status: number, body: Partial<ApiErrorBody>) {
    super(body.message || `Request failed (${status})`);
    this.status = status;
    this.code = body.code || "UNKNOWN";
    this.traceId = body.traceId;
    this.details = body.details;
  }
}

/** Short, human wording for an error. Screens show this, never raw codes. */
export function describe(e: unknown): string {
  if (e instanceof ApiError) {
    switch (e.status) {
      case 401:
        return "Your sign-in expired. Sign in again.";
      case 403:
      case 404:
        return "You don't have access to this.";
      case 409:
        return "Something changed since you loaded this page. It has been refreshed.";
      case 422:
        return e.message;
      case 504:
        return "The timetable took too long to compute. Try again.";
      case 503:
        return "The service is busy. Try again in a moment.";
      default:
        return e.message;
    }
  }
  if (e instanceof TypeError) return "Can't reach the server. Check the connection.";
  return e instanceof Error ? e.message : "Something went wrong.";
}
