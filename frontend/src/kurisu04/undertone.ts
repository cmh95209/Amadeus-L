import type { PulseResult, ResolvedCue } from "../avatar/backend";

export const performances = {
  Listening: "I’m listening",
  Really: "Really?",
  Enough: "Enough.",
  There: "There you are",
  You: "I meant you",
  BothDays: "Cute both days?",
  Blinked: "You blinked!",
  SecondTake: "Second Take · 14 s",
} as const;
export type Performance = keyof typeof performances;

export function reaction08(cue: ResolvedCue): Performance | undefined {
  if (cue.group === "activity") {
    if (cue.id === "listening") return "Listening";
    if (cue.id === "greeting") return "There";
  }
  if (cue.group === "emotion") {
    switch (cue.id) {
      case "skeptical": case "confused": return "Really";
      case "exasperated": case "irritated": return "Enough";
      case "bashful": return "BothDays";
      case "mischievous": return "Blinked";
      case "touched": return "You";
    }
  }
  if (cue.group === "reaction") {
    if (cue.id === "double blink") return "Blinked";
    if (cue.id === "greeting") return "There";
  }
  return undefined;
}

// Settings previews are local. They never send a message or enter the chat queue.
type Preview = (clip: Performance) => PulseResult;
let active: Preview | undefined;
export function attachPreview(play: Preview) {
  active = play;
  return () => { if (active === play) active = undefined; };
}
export function preview(clip: Performance): PulseResult {
  return active?.(clip) ?? "not-ready";
}
