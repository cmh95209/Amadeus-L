import assert from "node:assert/strict";
import { decisionDownload, toDecisionModelStatus, type DecisionModelStatus } from "../src/api";
import {
  DECISION_PAUSED_POLL_MS,
  DECISION_POLL_MS,
  choiceToSave,
  decisionPaused,
  decisionPollMs,
  decisionSettled,
  decisionStatusLines,
  optionLabel,
  recommendedOption,
  shownOption,
} from "../src/decisionStatus";

// Settings -> Preferences -> File recall check (backend decision_server.py).
const status = (over: Partial<DecisionModelStatus> = {}): DecisionModelStatus => ({
  state: "ready", device: "card", note: "", choice: "auto", recommended: "card", installed: true, ...over,
});

// Auto shows the recommended option selected; "off" means Embedder only.
assert.equal(shownOption(status()), "card");
assert.equal(shownOption(status({ recommended: "processor" })), "processor");
assert.equal(shownOption(status({ recommended: "off" })), "off");
assert.equal(shownOption(status({ choice: "processor" })), "processor");
assert.equal(shownOption(status({ choice: "off" })), "off");
assert.equal(recommendedOption(status({ recommended: "off" })), "off");

// Picking the recommended one goes back to auto; another one is saved as is.
assert.equal(choiceToSave("card", status()), "auto");
assert.equal(choiceToSave("processor", status()), "processor");
assert.equal(choiceToSave("off", status({ recommended: "off" })), "auto");
assert.equal(choiceToSave("card", status({ recommended: "off" })), "card");

// Only the recommended option carries the mark.
assert.equal(optionLabel("card", status()), "Decision model on the graphics card (recommended for this PC)");
assert.equal(optionLabel("processor", status()), "Decision model on the processor");
assert.equal(optionLabel("off", status({ recommended: "off" })), "Embedder only (recommended for this PC)");

// Polling runs only while it loads.
assert.equal(decisionSettled(status({ state: "loading" })), false);
assert.equal(decisionSettled(status()), true);
assert.equal(decisionSettled(status({ state: "failed" })), true);
assert.equal(decisionSettled(null), true);

// While paused with her model, Settings keeps asking slowly (it comes back
// by itself when she loads); loading asks often; anything else stops.
const paused = status({ state: "off", note: "paused while her model is unloaded" });
assert.equal(decisionPaused(paused), true);
assert.equal(decisionPaused(status({ state: "off", note: "" })), false);
assert.equal(decisionPaused(status({ state: "ready", note: "paused while her model is unloaded" })), false);
assert.equal(decisionPollMs(status({ state: "loading" })), DECISION_POLL_MS);
assert.equal(decisionPollMs(paused), DECISION_PAUSED_POLL_MS);
assert.ok(DECISION_PAUSED_POLL_MS > DECISION_POLL_MS);
assert.equal(decisionPollMs(status()), null);
assert.equal(decisionPollMs(status({ state: "off", note: "" })), null);
assert.equal(decisionPollMs(status({ state: "failed" })), null);
assert.equal(decisionPollMs(null), null);

// The status line: the state, then the note as a whole English line.
assert.deepEqual(decisionStatusLines(status({ state: "loading", device: "" })), ["Loading…"]);
assert.deepEqual(decisionStatusLines(status()), ["Ready (graphics card)"]);
assert.deepEqual(decisionStatusLines(status({
  device: "processor",
  note: "moved to the processor: 2.0 GB free on the graphics card, it needs about 2.9 GB",
})), ["Ready (processor)", "Moved to the processor: 2.0 GB free on the graphics card, it needs about 2.9 GB."]);
assert.deepEqual(decisionStatusLines(status({
  state: "loading", device: "processor", note: "moved to the processor: the graphics card start failed",
})), ["Loading…", "Moved to the processor: the graphics card start failed."]);
assert.deepEqual(decisionStatusLines(status({
  device: "processor", note: "moved to the processor: the graphics card build is missing",
})), ["Ready (processor)", "Moved to the processor: the graphics card build is missing."]);
assert.deepEqual(decisionStatusLines(status({ device: "processor", note: "moved to the processor: something new" })),
  ["Ready (processor)", "Moved to the processor: something new"]);
assert.deepEqual(decisionStatusLines(status({ state: "off", note: "paused while her model is unloaded" })),
  ["Paused while her model is unloaded."]);
assert.deepEqual(decisionStatusLines(status({ state: "off", device: "", note: "this PC has less than 16 GB of memory" })),
  ["Embedder only: this PC has less than 16 GB of memory."]);
assert.deepEqual(decisionStatusLines(status({ state: "off", device: "" })), ["Using the embedder only."]);
assert.deepEqual(decisionStatusLines(status({ state: "failed", note: "couldn't start: it did not load in 180 s" })),
  ["Couldn't start: it did not load in 180 s."]);
assert.deepEqual(decisionStatusLines(status({ state: "failed", note: "couldn't start: it stopped while loading (exit -1)" })),
  ["Couldn't start: it stopped while loading (exit -1)."]);
assert.deepEqual(decisionStatusLines(status({ state: "failed", note: "couldn't start: it did not answer its first question" })),
  ["Couldn't start: it did not answer its first question."]);
assert.deepEqual(decisionStatusLines(status({ state: "failed", note: "the processor build of llama-server is missing" })),
  ["Couldn't start: the processor build is missing."]);
assert.deepEqual(decisionStatusLines(status({ state: "failed", note: "couldn't start llama-server: access denied" })),
  ["Couldn't start: access denied"]);
assert.deepEqual(decisionStatusLines(status({ state: "failed", note: "could not start: boom" })),
  ["Couldn't start: boom"]);
assert.deepEqual(decisionStatusLines(status({ state: "failed", note: "the decision model stopped twice" })),
  ["Stopped after crashing twice."]);
assert.deepEqual(decisionStatusLines(status({ state: "not_installed", installed: false })), []);

// The backend's answer is checked; unknown values fall back safely.
assert.deepEqual(toDecisionModelStatus({
  state: "ready", device: "card", note: "", choice: "processor", recommended: "card", installed: true, log: "x",
}), status({ choice: "processor" }));
assert.deepEqual(toDecisionModelStatus({ state: "off", device: "gpu", choice: "max", recommended: "?" }),
  { state: "off", device: "", note: "", choice: "auto", recommended: "off", installed: false });
assert.throws(() => toDecisionModelStatus({ state: "weird" }));

// Opening Settings checks status only. A click starts one local download.
const originalFetch = globalThis.fetch;
try {
  const requests: RequestInit[] = [];
  const progress = { state: "downloading", percent: 31, supported: true };
  globalThis.fetch = async (url, init) => {
    assert.match(String(url), /\/decisionModel\/download$/);
    requests.push(init!);
    return Response.json(progress);
  };
  assert.deepEqual(await decisionDownload(false), progress);
  assert.equal(requests[0].method, undefined);
  assert.deepEqual(await decisionDownload(true), progress);
  assert.equal(requests[1].method, "POST");
  assert.deepEqual(JSON.parse(String(requests[1].body)), { action: "install" });
  progress.percent = 101;
  await assert.rejects(decisionDownload(false), /Invalid download status/);
} finally {
  globalThis.fetch = originalFetch;
}

console.log("decisionStatus.test.ts: ok");
