// Single entry point. Screens import `api` and nothing else.
// VITE_MOCK=1 runs the in-browser mock backend; otherwise calls go to VITE_API_BASE.
import type { Api } from "./types";
import { httpApi } from "./http";
import { mockApi } from "./mock";

export const IS_MOCK = import.meta.env.VITE_MOCK === "1";
export const api: Api = IS_MOCK ? mockApi : httpApi;
export * from "./types";
export { ApiError, describe } from "./errors";
