// Settings -> Preferences -> File recall check (backend decision_server.py):
// which choice the row shows, what a pick saves, and the status line in
// plain words. The backend's note is English; the known notes become whole
// English lines that the language files translate (i18n.ts), anything else
// is shown as it is.
import type { DecisionChoice, DecisionModelStatus } from "./api";

// --- TUNABLES -------------------------------------------------------------
export const DECISION_POLL_MS = 3000;   // status checks while it loads
export const DECISION_PAUSED_POLL_MS = 10000;   // slower checks while it is paused with her model
// ---------------------------------------------------------------------------

export type DecisionOption = "card" | "processor" | "off";

export const DECISION_OPTIONS: { value: DecisionOption; label: string }[] = [
  { value: "card", label: "Decision model on the graphics card" },
  { value: "processor", label: "Decision model on the processor" },
  { value: "off", label: "Embedder only" },
];

/** What "auto" means on this PC, as one of the three options. */
export function recommendedOption(status: DecisionModelStatus): DecisionOption {
  return status.recommended === "card" || status.recommended === "processor" ? status.recommended : "off";
}

/** The option the row shows: auto shows the recommended one. */
export function shownOption(status: DecisionModelStatus): DecisionOption {
  return status.choice === "auto" ? recommendedOption(status) : status.choice;
}

/** What a pick saves: the recommended one goes back to auto, so the PC's
 *  own rule keeps deciding. */
export function choiceToSave(option: DecisionOption, status: DecisionModelStatus): DecisionChoice {
  return option === recommendedOption(status) ? "auto" : option;
}

export function optionLabel(option: DecisionOption, status: DecisionModelStatus): string {
  const label = DECISION_OPTIONS.find((o) => o.value === option)?.label ?? option;
  return option === recommendedOption(status) ? `${label} (recommended for this PC)` : label;
}

/** Polling stops once it is no longer loading. */
export function decisionSettled(status: DecisionModelStatus | null): boolean {
  return !status || status.state !== "loading";
}

// The backend's own words (regexes: these are never shown as they are).
const PAUSED_NOTE = /^paused while her model is unloaded$/i;

/** Paused with her model: it starts again by itself when she loads. */
export function decisionPaused(status: DecisionModelStatus | null): boolean {
  return !!status && status.state === "off" && PAUSED_NOTE.test(status.note.trim());
}

/** How often Settings asks again (ms), or null for not at all: often while
 *  it loads, slowly while it is paused (so "Paused" does not stay on screen
 *  after her model loads again). */
export function decisionPollMs(status: DecisionModelStatus | null): number | null {
  if (!decisionSettled(status)) return DECISION_POLL_MS;
  if (decisionPaused(status)) return DECISION_PAUSED_POLL_MS;
  return null;
}
const CRASHED_NOTE = /^the decision model stopped twice$/i;

function movedLine(note: string): string {
  const reason = note.replace(/^moved to the processor:\s*/i, "").trim();
  const room = reason.match(/^(\d+(?:\.\d+)?) GB free on the graphics card, it needs about (\d+(?:\.\d+)?) GB$/);
  if (room) return `Moved to the processor: ${room[1]} GB free on the graphics card, it needs about ${room[2]} GB.`;
  if (reason === "the graphics card start failed") return "Moved to the processor: the graphics card start failed.";
  if (reason === "the graphics card build is missing") return "Moved to the processor: the graphics card build is missing.";
  return `Moved to the processor: ${reason}`;
}

function failedLine(note: string): string {
  if (CRASHED_NOTE.test(note)) return "Stopped after crashing twice.";
  if (note === "the processor build of llama-server is missing") return "Couldn't start: the processor build is missing.";
  const reason = note.replace(/^(?:couldn't|could not) start(?: llama-server)?:\s*/i, "").trim();
  let m = reason.match(/^it stopped while loading \(exit (-?\d+)\)$/);
  if (m) return `Couldn't start: it stopped while loading (exit ${m[1]}).`;
  m = reason.match(/^it did not load in (\d+) s$/);
  if (m) return `Couldn't start: it did not load in ${m[1]} s.`;
  if (reason === "it did not answer its first question") return "Couldn't start: it did not answer its first question.";
  return reason ? `Couldn't start: ${reason}` : "Couldn't start.";
}

/** The note as its own line (a move to the processor, or anything else
 *  the backend says), or "" when there is none. */
function noteLine(note: string): string {
  if (!note) return "";
  if (/^moved to the processor:/i.test(note)) return movedLine(note);
  return note;
}

/** The status line(s) under the row: the state first, then the note. */
export function decisionStatusLines(status: DecisionModelStatus): string[] {
  // (if, not switch: the language-file script skips text in case lines)
  const note = status.note.trim();
  const state = status.state;
  if (state === "loading") return ["Loading…", noteLine(note)].filter(Boolean);
  if (state === "ready") {
    return [status.device === "card" ? "Ready (graphics card)" : "Ready (processor)", noteLine(note)]
      .filter(Boolean);
  }
  if (state === "failed") return [failedLine(note)];
  if (state !== "off") return [];
  if (PAUSED_NOTE.test(note)) return ["Paused while her model is unloaded."];
  const ram = note.match(/^this PC has less than (\d+) GB of memory$/);
  if (ram) return [`Embedder only: this PC has less than ${ram[1]} GB of memory.`];
  return ["Using the embedder only.", noteLine(note)].filter(Boolean);
}
