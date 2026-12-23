import { interactions } from "./interactions";
import type { InteractionName } from "./interactions";

export const TOUCH_AIM_TUNABLES = {
  maxDistanceWidthRatio: 0.12,
  dragSlopPx: 12,
  feedbackMs: 1000,
} as const;

type StageRect = Pick<DOMRectReadOnly, "left" | "top" | "width" | "height">;
type PressPoint = Pick<PointerEvent, "clientX" | "clientY" | "pointerType">;

const percent = (value: string) => parseFloat(value) / 100;
type SpotPosition = { left: string; top: string; width: string; height: string; zIndex?: number };

/** Hit areas of one model. A spot without a position cannot be aimed at. */
export function aimSpots(positionOf: (name: InteractionName) => SpotPosition | undefined) {
  // Match CSS hit order: higher layers win, then later buttons on the same layer.
  return (Object.keys(interactions) as InteractionName[]).flatMap((name) => {
    const position = positionOf(name);
    return position ? [{
      name, x: percent(position.left), y: percent(position.top),
      halfWidth: percent(position.width) / 2, halfHeight: percent(position.height) / 2,
      layer: position.zIndex ?? 0,
    }] : [];
  }).reverse().sort((a, b) => b.layer - a.layer);
}
const classicSpots = aimSpots((name) => interactions[name].position);

export function allowsNearestSpot(pointerType: string): boolean {
  return pointerType === "touch" || pointerType === "pen";
}

export function resolveTouchSpot(
  stage: StageRect, point: PressPoint, spots = classicSpots,
): InteractionName | undefined {
  if (stage.width <= 0 || stage.height <= 0) return;
  const x = (point.clientX - stage.left) / stage.width;
  const y = (point.clientY - stage.top) / stage.height;
  if (x < 0 || x > 1 || y < 0 || y > 1) return;

  const exact = spots.find((spot) =>
    Math.abs(x - spot.x) <= spot.halfWidth && Math.abs(y - spot.y) <= spot.halfHeight);
  if (exact || !allowsNearestSpot(point.pointerType)) return exact?.name;

  const maxDistance = stage.width * TOUCH_AIM_TUNABLES.maxDistanceWidthRatio;
  return spots.reduce<{ name?: InteractionName; distance: number }>((best, spot) => {
    const distance = Math.hypot((x - spot.x) * stage.width, (y - spot.y) * stage.height);
    return distance <= maxDistance && (best.name === undefined || distance < best.distance)
      ? { name: spot.name, distance } : best;
  }, { distance: maxDistance }).name;
}

const FEEDBACK_KEY = "amadeus.touchFeedback";
type TouchStorage = Pick<Storage, "getItem" | "setItem">;
const browserStorage = () => localStorage;

export function readTouchFeedback(getStorage: () => TouchStorage = browserStorage) {
  try { return getStorage().getItem(FEEDBACK_KEY) !== "0"; }
  catch { return true; }
}

export function saveTouchFeedback(enabled: boolean, getStorage: () => TouchStorage = browserStorage) {
  try { getStorage().setItem(FEEDBACK_KEY, enabled ? "1" : "0"); }
  catch { /* The current page can still use the preference. */ }
}
