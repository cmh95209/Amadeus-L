import type { Touch } from "../avatar/contract";

// Offsets from whatever pose the model is performing. Author in the
// character's left-hand frame, then reflect the lateral channels for right.
type Pose = Partial<Record<
  "AngleX" | "AngleY" | "AngleZ" | "BodyAngleX" | "BodyAngleY" | "BodyAngleZ" |
  "EyeBallX" | "EyeBallY" | "EyeLOpen" | "EyeROpen" | "EyeLSmile" | "EyeRSmile" |
  "BrowLY" | "BrowRY" | "MouthForm" | "Cheek" | "Hunch" | "Weight" | "Breath" |
  "ShoulderL" | "ShoulderR" | "ReachL" | "ReachR" | "WristL" | "WristR" |
  "CurlL" | "CurlR" | "KneeL" | "KneeR" | "HeelL" | "HeelR" |
  "HairTip" | "HairSide" | "HairFront" | "HairBack" | "Breeze" | "Tie" | "HollySwing", number>>;

type Profile = { rest: Pose; accent: Pose; tap: number; releaseScale?: number };
function pose(rest: Pose, accent: Pose, tap = 0.35): Profile { return { rest, accent, tap }; }

// EyeOpen offsets describe fractions of closure. They multiply the existing
// lids so a blink or deliberate eye closure always wins.
const pat = pose(
  { AngleY: -11, AngleZ: 3, BodyAngleY: -2.1, EyeBallY: 0.17, EyeLOpen: 0.13, EyeROpen: 0.13,
    EyeLSmile: 0.32, EyeRSmile: 0.32, MouthForm: 0.73, ShoulderL: -0.24, ShoulderR: -0.24 },
  { AngleY: -6, EyeLOpen: 0.81, EyeROpen: 0.81, HairFront: 0.35 }, 0.53);
const hair = pose(
  { AngleX: 9, AngleZ: -5, EyeBallX: 0.55, EyeBallY: 0.38, BrowLY: 0.24,
    HairSide: -0.48, HairTip: -0.48, HairFront: -0.42, HairBack: -0.25 },
  { HairTip: -0.31, HairSide: -0.33, Breeze: -0.32, EyeLOpen: 0.29, EyeROpen: 0.17 }, 0.46);
const forehead = pose(
  { AngleY: 9, BodyAngleY: 4, EyeBallY: 0.55, BrowLY: 0.26, BrowRY: 0.26, MouthForm: -0.1 },
  { AngleY: 6, EyeLOpen: 1, EyeROpen: 1, ShoulderL: 0.28, ShoulderR: 0.28 }, 0.35);
const cheek = pose(
  { AngleX: -10, AngleZ: 8, BodyAngleX: -2.6, EyeBallX: 0.61, EyeBallY: -0.1, EyeLOpen: 0.38,
    EyeROpen: 0.06, BrowLY: -0.22, BrowRY: 0.19, ShoulderL: 0.22 },
  { AngleX: -7, AngleZ: 4, EyeLOpen: 0.63, EyeROpen: 0.28, HairTip: 0.34 }, 0.32);
// A pointer press arrives as "hold", a keyboard or menu poke as "poke".
// Preserve the quick recoil, then linger before easing back to the current pose.
const cheekPoke: Profile = { ...cheek, tap: 1.1, releaseScale: 1.6 };
const cup = pose(
  { AngleZ: -8, AngleX: 5, EyeBallX: 0.22, MouthForm: 0.54, EyeLOpen: 0.3, EyeROpen: 0.21 },
  { EyeLOpen: 0.36, EyeROpen: 0.29, HairSide: 0.34 }, 0.5);
const shoulder = pose(
  { AngleX: 18, AngleY: -9, AngleZ: -5, EyeBallX: 0.68, EyeBallY: -0.48, BodyAngleX: 4,
    ShoulderL: 0.47, ShoulderR: -0.18, BrowLY: 0.36 },
  { ShoulderL: 0.46, EyeLOpen: 0.22, AngleZ: -3 }, 0.49);
const arm = pose(
  { AngleX: 11, AngleY: -11, EyeBallX: 0.52, EyeBallY: -0.6, BodyAngleX: -2,
    ShoulderL: 0.36, ReachL: -0.69, WristL: -0.4, CurlL: 0.24, Weight: -0.17 },
  { ReachL: -0.26, ShoulderL: 0.35, AngleZ: 4, EyeLOpen: 0.25 }, 0.39);
const hand = pose(
  { AngleX: 13, AngleY: -19, AngleZ: -5, EyeBallX: 0.52, EyeBallY: -0.9, BrowLY: 0.15,
    BodyAngleY: -2, ReachL: 0.44, CurlL: 0.92, WristL: -0.65, ShoulderL: -0.14 },
  { CurlL: 0.07, WristL: -0.22, ShoulderL: 0.38, ReachL: 0.33 }, 0.55);
const palm = pose(
  { AngleX: 9, EyeBallX: 0.42, EyeBallY: -0.31, MouthForm: 0.68, ShoulderL: 0.56,
    ReachL: 0.85, WristL: 0.75, CurlL: -0.77 },
  { BodyAngleY: 3, BrowLY: 0.48, AngleZ: -6 }, 0.31);
const fist = pose(
  { AngleX: 7, AngleY: -8, EyeBallX: 0.35, EyeBallY: -0.48, MouthForm: 0.41,
    ShoulderL: 0.46, ReachL: 0.77, CurlL: 0.96, WristL: -0.26 },
  { AngleY: -6, BodyAngleY: -3, ShoulderL: 0.38 }, 0.35);
const back = pose(
  { AngleX: 21, AngleY: 4, BodyAngleX: 6.2, BodyAngleY: 4, AngleZ: 3, EyeBallX: 0.75,
    ShoulderL: -0.3, ShoulderR: 0.24, Weight: 0.22, BrowLY: 0.27 },
  { ShoulderL: 0.67, ShoulderR: 0.36, EyeLOpen: 0.52, EyeROpen: 0.52 }, 0.58);
const leg = pose(
  { Weight: -0.59, KneeL: 0.71, HeelL: 0.84, BodyAngleZ: -3, AngleY: -12, AngleX: 7,
    EyeBallY: -0.71, EyeBallX: 0.32, ReachR: 0.42 },
  { KneeL: 0.22, AngleZ: -5, BrowLY: 0.32 }, 0.65);
const nose = pose(
  { AngleY: 5, EyeBallY: -0.12, BrowLY: 0.3, BrowRY: 0.3, EyeLOpen: 0.18, EyeROpen: 0.18 },
  { EyeLOpen: 1, EyeROpen: 1, AngleY: 9, BodyAngleY: 4 }, 0.26);
const tie = pose(
  { AngleY: -14, EyeBallY: -0.72, Hunch: 0.24, BrowLY: -0.18, BrowRY: -0.18, Tie: 0.49 },
  { BodyAngleY: -3, ShoulderL: 0.35, ShoulderR: 0.35, Tie: 0.32 });
const side = pose(
  { Weight: -0.47, AngleZ: 6, AngleX: 11, BodyAngleZ: -4, EyeBallX: 0.51,
    EyeBallY: -0.54, ShoulderL: 0.57, ReachL: 0.58 },
  { AngleZ: 4, EyeLOpen: 0.63, EyeROpen: 0.51, KneeL: 0.42 });
const neck = pose(
  { AngleZ: 10, AngleX: -6, EyeBallX: 0.44, ShoulderL: 0.74, Hunch: 0.31, EyeLOpen: 0.36, EyeROpen: 0.19 },
  { AngleZ: 5, EyeLOpen: 0.66, EyeROpen: 0.57 });
const hug = pose(
  { AngleY: -7, AngleZ: -5, EyeLOpen: 0.39, EyeROpen: 0.39, MouthForm: 0.63,
    ShoulderL: -0.29, ShoulderR: -0.29, ReachL: -0.39, ReachR: -0.39, Breath: 0.13 },
  { EyeLOpen: 0.42, EyeROpen: 0.42, AngleY: 5 }, 0.63);
const gaze = pose(
  { AngleY: 4, AngleZ: -4, EyeBallY: 0.16, BrowLY: 0.28, BrowRY: 0.12, BodyAngleY: 2 },
  { EyeLOpen: 0.37, EyeROpen: 0.37 });
// She goes still, eyes shut for a moment, and colours.
const kiss = pose(
  { AngleY: 5, AngleZ: -5, BodyAngleY: 1.5, EyeBallX: -0.3, EyeBallY: -0.2, BrowLY: 0.3, BrowRY: 0.3, MouthForm: 0.2,
    Cheek: 0.5, ShoulderL: 0.32, ShoulderR: 0.32 },
  { EyeLOpen: 0.9, EyeROpen: 0.9, AngleY: 4 }, 0.9);
const handKiss = pose(
  { ...hand.rest, Cheek: 0.45, ReachL: 0.75, CurlL: 0.35 },
  { ...hand.accent, EyeLOpen: 0.3, EyeROpen: 0.3 }, 0.9);
// One answer for every mature touch: she tenses, looks away and blushes.
const bashful = pose(
  { AngleX: -12, AngleY: -8, AngleZ: 5, EyeBallX: -0.6, EyeBallY: -0.34, BrowLY: 0.3, BrowRY: 0.38, MouthForm: -0.2,
    Cheek: 0.6, Hunch: 0.35, ShoulderL: 0.5, ShoulderR: 0.5, ReachL: 0.3, ReachR: 0.3 },
  { EyeLOpen: 0.7, EyeROpen: 0.7, BodyAngleY: 2.5 }, 0.8);
const leaning = pose(
  { AngleZ: 13, AngleX: -5, AngleY: -5, BodyAngleX: 3, BodyAngleZ: 4, EyeLOpen: 0.45, EyeROpen: 0.45, MouthForm: 0.45,
    Cheek: 0.2, ShoulderL: -0.2, ShoulderR: -0.2 },
  { EyeLOpen: 0.4, EyeROpen: 0.4 }, 1);
const pompom = pose(
  { AngleX: -8, AngleY: 6, AngleZ: -7, EyeBallX: -0.58, EyeBallY: 0.48, BrowLY: 0.28, BrowRY: 0.16,
    MouthForm: -0.1, HollySwing: 0.95 },
  { EyeLOpen: 0.72, EyeROpen: 0.52, AngleZ: -5, HollySwing: 1.4 }, 0.42);
const profiles: Partial<Record<Touch["zone"], Profile>> = {
  head: pat, hair, forehead, cheek, nose, eyes: gaze, face: cup, ear: neck, jaw: cheek, lips: gaze,
  neck, shoulder, arm, sleeve: arm, hand, fingers: hand, palm, fist, "chest/tie": tie, tie, pompom,
  chest: tie, "upper back": back, back, "back/spine": back, spine: back, waist: side, belly: side,
  side, lap: leg, knee: leg, leg, "whole body": hug, "your shoulder": leaning,
  "lower back": bashful, "lower thigh": bashful, thigh: bashful, "inner thigh": bashful,
  breasts: bashful, "bra strap": bashful, heart: bashful,
};

function profile(cue: Touch) {
  if (!Object.hasOwn(profiles, cue.zone)) return;
  if (cue.zone === "cheek") {
    if (cue.kind === "poke" || cue.kind === "hold") return cheekPoke;
    if (cue.kind === "cup") return cup;
  }
  if (cue.kind === "kiss") return cue.zone === "hand" ? handKiss : kiss;
  if (cue.zone === "lips" && cue.kind === "intimate touch") return kiss;
  return profiles[cue.zone];
}

const lateral = new Set(["AngleX", "AngleZ", "EyeBallX", "BodyAngleX", "BodyAngleZ", "Weight",
  "HairBack", "HairTip", "HairSide", "HairFront", "Breeze", "Tie", "HollySwing"]);
const secondary = /^(Hair|Breeze|Tie|HollySwing)/;
const ease = (x: number) => x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x);

type Track = {
  id: string; start: number; target: number; accent: number;
  lag: number; rise: number; fall: number;
};

function timing(id: string) {
  if (id.startsWith("Eye")) return { lag: 0, rise: 0.095, fall: 0.28 };
  if (secondary.test(id)) return { lag: 0.055, rise: 0.2, fall: 0.61 };
  if (/^(Body|Weight|Knee|Heel)/.test(id)) return { lag: 0.055, rise: 0.24, fall: 0.51 };
  if (id.startsWith("Curl")) return { lag: 0.082, rise: 0.21, fall: 0.46 };
  if (/^(Wrist|Reach|Shoulder)/.test(id)) return { lag: 0.012, rise: 0.15, fall: 0.39 };
  return { lag: 0.03, rise: 0.19, fall: 0.43 };
}

// Single additive layer. A new contact blends from this frame's offsets.
// Sampling uses elapsed seconds, independent of the display refresh rate.
export class TouchResponse {
  private tracks: Track[] = [];
  private offsets = new Map<string, number>();
  private contact?: Touch;
  private time = 0;
  private releaseAt = 0;
  private releaseScale = 1;

  get active() { return !!this.contact; }
  static supports(cue: Touch) { return !!profile(cue); }

  trigger(cue: Touch) {
    if (cue.phase === "hold_release") {
      if (this.contact?.phase === "hold_start" && !this.contact.durationMs &&
          this.contact.zone === cue.zone && this.contact.side === cue.side &&
          this.contact.legacySpot === cue.legacySpot) {
        this.releaseAt = Math.min(this.releaseAt, Math.max(this.time, profile(this.contact)?.tap ?? 0.27));
      }
      return;
    }
    const p = profile(cue);
    if (!p) return;
    const mirror = cue.side === "right";
    const next = new Map<string, Track>();
    const bind = (id: string) => {
      let track = next.get(id);
      if (!track) {
        track = { id, start: this.offsets.get(id) ?? 0, target: 0, accent: 0, ...timing(id) };
        next.set(id, track);
      }
      return track;
    };
    // Let previous channels fade even when a different limb takes over.
    for (const id of this.offsets.keys()) bind(id);
    for (const kind of ["rest", "accent"] as const) {
      for (const [id, value] of Object.entries(p[kind])) {
        const key = mirror ? id.replace(/([LR])(?=Open|Smile|Y$|$)/, s => s === "L" ? "R" : "L") : id;
        bind(key)[kind === "rest" ? "target" : "accent"] = mirror && lateral.has(id) ? -value : value;
      }
    }
    this.contact = cue;
    this.tracks = [...next.values()];
    this.time = 0;
    this.releaseScale = p.releaseScale ?? 1;
    this.releaseAt = p.tap;
    if (cue.phase === "hold_start") {
      if (cue.durationMs === undefined) this.releaseAt = Infinity;
      else if (Number.isFinite(cue.durationMs)) this.releaseAt = Math.max(p.tap, cue.durationMs / 1000);
    }
  }

  advance(dt: number) {
    if (!this.contact || !(dt > 0) || !Number.isFinite(dt)) return;
    this.time += dt;
    const elapsed = (this.time - this.releaseAt) / this.releaseScale;
    if (elapsed >= 0.62) { this.reset(); return; }
    for (const { id, start, target, accent, lag, rise, fall } of this.tracks) {
      const t = this.time - lag;
      const arrive = ease(t / rise);
      const peak = id.startsWith("Eye") ? 0.076 : 0.13;
      const impulse = ease(t / peak) * (1 - ease((t - peak) / (peak * 1.8)));
      const settle = 1 + 0.042 * ease((t - 0.32) / 0.6) * Math.sin(3.4 * t);
      const offset = start * (1 - arrive) + target * arrive * settle + accent * impulse;
      this.offsets.set(id, offset * (1 - ease(elapsed / fall)));
    }
  }

  apply(afterPhysics: boolean, write: (id: string, value: number) => void) {
    if (!this.active) return;
    for (const [id, value] of this.offsets) {
      if (secondary.test(id) === afterPhysics && value) write("Param" + id, value);
    }
  }

  reset() {
    this.contact = undefined;
    this.tracks = [];
    this.offsets.clear();
    this.time = this.releaseAt = 0;
  }
}
