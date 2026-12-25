// TUNABLES
export const AVATAR_VERSION = 1;

export const VOCABULARY = {
  activity: {
    general: [
      "idle", "relaxed", "bored", "daydreaming", "sleepy", "dozing", "asleep", "waking up", "stretching", "yawning",
      "listening", "thinking", "speaking", "interrupted", "waiting for your reply", "perking up", "greeting", "saying goodbye",
      "looking at your picture", "reading", "writing diary", "watching screen", "searching", "working", "diagnosing",
      "presenting", "done", "waiting", "missing you", "reaching out", "eating", "drinking", "humming", "fidgeting",
    ],
    romantic: ["cuddling", "leaning on you", "holding hands", "pillow talk"],
    adult: ["intimate closeness", "foreplay", "sex", "climax", "afterglow resting"],
  },
  emotion: {
    general: [
      "content", "happy", "joyful", "amused", "laughing", "playful", "mischievous", "excited", "hopeful", "proud", "smug",
      "relieved", "grateful", "touched", "awe", "affectionate", "warm", "missing you", "nostalgic", "wistful", "shy",
      "bashful", "embarrassed", "flustered", "tsundere denial", "pouting", "sulking", "defiant", "curious", "interested",
      "thoughtful", "focused", "serious", "determined", "confused", "skeptical", "realisation", "sad", "lonely", "melancholy",
      "hurt", "disappointed", "guilty", "ashamed", "apologetic", "worried", "anxious", "nervous", "scared", "panicked",
      "startled", "surprised", "shocked", "irritated", "annoyed", "exasperated", "angry", "jealous", "disgusted", "contemptuous",
    ],
    romantic: ["smitten", "lovestruck", "tender", "longing", "yearning"],
    adult: ["flirtatious", "seductive", "sultry", "aroused", "desirous", "shy-aroused", "possessive", "enraptured", "intimate bliss", "afterglow"],
  },
  gazeTarget: {
    general: ["user", "screen", "picture", "chat box", "cursor", "touched spot", "down", "up", "away L", "away R", "far", "closed"],
    adult: ["at your lips"],
  },
  gazeMode: { general: ["steady", "wandering", "avoiding", "glance"], adult: ["locked intense"] },
  eyeStyle: {
    general: ["wide", "normal", "narrowed", "heavy-lidded", "closed peaceful", "closed smile"],
    adult: ["bedroom eyes", "half-lidded haze", "eyes rolling back"],
  },
  posture: {
    general: ["upright", "relaxed", "slouch", "head tilt", "head turn", "lean in", "lean back", "turn away", "arms folded",
      "chin in hand", "hands on hips", "hands behind back", "hugging herself", "sitting", "lying down"],
    romantic: ["head on your shoulder", "leaning against you"],
    adult: ["arching back", "pressing close", "straddling", "lying back", "(partly) undressed", "provocative pose"],
  },
  social: {
    general: ["attentive", "welcoming", "reassuring", "encouraging", "agreeing", "disagreeing", "skeptical stare", "teasing",
      "shy deflect", "hiding embarrassment", "sulking", "cold shoulder", "reserved", "showing off", "apologising"],
    romantic: ["flirting", "inviting closeness"],
    adult: ["seducing", "sensual teasing", "submissive", "dominant"],
  },
  physiology: {
    general: ["blush", "breath speed", "breath depth", "sweat", "tears", "eyelid heaviness", "pupil size", "energy",
      "cold/hot", "shivering", "tense"],
    adult: ["arousal flush", "heavy breathing", "panting", "trembling", "heart racing", "weak knees", "climax peak", "post-climax calm"],
  },
  reaction: {
    // Internal greeting and poke cues bridge app actions. Internal legacy motion is clip-rated.
    general: ["startle", "flinch", "gasp", "laugh", "giggle", "chuckle", "sigh", "huff", "yawn", "shiver", "blush spike",
      "double blink", "perk up", "tearing up", "sniffle", "gulp", "greeting", "poke"],
    adult: ["soft moan face", "shudder", "gasp of pleasure", "melt into touch", "kiss received", "legacy motion"],
  },
  gesture: {
    general: ["nod", "shake", "tilt", "wave", "point", "beckon", "shrug", "facepalm", "thumbs up", "clap", "cover face",
      "hand to chin", "play with hair", "adjust collar", "fist pump", "cross arms", "hands on hips", "bow", "stretch",
      "lean in", "turn away", "stick out tongue"],
    romantic: ["blow kiss", "heart hands", "reach for you", "nuzzle", "hold hand", "hug"],
    adult: ["kiss", "deep kiss", "tight embrace", "caress herself", "lip bite", "undress", "beckon in", "pull you closer"],
  },
  touchZone: {
    general: ["head", "hair", "forehead", "face", "cheek", "nose", "ear", "jaw", "lips", "neck", "shoulder", "arm",
      "sleeve", "hand", "fingers", "chest/tie", "belly", "back/spine", "waist", "lap", "leg", "knee", "whole body",
      "eyes", "chest", "tie", "side", "back", "upper back", "spine", "palm", "fist", "pompom"],
    romantic: ["your shoulder", "lower back", "lower thigh", "thigh"],
    adult: ["breasts", "inner thigh", "hips", "intimate areas", "bra strap", "heart"],
  },
  touchKind: {
    general: ["tap", "pat", "poke", "tickle", "rub", "stroke", "hold", "squeeze", "pinch", "ruffle", "cup", "trace",
      "high five", "fist bump", "hug"],
    romantic: ["kiss", "hand hold"],
    adult: ["caress", "grope", "intimate touch"],
  },
  touchPhase: { general: ["quick", "hold_start", "hold_release"] },
  speech: { general: ["speaking", "mouth openness", "a", "i", "u", "e", "o", "whisper", "timing"] },
} as const;

import type { TouchSpot } from "../touchBursts";

export type Rating = "general" | "romantic" | "adult";
export type Extension = `x:${string}:${string}`;
export type VocabularyGroup = keyof typeof VOCABULARY;
type KnownIds<Group extends VocabularyGroup> =
  (typeof VOCABULARY)[Group][keyof (typeof VOCABULARY)[Group]];
export type CueId<Group extends VocabularyGroup> = Extract<KnownIds<Group>, readonly string[]>[number] | Extension;

export type Liveliness = "off" | "subtle" | "lively";
export type AvatarPreferences = { liveliness: Liveliness; adult: boolean };
export type Point = { x: number; y: number };
// Strengths, energy and confidence are 0..1. Valence is -1..1.
export type EmotionDimensions = { valence: number; energy: number; confidence: number };
type Strength = { strength?: number };
export type Activity = { group: "activity"; id: CueId<"activity"> };
export type Emotion = Strength & Partial<EmotionDimensions> & {
  group: "emotion";
  id: CueId<"emotion">;
  blend?: Strength & { id: CueId<"emotion"> };
};
export type Gaze = {
  group: "gaze";
  target?: CueId<"gazeTarget">;
  mode?: CueId<"gazeMode">;
  eyeStyle?: CueId<"eyeStyle">;
  point?: Point;
};
export type Posture = Strength & { group: "posture"; id: CueId<"posture"> };
export type Social = Strength & { group: "social"; id: CueId<"social"> };
export type Physiology = { group: "physiology"; signals: Partial<Record<CueId<"physiology">, number>> };
export type Reaction = Strength & {
  group: "reaction";
  id: CueId<"reaction">;
  variant?: "relief" | "annoyed" | "tired";
  motionGroup?: string;
};
export type Gesture = Strength & { group: "gesture"; id: CueId<"gesture"> };
export type Touch = {
  group: "touch";
  zone: CueId<"touchZone">;
  kind: CueId<"touchKind">;
  phase: CueId<"touchPhase">;
  /** Menu holds have a known duration. Direct presses end on hold_release. */
  durationMs?: number;
  side?: "left" | "right";
  point?: Point;
  legacySpot?: TouchSpot;
  motionGroup?: string;
};
export type Speech = {
  group: "speech";
  speaking: boolean;
  level: number;
  utteranceId?: string | number;
  mediaTimeMs?: number;
  viseme?: "a" | "i" | "u" | "e" | "o" | Extension;
  whisper?: boolean;
};
export type StageDirection = { group: "stageDirection"; text: string; rating: Rating };

export type Cue = Activity | Emotion | Gaze | Posture | Social | Physiology | Reaction | Gesture | Touch | Speech | StageDirection;
export type AvatarChannel = Cue["group"] | "emotionDimensions";
