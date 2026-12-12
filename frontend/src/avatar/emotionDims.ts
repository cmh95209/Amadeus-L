import { type CueId, type Emotion, type EmotionDimensions, VOCABULARY } from "./contract";

// TUNABLES
const NEUTRAL: EmotionDimensions = { valence: 0, energy: 0.35, confidence: 0.5 };
const profiles = [
  [0.5, 0.35, 0.65, ["content", "hopeful", "relieved", "grateful", "touched", "affectionate", "warm", "tender", "afterglow"]],
  [0.85, 0.65, 0.65, ["happy", "joyful", "amused", "laughing", "playful", "smitten", "lovestruck", "intimate bliss"]],
  [0.7, 0.85, 0.8, ["mischievous", "excited", "proud", "smug", "flirtatious", "seductive", "desirous", "enraptured"]],
  [0.4, 0.3, 0.7, ["sultry"]],
  [-0.2, 0.25, 0.4, ["missing you", "nostalgic", "wistful", "longing", "yearning"]],
  [0.15, 0.45, 0.25, ["shy", "bashful", "embarrassed", "flustered", "tsundere denial", "shy-aroused"]],
  [-0.35, 0.45, 0.55, ["pouting", "sulking", "skeptical", "possessive"]],
  [-0.4, 0.75, 0.85, ["defiant", "irritated", "annoyed", "exasperated", "jealous"]],
  [-0.8, 0.85, 0.8, ["angry", "disgusted", "contemptuous"]],
  [0.15, 0.5, 0.7, ["curious", "interested", "thoughtful", "focused", "serious", "determined"]],
  [0.05, 0.65, 0.4, ["awe", "confused", "realisation", "surprised"]],
  [-0.65, 0.25, 0.3, ["sad", "lonely", "melancholy", "hurt", "disappointed", "guilty", "ashamed", "apologetic"]],
  [-0.55, 0.65, 0.3, ["worried", "anxious", "nervous"]],
  [-0.8, 0.95, 0.15, ["scared", "panicked", "startled", "shocked"]],
  [0.65, 0.85, 0.45, ["aroused"]],
] as const satisfies readonly (readonly [number, number, number, readonly CueId<"emotion">[]])[];

const profileById = new Map<string, EmotionDimensions>(profiles.flatMap(([valence, energy, confidence, ids]) =>
  ids.map((id) => [id, { valence, energy, confidence }] as const)));
export const EMOTION_DIMS = Object.fromEntries(
  Object.values(VOCABULARY.emotion).flat().map((id) => [id, profileById.get(id) ?? NEUTRAL]),
);

export function clamp(value: number, min = 0, max = 1): number {
  return Math.min(max, Math.max(min, value));
}

export function emotionDimensions(cue: Emotion): EmotionDimensions | undefined {
  const base = Object.hasOwn(EMOTION_DIMS, cue.id) ? EMOTION_DIMS[cue.id] : undefined;
  const blend = cue.blend && profileById.get(cue.blend.id);
  if (!base && !blend && ![cue.valence, cue.energy, cue.confidence].some(Number.isFinite)) return;
  const strength = clamp(cue.strength ?? 1);
  const blendStrength = blend ? clamp(cue.blend?.strength ?? 0.5) : 0;
  const dimension = (key: keyof EmotionDimensions, min: number) => {
    const supplied = cue[key];
    if (supplied !== undefined && Number.isFinite(supplied)) return clamp(supplied, min);
    const value = (base ?? NEUTRAL)[key];
    const mixed = value + ((blend ?? NEUTRAL)[key] - value) * blendStrength;
    return NEUTRAL[key] + (mixed - NEUTRAL[key]) * strength;
  };
  return { valence: dimension("valence", -1), energy: dimension("energy", 0), confidence: dimension("confidence", 0) };
}
