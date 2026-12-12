import { getMood, type MoodLevels } from "../api";
import type { Cue, CueId } from "./contract";
import type { AvatarDirector, AvatarSource } from "./director";
import { clamp } from "./emotionDims";

// TUNABLES
const TUNABLES = {
  minFetchIntervalMs: 60_000,
  scale: 100,
  minStrength: 0.15,
  expressionWeight: 0.55,
  breathWeight: 0.25,
};

export function moodCues(levels: MoodLevels): Cue[] {
  const candidates: [CueId<"emotion">, number][] = [
    ["irritated", levels.irritation], ["worried", levels.worry], ["playful", levels.playfulness],
    [levels.mood < 0 ? "sad" : "happy", Math.abs(levels.mood)],
  ];
  const [id, level] = candidates.reduce((best, candidate) => candidate[1] > best[1] ? candidate : best);
  const strength = clamp(level / TUNABLES.scale);
  if (strength < TUNABLES.minStrength) return [];
  const breath = clamp(Math.max(levels.worry, levels.irritation, levels.playfulness) / TUNABLES.scale);
  return [
    { group: "emotion", id, strength: strength * TUNABLES.expressionWeight },
    { group: "physiology", signals: { "breath speed": breath * TUNABLES.breathWeight } },
  ];
}

export class MoodSource {
  private source?: AvatarSource;
  private timer?: ReturnType<typeof setTimeout>;
  private request?: AbortController;
  private lastFetch = -Infinity;
  private pending = false;
  private sequence = 0;
  private levels?: MoodLevels;

  constructor(private readonly director: AvatarDirector) {}

  setScene(): void {
    this.source?.close();
    this.source = this.director.openSource("feelings", this.director.scene);
    if (this.levels) this.source.replace(++this.sequence, moodCues(this.levels));
  }

  refresh(): void {
    if (!this.source) this.setScene();
    this.pending = true;
    this.schedule();
  }

  close(): void {
    if (this.timer !== undefined) clearTimeout(this.timer);
    this.timer = undefined;
    this.request?.abort();
    this.request = undefined;
    this.pending = false;
    this.source?.close();
    this.source = undefined;
  }

  private schedule(): void {
    if (!this.pending || this.request || this.timer !== undefined) return;
    const wait = TUNABLES.minFetchIntervalMs + this.lastFetch - performance.now();
    if (wait > 0) {
      this.timer = setTimeout(() => {
        this.timer = undefined;
        this.schedule();
      }, wait);
      return;
    }
    this.pending = false;
    this.lastFetch = performance.now();
    const controller = new AbortController();
    this.request = controller;
    void getMood(controller.signal).then(({ levels }) => {
      if (controller.signal.aborted || !levels) return;
      // Mood is shared by chats. Publish through the current scene's handle.
      this.levels = levels;
      this.source?.replace(++this.sequence, moodCues(levels));
    }).catch(() => {
      // The next completed interaction can refresh the snapshot.
    }).finally(() => {
      if (this.request !== controller) return;
      this.request = undefined;
      this.schedule();
    });
  }
}
