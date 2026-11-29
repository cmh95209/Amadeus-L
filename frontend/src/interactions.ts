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
    position: { top: "58%", left: "32%", width: "5%", height: "40%" },
  },
  right_arm: {
    motion: "PokeReaction",
    label: "Poke her right arm",
    position: { top: "58%", left: "67%", width: "5%", height: "40%" },
  },
  belly: {
    motion: "BellyRubReaction",
    label: "Rub her belly",
    position: { top: "65%", left: "50%", width: "25%", height: "15%" },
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
