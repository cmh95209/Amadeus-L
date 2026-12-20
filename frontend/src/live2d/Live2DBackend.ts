import type { CubismModel } from "@framework/model/cubismmodel";
import type { AvatarBackend, AvatarCapabilities, PulseResult, ResetReason, ResolvedCue, ResolvedState } from "../avatar/backend";
import { VOCABULARY, type CueId, type Emotion, type EmotionDimensions, type Gaze, type Physiology,
  type Rating, type Reaction } from "../avatar/contract";
import { clamp, emotionDimensions } from "../avatar/emotionDims";
import { REST_POSE } from "../avatar/microLife";
import { isKnownCueId } from "../avatar/ratings";
import { KurisuController } from "./KurisuController";
import { Performance, activities, gestures, postures, type MotionAccent, type PerformancePose } from "./PerformancePose";

// TUNABLES
const TUNABLES = {
  modelPath: "/live2d/kurisu/kurisu.model3.json",
  baselinePriority: 1,
  poseEaseSeconds: 0.35,
  overlayEaseSeconds: 0.25,
  facePulseSeconds: 0.8,
  doubleBlink: { intervalSeconds: 0.24, durationSeconds: 0.13 },
  eyeSmileLimit: 0.35,
  mouthFormSign: 1, // checked on screen 2026-12-10: positive = smile, negative = frown.
  picturePose: { ParamEyeBallY: -0.55, Param3: 0.35, Param6: 0.8, Param8: 0.8 },
  thinkingShare: 0.8,
  adultFace: { blush: 0.86, lids: 0.43, pupil: 0.68, mouth: 0.22, breathSpeed: 0.65, breathDepth: 0.72 },
  expression: { smile: 0.8, frown: 0.36, shyBlush: 0.65, lidWeight: 0.62, tension: 0.11, yawn: 0.45, sigh: 0.15 },
  eyeStyles: { wide: 1, normal: 0.93, narrowed: 0.58, "heavy-lidded": 0.59, "closed peaceful": 0,
    "closed smile": 0, "bedroom eyes": 0.55, "half-lidded haze": 0.46 },
  gazeTargets: { user: [0, 0], screen: [0, 0], picture: [0, -0.55], "chat box": [0, -0.38], down: [0, -0.55],
    up: [0, 0.5], "away L": [-0.55, 0.08], "away R": [0.55, 0.08], far: [0.24, 0.13], "at your lips": [0, -0.28] },
  avoidance: [-0.5, -0.18],
  adultReactions: new Set<string>(["soft moan face", "gasp of pleasure", "melt into touch", "kiss received"]),
  faceReactions: new Set<string>(["double blink", "sigh", "yawn"]),
  adultEmotions: new Set<string>(VOCABULARY.emotion.adult),
  shyEmotions: new Set<string>(["embarrassed", "flustered", "bashful", "shy"]),
  namedEmotions: new Set<string>(["embarrassed", "flustered", "bashful", "shy", ...VOCABULARY.emotion.adult]),
  touchMotions: { pat: "PatReaction", poke: "PokeReaction", tickle: "NeckTickleReaction", rub: "BellyRubReaction" },
  signalParameters: {
    blush: "Param9", "arousal flush": "Param9", "breath speed": "ParamBreath", "breath depth": "ParamBreath",
    "heavy breathing": "ParamBreath", panting: "ParamBreath", "heart racing": "ParamBreath", "post-climax calm": "ParamBreath",
    "eyelid heaviness": "ParamEyeROpen", "pupil size": "Param3", energy: "ParamBreath",
  },
} as const;

type FacePulse = MotionAccent & {
  emotion?: Emotion;
  dimensions?: EmotionDimensions;
  gaze?: Gaze;
  signals?: Physiology["signals"];
  reaction?: Reaction;
  remaining: number;
  rating: Rating;
};
type Surface = { canvas: HTMLCanvasElement; frame: (dt: number) => void };

function lookup<T>(entries: Readonly<Record<string, T>>, id?: string): T | undefined {
  return id && Object.hasOwn(entries, id) ? entries[id] : undefined;
}

function motionFor(cue: ResolvedCue): string | undefined {
  if (cue.group === "reaction") {
    if (cue.id === "greeting" || cue.id === "poke") return "TapReaction";
    if (cue.id === "legacy motion") return cue.motionGroup;
  }
  if (cue.group === "touch") {
    if (cue.motionGroup) return cue.motionGroup;
    if (cue.phase === "hold_release") return;
    return (cue.phase === "hold_start" ? "PatReaction" : lookup(TUNABLES.touchMotions, cue.kind)) ?? "TapReaction";
  }
}

export function live2dCapabilities(parameterIds: readonly string[], articulated = false): AvatarCapabilities {
  const ids = new Set(parameterIds);
  return {
    parameterIds,
    maxRating: "adult",
    supports(cue) {
      switch (cue.group) {
        case "gesture":
          return articulated && gestures.has(cue.id);
        case "posture":
          return articulated && postures.has(cue.id);
        case "activity":
          if (articulated && activities.has(cue.id)) return true;
          return (cue.id === "thinking" || cue.id === "looking at your picture") && ids.has("Param8");
        case "emotion":
          return cue.id !== "tsundere denial" && ids.has("Param9") &&
            (TUNABLES.namedEmotions.has(cue.id) || (!!cue.blend && TUNABLES.namedEmotions.has(cue.blend.id))) &&
            isKnownCueId("emotion", cue.id) && (!cue.blend || isKnownCueId("emotion", cue.blend.id));
        case "emotionDimensions":
          return ids.has("ParamMouthForm") || ids.has("ParamEyeROpen");
        case "gaze":
          return (!cue.target || cue.target === "closed" || isKnownCueId("gazeTarget", cue.target))
            && (!cue.mode || isKnownCueId("gazeMode", cue.mode))
            && (!cue.eyeStyle || lookup(TUNABLES.eyeStyles, cue.eyeStyle) !== undefined)
            && (ids.has("ParamEyeBallX") || ids.has("ParamEyeROpen"));
        case "physiology":
          return Object.keys(cue.signals).some((id) => ids.has(lookup(TUNABLES.signalParameters, id) ?? ""));
        case "touch":
          return isKnownCueId("touchZone", cue.zone) && isKnownCueId("touchKind", cue.kind) &&
            isKnownCueId("touchPhase", cue.phase);
        case "speech":
          return cue.viseme === undefined || isKnownCueId("speech", cue.viseme);
        case "reaction":
          return !!motionFor(cue) || (TUNABLES.adultReactions.has(cue.id) && ids.has("Param9"))
            || (TUNABLES.faceReactions.has(cue.id) && ids.has("ParamEyeROpen"));
        default:
          return false;
      }
    },
  };
}

function ease(weight: number, active: boolean, dt: number, seconds: number): number {
  return clamp(weight + (active ? dt : -dt) / seconds);
}

function signal(held: Physiology["signals"] | undefined, pulse: Physiology["signals"] | undefined, id: CueId<"physiology">) {
  return Math.max(held?.[id] ?? 0, pulse?.[id] ?? 0);
}

class PoseParameters {
  private readonly indices = new Map<string, number>();

  constructor(private readonly model: CubismModel) {
    const count = model.getParameterCount();
    for (let index = 0; index < count; index++) this.indices.set(model.getParameterId(index).getString(), index);
  }

  private indexOf(id: string): number {
    const index = this.indices.get(id) ?? -1;
    return index >= 0 && index < this.model.getParameterCount() ? index : -1;
  }

  toward(id: string, share: number, weight: number, fromDefault = false): void {
    const index = this.indexOf(id);
    if (index < 0) return;
    const model = this.model;
    const base = fromDefault ? model.getParameterDefaultValue(index) : model.getParameterValueByIndex(index);
    const end = share < 0 ? model.getParameterMinimumValue(index) : model.getParameterMaximumValue(index);
    model.setParameterValueByIndex(index, base + (end - base) * Math.abs(share), weight);
  }

  unit(id: string, fraction: number, weight: number): void {
    const index = this.indexOf(id);
    if (index < 0) return;
    const model = this.model;
    const min = model.getParameterMinimumValue(index);
    model.setParameterValueByIndex(index, min + (model.getParameterMaximumValue(index) - min) * clamp(fraction), weight);
  }
}

/** Draws over a saved Cubism motion pose. */
export class Live2DOverlay {
  constructor(private readonly articulated = false) {}

  private readonly performance = new Performance();
  private gazeX = 0;
  private gazeY = 0;
  private weight = 0;
  private lookWeight = 0;
  private thinkingWeight = 0;
  private lastEyeOpen = 1;
  private breathPhase = 0;
  private readonly lastMicro = { ...REST_POSE };
  private readonly parameters = new WeakMap<CubismModel, PoseParameters>();
  private readonly dimensions = new WeakMap<Emotion, EmotionDimensions>();

  reset(): void {
    this.performance.reset();
    this.gazeX = this.gazeY = 0;
    this.weight = 0;
    this.lookWeight = 0;
    this.thinkingWeight = 0;
    this.lastEyeOpen = 1;
    this.breathPhase = 0;
    Object.assign(this.lastMicro, REST_POSE);
  }

  private dimensionsFor(emotion: Emotion): EmotionDimensions | undefined {
    const cached = this.dimensions.get(emotion);
    if (cached) return cached;
    const dimensions = emotionDimensions(emotion);
    if (dimensions) this.dimensions.set(emotion, dimensions);
    return dimensions;
  }

  apply(model: CubismModel, motionPriority: number, dt: number, state: ResolvedState, pulse?: FacePulse,
    speechLevel?: number): PerformancePose | undefined {
    let pose: PerformancePose | undefined;
    const { channels, preferences } = state;
    let parameters = this.parameters.get(model);
    if (!parameters) {
      parameters = new PoseParameters(model);
      this.parameters.set(model, parameters);
    }
    const off = preferences.liveliness === "off";
    if (!off) Object.assign(this.lastMicro, state.micro);
    const micro = off ? this.lastMicro : state.micro;
    this.weight = ease(this.weight, !off && motionPriority <= TUNABLES.baselinePriority, dt, TUNABLES.overlayEaseSeconds);
    this.lookWeight = ease(this.lookWeight, channels.activity?.id === "looking at your picture", dt, TUNABLES.poseEaseSeconds);
    this.thinkingWeight = ease(this.thinkingWeight, channels.activity?.id === "thinking", dt, TUNABLES.poseEaseSeconds);

    const weight = this.weight;
    if (!weight) {
      this.gazeX = this.gazeY = 0;
      this.performance.reset();
    } else {
      const emotion = pulse?.emotion ?? channels.emotion;
      const dims = pulse?.dimensions ?? (emotion ? this.dimensionsFor(emotion) : channels.emotionDimensions?.dimensions);
      const gaze = pulse?.gaze ?? channels.gaze;
      const signals = channels.physiology?.signals;
      const pulseSignals = pulse?.signals;
      const reaction = pulse?.reaction ?? channels.reaction;
      const elapsed = pulse ? TUNABLES.facePulseSeconds - pulse.remaining : 0;
      const impulse = pulse ? Math.sin(elapsed / TUNABLES.facePulseSeconds * Math.PI) : 0;
      const adult = preferences.adult ? Math.max(
        emotion && TUNABLES.adultEmotions.has(emotion.id) ? clamp(emotion.strength ?? 1) : 0,
        emotion?.blend && TUNABLES.adultEmotions.has(emotion.blend.id) ? clamp(emotion.blend.strength ?? 0.5) : 0,
        signal(signals, pulseSignals, "arousal flush"),
        reaction && TUNABLES.adultReactions.has(reaction.id) ? impulse : 0,
      ) : 0;
      const face = TUNABLES.adultFace;
      const expression = TUNABLES.expression;
      const eyes = gaze?.target === "closed" ? 0 : lookup(TUNABLES.eyeStyles, gaze?.eyeStyle) ?? 1;
      const tension = dims ? Math.max(0, -dims.valence) * dims.confidence * expression.tension : 0;
      const lids = Math.max(signal(signals, pulseSignals, "eyelid heaviness") * expression.lidWeight, adult * face.lids,
        reaction?.id === "yawn" ? impulse * expression.yawn : 0, tension);
      const { intervalSeconds, durationSeconds } = TUNABLES.doubleBlink;
      const blink = reaction?.id === "double blink" && elapsed < intervalSeconds + durationSeconds
        ? Math.sin(clamp(elapsed % intervalSeconds / durationSeconds) * Math.PI) : 0;
      const eyeOpen = eyes * micro.eyeOpen * (1 - lids) * (1 - blink);
      const point = gaze?.point;
      const target = lookup(TUNABLES.gazeTargets, gaze?.target) ?? (gaze?.mode === "avoiding" ? TUNABLES.avoidance : undefined);
      const wandering = gaze?.mode === "wandering" || gaze?.mode === "glance";
      const gazeScale = wandering ? 1.5 : 1;
      const activity = (pulse?.activity ?? channels.activity)?.id;
      const reading = activity === "writing diary" || activity === "working" || activity === "searching";
      const x = point ? clamp(point.x, -1) : target?.[0] ?? micro.gazeX * gazeScale;
      const y = point ? clamp(point.y, -1) : target?.[1] ?? (reading ? -0.36 : micro.gazeY * gazeScale);
      const fast = -Math.expm1(-dt / 0.038);
      this.gazeX += (x - this.gazeX) * fast;
      this.gazeY += (y - this.gazeY) * fast;
      parameters.toward("ParamEyeBallX", this.gazeX, weight, true);
      parameters.toward("ParamEyeBallY", this.gazeY, weight, true);
      if (this.articulated) {
        pose = this.performance.sample(state, dt, weight, this.gazeX, this.gazeY, dims,
          speechLevel ?? channels.speech?.level ?? 0, pulse, impulse);
        if (pose.chin) parameters.toward("Param6", pose.chin, 1);
      }
      parameters.unit("ParamEyeROpen", eyeOpen, weight);
      const closing = eyeOpen < this.lastEyeOpen || (eyes > 0 && micro.closing && eyeOpen <= this.lastEyeOpen);
      const smile = gaze?.eyeStyle === "closed smile" ? 1
        : closing && eyeOpen <= TUNABLES.eyeSmileLimit ? Math.max(0, dims?.valence ?? 0) : 0;
      parameters.unit("ParamEyeRSmile", smile, weight);
      this.lastEyeOpen = eyeOpen;

      const heavyBreathing = Math.max(signal(signals, pulseSignals, "heavy breathing"), signal(signals, pulseSignals, "panting"));
      const speed = Math.max(signal(signals, pulseSignals, "breath speed"), heavyBreathing,
        signal(signals, pulseSignals, "heart racing"), signal(signals, pulseSignals, "energy") * 0.6, adult * face.breathSpeed);
      const depth = Math.max(signal(signals, pulseSignals, "breath depth"), heavyBreathing, adult * face.breathDepth);
      const calm = signal(signals, pulseSignals, "post-climax calm");
      const breathActivity = Math.max(speed, depth, calm);
      this.breathPhase += dt * (1.4 + 2.8 * speed - calm * 0.7);
      const posedBreath = 0.5 + Math.sin(this.breathPhase) * (0.24 + depth * 0.25);
      parameters.unit("ParamBreath", micro.breath + (posedBreath - micro.breath) * breathActivity, weight);

      const shy = emotion && TUNABLES.shyEmotions.has(emotion.id)
        ? expression.shyBlush * clamp(emotion.strength ?? 1) : 0;
      const blush = Math.max(shy, signal(signals, pulseSignals, "blush"), adult * face.blush);
      if (blush) parameters.toward("Param9", blush, weight);
      const pupil = Math.max(signal(signals, pulseSignals, "pupil size"), adult * face.pupil);
      if (pupil) parameters.toward("Param3", pupil, weight);
      if (dims) parameters.toward("ParamMouthForm", dims.valence * TUNABLES.mouthFormSign * (dims.valence > 0 ? expression.smile : expression.frown), weight);
      const mouth = Math.max(adult * face.mouth, impulse *
        (reaction?.id === "yawn" ? expression.yawn : reaction?.id === "sigh" ? expression.sigh : 0));
      if (mouth && !channels.speech?.speaking) parameters.toward("ParamMouthOpenY", mouth, weight);
      if (this.thinkingWeight) parameters.toward("Param8", TUNABLES.thinkingShare, this.thinkingWeight * weight);
    }
    if (this.lookWeight) {
      const picture = TUNABLES.picturePose;
      parameters.toward("ParamEyeBallY", picture.ParamEyeBallY, this.lookWeight);
      parameters.toward("Param3", picture.Param3, this.lookWeight);
      parameters.toward("Param6", picture.Param6, this.lookWeight);
      parameters.toward("Param8", picture.Param8, this.lookWeight);
    }
    return pose;
  }
}

export class Live2DBackend implements AvatarBackend<Surface> {
  private controller?: KurisuController;
  private caps = live2dCapabilities([]);
  private overlay = new Live2DOverlay();
  private state?: ResolvedState;
  private pulse?: FacePulse;
  private motionRating?: Rating;
  private speechLevel?: number;

  async init({ canvas, frame }: Surface): Promise<void> {
    this.destroy();
    const controller = new KurisuController(canvas, TUNABLES.modelPath, frame, (model, priority, dt) => {
      if (this.state) return this.overlay.apply(model, priority, dt, this.state, this.pulse, this.speechLevel);
    }, (ids, articulated) => {
      this.overlay = new Live2DOverlay(articulated);
      this.caps = live2dCapabilities(ids, articulated);
    });
    this.controller = controller;
    await controller.initialize();
  }

  destroy(): void {
    this.controller?.destroy();
    this.controller = undefined;
    this.caps = live2dCapabilities([]);
    this.overlay.reset();
    this.pulse = undefined;
    this.motionRating = undefined;
    this.state = undefined;
  }

  capabilities(): AvatarCapabilities { return this.caps; }

  setSpeechLevel(level?: number): void {
    this.speechLevel = level === undefined ? undefined : Number.isFinite(level) ? clamp(level) : 0;
  }

  apply(state: ResolvedState, dt: number): void {
    this.state = state;
    const speech = state.channels.speech;
    this.controller?.setSpeaking(speech?.speaking === true);
    this.controller?.setLipSyncValue(speech?.speaking ? this.speechLevel ?? speech.level : 0);
    if (this.pulse) {
      this.pulse.remaining -= dt;
      if (this.pulse.remaining <= 0) this.pulse = undefined;
    }
  }

  playReaction(cues: readonly ResolvedCue[], rating: Rating): PulseResult {
    const motion = cues.map(motionFor).find(Boolean);
    if (motion) {
      const result = this.controller?.playMotion(motion) ?? "not-ready";
      if (result === "started") {
        this.pulse = undefined;
        this.motionRating = rating;
      }
      return result;
    }
    if (cues.every((cue) => cue.group === "touch" || cue.group === "speech")) return "unsupported";
    if (!this.caps.parameterIds.length) return "not-ready";
    if (this.state?.preferences.liveliness === "off") return "unsupported";
    if (this.pulse || (this.controller?.motionPriority ?? 0) > TUNABLES.baselinePriority) return "busy";
    this.pulse = {
      gesture: cues.find((cue) => cue.group === "gesture"),
      posture: cues.find((cue) => cue.group === "posture"),
      activity: cues.find((cue) => cue.group === "activity"),
      emotion: cues.find((cue) => cue.group === "emotion"),
      dimensions: cues.find((cue) => cue.group === "emotionDimensions")?.dimensions,
      gaze: cues.find((cue) => cue.group === "gaze"),
      signals: cues.find((cue) => cue.group === "physiology")?.signals,
      reaction: cues.find((cue) => cue.group === "reaction"),
      rating,
      remaining: TUNABLES.facePulseSeconds,
    };
    return "started";
  }

  reset(_epoch: number, reason: ResetReason): void {
    if (this.motionRating === "adult" && (this.controller?.motionPriority ?? 0) > TUNABLES.baselinePriority) {
      this.controller?.resetMotion();
      this.motionRating = undefined;
    }
    if (reason === "scene") {
      this.pulse = undefined;
      this.motionRating = undefined;
      this.state = undefined;
      this.overlay.reset();
    } else {
      this.overlay.reset();
      if (this.pulse?.rating === "adult") this.pulse = undefined;
    }
  }

  isContextLost(): boolean { return this.controller?.isContextLost() ?? false; }
}
