import type { Liveliness } from "../avatar/contract";
import type { CubismModel } from "@framework/model/cubismmodel";
import type { Clip, Edition } from "./clips";

// TUNABLES
export const TALK_TUNABLES = {
  firstSeconds: 0.4,          // the first gesture, when no reaction opens the line
  newLineSeconds: 2,          // a shorter silence is a pause in the same line
  // The pause between two gestures. Off never gestures.
  pause: { subtle: [0.3, 1], lively: [0.1, 0.4] } as Record<Exclude<Liveliness, "off">, readonly [number, number]>,
  size: { subtle: 1, lively: 1.25 } as Record<Exclude<Liveliness, "off">, number>,
  head: 1.4,                  // both on top of a gesture's own size
  body: 2,
  limit: 0.85,                // share of the model's range. Large movements ease into it
  easeSeconds: 0.2,           // how fast the size and the muted expression come and go
  sway: 2,                    // her own sway grows this much while she speaks
};

type Gesture = readonly [group: string, index: number, seconds: number, size: number];
// TUNABLES
// `size` makes the movement of a clip larger. Only its body moves her: the expression
// inside a clip is muted, because her face belongs to the feeling and her lips to the voice.
const BOTH: readonly Gesture[] = [
  ["nod", 0, 1.04, 1.5], ["nod", 1, 1.04, 1.7], ["tilt", 0, 1.44, 1.5], ["tilt", 1, 1.44, 1.5],
  ["hello", 0, 1.5, 1.4], ["giggle", 0, 1.9, 1.4], ["Brighten", 0, 4.24, 1.1],
  ["Posture", 1, 6.1, 2.2], ["Posture", 2, 5.27, 2.2], ["Posture", 3, 6.94, 2.2],
  ["UpHere", 0, 6.29, 1.4], ["OnePhoto", 0, 7.02, 1.1], ["InThePicture", 0, 9.15, 1.2],
];
const UNDERTONE: readonly Gesture[] = [
  ["You", 0, 3.47, 1.6], ["There", 0, 3.89, 1.5], ["Listening", 0, 3.46, 1.8],
  ["Really", 0, 3.33, 1.6], ["Blinked", 0, 5.06, 1.5], ["BothDays", 0, 5.66, 1.5],
];
export const gesturesFor = (edition: Edition): readonly Gesture[] => edition === "08" ? [...BOTH, ...UNDERTONE] : BOTH;

const FACE = /^Param(Mouth|Eye|Brow|Smirk|Cheek|Blush|Shine|Iris|Focus|Round|Tongue|Silence|LipPose|[AIUEO]$)/;
const HEAD = /^ParamAngle/;
const BODY = /^Param(BodyAngle|Shoulder|Hunch|Weight|Reach|Wrist|Curl|Knee|Heel)/;
type Rig = Pick<CubismModel, "getParameterValueByIndex" | "setParameterValueByIndex" | "getParameterDefaultValue" | "getParameterMaximumValue">;

/** Decides when she gestures while she speaks, and with which clip. */
export class TalkGestures {
  private wait = TALK_TUNABLES.firstSeconds;
  private silence = Infinity;
  private last = -1;
  /** A gesture may still be running. It ends with her voice. */
  private moving = false;
  private size = 1;
  private share = 0;
  gestures = gesturesFor("08");

  constructor(private readonly random: () => number = Math.random) {}

  /**
   * One frame. `free` = no touch or reaction is moving her. `play` starts a clip.
   * `settle` lets a running gesture fade out.
   */
  update(dt: number, speaking: boolean, free: boolean, level: Liveliness,
    play: (clip: Clip) => boolean, settle: () => void): void {
    if (!speaking || level === "off") {
      this.silence += dt;
      if (this.moving) {
        settle();
        // A pause in her voice cut it short: the next one does not wait for its full length.
        this.wait = Math.min(this.wait, TALK_TUNABLES.firstSeconds);
      }
      this.moving = false;
      return;
    }
    if (this.silence > TALK_TUNABLES.newLineSeconds) this.wait = TALK_TUNABLES.firstSeconds;
    this.silence = 0;
    if (!free) {
      // A touch or reaction took over. Carry on soon after it.
      if (this.moving) settle();
      this.moving = false;
      this.wait = Math.min(this.wait, TALK_TUNABLES.pause[level][0]);
      return;
    }
    if ((this.wait -= dt) > 0) return;
    // Any clip but the last one.
    const { gestures } = this, count = gestures.length;
    const pick = this.last < 0 ? Math.floor(this.random() * count)
      : (this.last + 1 + Math.floor(this.random() * (count - 1))) % count;
    const [group, index, seconds, size] = gestures[pick];
    const started = play([group, index]);
    if (started) {
      this.last = pick;
      this.size = size * TALK_TUNABLES.size[level];
      this.moving = true;
    }
    this.wait = (started ? seconds : 0) + this.pause(level);
  }

  /** After the clip and before her face: larger movement, none of the clip's expression. */
  shape(model: Rig, indices: ReadonlyMap<string, number>, dt: number): void {
    const step = dt / TALK_TUNABLES.easeSeconds;
    this.share = Math.max(0, Math.min(1, this.share + (this.moving ? step : -step)));
    if (!this.share) return;
    for (const [id, i] of indices) {
      if (FACE.test(id)) model.setParameterValueByIndex(i, model.getParameterDefaultValue(i), this.share);
      const part = HEAD.test(id) ? TALK_TUNABLES.head : BODY.test(id) ? TALK_TUNABLES.body : 0;
      if (!part) continue;
      // These rest at zero, with the same range to both sides.
      const limit = model.getParameterMaximumValue(i) * TALK_TUNABLES.limit;
      const large = limit * Math.tanh(model.getParameterValueByIndex(i) * this.size * part / limit);
      model.setParameterValueByIndex(i, large, this.share);
    }
  }

  private pause(level: Exclude<Liveliness, "off">) {
    const [least, most] = TALK_TUNABLES.pause[level];
    return least + this.random() * (most - least);
  }

  reset(): void {
    this.wait = TALK_TUNABLES.firstSeconds;
    this.silence = Infinity;
    this.last = -1;
    this.moving = false;
    this.share = 0;
  }
}
