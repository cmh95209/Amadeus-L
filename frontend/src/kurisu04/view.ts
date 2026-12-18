import type { InteractionName } from "../interactions";

export type Mode = "full" | "portrait" | "classic";
export const MODE_KEY = "amadeus.kurisu04.view.v1";

export function readMode(): Mode {
  try {
    const choice = localStorage.getItem(MODE_KEY);
    if (choice === "portrait" || choice === "classic") return choice;
  } catch { /* storage can be disabled */ }
  return "full";
}

export const camera = {
  full: { zoom: 0.985, offsetY: 0 },
  // Fit the crown and both hand targets with room for the idle sway.
  portrait: { zoom: 1.72, offsetY: -0.74 },
};

// Rig coordinates, in units of one canvas width. Positive x is her left.
const regions: Partial<Record<InteractionName, [number, number, number, number]>> = {
  head: [0, 1.014, 0.277, 0.228],
  left_cheek: [0.064, 0.854, 0.093, 0.096],
  right_cheek: [-0.064, 0.854, 0.093, 0.096],
  left_shoulder: [0.163, 0.653, 0.136, 0.119],
  right_shoulder: [-0.163, 0.653, 0.136, 0.119],
  left_arm: [0.201, 0.316, 0.112, 0.535],
  right_arm: [-0.201, 0.316, 0.112, 0.535],
  left_hand: [0.222, -0.045, 0.1, 0.15],
  right_hand: [-0.222, -0.045, 0.1, 0.15],
};

export function spotPosition(mode: Exclude<Mode, "classic">, spot: InteractionName) {
  const bounds = regions[spot];
  if (!bounds) return;
  const [x, y, w, h] = bounds;
  const { zoom, offsetY } = camera[mode];
  const heightFactor = 100 * zoom * 4160 / 9800;
  const widthFactor = heightFactor * 4 / 3;
  const top = Math.max(0, 50 * (1 - offsetY) - (y + h / 2) * heightFactor);
  const bottom = Math.min(100, 50 * (1 - offsetY) - (y - h / 2) * heightFactor);
  if (bottom - top < 2) return;
  return {
    left: (50 + x * widthFactor) + "%", top: (top + bottom) / 2 + "%",
    width: w * widthFactor + "%", height: bottom - top + "%",
  };
}
