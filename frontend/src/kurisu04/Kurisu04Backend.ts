import type { CubismModel } from "@framework/model/cubismmodel";
import type { AvatarBackend, AvatarCapabilities, PulseResult, ResolvedCue, ResolvedState, ResetReason } from "../avatar/backend";
import type { Rating } from "../avatar/contract";
import { clamp, emotionDimensions } from "../avatar/emotionDims";
import { KurisuController } from "../live2d/KurisuController";
import { TouchResponse } from "./TouchResponse";
import { appearance, blushAmount, modelPath, changeAppearance } from "./appearance";
import { attachPreview, reaction08 } from "./undertone";
import { camera, type Mode } from "./view";

export type Stage = { canvas: HTMLCanvasElement; frame: (dt: number) => void };
const root = "/live2d/Kurisu04/";
const faces = ["calm", "pleased", "thinking", "annoyed", "flustered", "working", "waiting", "alert", "soft", "proud"] as const;
const extraFaces = ["Listening", "Really", "Enough", "Relief"] as const;
type Face = typeof faces[number] | typeof extraFaces[number];
type Expression = {
  FadeInTime: number;
  FadeOutTime: number;
  Parameters: { Id: string; Value: number; Blend: "Multiply" | "Overwrite" }[];
};

const gestures = new Map([
  ["nod", "nod"], ["shake", "shake"], ["tilt", "tilt"], ["wave", "hello"],
  ["bow", "nod"], ["lean in", "InThePicture"], ["turn away", "shy"],
]);
const reactions = new Map([
  ["startle", "startle"], ["flinch", "startle"], ["gasp", "oh"], ["laugh", "giggle"],
  ["chuckle", "giggle"], ["giggle", "giggle"], ["sigh", "sigh"], ["huff", "shake"],
  ["blush spike", "Flustered"], ["perk up", "Brighten"], ["greeting", "hello"], ["poke", "notice"],
]);
const legacy = new Map([
  ["TapReaction", "notice"], ["PokeReaction", "startle"], ["PatReaction", "Pleased"],
  ["NeckTickleReaction", "giggle"], ["BellyRubReaction", "tilt"],
]);
const glance = new Map<string, [number, number]>([
  ["picture", [0, -0.48]], ["down", [0, -0.5]], ["up", [0, 0.44]], ["chat box", [0, -0.33]],
  ["away L", [-0.53, 0.06]], ["away R", [0.53, 0.06]], ["user", [0, 0]], ["screen", [0, 0]],
]);
const activityFaces = new Map<string, Face>([
  ["thinking", "thinking"], ["looking at your picture", "thinking"], ["working", "working"],
  ["writing diary", "working"], ["searching", "working"], ["reading", "working"],
  ["waiting", "waiting"], ["waiting for your reply", "waiting"], ["listening", "soft"],
  ["perking up", "alert"], ["greeting", "pleased"], ["relaxed", "calm"],
]);
const poses = new Set(["head tilt", "head turn", "slouch", "lean in", "lean back", "turn away", "relaxed"]);

function motion(cue: ResolvedCue): string | undefined {
  switch (cue.group) {
    case "gesture": return gestures.get(cue.id);
    case "reaction": return cue.id === "legacy motion" ? legacy.get(cue.motionGroup ?? "") : reactions.get(cue.id);
    case "emotion":
      if (["flustered", "embarrassed", "bashful"].includes(cue.id)) return "Flustered";
      if (["laughing", "joyful", "amused"].includes(cue.id)) return "giggle";
      if (["shy", "playful"].includes(cue.id)) return "shy";
      if (["surprised", "shocked"].includes(cue.id)) return "oh";
      if (["happy", "content", "grateful"].includes(cue.id)) return "Pleased";
      return "nod";
    case "activity":
      if (cue.id === "looking at your picture") return "OnePhoto";
      if (cue.id === "interrupted") return "NotReady";
      if (cue.id === "greeting") return "UpHere";
      return "tilt";
    case "posture": return cue.id === "head tilt" ? "tilt" : "Posture";
  }
}

function supports(cue: ResolvedCue) {
  if (appearance().edition === "08" && reaction08(cue)) return true;
  switch (cue.group) {
    case "touch": return TouchResponse.supports(cue);
    case "speech": case "gaze": case "emotion": case "emotionDimensions": return true;
    case "physiology": return ["blush", "pupil size", "eyelid heaviness", "breath depth"].some(k => k in cue.signals);
    case "posture": return poses.has(cue.id);
    case "activity": return activityFaces.has(cue.id) || cue.id === "interrupted";
    default: return !!motion(cue);
  }
}

function expressionFor(c: ResolvedState["channels"]): Face {
  const id = c.emotion?.id ?? "";
  if (appearance().edition === "08") {
    if (id === "skeptical" || id === "confused") return "Really";
    if (id === "exasperated" || id === "irritated") return "Enough";
    if (id === "relieved") return "Relief";
    if (!id && c.activity?.id === "listening") return "Listening";
  }
  if (["flustered", "shy", "bashful", "embarrassed"].includes(id)) return "flustered";
  if (["proud", "smug", "determined"].includes(id)) return "proud";
  if (["angry", "annoyed", "irritated", "exasperated", "pouting"].includes(id)) return "annoyed";
  if (["startled", "surprised", "shocked", "excited", "curious"].includes(id)) return "alert";
  if (["focused", "serious", "thoughtful", "skeptical"].includes(id)) return "thinking";
  const face = activityFaces.get(c.activity?.id ?? "");
  if (face === "soft" && appearance().finish === "reserved") return "calm";
  if (face && face !== "calm") return face;
  const dims = c.emotion ? emotionDimensions(c.emotion) : c.emotionDimensions?.dimensions;
  return (dims?.valence ?? 0) > 0.35 ? "pleased" : (dims?.valence ?? 0) < -0.2 ? "soft" : "calm";
}

export class Kurisu04Backend implements AvatarBackend<Stage> {
  private readonly touch = new TouchResponse();
  private controller?: KurisuController;
  private pending?: AbortController;
  private caps: AvatarCapabilities = { parameterIds: [], maxRating: "general", supports };
  private state?: ResolvedState;
  private indices = new Map<string, number>();
  private expressions = new Map<Face, Expression>();
  private weights = new Map<Face, number>();
  private nextVariant = new Map<string, number>();
  private speechLevel?: number;
  private seconds = 0;
  private x = 0;
  private y = 0;
  private tilt = 0;
  private lean = 0;
  private energy = 0;
  private postureTime = 0;
  private postureIndex = 0;
  private detachPreview?: () => void;
  private showingTake = false;
  private lastActivity?: string;

  constructor(private readonly mode: Exclude<Mode, "classic">) {}

  async init({ canvas, frame }: Stage) {
    this.destroy();
    const pending = this.pending = new AbortController();
    const look = appearance();
    const is08 = look.edition === "08";
    const controller = new KurisuController(canvas, modelPath(look), frame,
      (model, priority, dt) => this.animate(model, priority, dt),
      ids => {
        this.indices = new Map(ids.map((id, i) => [id, i]));
        this.caps = { parameterIds: ids, maxRating: "general", supports };
      });
    controller.camera = camera[this.mode];
    controller.afterPhysics = model => this.touch.apply(true, (id, value) => {
      const i = this.indices.get(id);
      if (i !== undefined) model.addParameterValueByIndex(i, value);
    });
    this.controller = controller;
    try {
      const presets = is08 ? [...faces, ...extraFaces] : faces;
      const loaded = await Promise.all(presets.map(async name => {
        const folder = extraFaces.some(extra => extra === name) ? "/live2d/Kurisu08/" : root;
        const response = await fetch(folder + "expressions/" + name + ".exp3.json", { signal: pending.signal });
        if (!response.ok) throw new Error("Could not load expression " + name);
        return [name, await response.json() as Expression] as const;
      }));
      if (pending.signal.aborted) return;
      this.expressions = new Map(loaded);
      await controller.initialize();
      if (is08 && !pending.signal.aborted) {
        this.detachPreview = attachPreview(clip => {
          if (this.touch.active || this.state?.channels.speech?.speaking) return "busy";
          const result = controller.playMotion(clip);
          if (result === "started") this.showingTake = clip === "SecondTake";
          return result;
        });
      }
    } catch (error) {
      if (pending.signal.aborted) return;
      this.destroy();
      if (is08 && modelPath() === modelPath(look)) {
        // Recreate the renderer on a fresh canvas via the normal rig selector.
        console.warn("Kurisu 08 failed to load. Returning to Kurisu 04.", error);
        changeAppearance({ edition: "04" });
        return;
      }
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
    if (this.showingTake) {
      // The 14 s showcase owns its own vocal curves. Give live speech priority.
      if (voice?.speaking) this.controller?.resetMotion();
      if (voice?.speaking || this.controller?.motionPriority !== 2) this.showingTake = false;
    }
    this.controller?.setSpeaking(!!voice?.speaking);
    this.controller?.setLipSyncValue(voice?.speaking ? this.speechLevel ?? voice.level : 0);
    const level = state.preferences.liveliness;
    const activity = state.channels.activity?.id;
    if (activity !== this.lastActivity && appearance().edition === "08" &&
        activity === "listening" && level !== "off" && !voice?.speaking && !this.touch.active) {
      this.controller?.playMotion("Listening");
    }
    this.lastActivity = activity;
    // The long weight shifts use the author's knee, boot and wrist curves.
    if (this.touch.active || level === "off" || voice?.speaking || this.controller?.motionPriority !== 1) {
      this.postureTime = 0;
    } else if ((this.postureTime += dt) > (level === "lively" ? 11 : 31)) {
      this.postureTime = 0;
      this.controller.playMotion("Posture", [1, 0, 3, 2][this.postureIndex++ % 4]);
    }
  }

  playReaction(cues: readonly ResolvedCue[], rating: Rating): PulseResult {
    if (rating !== "general") return "blocked";
    const contact = cues.find(cue => cue.group === "touch");
    if (contact) {
      if (!TouchResponse.supports(contact)) return "unsupported";
      if (!this.controller || !this.indices.size) return "not-ready";
      this.postureTime = 0;
      this.touch.trigger(contact);
      return "started";
    }
    const group = cues.map(cue => (appearance().edition === "08" ? reaction08(cue) : undefined) ?? motion(cue)).find(Boolean);
    if (!group) return "unsupported";
    const index = this.nextVariant.get(group) ?? 0;
    const result = this.controller?.playMotion(group, index) ?? "not-ready";
    if (result === "started" && ["nod", "tilt", "startle"].includes(group)) this.nextVariant.set(group, 1 - index);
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
    const face = expressionFor(c);
    const reserved = appearance().finish === "reserved";
    for (const [name, preset] of this.expressions) {
      const active = name === face;
      const length = active ? preset.FadeInTime : preset.FadeOutTime;
      const old = this.weights.get(name) ?? 0;
      const w = clamp(old + (active ? dt : -dt) / Math.max(length, 0.01));
      this.weights.set(name, w);
      if (!w) continue;
      // The persistent mood source can send a very weak cue for minutes.
      // Let it color the idle pose without turning it into a full reaction.
      const intensity = reserved && name !== "calm" ? clamp(c.emotion?.strength ?? 0.8) : 1;
      const weight = w * w * (3 - 2 * w) * gain * intensity;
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
    add("ParamEyeBallX", this.x * gain);
    add("ParamEyeBallY", this.y * gain);
    add("ParamAngleX", (this.x * 10 + 2.2 * Math.sin(0.86 * t) + (posture === "turn away" || posture === "head turn" ? 9 : 0)) * gain);
    add("ParamAngleY", (this.y * 8 + Math.sin(t * 1.38) - 3.6 * this.energy) * gain);
    add("ParamAngleZ", (this.tilt + Math.sin(t * 0.77) * 1.5) * gain);
    add("ParamBodyAngleX", (this.x * 2.5 + 0.65 * Math.sin(t * 0.6)) * gain);
    add("ParamBodyAngleY", (this.lean - 0.8 * this.energy) * gain);
    add("ParamWeight", 0.14 * Math.sin(0.46 * t) * gain);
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
      set("ParamMouthForm", clamp(rest + (mouth > 0 ? 0.96 : 0.4) * mouth, -0.93, 0.52));
      set("ParamSmirk", read("ParamSmirk") * 0.21);
      set("ParamCheek", Math.min(0.23, read("ParamCheek") * 0.25));
      set("ParamShine", read("ParamShine") * 0.24);
      set("ParamIrisSize", read("ParamIrisSize") * 0.6 - 0.045);
      for (const side of ["L", "R"]) {
        const lid = "ParamEye" + side + "Open";
        if (priority <= 1) set(lid, 1 - (1 - read(lid)) * 0.58);
        add("ParamBrow" + side + "Angle", 0.16);
        add("ParamBrow" + side + "Y", -0.056);
      }
    }
    const blush = this.indices.get("ParamBlush");
    if (blush !== undefined) {
      set("ParamBlush", blushAmount(appearance().blush, model.getParameterValueByIndex(blush), reserved));
    }
    this.touch.advance(dt);
    this.touch.apply(false, (id, value) => {
      if (id === "ParamEyeLOpen" || id === "ParamEyeROpen") {
        const i = this.indices.get(id);
        if (i !== undefined) model.multiplyParameterValueByIndex(i, 1 - clamp(value), 1);
      } else add(id, value);
    });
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
    this.showingTake = false;
    this.lastActivity = undefined;
    this.weights.clear();
    this.nextVariant.clear();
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
    this.caps = { parameterIds: [], maxRating: "general", supports };
    this.reset(0, "scene");
  }
}
