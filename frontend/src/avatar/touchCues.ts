import { interactions, type InteractionName } from "../interactions";
import type { TouchSpot } from "../touchBursts";
import { isMenuSpot, menuSpotIsAdult, type MenuItemId, type TouchMenuMetadata } from "../touchMenu";
import type { CueId, Touch } from "./contract";

// TUNABLES
type TouchAction = readonly [CueId<"touchZone">, CueId<"touchKind">];
const SPOTS: Record<InteractionName, TouchAction> = {
  lips: ["lips", "tap"], left_cheek: ["cheek", "poke"], right_cheek: ["cheek", "poke"],
  left_breast: ["breasts", "tap"], right_breast: ["breasts", "tap"], chest: ["chest/tie", "tap"],
  head: ["head", "pat"], neck: ["neck", "tickle"], left_arm: ["arm", "poke"], right_arm: ["arm", "poke"],
  belly: ["belly", "rub"], left_hand: ["hand", "tap"], right_hand: ["hand", "tap"],
  left_waist: ["waist", "tap"], right_waist: ["waist", "tap"],
  left_shoulder: ["shoulder", "poke"], right_shoulder: ["shoulder", "poke"],
};
const MENU: Record<MenuItemId, TouchAction> = {
  hair_ruffle: ["hair", "ruffle"], nose: ["nose", "tap"], cheek_pinch: ["cheek", "pinch"],
  face_wipe: ["face", "stroke"], lean_in: ["eyes", "hold"], cheek_cup: ["cheek", "cup"],
  hair_tuck: ["hair", "stroke"], forehead_touch: ["forehead", "tap"], forehead_kiss: ["forehead", "kiss"],
  cheek_kiss: ["cheek", "kiss"], jaw_trace: ["jaw", "trace"], lips_trace: ["lips", "trace"], lips_kiss: ["lips", "kiss"],
  ear: ["ear", "kiss"], tie: ["tie", "hold"], hug: ["whole body", "hug"], side_hug: ["side", "hug"],
  shoulder_lean: ["your shoulder", "hold"], upper_back: ["upper back", "pat"], breasts_front: ["breasts", "caress"],
  bra_strap: ["bra strap", "intimate touch"], neck_kiss: ["neck", "kiss"], heart: ["heart", "hold"],
  back_hug: ["back", "hug"], spine: ["spine", "trace"], sleeve: ["sleeve", "hold"],
  high_five: ["palm", "high five"], fist_bump: ["fist", "fist bump"], fingers: ["fingers", "hand hold"],
  hand_kiss: ["hand", "kiss"], link_arms: ["arm", "hold"], hand_to_cheek: ["hand", "hold"], waist_arm: ["waist", "hold"],
  lower_back: ["lower back", "hold"], pull_close: ["waist", "hug"], knee: ["knee", "hold"], lower_thigh: ["lower thigh", "stroke"],
  thigh: ["thigh", "caress"], inner_thigh: ["inner thigh", "caress"], lap_pillow: ["lap", "hold"],
};
// Use an existing general spot for the delivery if an intimate menu pick is blocked.
const GENERAL_SPOT: Partial<Record<CueId<"touchZone">, InteractionName>> = {
  jaw: "left_cheek", ear: "left_cheek", lips: "left_cheek", cheek: "left_cheek", face: "left_cheek",
  neck: "neck", breasts: "chest", heart: "chest", chest: "chest", tie: "chest",
  "bra strap": "left_shoulder", back: "left_shoulder", spine: "left_shoulder", "upper back": "left_shoulder",
  waist: "left_waist", lap: "left_waist", "lower back": "left_waist",
  knee: "left_waist", "lower thigh": "left_waist", thigh: "left_waist", "inner thigh": "left_waist",
};

export function generalTouchSpot(cue: Touch): InteractionName {
  return Object.hasOwn(GENERAL_SPOT, cue.zone) ? GENERAL_SPOT[cue.zone] ?? "left_hand" : "left_hand";
}

export function makeTouchCue(
  legacySpot: TouchSpot, phase: Touch["phase"], motionGroup?: string, metadata?: TouchMenuMetadata,
): Touch {
  if (isMenuSpot(legacySpot)) {
    const id = legacySpot.slice("menu:".length) as MenuItemId;
    const [zone, kind] = MENU[id];
    return { group: "touch", zone, kind: menuSpotIsAdult(legacySpot, metadata) ? "intimate touch" : kind,
      phase, legacySpot, motionGroup };
  }
  const [zone, kind] = SPOTS[legacySpot];
  const side = legacySpot.startsWith("left_") ? "left" : legacySpot.startsWith("right_") ? "right" : undefined;
  const { left, top } = interactions[legacySpot].position;
  const point = { x: parseFloat(left) / 50 - 1, y: 1 - parseFloat(top) / 50 };
  return {
    group: "touch", zone, kind: phase === "quick" ? kind : zone === "lips" ? "intimate touch" : "hold",
    phase, side, point, legacySpot, motionGroup,
  };
}
