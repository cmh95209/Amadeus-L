import assert from "node:assert/strict";
import { SystemPanel } from "../src/components/SystemPanel";
import type { SystemStatusHook } from "../src/useSystemStatus";
import type { UpdatesHook } from "../src/useUpdates";
import type { Services } from "../src/api";
import type { RestartStatus, SystemStatus } from "../src/api";
import { deriveFooter } from "../src/greetingFlow";
import { modelRoles, type ModelRoles, describePart, formatElapsed, partStates, restartFinished } from "../src/systemStatus";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QuitPanel, stillOpenMessage } from "../src/components/QuitPanel";

// Settings -> System (2026-11-01): plain words for each part's state.
assert.deepEqual(describePart("ready"), { label: "Running", tone: "ok" });
assert.deepEqual(describePart("starting"), { label: "Starting...", tone: "busy" });
assert.deepEqual(describePart("unreachable"), { label: "Restarting...", tone: "busy" });
assert.deepEqual(describePart("failed"), { label: "Did not come back", tone: "bad" });
assert.deepEqual(describePart("off"), { label: "Not installed", tone: "quiet" });
assert.deepEqual(describePart("offline"), { label: "Offline", tone: "bad" });

const restart = (state: RestartStatus["state"], started = 1000): RestartStatus => ({
  state, started, finished: null, message: "",
  parts: { brain: "ready", voice: "starting", memory: "starting" },
});
const status = (r: RestartStatus | null): SystemStatus => ({
  launcher: true, parts: { brain: "ready", voice: "ready", memory: "offline" }, restart: r,
});

// Normal times: the live port checks.
assert.deepEqual(partStates(status(null), false, false),
  { brain: "ready", voice: "ready", memory: "offline" });
// During a restart: the launcher's status wins.
assert.deepEqual(partStates(status(restart("running")), true, false),
  { brain: "ready", voice: "starting", memory: "starting" });
// Her brain is down on purpose: "Restarting", the rest keep their last state.
assert.deepEqual(partStates(status(restart("requested")), true, true),
  { brain: "unreachable", voice: "starting", memory: "starting" });
// Down without a restart: offline.
assert.equal(partStates(status(null), false, true).brain, "offline");
assert.equal(partStates(null, false, true).voice, "offline");

// Reload only when THIS page's restart is over.
assert.equal(restartFinished(1000, restart("done")), true);
assert.equal(restartFinished(1000, restart("partial")), true);
assert.equal(restartFinished(1000, restart("running")), false);
assert.equal(restartFinished(1000, restart("done", 2000)), false);
assert.equal(restartFinished(null, restart("done")), false);
assert.equal(restartFinished(1000, null), false);

assert.equal(formatElapsed(0), "0:00");
assert.equal(formatElapsed(65_400), "1:05");

// The footer says she is restarting, not "backend not running".
const footer = deriveFooter({
  status: "Online", backendDown: true, missingKey: false, conn: null,
  notListedForMs: null, greetPhase: "done", restarting: true,
});
assert.equal(footer.text, "Amadeus is restarting...");
assert.equal(footer.pulse, true);
assert.equal(deriveFooter({
  status: "Online", backendDown: true, missingKey: false, conn: null,
  notListedForMs: null, greetPhase: "done",
}).text, "Backend not running. Restart the app.");

// Settings -> Quit (2026-11-06): the phone only closes the app; the PC also
// offers a full shutdown; a page the browser won't close says what to do.
const phoneQuit = renderToStaticMarkup(createElement(QuitPanel, { onCancel: () => undefined, local: false }));
assert.ok(phoneQuit.includes("keeps running on your PC") && phoneQuit.includes(">Quit<"));
assert.ok(!phoneQuit.includes("Shut down Amadeus"));
const pcQuit = renderToStaticMarkup(createElement(QuitPanel, { onCancel: () => undefined, local: true }));
assert.ok(pcQuit.includes("Close this window") && pcQuit.includes("Shut down Amadeus"));
assert.match(stillOpenMessage(false, false), /Swipe it away/);
assert.match(stillOpenMessage(true, false), /Close the tab yourself/);
assert.match(stillOpenMessage(true, true), /shut down/);

console.log("systemStatus.test.ts: ok");

// Status stays simple. An available model can fall back on an individual check.
const services: Services = {
  control: true, decision: { state: "ready", device: "card", check: "fallback" },
  builtin: "unloaded", inUse: false, memoryInstalled: true,
};
function panelHtml(memory: "ready" | "disabled" = "ready", models: ModelRoles | null = null) {
  return renderToStaticMarkup(createElement(SystemPanel, {
    sys: { models, status: { launcher: true, parts: { brain: "ready", memory, voice: "ready" },
      services, restart: null } } as SystemStatusHook,
    updates: {} as UpdatesHook,
  }));
}
const degraded = panelHtml();
assert.match(degraded, /Using basic file recall/);
assert.match(degraded, /tone-warning/);
assert.doesNotMatch(degraded, /Start automatically|Successful checks|<select|checkbox|<details/);
assert.equal(degraded.match(/>Unload</g)?.length, 3);
services.decision.check = "ok";
assert.doesNotMatch(panelHtml(), /Using basic file recall/);
assert.match(panelHtml(), /GPU/);
services.inUse = true;
assert.match(panelHtml(), />Load</);
assert.match(panelHtml("disabled"), /Semantic search is off/);
services.control = false;
assert.doesNotMatch(panelHtml(), />Unload</);

const cloud = { mode: "custom" as const, model_label: "Local Q8" };
const listing = { active: "vertex", providers: [
  { id: "vertex", label: "Google Vertex AI (JSON key)", kind: "vertex" as const, url: "", has_key: true },
  { id: "ollama", label: "Ollama", kind: "local" as const, url: "http://localhost:11434/v1", has_key: false },
] };
const other = { mode: "provider_model" as const, model: "fast-model", server_url: "" };
const separate = modelRoles(cloud, listing, "chat-model", other);
const cloudPanel = panelHtml("ready", separate);
assert.match(cloudPanel, /Amadeus backend/);
assert.doesNotMatch(cloudPanel, /Her brain|JSON key|localhost/);
assert.match(cloudPanel, /Main model.*Google Vertex AI.*chat-model.*Helper model.*Google Vertex AI.*fast-model/);
const custom = modelRoles(cloud, listing, "chat-model", { ...other, mode: "custom_server",
  server_url: "https://private.invalid/v1" });
assert.match(panelHtml("ready", custom), /Different server/);
assert.doesNotMatch(panelHtml("ready", custom), /private.invalid/);
assert.equal(modelRoles(cloud, listing, "chat-model", { ...other, mode: "custom_server",
  server_url: "http://localhost:11434/v1/" }).helper?.provider, "Ollama");
assert.equal(modelRoles({ ...cloud, mode: "chatgpt" }, listing, "gpt", other).helper?.provider, "ChatGPT");
services.control = true;
services.builtin = "loaded";
const built = modelRoles({ ...cloud, mode: "builtin" }, listing, "old-model", other);
const localPanel = panelHtml("ready", built);
assert.match(localPanel, /Same as main/);
assert.doesNotMatch(localPanel, /old-model|fast-model/);
assert.equal(localPanel.match(/>Unload</g)?.length, 4);
const mixed = panelHtml("ready", modelRoles(cloud, listing, "chat-model", { ...other, mode: "builtin" }));
assert.match(mixed, /Helper model.*llama\.cpp.*Local Q8/);
assert.equal(mixed.match(/>Unload</g)?.length, 4);
