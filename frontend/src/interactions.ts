// Keep smaller spots above the base .touch-button z-index in styles.css.
const DETAIL_SPOT_Z_INDEX = 11;

/** Spot sides are hers, so her left is on the right side of the screen. */
export const interactions = {
  lips: {
    motion: "PokeReaction",
    label: "Touch her lips",
    position: { top: "25.5%", left: "50%", width: "4.5%", height: "3%", zIndex: DETAIL_SPOT_Z_INDEX },
    hold: true,
  },
  left_cheek: {
    motion: "PokeReaction",
    label: "Touch her left cheek",
    position: { top: "23.8%", left: "54%", width: "4.5%", height: "3.6%", zIndex: DETAIL_SPOT_Z_INDEX },
    hold: true,
  },
  right_cheek: {
    motion: "PokeReaction",
    label: "Touch her right cheek",
    position: { top: "23.8%", left: "46%", width: "4.5%", height: "3.6%", zIndex: DETAIL_SPOT_Z_INDEX },
    hold: true,
  },
  left_breast: {
    motion: "TapReaction",
    label: "Touch her left breast",
    position: { top: "45%", left: "56%", width: "9%", height: "7%", zIndex: DETAIL_SPOT_Z_INDEX },
    hold: true,
    recorded: true,
  },
  right_breast: {
    motion: "TapReaction",
    label: "Touch her right breast",
    position: { top: "45%", left: "44%", width: "9%", height: "7%", zIndex: DETAIL_SPOT_Z_INDEX },
    hold: true,
    recorded: true,
  },
  chest: {
    motion: "TapReaction",
    label: "Touch her chest",
    // All four values use the shared 600 x 800 character design space.
    position: { top: "38%", left: "50%", width: "12%", height: "5%" },
    hold: true,
    recorded: true,
  },

  head: {
    motion: "PatReaction",
    label: "Head Pat",
    // All four values use the shared 600 x 800 character design space.
    // 15% x 7.5% corresponds to 90 x 60 design pixels.
    position: { top: "11%", left: "50%", width: "25%", height: "7.5%" },
    hold: true,
    recorded: true,
  },
  neck: {
    motion: "NeckTickleReaction",
    label: "Tickle her neck",
    position: { top: "30%", left: "50%", width: "10%", height: "4.5%" },
    hold: true,
    recorded: true,
  },
  left_arm: {
    motion: "PokeReaction",
    label: "Poke her left arm",
    position: { top: "54%", left: "67%", width: "5%", height: "32%" },
    hold: true,
    recorded: true,
  },
  right_arm: {
    motion: "PokeReaction",
    label: "Poke her right arm",
    position: { top: "54%", left: "32%", width: "5%", height: "32%" },
    hold: true,
    recorded: true,
  },
  belly: {
    motion: "BellyRubReaction",
    label: "Rub her belly",
    position: { top: "66%", left: "50%", width: "18%", height: "13%" },
    hold: true,
    recorded: true,
  },
  // Spots follow her normal arms-down pose (the crossed "thinking" pose moves the hands).
  left_hand: {
    motion: "PokeReaction",
    label: "Touch her left hand",
    position: { top: "80%", left: "67.5%", width: "7%", height: "10%" },
    hold: true,
  },
  right_hand: {
    motion: "PokeReaction",
    label: "Touch her right hand",
    position: { top: "80%", left: "31.5%", width: "7%", height: "10%" },
    hold: true,
  },
  left_waist: {
    motion: "PokeReaction",
    label: "Touch the left side of her waist",
    position: { top: "57%", left: "60%", width: "5%", height: "7%" },
    hold: true,
  },
  right_waist: {
    motion: "PokeReaction",
    label: "Touch the right side of her waist",
    position: { top: "57%", left: "40%", width: "5%", height: "7%" },
    hold: true,
  },
  left_shoulder: {
    motion: "TapReaction",
    label: "Poke her left shoulder",
    position: { top: "33.5%", left: "61%", width: "11%", height: "6%" },
    hold: true,
    recorded: true,
  },
  right_shoulder: {
    motion: "TapReaction",
    label: "Poke her right shoulder",
    position: { top: "33.5%", left: "39%", width: "11%", height: "6%" },
    hold: true,
    recorded: true,
  },
};

export type InteractionName = keyof typeof interactions;

/** The motion a held spot plays while it is held. */
export const HOLD_MOTION = "PatReaction";

export function canHold(name: InteractionName): boolean {
  return "hold" in interactions[name];
}

/** Keep recording availability in sync with backend/chat_interactions.py. */
export function hasRecording(name: InteractionName): boolean {
  return "recorded" in interactions[name];
}
