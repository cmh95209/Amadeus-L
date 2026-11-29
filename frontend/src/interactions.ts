/** Add buttons here; motion names match groups in kurisu.model3.json. */
export const interactions = {
  chest: {
    motion: "TapReaction",
    label: "Special touch",
    // All four values use the shared 600 x 800 character design space.
    position: { top: "45%", left: "50%", width: "30%", height: "10.5%" },
  },

  head: {
    motion: "PatReaction",
    label: "Head Pat",
    // All four values use the shared 600 x 800 character design space.
    // 15% x 7.5% corresponds to 90 x 60 design pixels.
    position: { top: "11%", left: "50%", width: "25%", height: "7.5%" },
  },
  neck: {
    motion: "NeckTickleReaction",
    label: "Tickle her neck",
    position: { top: "30%", left: "50%", width: "10%", height: "4.5%" },
  },
  left_arm: {
    motion: "PokeReaction",
    label: "Poke her left arm",
    position: { top: "54%", left: "32%", width: "5%", height: "32%" },
  },
  right_arm: {
    motion: "PokeReaction",
    label: "Poke her right arm",
    position: { top: "54%", left: "67%", width: "5%", height: "32%" },
  },
  belly: {
    motion: "BellyRubReaction",
    label: "Rub her belly",
    position: { top: "66%", left: "50%", width: "18%", height: "13%" },
  },
  // Spots follow her normal arms-down pose (the crossed "thinking" pose moves the hands).
  // Hands and waist can be held down (Natural mode only; Pre-recorded plays the motion).
  left_hand: {
    motion: "PokeReaction",
    label: "Touch her left hand",
    position: { top: "80%", left: "31.5%", width: "7%", height: "10%" },
    hold: true,
  },
  right_hand: {
    motion: "PokeReaction",
    label: "Touch her right hand",
    position: { top: "80%", left: "67.5%", width: "7%", height: "10%" },
    hold: true,
  },
  left_waist: {
    motion: "PokeReaction",
    label: "Touch her waist",
    position: { top: "57%", left: "40%", width: "5%", height: "7%" },
    hold: true,
  },
  right_waist: {
    motion: "PokeReaction",
    label: "Touch her waist",
    position: { top: "57%", left: "60%", width: "5%", height: "7%" },
    hold: true,
  },
  left_shoulder: {
    motion: "TapReaction",
    label: "Poke her shoulder",
    position: { top: "33.5%", left: "39%", width: "11%", height: "6%" },
  },
  right_shoulder: {
    motion: "TapReaction",
    label: "Poke her shoulder",
    position: { top: "33.5%", left: "61%", width: "11%", height: "6%" },
  },
};

export type InteractionName = keyof typeof interactions;

/** The motion a held spot plays while it is held. */
export const HOLD_MOTION = "PatReaction";

export function canHold(name: InteractionName): boolean {
  return "hold" in interactions[name];
}
