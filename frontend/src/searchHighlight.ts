// Pure Unicode-safe keyword highlight splitter for chat bubbles and snippets.
// Works across English, Japanese, Chinese, Malay, Tamil, Hindi without space assumptions.

export type HighlightRun = { text: string; hit: boolean };

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Split `text` into alternating plain and matched runs for case-insensitive highlighting. */
export function splitHighlightRuns(text: string, query: string): HighlightRun[] {
  const needle = (query || "").trim();
  if (!text || !needle) return text ? [{ text, hit: false }] : [];
  let regex: RegExp;
  try {
    regex = new RegExp(`(${escapeRegExp(needle)})`, "giu");
  } catch {
    return [{ text, hit: false }];
  }
  const parts = text.split(regex);
  if (parts.length <= 1) return [{ text, hit: false }];
  const runs: HighlightRun[] = [];
  for (let i = 0; i < parts.length; i += 1) {
    const part = parts[i];
    if (!part) continue;
    runs.push({ text: part, hit: i % 2 === 1 });
  }
  return runs;
}
