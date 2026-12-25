import type { ResolvedCue } from "../avatar/backend";

export type Edition = "04" | "08";
/** A motion group of the model and the variant in it. */
export type Clip = readonly [group: string, index: number];

// TUNABLES
// Which clips a cue can play. She takes them in turn, so a feeling does not always look the same.
const nod = ["nod", "nod:1"], tilt = ["tilt", "tilt:1"];
const BOTH: Record<string, readonly string[]> = {
  "gesture:nod": nod, "gesture:shake": ["shake"], "gesture:tilt": tilt, "gesture:wave": ["hello"],
  "gesture:bow": nod, "gesture:lean in": ["InThePicture"], "gesture:turn away": ["shy"],

  "reaction:startle": ["startle", "startle:1"], "reaction:flinch": ["startle:1", "startle"], "reaction:gasp": ["oh"],
  "reaction:laugh": ["giggle"], "reaction:chuckle": ["giggle"], "reaction:giggle": ["giggle"], "reaction:sigh": ["sigh"],
  "reaction:huff": ["shake"], "reaction:blush spike": ["Flustered"], "reaction:perk up": ["Brighten"],
  "reaction:greeting": ["hello"], "reaction:poke": ["notice", "startle"],

  "emotion:flustered": ["Flustered"], "emotion:embarrassed": ["Flustered"], "emotion:bashful": ["Flustered", "shy"],
  "emotion:shy": ["shy"], "emotion:playful": ["wink", "shy"], "emotion:mischievous": ["wink", "shy"], "emotion:smug": ["wink", "Pleased"],
  "emotion:laughing": ["giggle"], "emotion:joyful": ["giggle", "Brighten"], "emotion:amused": ["giggle", "wink"],
  "emotion:happy": ["Pleased", "wink", "Brighten"], "emotion:content": ["Pleased"], "emotion:grateful": ["Pleased"],
  "emotion:touched": ["Pleased"], "emotion:relieved": ["Pleased", "nod"], "emotion:affectionate": ["InThePicture", "Pleased"],
  "emotion:surprised": ["oh", "startle", "startle:1"], "emotion:shocked": ["oh", "startle:1"], "emotion:startled": ["startle", "startle:1"],
  "emotion:sad": ["sigh"], "emotion:lonely": ["sigh"], "emotion:melancholy": ["sigh"], "emotion:hurt": ["sigh"], "emotion:disappointed": ["sigh"],
  "emotion:worried": tilt, "emotion:confused": tilt, "emotion:skeptical": tilt, "emotion:curious": ["tilt", "Brighten", "tilt:1"],
  "emotion:irritated": ["shake"], "emotion:exasperated": ["shake"], "emotion:annoyed": ["shake"],

  "activity:looking at your picture": ["OnePhoto"], "activity:interrupted": ["NotReady"], "activity:greeting": ["hello"],
  "activity:saying goodbye": ["hello"], "activity:listening": tilt, "activity:perking up": ["Brighten"],
  "activity:reaching out": ["UpHere"], "activity:fidgeting": ["wink", "notice"], "activity:presenting": ["InThePicture"],
};
// Kurisu 08 brings eight clips of its own. They replace the lines above.
const UNDERTONE: Record<string, readonly string[]> = {
  "reaction:greeting": ["There", "hello"], "reaction:double blink": ["Blinked"],
  "emotion:skeptical": ["Really"], "emotion:confused": ["Really", "tilt"],
  "emotion:irritated": ["Enough"], "emotion:exasperated": ["Enough", "shake"],
  "emotion:bashful": ["BothDays", "Flustered", "shy"], "emotion:mischievous": ["wink", "Blinked"],
  "emotion:touched": ["You", "Pleased"], "emotion:affectionate": ["You", "InThePicture"],
  "activity:greeting": ["There"], "activity:listening": ["Listening"], "activity:presenting": ["SecondTake"],
};
// She plays these for herself. Anything that really happens cuts them short.
export const OWN_ACTIVITIES: ReadonlySet<string> = new Set(["reaching out", "fidgeting", "presenting"]);
const LEGACY: Record<string, string> = {
  TapReaction: "notice", PokeReaction: "startle", PatReaction: "Pleased", NeckTickleReaction: "giggle", BellyRubReaction: "tilt",
};

const parse = (name: string): Clip => {
  const [group, index] = name.split(":");
  return [group, Number(index ?? 0)];
};

export function clipsFor(cue: ResolvedCue, edition: Edition): readonly Clip[] {
  if (cue.group === "reaction" && cue.id === "legacy motion") {
    const group = LEGACY[cue.motionGroup ?? ""];
    return group ? [[group, 0]] : [];
  }
  if (cue.group === "posture") return cue.id === "head tilt" ? tilt.map(parse) : [["Posture", 0]];
  if (cue.group !== "gesture" && cue.group !== "reaction" && cue.group !== "emotion" && cue.group !== "activity") return [];
  const key = cue.group + ":" + cue.id;
  const names = (edition === "08" ? UNDERTONE[key] : undefined) ?? BOTH[key]
    ?? (cue.group === "emotion" ? nod : []);
  return names.map(parse);
}
