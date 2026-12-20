import assert from "node:assert/strict";
import test from "node:test";
import { confirmed, fetchJson } from "../src/request.ts";

function stall(signal) {
  return new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason)));
}

for (const phase of ["headers", "body"]) {
  test(`deadline covers stalled ${phase} without repeating a write`, async t => {
    const fetch = t.mock.method(globalThis, "fetch", (_, { signal }) =>
      phase === "headers" ? stall(signal) : { json: () => stall(signal) });
    await assert.rejects(fetchJson("/day", { method: "PUT" }, 10), { name: "AbortError" });
    assert.equal(fetch.mock.callCount(), 1);
  });
}

test("switching dates cancels the previous read", async t => {
  t.mock.method(globalThis, "fetch", (_, { signal }) => stall(signal));
  const caller = new AbortController();
  const request = fetchJson("/day", { signal: caller.signal });
  caller.abort();
  await assert.rejects(request, { name: "AbortError" });
});

test("only a saved matching answer confirms an interrupted write", () => {
  const parent = { role: "PARENT", data: { phone: { confirmed: false, blockedSlots: [] } } };
  assert.equal(confirmed(parent, { blockedSlots: [] }), false);
  parent.data.phone.confirmed = true;
  assert.equal(confirmed(parent, { blockedSlots: [] }), true);
  parent.data.phone.blockedSlots = ["S01", "S05"];
  assert.equal(confirmed(parent, { blockedSlots: ["S05", "S01"] }), true);
  assert.equal(confirmed(parent, { blockedSlots: ["S05"] }), false);
  const teacher = { role: "TEACHER", data: { attendance: { mark: "ABSENT" } } };
  assert.equal(confirmed(teacher, { mark: "ABSENT" }), true);
  assert.equal(confirmed(teacher, { mark: "PRESENT" }), false);
});

test("an interrupted retry requires a different run ID", () => {
  const day = { role: "COORDINATOR", runStatus: null };
  assert.equal(confirmed(day, { previousRun: undefined }), false);
  day.runStatus = { runId: "r1" };
  assert.equal(confirmed(day, { previousRun: "r1" }), false);
  assert.equal(confirmed(day, { previousRun: "r0" }), true);
});
