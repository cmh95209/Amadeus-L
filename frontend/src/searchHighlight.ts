// Pure Unicode-safe keyword highlight splitter for chat bubbles and snippets.
// Works across English, Japanese, Chinese, Malay, Tamil, Hindi without space assumptions.
import { foldSearchCharacter } from "./searchCaseFold";

export type HighlightRun = { text: string; hit: boolean };

/** Split `text` into alternating plain and matched runs for case-insensitive highlighting. */
export function splitHighlightRuns(text: string, query: string): HighlightRun[] {
  const needle = Array.from((query || "").trim(), foldSearchCharacter).join("");
  if (!text || !needle) return text ? [{ text, hit: false }] : [];

  // A folded character can occupy several code units (e.g. ß becomes ss).
  // Keep each unit's original offset so the rendered runs retain the source text.
  let folded = "";
  let sourceOffset = 0;
  const offsets: number[] = [];
  for (const character of text) {
    const part = foldSearchCharacter(character);
    folded += part;
    for (let unit = 0; unit < part.length; unit++) offsets.push(sourceOffset);
    sourceOffset += character.length;
  }

  const runs: HighlightRun[] = [];
  let cursor = 0;
  for (let match = folded.indexOf(needle); match !== -1; match = folded.indexOf(needle, match + needle.length)) {
    const start = offsets[match];
    const last = offsets[match + needle.length - 1];
    const end = last + (text.codePointAt(last)! > 0xffff ? 2 : 1);
    if (start < cursor) {
      runs[runs.length - 1].text += text.slice(cursor, end);
    } else {
      if (cursor < start) runs.push({ text: text.slice(cursor, start), hit: false });
      runs.push({ text: text.slice(start, end), hit: true });
    }
    cursor = end;
  }
  if (cursor < text.length) runs.push({ text: text.slice(cursor), hit: false });
  return runs;
}
