import type { InteractionName } from "./interactions";
import type { TouchMode } from "./touchBursts";

export const TOUCH_MENU_TUNABLES = {
  MENU_HOLD_MS: 2500,
  showKey: "amadeus.showTouchMenu",
  gestureKey: "amadeus.touchMenuGesture",
  // "Mature content (18+ only)": keep the existing per-device setting.
  moreKey: "amadeus.moreTouchOptions",
  // Trust where the switch appears (matches backend touch_menu.HIDDEN_TRUST).
  moreTrust: 110,
  groups: {
    head: "Head and face",
    upper: "Neck and upper body",
    arms: "Arms and hands",
    waist: "Waist and legs",
  },
  spotRows: [
    ["head", "Head", "Pat her head", "Stroke her head", "head"],
    ["head", "Cheek", "Poke her cheek", "Caress her cheek", "left_cheek", "right_cheek"],
    ["head", "Lips", "Touch her lips", "Brush her lips", "lips"],
    ["upper", "Neck", "Tickle her neck", "Caress her neck", "neck"],
    ["upper", "Shoulder", "Poke her shoulder", "Massage her shoulder", "left_shoulder", "right_shoulder"],
    ["upper", "Chest", "Touch her chest", "Hold your hand over her chest", "chest"],
    ["upper", "Breast", "Brush her breast", "Touch her breast", "left_breast", "right_breast"],
    ["arms", "Arm", "Poke her arm", "Hold her arm", "left_arm", "right_arm"],
    ["arms", "Hand", "Touch her hand", "Hold her hand", "left_hand", "right_hand"],
    ["waist", "Belly", "Rub her belly", "Keep rubbing her belly", "belly"],
    ["waist", "Waist", "Touch her waist", "Hold her waist", "left_waist", "right_waist"],
  ],
  // Group, part, motion, labels and corresponding past-tense bubble lines.
  items: {
    hair_ruffle: ["head", "Hair", "PatReaction",
      "Ruffle her hair", "Smooth her hair down",
      "You ruffled her hair", "You smoothed her hair down for {1} s"],
    nose: ["head", "Nose", "PokeReaction",
      "Boop her nose", "Keep a fingertip on her nose",
      "You booped her nose", "You kept a fingertip on her nose for {1} s"],
    cheek_pinch: ["head", "Cheek", "PokeReaction",
      "Pinch her cheek", "Gently stretch her cheek",
      "You pinched her cheek", "You gently stretched her cheek for {1} s"],
    face_wipe: ["head", "Face", "TapReaction",
      "Wipe something off her face", "Slowly wipe her cheek with your thumb",
      "You wiped something off her face", "You slowly wiped her cheek with your thumb for {1} s"],
    lean_in: ["head", "Eyes", "TapReaction",
      "Lean in close to her face", "Gaze into her eyes",
      "You leaned in close to her face", "You gazed into her eyes for {1} s"],
    cheek_cup: ["head", "Cheek", "TapReaction",
      "Cup her cheek", "Hold her face in both hands",
      "You cupped her cheek", "You held her face in both hands for {1} s"],
    hair_tuck: ["head", "Hair", "PatReaction",
      "Tuck her hair behind her ear", "Rest your hand by her ear",
      "You tucked her hair behind her ear", "You rested your hand by her ear for {1} s"],
    forehead_touch: ["head", "Forehead", "TapReaction",
      "Touch your forehead to hers", "Rest your forehead on hers",
      "You touched your forehead to hers", "You rested your forehead on hers for {1} s"],
    forehead_kiss: ["head", "Forehead", "TapReaction",
      "Kiss her forehead", "Long kiss on her forehead",
      "You kissed her forehead", "You gave her forehead a long kiss for {1} s"],
    cheek_kiss: ["head", "Cheek", "TapReaction",
      "Kiss her cheek", "Lingering kiss on her cheek",
      "You kissed her cheek", "You lingered on a kiss to her cheek for {1} s"],
    jaw_trace: ["head", "Jaw", "TapReaction",
      "Trace her jawline", "Slowly trace her jawline",
      "You traced her jawline", "You slowly traced her jawline for {1} s"],
    lips_trace: ["head", "Lips", "TapReaction",
      "Trace her lips with a finger", "Slowly trace her lips",
      "You traced her lips with a finger", "You slowly traced her lips for {1} s"],
    lips_kiss: ["head", "Lips", "TapReaction",
      "Kiss her lips", "Deep, lingering kiss on her lips",
      "You kissed her lips", "You gave her lips a deep, lingering kiss for {1} s"],
    ear: ["head", "Ear", "NeckTickleReaction",
      "Kiss behind her ear", "Whisper close to her ear",
      "You kissed behind her ear", "You whispered close to her ear for {1} s"],
    tie: ["upper", "Tie", "TapReaction",
      "Straighten her tie", "Carefully adjust her tie",
      "You straightened her tie", "You carefully adjusted her tie for {1} s"],
    hug: ["upper", "Whole body", "TapReaction",
      "Give her whole body a quick hug", "Hold her whole body in a full embrace",
      "You gave her whole body a quick hug", "You held her whole body in a full embrace for {1} s"],
    side_hug: ["upper", "Side", "TapReaction",
      "Give her a side hug", "Keep your arm round her side",
      "You gave her a side hug", "You kept your arm round her side for {1} s"],
    shoulder_lean: ["upper", "Your shoulder", "TapReaction",
      "Let her lean on your shoulder", "Let her rest her head on your shoulder",
      "You let her lean on your shoulder", "You let her rest her head on your shoulder for {1} s"],
    upper_back: ["upper", "Upper back", "PatReaction",
      "Pat her upper back", "Rub her upper back",
      "You patted her upper back", "You rubbed her upper back for {1} s"],
    breasts_front: ["upper", "Breasts", "TapReaction",
      "Touch her breasts", "Caress her breasts sensually",
      "You touched her breasts", "You sensually caressed her breasts for {1} s"],
    bra_strap: ["upper", "Bra strap", "PokeReaction",
      "Snap her bra strap", "Play with her bra strap",
      "You snapped her bra strap", "You played with her bra strap for {1} s"],
    neck_kiss: ["upper", "Neck", "NeckTickleReaction",
      "Kiss her neck", "Nuzzle her neck",
      "You kissed her neck", "You nuzzled her neck for {1} s"],
    heart: ["upper", "Heart", "TapReaction",
      "Put your hand over her heart", "Feel her heartbeat through her chest",
      "You put your hand over her heart", "You felt her heartbeat through her chest for {1} s"],
    back_hug: ["upper", "Back", "TapReaction",
      "Hug her with her back against you", "Hold her with her back against you",
      "You hugged her with her back against you", "You held her with her back against you for {1} s"],
    spine: ["upper", "Spine", "NeckTickleReaction",
      "Trace down her spine", "Slowly trace down her spine",
      "You traced down her spine", "You slowly traced down her spine for {1} s"],
    sleeve: ["arms", "Sleeve", "PokeReaction",
      "Tug her sleeve", "Hold on to her sleeve",
      "You tugged her sleeve", "You held on to her sleeve for {1} s"],
    high_five: ["arms", "Palm", "TapReaction",
      "High-five her palm", "Press your palm to hers",
      "You high-fived her palm", "You pressed your palm to hers for {1} s"],
    fist_bump: ["arms", "Fist", "TapReaction",
      "Bump her fist", "Press your fist to hers",
      "You bumped her fist", "You pressed your fist to hers for {1} s"],
    fingers: ["arms", "Fingers", "TapReaction",
      "Lace your fingers with hers", "Hold her hand, fingers interlaced",
      "You laced your fingers with hers", "You held her hand, fingers interlaced for {1} s"],
    hand_kiss: ["arms", "Hand", "TapReaction",
      "Kiss the back of her hand", "Linger on a kiss to her hand",
      "You kissed the back of her hand", "You lingered on a kiss to her hand for {1} s"],
    link_arms: ["arms", "Arm", "TapReaction",
      "Link arms with her", "Walk arm in arm with her",
      "You linked arms with her", "You walked arm in arm with her for {1} s"],
    hand_to_cheek: ["arms", "Hand", "TapReaction",
      "Bring her hand to your cheek", "Hold her hand against your cheek",
      "You brought her hand to your cheek", "You held her hand against your cheek for {1} s"],
    waist_arm: ["waist", "Waist", "TapReaction",
      "Put your arm round her waist", "Keep your arm round her waist",
      "You put your arm round her waist", "You kept your arm round her waist for {1} s"],
    lower_back: ["waist", "Lower back", "TapReaction",
      "Put a hand on her lower back", "Keep your hand on her lower back",
      "You put a hand on her lower back", "You kept your hand on her lower back for {1} s"],
    pull_close: ["waist", "Waist", "TapReaction",
      "Pull her in by the waist", "Hold her against you by the waist",
      "You pulled her in by the waist", "You held her against you by the waist for {1} s"],
    knee: ["waist", "Knee", "TapReaction",
      "Put a hand on her knee", "Keep your hand on her knee",
      "You put a hand on her knee", "You kept your hand on her knee for {1} s"],
    lower_thigh: ["waist", "Lower thigh", "TapReaction",
      "Touch her lower thigh", "Stroke along her lower thigh",
      "You touched her lower thigh", "You stroked along her lower thigh for {1} s"],
    thigh: ["waist", "Thigh", "TapReaction",
      "Brush her thigh", "Caress her thigh",
      "You brushed her thigh", "You caressed her thigh for {1} s"],
    inner_thigh: ["waist", "Inner thigh", "TapReaction",
      "Brush her inner thigh", "Caress her inner thigh",
      "You brushed her inner thigh", "You caressed her inner thigh for {1} s"],
    lap_pillow: ["waist", "Lap", "PatReaction",
      "Let her rest her head on your lap", "Stroke her hair as she rests on your lap",
      "You let her rest her head on your lap", "You stroked her hair as she rested on your lap for {1} s"],
  },
} as const;

export type MenuItemId = keyof typeof TOUCH_MENU_TUNABLES.items;
export type MenuSpot = `menu:${MenuItemId}`;
export type TouchGesture = "quick" | "hold";

type MenuGroup = keyof typeof TOUCH_MENU_TUNABLES.groups;
type MenuRow = {
  group: MenuGroup;
  part: string;
  quick: string;
  hold: string;
  spots: readonly [InteractionName | MenuSpot, (InteractionName | MenuSpot)?];
};

export type TouchMenuMetadata = {
  hidden_trust: number;
  items: Partial<Record<MenuItemId, { min_trust: number; tier: string | null }>>;
};

export const touchMenuRows: MenuRow[] = [
  ...TOUCH_MENU_TUNABLES.spotRows.map(([group, part, quick, hold, ...spots]): MenuRow => ({
    group, part, quick, hold, spots,
  })),
  ...(Object.keys(TOUCH_MENU_TUNABLES.items) as MenuItemId[]).map((id): MenuRow => {
    const [group, part, , quick, hold] = TOUCH_MENU_TUNABLES.items[id];
    return { group, part, quick, hold, spots: [`menu:${id}`] };
  }),
];

export function isMenuSpot(spot: InteractionName | MenuSpot | "arm"): spot is MenuSpot {
  return spot.startsWith("menu:");
}

export function menuItemForSpot(spot: MenuSpot) {
  const id = spot.slice("menu:".length) as MenuItemId;
  if (!Object.hasOwn(TOUCH_MENU_TUNABLES.items, id)) return undefined;
  const [, , motion, , , quickBubble, holdBubble] = TOUCH_MENU_TUNABLES.items[id];
  return { motion, quickBubble, holdBubble };
}

export function menuSpotIsAdult(spot: MenuSpot, metadata?: TouchMenuMetadata): boolean {
  const item = metadata?.items[spot.slice("menu:".length) as MenuItemId];
  return !item || item.min_trust === metadata?.hidden_trust;
}

export function touchMenuAvailability(
  spot: InteractionName | MenuSpot, gesture: TouchGesture, trust: number,
  mode: TouchMode | null, metadata: TouchMenuMetadata | undefined, more = true,
) {
  if (isMenuSpot(spot)) {
    const item = metadata?.items[spot.slice("menu:".length) as MenuItemId];
    const locked = !!item && trust < item.min_trust;
    const hidden = menuSpotIsAdult(spot, metadata);
    return {
      visible: !!item && (!hidden || (more && !locked)),
      lockedTier: locked ? item.tier : null,
      naturalOnly: mode === "pre-recorded",
    };
  }
  const hidden = spot === "left_breast" || spot === "right_breast" || (spot === "lips" && gesture === "hold");
  return { visible: !hidden || (more && !!metadata && trust >= metadata.hidden_trust), lockedTier: null, naturalOnly: false };
}

export function readShowTouchMenu() {
  try { return localStorage.getItem(TOUCH_MENU_TUNABLES.showKey) !== "0"; }
  catch { return true; }
}

export function saveShowTouchMenu(show: boolean) {
  try { localStorage.setItem(TOUCH_MENU_TUNABLES.showKey, show ? "1" : "0"); }
  catch { /* The setting still works for this page. */ }
}

export function readMoreTouchOptions() {
  try { return localStorage.getItem(TOUCH_MENU_TUNABLES.moreKey) === "1"; }
  catch { return false; }
}

export function saveMoreTouchOptions(more: boolean) {
  try { localStorage.setItem(TOUCH_MENU_TUNABLES.moreKey, more ? "1" : "0"); }
  catch { /* The setting still works for this page. */ }
}

export function readTouchGesture(): TouchGesture {
  try { return localStorage.getItem(TOUCH_MENU_TUNABLES.gestureKey) === "hold" ? "hold" : "quick"; }
  catch { return "quick"; }
}

export function saveTouchGesture(gesture: TouchGesture) {
  try { localStorage.setItem(TOUCH_MENU_TUNABLES.gestureKey, gesture); }
  catch { /* The setting still works for this page. */ }
}
