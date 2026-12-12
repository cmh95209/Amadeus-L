import type { Cue, CueId, Emotion, Gaze, Physiology, Posture } from "./contract";
import { ratingOf } from "./ratings";

// TUNABLES
const emotion = (id: CueId<"emotion">): Emotion => ({ group: "emotion", id });
const posture = (id: CueId<"posture">): Posture => ({ group: "posture", id });
const blush: Physiology = { group: "physiology", signals: { blush: 0.55 } };
const avoid: Gaze = { group: "gaze", mode: "avoiding", target: "away L" };
const affectionate = emotion("affectionate");
const tender = emotion("tender");
const flustered = emotion("flustered");
const lean = posture("lean in");
const inviting = { group: "social", id: "inviting closeness" } as const;
const FALLBACKS: Partial<Record<Cue["group"], Record<string, readonly Cue[]>>> = {
  activity: {
    "intimate closeness": [{ group: "activity", id: "cuddling" }],
    foreplay: [{ group: "activity", id: "cuddling" }],
    sex: [{ group: "activity", id: "cuddling" }],
    climax: [flustered, blush],
    "afterglow resting": [{ group: "activity", id: "pillow talk" }],
    cuddling: [tender, lean],
    "leaning on you": [tender, lean],
    "holding hands": [affectionate],
    "pillow talk": [tender, posture("relaxed")],
    "waiting for your reply": [{ group: "activity", id: "listening" }],
    reading: [{ group: "gaze", target: "down" }],
    sleepy: [{ group: "physiology", signals: { "eyelid heaviness": 0.5 } }],
    dozing: [{ group: "physiology", signals: { "eyelid heaviness": 0.8 } }],
    asleep: [{ group: "gaze", eyeStyle: "closed peaceful" }],
  },
  emotion: {
    smitten: [affectionate, blush], lovestruck: [affectionate, blush], tender: [affectionate],
    longing: [emotion("wistful")], yearning: [emotion("missing you")],
    flirtatious: [emotion("smitten")], seductive: [emotion("smitten")], sultry: [tender],
    aroused: [flustered, blush], desirous: [emotion("longing")], "shy-aroused": [flustered, blush],
    possessive: [emotion("jealous")], enraptured: [emotion("lovestruck")],
    "intimate bliss": [tender], afterglow: [tender],
    "tsundere denial": [emotion("embarrassed"), avoid],
  },
  posture: {
    "head on your shoulder": [lean, tender], "leaning against you": [lean, tender],
    "arching back": [posture("lean back")], "pressing close": [posture("leaning against you")],
    straddling: [posture("sitting")], "lying back": [posture("lying down")],
    "provocative pose": [inviting],
  },
  social: {
    flirting: [{ group: "social", id: "teasing" }], "inviting closeness": [affectionate, lean],
    seducing: [{ group: "social", id: "flirting" }], "sensual teasing": [{ group: "social", id: "flirting" }],
    submissive: [emotion("shy")], dominant: [emotion("determined")],
  },
  physiology: {
    "arousal flush": [blush], "heavy breathing": [{ group: "physiology", signals: { "breath depth": 0.6 } }],
    panting: [{ group: "physiology", signals: { "breath speed": 0.7 } }],
    trembling: [{ group: "physiology", signals: { shivering: 0.6 } }],
    "heart racing": [{ group: "physiology", signals: { "breath speed": 0.45 } }],
    "weak knees": [flustered], "climax peak": [blush], "post-climax calm": [emotion("relieved")],
  },
  reaction: {
    "soft moan face": [{ group: "reaction", id: "sigh", variant: "relief" }],
    shudder: [{ group: "reaction", id: "shiver" }],
    "gasp of pleasure": [{ group: "reaction", id: "gasp" }],
    "melt into touch": [tender], "kiss received": [{ group: "gesture", id: "blow kiss" }],
    laugh: [emotion("laughing")], giggle: [emotion("amused")], chuckle: [emotion("amused")],
    gasp: [emotion("surprised")], startle: [emotion("startled")], flinch: [emotion("startled"), avoid],
    huff: [emotion("annoyed")], "blush spike": [blush], "perk up": [emotion("interested")],
  },
  gesture: {
    "deep kiss": [{ group: "gesture", id: "kiss" }],
    kiss: [{ group: "gesture", id: "blow kiss" }],
    "blow kiss": [lean, affectionate],
    "tight embrace": [{ group: "gesture", id: "hug" }],
    "caress herself": [posture("hugging herself")], "lip bite": [flustered],
    "beckon in": [inviting], "pull you closer": [inviting],
    "heart hands": [affectionate], "reach for you": [lean, affectionate],
    nuzzle: [lean, tender], "hold hand": [tender], hug: [lean, tender],
    "hand to chin": [{ group: "activity", id: "thinking" }],
  },
};

export function cueFallbacks(cue: Cue): readonly Cue[] {
  switch (cue.group) {
    case "gaze": {
      const target = cue.target === "at your lips" ? "down" : cue.target;
      const mode = cue.mode === "locked intense" ? "steady" : cue.mode;
      const eyeStyle = cue.eyeStyle === "bedroom eyes" || cue.eyeStyle === "half-lidded haze" ? "heavy-lidded"
        : cue.eyeStyle === "eyes rolling back" ? "closed peaceful" : cue.eyeStyle;
      return target === cue.target && mode === cue.mode && eyeStyle === cue.eyeStyle ? [] : [{ ...cue, target, mode, eyeStyle }];
    }
    case "physiology": {
      const [first] = Object.entries(cue.signals);
      if (!first) return [];
      const [id, strength] = first;
      return (FALLBACKS.physiology?.[id] ?? []).map((fallback) => fallback.group === "physiology"
        ? { ...fallback, signals: Object.fromEntries(Object.entries(fallback.signals)
          .map(([key, value]) => [key, (value ?? 0) * (strength ?? 0)])) }
        : fallback);
    }
    case "touch":
      if (cue.legacySpot === "left_breast" || cue.legacySpot === "right_breast") {
        if (cue.zone === "breasts") return [{ ...cue, zone: "chest/tie", legacySpot: "chest", kind: cue.phase === "quick" ? "tap" : "hold" }];
      }
      if (cue.legacySpot === "lips" && cue.kind === "intimate touch") return [{ ...cue, kind: "hold" }];
      return cue.kind === "kiss" ? [{ group: "gesture", id: "blow kiss" }] : [];
    case "speech":
      return cue.viseme && ratingOf("speech", cue.viseme) === "adult" ? [{ ...cue, viseme: undefined }] : [];
    case "stageDirection":
      return [];
    default:
      return Object.hasOwn(FALLBACKS[cue.group] ?? {}, cue.id) ? FALLBACKS[cue.group]![cue.id] : [];
  }
}
