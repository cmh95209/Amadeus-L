import assert from "node:assert/strict";
import { touchLines } from "../src/touchMessages";
import { touchMenuAvailability, touchMenuRows, TOUCH_MENU_TUNABLES } from "../src/touchMenu";
import type { MenuItemId, TouchMenuMetadata } from "../src/touchMenu";

const TOUCH_MENU_TEST_TUNABLES = {
  languages: ["ar", "de", "en", "es", "fr", "hi", "id", "ja", "ko", "ms", "pt-pt", "pt", "ru", "ta", "th", "vi", "zh"],
  keys: ["Touch menu", "Show touch menu", "More touch options (NSFW)", "Quick", "Hold", "Natural only", "Left", "Right", "Close"],
  trust: {
    hidden_trust: 110,
    items: {
      tie: { min_trust: 0, tier: null },
      hair_ruffle: { min_trust: 60, tier: "Familiar" },
      cheek_pinch: { min_trust: 80, tier: "Close" },
      lean_in: { min_trust: 85, tier: "Trusted" },
      hug: { min_trust: 99, tier: "Special" },
      jaw_trace: { min_trust: 110, tier: "Special" },
    },
  } satisfies TouchMenuMetadata,
} as const;

const { trust } = TOUCH_MENU_TEST_TUNABLES;
for (const id of Object.keys(trust.items) as (keyof typeof trust.items & MenuItemId)[]) {
  const { min_trust, tier } = trust.items[id];
  const spot = `menu:${id}` as const;
  if (min_trust > 0) {
    const locked = touchMenuAvailability(spot, "quick", min_trust - 1, "natural", trust);
    assert.equal(locked.visible, min_trust < trust.hidden_trust, id);
    assert.equal(locked.lockedTier, tier, id);
  }
  assert.deepEqual(touchMenuAvailability(spot, "hold", min_trust, "natural", trust),
    { visible: true, lockedTier: null, naturalOnly: false }, id);
  assert.deepEqual(touchMenuAvailability(spot, "quick", min_trust, "pre-recorded", trust),
    { visible: true, lockedTier: null, naturalOnly: true }, id);
}

for (const mode of ["natural", "pre-recorded"] as const) {
  for (const spot of ["left_breast", "right_breast", "lips"] as const) {
    assert.equal(touchMenuAvailability(spot, "hold", 109, mode, trust).visible, false);
    assert.deepEqual(touchMenuAvailability(spot, "hold", 110, mode, trust),
      { visible: true, lockedTier: null, naturalOnly: false });
  }
  assert.equal(touchMenuAvailability("lips", "quick", 0, mode, trust).visible, true);
  assert.equal(touchMenuAvailability("left_breast", "quick", 109, mode, trust).visible, false);
  assert.equal(touchMenuAvailability("right_breast", "quick", 110, mode, trust).visible, true);
  assert.deepEqual(touchMenuAvailability("head", "quick", 0, mode, undefined),
    { visible: true, lockedTier: null, naturalOnly: false });
}

// "More touch options (NSFW)" Off hides every level-110 touch, even at 110 trust; the rest stay as they are.
for (const mode of ["natural", "pre-recorded"] as const) {
  assert.equal(touchMenuAvailability("menu:jaw_trace", "quick", 110, mode, trust, false).visible, false);
  assert.equal(touchMenuAvailability("menu:jaw_trace", "quick", 110, mode, trust, true).visible, true);
  assert.equal(touchMenuAvailability("menu:hug", "quick", 110, mode, trust, false).visible, true);
  assert.equal(touchMenuAvailability("menu:hug", "quick", 90, mode, trust, false).visible, true);
  for (const spot of ["left_breast", "right_breast"] as const) {
    assert.equal(touchMenuAvailability(spot, "quick", 110, mode, trust, false).visible, false);
  }
  assert.equal(touchMenuAvailability("lips", "hold", 110, mode, trust, false).visible, false);
  assert.equal(touchMenuAvailability("lips", "quick", 110, mode, trust, false).visible, true);
}

const translate = (key: string, vars?: Record<string, string>) => key.replace("{1}", vars?.["1"] ?? "{1}");
assert.deepEqual(touchLines([
  { spot: "menu:hair_ruffle", count: 1 },
  { spot: "menu:hair_ruffle", count: 1, hold_ms: TOUCH_MENU_TUNABLES.MENU_HOLD_MS },
], translate, "en"), ["You ruffled her hair", "You smoothed her hair down for 2.5 s"]);

const keys = new Set([
  ...TOUCH_MENU_TEST_TUNABLES.keys,
  ...Object.values(TOUCH_MENU_TUNABLES.groups),
  ...touchMenuRows.flatMap(({ part, quick, hold }) => [part, quick, hold]),
  ...Object.values(TOUCH_MENU_TUNABLES.items).flatMap((item) => item.slice(5)),
]);
const catalogs = import.meta.glob<{ page: Record<string, string> }>(
  "../src/lang/*.json", { eager: true, import: "default" },
);
for (const language of TOUCH_MENU_TEST_TUNABLES.languages) {
  const { page } = catalogs[`../src/lang/${language}.json`];
  for (const key of keys) {
    assert.ok(Object.hasOwn(page, key) && page[key].trim(), `${language}: ${key}`);
    if (key.includes("{1}")) assert.ok(page[key].includes("{1}"), `${language}: missing duration in ${key}`);
  }
}
