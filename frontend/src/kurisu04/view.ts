import { interactions, type InteractionName } from "../interactions";

export type Mode = "full" | "portrait" | "classic";
export const MODE_KEY = "amadeus.kurisu04.view.v1";

export function readMode(): Mode {
  try {
    const choice = localStorage.getItem(MODE_KEY);
    if (choice === "full" || choice === "classic") return choice;
  } catch { /* storage can be disabled */ }
  return "portrait";
}

export const camera = {
  full: { zoom: 0.985, offsetY: 0 },
  // Fit the crown and both hand targets with room for the idle sway.
  portrait: { zoom: 1.72, offsetY: -0.74 },
};

// Rig coordinates, in units of one canvas width. Positive x is her left.
const regions: Record<InteractionName, [number, number, number, number]> = {
  head: [0, 1.014, 0.277, 0.228],
  lips: [0, 0.822, 0.05, 0.032],
  neck: [0, 0.742, 0.1, 0.066],
  chest: [0, 0.625, 0.13, 0.08],
  left_breast: [0.062, 0.525, 0.1, 0.1],
  right_breast: [-0.062, 0.525, 0.1, 0.1],
  belly: [0, 0.34, 0.13, 0.15],
  left_waist: [0.1, 0.33, 0.06, 0.1],
  right_waist: [-0.1, 0.33, 0.06, 0.1],
  left_cheek: [0.064, 0.854, 0.093, 0.096],
  right_cheek: [-0.064, 0.854, 0.093, 0.096],
  left_shoulder: [0.163, 0.653, 0.136, 0.119],
  right_shoulder: [-0.163, 0.653, 0.136, 0.119],
  left_arm: [0.201, 0.316, 0.112, 0.535],
  right_arm: [-0.201, 0.316, 0.112, 0.535],
  left_hand: [0.222, -0.045, 0.1, 0.15],
  right_hand: [-0.222, -0.045, 0.1, 0.15],
};

// Holly's hat adds 550 px above the 9800 px canvas, shifting body coordinates down by 275 px.
const HOLLY_CANVAS_HEIGHT = 10350;
const HOLLY_Y_SHIFT = 275 / 4160;
const POMPOM_REGION: readonly [number, number, number, number] = [-0.192, 1.03, 0.162, 0.167];

function projectRegion(mode: Exclude<Mode, "classic">, region: readonly [number, number, number, number], holly: boolean, zIndex?: number) {
  const [x, rawY, w, h] = region;
  const y = holly ? rawY - HOLLY_Y_SHIFT : rawY;
  const { zoom, offsetY } = camera[mode];
  const heightFactor = 100 * zoom * 4160 / (holly ? HOLLY_CANVAS_HEIGHT : 9800);
  const widthFactor = heightFactor * 4 / 3;
  const top = Math.max(0, 50 * (1 - offsetY) - (y + h / 2) * heightFactor);
  const bottom = Math.min(100, 50 * (1 - offsetY) - (y - h / 2) * heightFactor);
  // Mostly outside this view.
  if (bottom - top < h * heightFactor / 2) return;
  return {
    left: (50 + x * widthFactor) + "%", top: (top + bottom) / 2 + "%",
    width: w * widthFactor + "%", height: bottom - top + "%",
    zIndex,
  };
}

export function spotPosition(mode: Exclude<Mode, "classic">, spot: InteractionName, holly = false) {
  // Same layers as Classic: small face and body spots sit above large ones.
  return projectRegion(mode, regions[spot], holly, (interactions[spot].position as { zIndex?: number }).zIndex);
}

export function pompomPosition(mode: Exclude<Mode, "classic">) {
  return projectRegion(mode, POMPOM_REGION, true, 11);
}
