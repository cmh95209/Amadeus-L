import type { PulseResult } from "../avatar/backend";

export const performances = {
  Listening: "I'm listening",
  Really: "Really?",
  Enough: "Enough.",
  There: "There you are",
  You: "I meant you",
  BothDays: "Cute both days?",
  Blinked: "You blinked!",
  SecondTake: "Second Take · 14 s",
} as const;
export type Performance = keyof typeof performances;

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
