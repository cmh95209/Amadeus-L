// The model's reasoning under her reply (2026-12-17, backend thoughts.py).
// Her own passing thoughts are innerThought.ts.
//
// The server sends what the model thought while writing the reply, when it
// sent any: the FULL raw thinking (built-in model, local servers, open
// models) or a SUMMARY (Google, some OpenRouter models). When only the fact
// that she thought came back (Vertex's OpenAI-style route), there is no text
// - just the seconds and thinking-token count.

export type Thoughts = {
  /** What she was thinking; null when the server sent no text. */
  text: string | null;
  /** "summary" = written by the provider from the hidden thinking. */
  kind: "full" | "summary" | null;
  /** Seconds her reply's model calls took (thinking + writing). */
  seconds: number | null;
  tokens: number | null;
  /** She ran with Reasoning on but no thinking was reported (MH 2026-12-18). */
  none?: true;
};

/** The server's field, checked; undefined when there is nothing to show. */
export function normalizeThoughts(raw: unknown): Thoughts | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const value = raw as Record<string, unknown>;
  const text = typeof value.text === "string" && value.text.trim()
    ? value.text : null;   // shown whole: the model's own token limit bounds it
  const kind = value.kind === "summary" ? "summary" : text ? "full" : null;
  const seconds = typeof value.seconds === "number" && Number.isFinite(value.seconds) && value.seconds > 0
    ? value.seconds : null;
  const tokens = typeof value.tokens === "number" && Number.isInteger(value.tokens) && value.tokens > 0
    ? value.tokens : null;
  if (!text && !tokens) {
    return value.none === true ? { text: null, kind: null, seconds: null, tokens: null, none: true } : undefined;
  }
  return { text, kind: text ? kind : null, seconds, tokens };
}

/** The panel's lines: a line that is only `**Heading**` becomes a heading. */
export type ThoughtLine = { heading: boolean; text: string };

export function thoughtLines(text: string): ThoughtLine[] {
  return text.split(/\r?\n/).map((line) => {
    // One bold span alone on the line (not "**a** and **b**").
    const heading = /^\s*\*\*((?:(?!\*\*).)+)\*\*\s*$/.exec(line);
    return heading ? { heading: true, text: heading[1].trim() } : { heading: false, text: line };
  });
}

/** Her message ran with Reasoning on, but the model reported no thinking. */
export const NO_THINKING_LABEL = "replied instantly (no thinking reported)";

/** "She thought it over · 12 s" (or without seconds when unknown). */
export function thoughtItOverLabel(seconds: number | null): string {
  return seconds ? `She thought it over · ${Math.max(1, Math.round(seconds))} s` : "She thought it over";
}

/** The translation's line when only the fact that it was thought out came back. */
export function translationThoughtLabel(seconds: number | null): string {
  return seconds
    ? `Thought about the translation · ${Math.max(1, Math.round(seconds))} s`
    : "Thought about the translation";
}
