import type { CubismModel } from "@framework/model/cubismmodel";
import type { AvatarBackend, AvatarCapabilities, PulseResult, ResolvedCue, ResolvedState, ResetReason } from "../avatar/backend";
import type { Rating } from "../avatar/contract";
import { clamp } from "../avatar/emotionDims";
import { cueRating } from "../avatar/ratings";
import { KurisuController } from "../live2d/KurisuController";
import { TouchResponse } from "./TouchResponse";
import { appearance, blushAmount, modelPath } from "./appearance";
import { clipsFor, OWN_ACTIVITIES, type Edition } from "./clips";
import { attachPreview } from "./undertone";
import { activityFaces, FACE_POSES, faceFor, facePresence, loadFaces, type Expression, type Face } from "./faces";
import { gesturesFor, TALK_TUNABLES, TalkGestures } from "./talkGestures";
import { camera, type Mode } from "./view";

export type Stage = { canvas: HTMLCanvasElement; frame: (dt: number) => void };
const root = "/live2d/Kurisu04/";
// TUNABLES
// Seconds from one weight shift to the next while nothing else moves her. Off never shifts.
// Longer than the longest Posture clip (6.94 s), so no shift cuts the one before it.
export const POSTURE_EVERY = { subtle: 9, lively: 7.5 };
const glance = new Map<string, [number, number]>([
  ["picture", [0, -0.48]], ["down", [0, -0.5]], ["up", [0, 0.44]], ["chat box", [0, -0.33]],
  ["away L", [-0.53, 0.06]], ["away R", [0.53, 0.06]], ["user", [0, 0]], ["screen", [0, 0]],
]);
const poses = new Set(["head tilt", "head turn", "slouch", "lean in", "lean back", "turn away", "relaxed"]);

function supports(cue: ResolvedCue, edition: Edition) {
  // Touches of every rating have a reaction. For the rest, the director uses its general fallbacks.
  if (cue.group !== "touch" && cue.group !== "emotionDimensions" && cueRating(cue) !== "general") return false;
  switch (cue.group) {
    case "touch": return TouchResponse.supports(cue);
    case "speech": case "gaze": case "emotion": case "emotionDimensions": return true;
    case "physiology": return ["blush", "pupil size", "eyelid heaviness", "breath depth"].some(k => k in cue.signals);
    case "posture": return poses.has(cue.id);
    case "activity": return activityFaces.has(cue.id) || clipsFor(cue, edition).length > 0;
    default: return clipsFor(cue, edition).length > 0;
  }
}

export class Kurisu04Backend implements AvatarBackend<Stage> {
  private readonly touch = new TouchResponse();
  private readonly talk = new TalkGestures();
  private controller?: KurisuController;
  private pending?: AbortController;
  private readonly supports = (cue: ResolvedCue) => supports(cue, this.edition);
  private caps: AvatarCapabilities = { parameterIds: [], maxRating: "adult", supports: this.supports };
  private state?: ResolvedState;
  private indices = new Map<string, number>();
  private expressions = new Map<Face, Expression>();
  private weights = new Map<Face, number>();
  // Kept while a face fades, so a mood that ends never flares up first.
  private strengths = new Map<Face, number>();
  private nextVariant = new Map<string, number>();
  private speechLevel?: number;
  private seconds = 0;
  private x = 0;
  private y = 0;
  private tilt = 0;
  private lean = 0;
  private energy = 0;
  private sway = 1;
  private facePose = { x: 0, y: 0, tilt: 0, gazeY: 0 };
  private postureTime = 0;
  private postureIndex = 0;
  private detachPreview?: () => void;
  // Second Take moves her lips. Without sound that only makes sense in a preview.
  private take?: "preview" | "quiet";
  private ownClip = false;
  // The loaded model. The saved choice may already be another one.
  private edition: Edition = appearance().edition;

  constructor(private readonly mode: Exclude<Mode, "classic">) {}

  async init({ canvas, frame }: Stage) {
    this.destroy();
    const pending = this.pending = new AbortController();
    const look = appearance();
    const is08 = look.edition === "08";
    this.edition = look.edition;
    this.talk.gestures = gesturesFor(look.edition);
    const controller = new KurisuController(canvas, modelPath(look), frame,
      (model, priority, dt) => this.animate(model, priority, dt),
      ids => {
        this.indices = new Map(ids.map((id, i) => [id, i]));
        this.caps = { parameterIds: ids, maxRating: "adult", supports: this.supports };
      });
    controller.camera = camera[this.mode];
    controller.afterPhysics = model => this.touch.apply(true, (id, value) => {
      const i = this.indices.get(id);
      if (i !== undefined) model.addParameterValueByIndex(i, value);
    });
    this.controller = controller;
    try {
      const expressions = await loadFaces(root, pending.signal, look.edition);
      if (pending.signal.aborted) return;
      this.expressions = expressions;
      await controller.initialize();
      if (is08 && !pending.signal.aborted) {
        this.detachPreview = attachPreview(clip => {
          if (this.touch.active || this.state?.channels.speech?.speaking) return "busy";
          const result = controller.playMotion(clip, 0, this.ownClip);
          if (result === "started") {
            this.take = clip === "SecondTake" ? "preview" : undefined;
            this.ownClip = false;
          }
          return result;
        });
      }
    } catch (error) {
      if (pending.signal.aborted) return;
      this.destroy();
      throw error;
    }
  }

  capabilities() { return this.caps; }
  setSpeechLevel(level?: number) {
    this.speechLevel = level === undefined ? undefined : Number.isFinite(level) ? clamp(level) : 0;
  }
  isContextLost() { return this.controller?.isContextLost() ?? false; }

  apply(state: ResolvedState, dt: number) {
    this.state = state;
    const voice = state.channels.speech;
    if (this.ownClip && this.controller?.motionPriority !== 2) this.ownClip = false;
    if (this.take) {
      // The 14 s showcase owns its own vocal curves. Give live speech priority.
      if (voice?.speaking) this.controller?.resetMotion();
      if (voice?.speaking || this.controller?.motionPriority !== 2) this.take = undefined;
    }
    this.controller?.setSpeaking(!!voice?.speaking);
    this.controller?.setLipSyncValue(voice?.speaking ? this.speechLevel ?? voice.level : 0);
    const level = state.preferences.liveliness;
    this.talk.update(dt, !!voice?.speaking, !this.touch.active && (this.controller?.motionPriority ?? 0) <= 1, level,
      ([group, index]) => this.controller?.playMotion(group, index, false, true) === "started",
      () => this.controller?.playMotion("Idle"));
    // The long weight shifts use the author's knee, boot and wrist curves.
    if (this.touch.active || level === "off" || voice?.speaking || this.controller?.motionPriority !== 1) {
      this.postureTime = 0;
    } else if ((this.postureTime += dt) > POSTURE_EVERY[level]) {
      this.postureTime = 0;
      this.controller.playMotion("Posture", [1, 0, 3, 2][this.postureIndex++ % 4]);
    }
  }

  // The director has already checked the rating against the adult switch.
  playReaction(cues: readonly ResolvedCue[], _rating: Rating): PulseResult {
    const contact = cues.find(cue => cue.group === "touch");
    if (contact) {
      if (!TouchResponse.supports(contact)) return "unsupported";
      if (!this.controller || !this.indices.size) return "not-ready";
      this.postureTime = 0;
      this.touch.trigger(contact);
      return "started";
    }
    const clips = cues.map(cue => clipsFor(cue, this.edition)).find(found => found.length);
    if (!clips) return "unsupported";
    if (this.touch.active) return "busy";
    // Feelings that share the same clips also share the turn.
    const key = clips.join();
    const turn = this.nextVariant.get(key) ?? 0;
    const [group, index] = clips[turn % clips.length];
    const own = cues.some(cue => cue.group === "activity" && OWN_ACTIVITIES.has(cue.id));
    const result = this.controller?.playMotion(group, index, this.ownClip && !own) ?? "not-ready";
    if (result === "started") {
      this.ownClip = own;
      this.nextVariant.set(key, turn + 1);
      this.take = group === "SecondTake" ? "quiet" : undefined;
    }
    return result;
  }

  private animate(model: CubismModel, priority: number, dt: number) {
    if (!this.state) return;
    const { channels: c, preferences, micro } = this.state;
    const voice = c.speech;
    const speaking = voice?.speaking === true;
    const level = speaking ? this.speechLevel ?? voice.level : 0;
    const smooth = 1 - Math.exp(-dt / 0.17);
    this.seconds += dt;
    this.energy += (level - this.energy) * (1 - Math.exp(-dt / 0.09));
    const t = this.seconds;
    const amount = preferences.liveliness === "lively" ? 1 : preferences.liveliness === "subtle" ? 0.47 : 0;
    const gain = amount * (priority > 1 ? 0.22 : 1);
    const set = (id: string, value: number, weight = 1) => {
      const i = this.indices.get(id);
      if (i !== undefined) model.setParameterValueByIndex(i, value, weight);
    };
    const add = (id: string, value: number) => {
      const i = this.indices.get(id);
      if (i !== undefined) model.addParameterValueByIndex(i, value);
    };
    this.talk.shape(model, this.indices, dt);
    this.sway += ((speaking ? TALK_TUNABLES.sway : 1) - this.sway) * smooth;
    const look = faceFor(c, this.expressions), face = look.face;
    const reserved = appearance().finish === "reserved";
    for (const [name, preset] of this.expressions) {
      const active = name === face;
      const length = active ? preset.FadeInTime : preset.FadeOutTime;
      const old = this.weights.get(name) ?? 0;
      const w = clamp(old + (active ? dt : -dt) / Math.max(length, 0.01));
      this.weights.set(name, w);
      if (!w) continue;
      let strength = this.strengths.get(name) ?? look.strength;
      if (active) strength = old ? strength + (look.strength - strength) * smooth : look.strength;
      this.strengths.set(name, strength);
      const weight = w * w * (3 - 2 * w) * facePresence({ face: name, strength }, this.state, priority > 1);
      for (const p of preset.Parameters) {
        const i = this.indices.get(p.Id);
        if (i === undefined) continue;
        if (p.Blend === "Multiply") model.multiplyParameterValueByIndex(i, p.Value, weight);
        else model.setParameterValueByIndex(i, p.Value, weight);
      }
    }

    const gaze = c.gaze;
    const target = glance.get(gaze?.target ?? "") ?? (gaze?.mode === "avoiding" ? [-0.4, 0.03] : undefined);
    const reading = face === "working" || c.activity?.id === "looking at your picture";
    const x = gaze?.point?.x ?? target?.[0] ?? micro.gazeX;
    const y = gaze?.point?.y ?? target?.[1] ?? (reading ? -0.38 : micro.gazeY);
    this.x += (x - this.x) * smooth;
    this.y += (y - this.y) * smooth;
    const posture = c.posture?.id;
    this.tilt += ((posture === "head tilt" ? 7 : face === "thinking" ? -3.7 : 0) - this.tilt) * smooth;
    this.lean += ((posture === "lean in" ? 4 : posture === "lean back" ? -3 : 0) - this.lean) * smooth;
    const held = FACE_POSES[face], share = held ? facePresence(look, this.state, false) : 0;
    for (const key of ["x", "y", "tilt", "gazeY"] as const) {
      this.facePose[key] += ((held?.[key] ?? 0) * share - this.facePose[key]) * smooth;
    }
    // Full size at both liveliness steps. facePresence() already scales it.
    const poseGain = priority > 1 ? 0.22 : 1;
    add("ParamAngleX", this.facePose.x * poseGain);
    add("ParamAngleY", this.facePose.y * poseGain);
    add("ParamAngleZ", this.facePose.tilt * poseGain);
    add("ParamEyeBallY", this.facePose.gazeY * poseGain);
    add("ParamEyeBallX", this.x * gain);
    add("ParamEyeBallY", this.y * gain);
    add("ParamAngleX", (this.x * 10 + 2.2 * this.sway * Math.sin(0.86 * t) + (posture === "turn away" || posture === "head turn" ? 9 : 0)) * gain);
    add("ParamAngleY", (this.y * 8 + (Math.sin(t * 1.38) - 3.6 * this.energy) * this.sway) * gain);
    add("ParamAngleZ", (this.tilt + Math.sin(t * 0.77) * 1.5 * this.sway) * gain);
    add("ParamBodyAngleX", (this.x * 2.5 + 0.65 * this.sway * Math.sin(t * 0.6)) * gain);
    add("ParamBodyAngleY", (this.lean - 0.8 * this.sway * this.energy) * gain);
    add("ParamWeight", 0.14 * this.sway * Math.sin(0.46 * t) * gain);
    if (posture === "slouch" || posture === "relaxed") add("ParamHunch", 0.32 * gain);
    const signals = c.physiology?.signals;
    add("ParamCheek", (signals?.blush ?? 0) * gain);
    add("ParamIrisSize", (signals?.["pupil size"] ?? 0) * gain);
    add("ParamBreath", (micro.breath - 0.5) * (signals?.["breath depth"] ?? 0) * gain);
    if (reserved) {
      // Work on this frame only. Keep the rig's authored blinks, wink and
      // speech channel intact. Positive MouthForm produces a smile.
      const read = (id: string) => model.getParameterValueByIndex(this.indices.get(id)!);
      const mouth = read("ParamMouthForm");
      const rest = -0.54 + 0.14 * this.energy;
      set("ParamMouthForm", clamp(rest + (mouth > 0 ? 1.25 : 0.6) * mouth, -0.93, 0.52));
      set("ParamSmirk", read("ParamSmirk") * 0.21);
      // A smile stays pale, a real blush shows.
      set("ParamCheek", Math.min(0.85, 0.95 * read("ParamCheek") ** 2));
      set("ParamShine", read("ParamShine") * 0.24);
      set("ParamIrisSize", read("ParamIrisSize") * 0.6 - 0.045);
      for (const side of ["L", "R"]) {
        const lid = "ParamEye" + side + "Open";
        if (priority <= 1) set(lid, 1 - (1 - read(lid)) * 0.9);
        add("ParamBrow" + side + "Angle", 0.16);
        add("ParamBrow" + side + "Y", -0.056);
      }
    }
    const blush = this.indices.get("ParamBlush");
    if (blush !== undefined) {
      set("ParamBlush", blushAmount(appearance().blush, model.getParameterValueByIndex(blush), reserved,
        clamp(model.getParameterValueByIndex(this.indices.get("ParamCheek")!))));
    }
    this.touch.advance(dt);
    this.touch.apply(false, (id, value) => {
      if (id === "ParamEyeLOpen" || id === "ParamEyeROpen") {
        const i = this.indices.get(id);
        if (i !== undefined) model.multiplyParameterValueByIndex(i, 1 - clamp(value), 1);
      } else add(id, value);
    });
    if (this.take === "quiet" && !speaking) {
      set("ParamSilence", 1);
      for (const id of ["ParamMouthOpenY", "ParamLipPose", "ParamRound", "ParamA", "ParamI", "ParamU", "ParamE", "ParamO"]) set(id, 0);
    }
    const shut = gaze?.target === "closed" || gaze?.eyeStyle?.startsWith("closed");
    const lids = shut ? 0 : (gaze?.eyeStyle === "narrowed" ? 0.65 : 1) * (1 - (signals?.["eyelid heaviness"] ?? 0) * 0.6);
    for (const id of ["ParamEyeLOpen", "ParamEyeROpen"]) {
      const i = this.indices.get(id);
      if (i !== undefined) model.multiplyParameterValueByIndex(i, micro.eyeOpen * lids, 1);
    }
    if (speaking) {
      // KurisuModel writes mouth openness after this overlay. Preserve authored
      // silent performances when there is no speech channel.
      set("ParamSilence", 1 - clamp(level * 3));
      set("ParamLipPose", 0);
      for (const vowel of ["a", "i", "u", "e", "o"]) {
        set("Param" + vowel.toUpperCase(), voice.viseme === vowel ? level : 0);
      }
    }
  }

  reset(_epoch: number, reason: ResetReason) {
    this.touch.reset();
    if (reason !== "scene") return;
    this.controller?.resetMotion();
    this.state = undefined;
    this.take = undefined;
    this.ownClip = false;
    this.weights.clear();
    this.strengths.clear();
    this.facePose = { x: 0, y: 0, tilt: 0, gazeY: 0 };
    this.nextVariant.clear();
    this.talk.reset();
    this.sway = 1;
    this.x = this.y = this.tilt = this.lean = this.energy = this.postureTime = this.postureIndex = this.seconds = 0;
  }
  destroy() {
    this.detachPreview?.();
    this.detachPreview = undefined;
    this.pending?.abort();
    this.pending = undefined;
    this.controller?.destroy();
    this.controller = undefined;
    this.indices.clear();
    this.expressions.clear();
    this.caps = { parameterIds: [], maxRating: "adult", supports: this.supports };
    this.reset(0, "scene");
  }
}
