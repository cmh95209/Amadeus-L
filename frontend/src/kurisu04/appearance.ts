export type Outfit = "buttoned" | "coat" | "jacket";
export type Finish = "reserved" | "original";
export type Blush = "auto" | "clear" | "soft" | "warm";
type Look = Readonly<{
  edition: "08" | "04";
  outfit: Outfit;
  finish: Finish;
  quality: "4k" | "8k";
  blush: Blush;
}>;

const KEY = "amadeus.kurisu08.appearance.v1";
const PREVIOUS = "amadeus.kurisu04.appearance.v1";
const defaults: Look = { edition: "08", outfit: "buttoned", finish: "reserved", quality: "4k", blush: "auto" };
function load(): Look {
  try {
    // Read the 04 preference without changing it, so returning to 04 is safe.
    const item = JSON.parse(localStorage.getItem(KEY) ?? localStorage.getItem(PREVIOUS) ?? "{}");
    return {
      edition: item.edition === "04" ? "04" : "08",
      outfit: item.outfit === "jacket" || item.outfit === "coat" ? item.outfit : "buttoned",
      finish: item.finish === "original" ? "original" : "reserved",
      quality: item.quality === "8k" ? "8k" : "4k",
      blush: ["clear", "soft", "warm"].includes(item.blush) ? item.blush : "auto",
    };
  } catch { return defaults; }
}

let current = load();
const listeners = new Set<() => void>();
export function appearance() { return current; }
export function observeAppearance(notify: () => void) {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
}
export function changeAppearance(change: Partial<Look>) {
  current = { ...current, ...change };
  try { localStorage.setItem(KEY, JSON.stringify(current)); } catch { /* session only */ }
  listeners.forEach(notify => notify());
}

export function modelPath(look = current) {
  if (look.edition === "04") return "/live2d/Kurisu04/Kurisu04.model3.json";
  const rig = { jacket: "Classic", coat: "Open", buttoned: "Buttoned" }[look.outfit];
  return "/live2d/Kurisu08/Kurisu08-" + rig + ".model3.json";
}

// The 04 clothes, both lighting options and blush are applied in place.
export function rigKey() {
  return current.edition === "04" ? "04" : modelPath() + ":" + current.quality;
}

export function blushAmount(mode: Blush, animated: number, reserved: boolean) {
  switch (mode) {
    case "clear": return 0;
    case "soft": return 0.36;
    case "warm": return 0.72;
    case "auto": return reserved ? animated * 0.38 : animated;
  }
}
