export type Outfit = "coat" | "jacket";
export type Finish = "reserved" | "original";
type Look = Readonly<{ outfit: Outfit; finish: Finish }>;

const KEY = "amadeus.kurisu04.appearance.v1";
function load(): Look {
  try {
    const item = JSON.parse(localStorage.getItem(KEY) ?? "null");
    return {
      outfit: item?.outfit === "jacket" ? "jacket" : "coat",
      finish: item?.finish === "original" ? "original" : "reserved",
    };
  } catch { return { outfit: "coat", finish: "reserved" }; }
}

// Changes are consumed on the next frame, without replacing the voice player
// or restarting the running motion.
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
