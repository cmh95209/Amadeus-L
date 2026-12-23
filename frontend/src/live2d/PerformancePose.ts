import type { ResolvedState } from "../avatar/backend";
import type { Activity, EmotionDimensions, Gesture, Posture } from "../avatar/contract";
import { clamp } from "../avatar/emotionDims";

// Normalized controls. All angles, depths and anchors live in the mesh adapter.
const REST = {
  roll: 0, yaw: 0, pitch: 0, lean: 0, sway: 0, hair: 0,
  left: 0, right: 0, knit: 0, chin: 0,
};
export type PerformancePose = Readonly<typeof REST>;
export const postures = new Set<string>(["head tilt", "head turn", "turn away", "lean in", "lean back", "chin in hand"]);
export const gestures = new Set<string>(["nod", "shake", "tilt", "bow", "lean in", "turn away", "hand to chin"]);
export const activities = new Set<string>(["listening", "watching screen", "writing diary", "searching", "working"]);

export type MotionAccent = {
  activity?: Activity;
  gesture?: Gesture;
  posture?: Posture;
};

function follow(value: number, target: number, dt: number, seconds: number) {
  return value + (clamp(target, -1) - value) * -Math.expm1(-dt / seconds);
}

// On this rig the hand travels from chest to chin in just 3.5..4 of Param6's
// 0..10 span. Give that interval most of the travel time in both directions.
function armCurve(progress: number): number {
  if (progress < 0.36) return 0.345 * progress / 0.36;
  const t = clamp((progress - 0.36) / 0.64);
  return 0.345 + 0.055 * t * t * (3 - 2 * t);
}

/** A short gaze change leads the head. The shoulders and loose hair follow later. */
export class Performance {
  private readonly pose = { ...REST };
  private readonly output = { ...REST };
  private readonly controls = Object.keys(REST) as (keyof PerformancePose)[];
  private time = 0;
  private thoughtTime = 0;
  private armProgress = 0;
  private lastGesture?: Gesture;
  private gestureAge = 0;
  private speech = 0;
  private trailingRoll = 0;

  reset() {
    Object.assign(this.pose, REST);
    this.thoughtTime = this.armProgress = 0;
    this.time = this.speech = this.trailingRoll = this.gestureAge = 0;
    this.lastGesture = undefined;
  }

  sample(state: ResolvedState, dt: number, weight: number, x: number, y: number,
    dims: EmotionDimensions | undefined, level: number, pulse?: MotionAccent, impulse = 0): PerformancePose {
    const { channels, preferences, micro } = state;
    const p = this.pose;
    const strength = preferences.liveliness === "lively" ? 1 : 0.62;
    this.time += dt;
    const t = this.time;
    const speaking = channels.speech?.speaking === true;
    // Follow the energy envelope, never the raw viseme (which would chatter).
    this.speech = follow(this.speech, speaking ? level : 0, dt, 0.16);
    const energy = this.speech;
    const drift = 0.13 * Math.sin(t * 0.89) + 0.075 * Math.sin(t * 1.61);
    const breath = micro.breath - 0.5;
    const valence = dims?.valence ?? 0;
    const worry = Math.max(0, -valence);
    const tension = worry * ((dims?.confidence ?? 0.5) * 2 - 1);
    const surprise = Math.max(0, (dims?.energy ?? 0.35) - 0.35);
    const activity = pulse?.activity ?? channels.activity;
    const thought = activity?.id === "thinking";
    this.thoughtTime = thought && !speaking ? this.thoughtTime + dt : 0;
    const picture = activity?.id === "looking at your picture";
    const work = activity?.id === "writing diary" || activity?.id === "working" || activity?.id === "searching";
    const listening = activity?.id === "listening" || activity?.id === "watching screen";
    const focus = pulse?.activity ? impulse : 1;
    const pose = pulse?.posture ?? channels.posture;
    const posture = clamp(pose?.strength ?? 1) * (pulse?.posture ? impulse : 1);
    const gesture = pulse?.gesture ?? channels.gesture;
    // A held cue plays once. Replaying the same gesture as a new pulse is allowed.
    if (this.lastGesture !== gesture) {
      this.gestureAge = 0;
      this.lastGesture = gesture;
    }
    this.gestureAge += dt;
    const phase = clamp(this.gestureAge / 0.76);
    const arc = Math.sin(Math.PI * phase) ** 2 * clamp(gesture?.strength ?? 1);
    const nod = gesture?.id === "nod" ? arc * (0.55 - 0.55 * Math.cos(2 * Math.PI * phase)) : 0;
    const shake = gesture?.id === "shake" ? arc * Math.sin(4 * Math.PI * phase) : 0;
    const bow = gesture?.id === "bow" ? arc : 0;
    const tilt = (pose?.id === "head tilt" ? posture : 0) + (gesture?.id === "tilt" ? arc : 0);
    const turn = (pose?.id === "head turn" || pose?.id === "turn away" ? posture : 0)
      + (gesture?.id === "turn away" ? arc : 0);
    const lean = (pose?.id === "lean in" ? posture : pose?.id === "lean back" ? -posture : 0)
      + (gesture?.id === "lean in" ? arc : 0);
    // Let short responses finish without a half-raised hand.
    const longThought = this.thoughtTime > 1.2 && preferences.liveliness === "lively" && !pose;
    const handGesture = gesture?.id === "hand to chin" && phase < 0.56 && (gesture.strength ?? 1) > 0;
    const chin = longThought || handGesture || (pose?.id === "chin in hand" && posture > 0) ? 1 : 0;
    const curious = (thought ? 0.72 : listening ? -0.46 : picture ? 0.25 : 0) * focus;
    const down = (picture || work ? 0.58 : thought ? -0.16 : 0) * focus;
    const lift = 0.28 * valence + 0.85 * surprise - 0.6 * tension + 0.35 * energy;
    const arch = curious * 0.82 + tilt * 0.44 + 0.12 * x;
    p.left = follow(p.left, (lift + arch) * strength, dt, 0.095);
    p.right = follow(p.right, (lift - arch * 0.65) * strength, dt, 0.115);
    p.knit = follow(p.knit, (tension * 2.1 + (work ? 0.42 * focus : 0)) * strength, dt, 0.13);
    p.roll = follow(p.roll, (drift + curious + tilt + 0.23 * x - 0.24 * valence) * strength, dt, 0.17);
    p.yaw = follow(p.yaw, (x * 0.95 + (x < -0.2 ? -turn : turn) + shake * 1.45 + 0.4 * drift) * strength,
      dt, gesture?.id === "shake" ? 0.052 : 0.14);
    p.pitch = follow(p.pitch, (y * 0.86 + 0.46 * breath - down - nod - bow * 1.2 - worry * 0.35
      + (0.25 + 0.32 * Math.sin(t * 4.6)) * energy) * strength, dt, nod || bow ? 0.072 : 0.14);
    p.lean = follow(p.lean, (lean + bow + (listening || work ? 0.48 * focus : 0) + 0.26 * energy) * strength, dt, 0.24);
    p.sway = follow(p.sway, (1.42 * drift + x * 0.42 + 0.22 * tilt) * strength, dt, 0.32);
    this.trailingRoll = follow(this.trailingRoll, p.roll, dt, 0.24);
    p.hair = this.trailingRoll - p.roll;
    const travel = dt / (handGesture ? 0.36 : 0.48);
    this.armProgress += clamp(chin - this.armProgress, -travel, travel);
    // Apply the crossfade after the follow filters so the last frame before
    // a touch clip or Off lands exactly on the authored motion.
    for (const key of this.controls) this.output[key] = p[key] * weight;
    this.output.chin = armCurve(this.armProgress * weight);
    return this.output;
  }
}
