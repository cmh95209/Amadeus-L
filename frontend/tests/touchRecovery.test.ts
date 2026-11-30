import assert from "node:assert/strict";
import type { MemoryMessage, TouchJob } from "../src/api";
import { replyProgressText } from "../src/replyProgress";
import { pendingTouchReducer, placeTouchOutcomes } from "../src/touchMessages";
import type { PendingTouch, TouchOutcome } from "../src/touchMessages";

const neck = { spot: "neck" as const, count: 1, hold_ms: null };
const belly = { spot: "belly" as const, count: 2, hold_ms: null };
const job = (id: string, step: string, extra: Partial<TouchJob> = {}, requestId = 100) =>
  ({ job_id: id, step, text: "", slow: false, detail: [neck], retry_id: null, ...extra, requestId });

// Reload while queued: the page shows the running touches again, with live status.
{
  let pending: PendingTouch[] = [];
  pending = pendingTouchReducer(pending, { type: "sync", jobs: [
    job("a", "thinking", {}, 1), job("b", "queued", { detail: [belly] }, 2)] });
  assert.equal(pending.length, 2);
  assert.ok(pending.every((touch) => touch.recovered));
  assert.deepEqual(pending.map((touch) => [touch.progress?.jobId, touch.progress?.step]),
    [["a", "thinking"], ["b", "queued"]]);
  assert.equal(replyProgressText(pending[1].progress), "Waiting for her to finish her current reply…");

  // The next check updates the status (and "taking longer") and drops finished jobs.
  const before = pending;
  pending = pendingTouchReducer(pending, { type: "sync", jobs: [job("b", "thinking", { slow: true }, 3)] });
  assert.deepEqual(pending.map((touch) => [touch.requestId, touch.progress?.step, touch.progress?.slow]),
    [[2, "thinking", true]]);
  assert.notEqual(pending, before);

  // Nothing changed: the same state comes back (no extra redraw).
  const same = pendingTouchReducer(pending, { type: "sync", jobs: [job("b", "thinking", { slow: true }, 4)] });
  assert.deepEqual(same, pending);
  pending = pendingTouchReducer(pending, { type: "sync", jobs: [] });
  assert.deepEqual(pending, []);
}

// A touch this page still streams is never duplicated by the check.
{
  let pending: PendingTouch[] = pendingTouchReducer([], { type: "accepted", requestId: 1, detail: [neck], jobId: "live" });
  // Accepted alone goes straight to "thinking"; the backend says "queued" only when it waits.
  assert.equal(pending[0].progress?.step, "thinking");
  pending = pendingTouchReducer(pending, { type: "sync", jobs: [job("live", "queued", {}, 9)] });
  assert.equal(pending.length, 1);
  assert.equal(pending[0].requestId, 1);
  assert.equal(pending[0].recovered, undefined);

  // A live touch not yet accepted may be one of the listed jobs: nothing is added yet.
  let waiting = pendingTouchReducer([], { type: "queued", requestId: 5 });
  waiting = pendingTouchReducer(waiting, { type: "sync", jobs: [job("unknown", "thinking", {}, 6)] });
  assert.deepEqual(waiting.map((touch) => touch.requestId), [5]);
}

// A running retry comes back attached to its failed bubble.
{
  const pending = pendingTouchReducer([], { type: "sync", jobs: [job("r", "thinking", { retry_id: "outcome-1" }, 7)] });
  assert.equal(pending[0].retryId, "outcome-1");
}

// Failed/cancelled touch bubbles show where the touch happened.
{
  const messages: MemoryMessage[] = [
    { id: 1, role: "user", content: "Hi" },
    { id: 2, role: "assistant", content: "Hello" },
    { id: 3, role: "user", content: "Later" },
    { id: 4, role: "assistant", content: "Mm." },
  ];
  const outcomes: TouchOutcome[] = [
    { id: "late", outcome: "cancelled", detail: [belly], after_user_id: 3, anchor_id: 4 },
    { id: "early", outcome: "failed", detail: [neck], after_user_id: 1, anchor_id: 2 },
    { id: "old", outcome: "failed", detail: [neck], after_user_id: 1 },
  ];
  const placed = placeTouchOutcomes(messages, outcomes);
  assert.deepEqual(placed.map((message) => message.touch_outcome_id ?? message.id),
    [1, "old", 2, "early", 3, 4, "late"]);
  assert.equal(placed[3].reply_outcome, "failed");
  // Two touches after the same message keep the order they happened in.
  const same: TouchOutcome[] = [
    { id: "second", outcome: "cancelled", detail: [belly], anchor_id: 4, touched_at: 20 },
    { id: "first", outcome: "failed", detail: [neck], anchor_id: 4, touched_at: 10 },
  ];
  assert.deepEqual(placeTouchOutcomes(messages, same).slice(-2).map((m) => m.touch_outcome_id), ["first", "second"]);
  assert.deepEqual(placeTouchOutcomes(messages, []), messages);
}

console.log("touchRecovery.test.ts: ok");
