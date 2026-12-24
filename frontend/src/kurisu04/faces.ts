import type { ResolvedState } from "../avatar/backend";
import { clamp, emotionDimensions } from "../avatar/emotionDims";
import { appearance } from "./appearance";

export type Expression = {
  FadeInTime: number;
  FadeOutTime: number;
  Parameters: { Id: string; Value: number; Blend: "Multiply" | "Overwrite" }[];
};
const AUTHORED = ["calm", "pleased", "thinking", "annoyed", "flustered", "working", "waiting", "alert", "soft", "proud"] as const;
const UNDERTONE = ["Listening", "Really", "Enough", "Relief"] as const;
type Undertone = typeof UNDERTONE[number];
type Added = "sad" | "worried";
export type Face = typeof AUTHORED[number] | Added | Undertone;

// TUNABLES
const FACE_TUNABLES = {
  // How much of a face shows at each liveliness. "Off" keeps the authored motions only.
  presence: { off: 0, subtle: 0.66, lively: 1 },
  // While a clip plays, the clip leads.
  clipShare: 0.22,
  // Mood levels arrive weak (0.08 to 0.55). This curve keeps them readable in Reserved.
  reservedCurve: 0.25,
  reservedBoost: 1.4,
  pleasedFrom: 0.35,
  worriedFrom: -0.2,
};
// The model has no low faces of its own: its "soft" one smiles. Left and right brows differ a little.
const ADDED: Record<Added, Record<string, number>> = {
  sad: {
    MouthForm: -0.75, Smirk: 0, Cheek: 0.05, Shine: 0.45, IrisSize: 0.04, Focus: -0.4, EyeROpen: 0.56, EyeLOpen: 0.54,
    BrowRY: -0.12, BrowLY: -0.08, BrowRAngle: -1, BrowLAngle: -1, BrowRForm: -0.3, BrowLForm: -0.3, BrowRX: 0.1, BrowLX: 0.12,
  },
  worried: {
    MouthForm: -0.42, Smirk: -0.06, Cheek: 0.03, Shine: 0.4, IrisSize: -0.35, Focus: 0.4, EyeROpen: 1, EyeLOpen: 1,
    BrowRY: 0.75, BrowLY: 0.66, BrowRAngle: -1, BrowLAngle: -1, BrowRForm: 0.2, BrowLForm: 0.2, BrowRX: 0.45, BrowLX: 0.5,
  },
};
// Head and gaze that go with a face, eased in and out by the backend. Same sizes as the idle sway.
export const FACE_POSES: Partial<Record<Face, { x: number; y: number; tilt: number; gazeY: number }>> = {
  sad: { x: 2, y: -9, tilt: 3, gazeY: -0.3 },
  worried: { x: -2, y: 2, tilt: -5, gazeY: 0 },
  annoyed: { x: 7, y: -3, tilt: -2, gazeY: 0.1 },
};
const EMOTION_FACES: [Face, readonly string[]][] = [
  ["flustered", ["flustered", "shy", "bashful", "embarrassed"]],
  ["proud", ["proud", "smug", "determined"]],
  ["annoyed", ["angry", "annoyed", "irritated", "exasperated", "pouting", "sulking", "defiant", "jealous", "disgusted", "contemptuous"]],
  ["alert", ["startled", "surprised", "shocked", "excited", "curious"]],
  ["thinking", ["focused", "serious", "thoughtful", "skeptical"]],
  ["sad", ["sad", "lonely", "melancholy", "hurt", "disappointed", "guilty", "ashamed", "apologetic", "missing you", "wistful"]],
  ["worried", ["worried", "anxious", "nervous", "scared", "panicked"]],
];
const ACTIVITY_FACES: [Face, readonly string[]][] = [
  ["thinking", ["thinking", "looking at your picture"]],
  ["working", ["working", "writing diary", "searching", "reading"]],
  ["waiting", ["waiting", "waiting for your reply"]],
  ["soft", ["listening"]], ["alert", ["perking up"]], ["pleased", ["greeting"]], ["calm", ["relaxed"]],
];

const flat = (rows: [Face, readonly string[]][]) => new Map(rows.flatMap(([face, ids]) => ids.map(id => [id, face] as const)));
const emotionFaces = flat(EMOTION_FACES);
export const activityFaces = flat(ACTIVITY_FACES);
// What she is doing right now shows over her background mood.
const BUSY = new Set<Face | undefined>(["thinking", "working", "alert"]);

// Both rigs share the 04 presets. Only 08 provides the four extra files.
export async function loadFaces(root: string, signal: AbortSignal, edition: "04" | "08" = "04"): Promise<Map<Face, Expression>> {
  const presets = AUTHORED.map(name => ({ name, folder: root }));
  const extra = edition === "08" ? UNDERTONE.map(name => ({ name, folder: "/live2d/Kurisu08/" })) : [];
  const authored = await Promise.all([...presets, ...extra].map(async ({ name, folder }) => {
    const response = await fetch(folder + "expressions/" + name + ".exp3.json", { signal });
    if (!response.ok) throw new Error("Could not load expression " + name);
    return [name, await response.json() as Expression] as const;
  }));
  const added = Object.entries(ADDED).map(([name, values]) => [name as Added, {
    FadeInTime: 0.29, FadeOutTime: 0.47,
    Parameters: Object.entries(values).map(([id, Value]) => ({
      Id: "Param" + id, Value, Blend: id.endsWith("Open") ? "Multiply" as const : "Overwrite" as const,
    })),
  }] as const);
  return new Map<Face, Expression>([...authored, ...added]);
}

const undertoneEmotions = new Map<string, Undertone>([
  ["skeptical", "Really"], ["confused", "Really"],
  ["exasperated", "Enough"], ["irritated", "Enough"], ["relieved", "Relief"],
]);

type Look = { face: Face; strength: number };

/** Her face, and how strongly she feels it. An activity has no strength of its own. */
export function faceFor(channels: ResolvedState["channels"], loaded?: ReadonlyMap<Face, Expression>): Look {
  const strength = clamp(channels.emotion?.strength ?? 0.8);
  const activity = activityFaces.get(channels.activity?.id ?? "");
  if (activity && BUSY.has(activity)) return { face: activity, strength: 0.8 };
  // Consult the loaded rig rather than an outfit preference that may have
  // changed while a new model is loading. Busy activities still take priority.
  const emotion = channels.emotion?.id ?? "";
  const extra = !emotion && channels.activity?.id === "listening" ? "Listening" : undertoneEmotions.get(emotion);
  if (extra && loaded?.has(extra)) return { face: extra, strength };
  const named = emotionFaces.get(emotion);
  if (named) return { face: named, strength };
  const face = activity === "soft" && appearance().finish === "reserved" ? "calm" : activity;
  if (face && face !== "calm") return { face, strength: 0.8 };
  // The kind of emotion picks the face. facePresence() handles how strong it is.
  const valence = (channels.emotion ? emotionDimensions({ ...channels.emotion, strength: 1 }) : channels.emotionDimensions?.dimensions)?.valence ?? 0;
  return { face: valence > FACE_TUNABLES.pleasedFrom ? "pleased" : valence < FACE_TUNABLES.worriedFrom ? "worried" : "calm", strength };
}

/** Share of a face to draw this frame, before its own fade. */
export function facePresence({ face, strength }: Look, state: ResolvedState, inClip: boolean): number {
  const share = FACE_TUNABLES.presence[state.preferences.liveliness] * (inClip ? FACE_TUNABLES.clipShare : 1);
  if (face === "calm" || appearance().finish !== "reserved") return share;
  return clamp(share * strength ** FACE_TUNABLES.reservedCurve * FACE_TUNABLES.reservedBoost);
}
