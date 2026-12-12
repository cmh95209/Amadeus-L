import { VOCABULARY, type Cue, type Rating, type VocabularyGroup } from "./contract";

// TUNABLES
const ORDER = { general: 0, romantic: 1, adult: 2 } as const;
const GENERAL_CLIPS = new Set([
  "Idle", "Talk", "TapReaction", "PatReaction", "PokeReaction", "NeckTickleReaction", "BellyRubReaction",
]);
const ratings = new Map<string, Map<string, Rating>>(Object.entries(VOCABULARY).map(([group, tiers]) => [
  group,
  new Map<string, Rating>(Object.entries(tiers).flatMap(([rating, ids]) =>
    ids.map((id: string) => [id, rating as Rating] as const))),
]));

export function ratingOf(group: VocabularyGroup, id: string): Rating {
  return ratings.get(group)?.get(id) ?? "adult";
}

export function isKnownCueId(group: VocabularyGroup, id: string): boolean {
  return ratings.get(group)?.has(id) ?? false;
}

export function allowsRating(max: Rating, rating: Rating): boolean {
  return ORDER[rating] <= ORDER[max];
}

function highest(...values: Rating[]): Rating {
  if (values.includes("adult")) return "adult";
  return values.includes("romantic") ? "romantic" : "general";
}

export function cueRating(cue: Cue): Rating {
  switch (cue.group) {
    case "stageDirection":
      return cue.rating === "general" || cue.rating === "romantic" ? cue.rating : "adult";
    case "emotion":
      return highest(ratingOf("emotion", cue.id), cue.blend ? ratingOf("emotion", cue.blend.id) : "general");
    case "gaze":
      return highest(ratingOf("gazeTarget", cue.target ?? "user"), ratingOf("gazeMode", cue.mode ?? "steady"),
        ratingOf("eyeStyle", cue.eyeStyle ?? "normal"));
    case "touch":
      return highest(ratingOf("touchZone", cue.zone), ratingOf("touchKind", cue.kind), ratingOf("touchPhase", cue.phase),
        cue.motionGroup === undefined || GENERAL_CLIPS.has(cue.motionGroup) ? "general" : "adult");
    case "reaction":
      if (cue.id === "legacy motion") return cue.motionGroup && GENERAL_CLIPS.has(cue.motionGroup) ? "general" : "adult";
      return ratingOf("reaction", cue.id);
    case "physiology":
      return highest(...Object.keys(cue.signals).map((id) => ratingOf("physiology", id)));
    case "speech":
      return cue.viseme === undefined ? "general" : ratingOf("speech", cue.viseme);
    default:
      return ratingOf(cue.group, cue.id);
  }
}
