import type { Liveliness } from "./contract";

// TUNABLES
export const PART_TUNABLES = {
  // A new part, and with it a new reaction, after about this many seconds of speech.
  every: { subtle: 6, lively: 4 } as Record<Exclude<Liveliness, "off">, number>,
  most: 24,                // a very long line gets longer parts instead of more
  secondsPerSign: 0.16,    // kana, Chinese characters, Hangul and digits
  secondsPerLetter: 0.065, // everything else
};

/** A few sentences of her line. `at` = where they start, as a share of the whole line. */
export type LinePart = { text: string; at: number };

const SIGN = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}\p{N}]/u;
const LETTER = /[\p{L}\p{M}]/u;   // with the vowel signs of Hindi, Thai and others

/** About how long she speaks it. Only the proportions matter once her voice plays. */
function seconds(text: string): number {
  let sum = 0;
  for (const c of text) {
    if (SIGN.test(c)) sum += PART_TUNABLES.secondsPerSign;
    else if (LETTER.test(c)) sum += PART_TUNABLES.secondsPerLetter;
  }
  return sum;
}

function sentences(text: string): string[] {
  if (typeof Intl === "undefined" || !("Segmenter" in Intl)) return text.split(/(?<=[.!?\u3002\uff01\uff1f\u0964\n])/u);
  return [...new Intl.Segmenter(undefined, { granularity: "sentence" }).segment(text)].map((part) => part.segment);
}

/** Cuts her line between sentences, in any language. */
export function splitLine(text: string, liveliness: Exclude<Liveliness, "off">): LinePart[] {
  const total = seconds(text);
  const every = Math.max(PART_TUNABLES.every[liveliness], total / PART_TUNABLES.most);
  const parts: { text: string; from: number }[] = [{ text: "", from: 0 }];
  let said = 0;
  for (const sentence of sentences(text)) {
    // Not for a short rest: that belongs to the part before it.
    if (said - parts.at(-1)!.from >= every && total - said >= every / 2) parts.push({ text: "", from: said });
    parts.at(-1)!.text += sentence;
    said += seconds(sentence);
  }
  return parts.map((part) => ({ text: part.text.trim(), at: total ? part.from / total : 0 }));
}
