import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import type { AvatarBackend, ResolvedCue, ResolvedState } from "../src/avatar/backend";
import { DEFAULT_PREFERENCES } from "../src/avatar/backend";
import type { Cue } from "../src/avatar/contract";
import { AvatarDirector } from "../src/avatar/director";
import { REST_POSE } from "../src/avatar/microLife";
import { moodCues } from "../src/avatar/moodSource";
import { cueRating } from "../src/avatar/ratings";
import { makeTouchCue } from "../src/avatar/touchCues";
import { interactions, type InteractionName } from "../src/interactions";
import { faceFor, loadFaces } from "../src/kurisu04/faces";
import { Kurisu04Backend } from "../src/kurisu04/Kurisu04Backend";
import { MODE_KEY, readMode, spotPosition } from "../src/kurisu04/view";
import { aimSpots, resolveTouchSpot } from "../src/touchAim";
import type { TouchSpot } from "../src/touchBursts";
import { TOUCH_MENU_TUNABLES, type MenuItemId } from "../src/touchMenu";

const base = new URL("../public", import.meta.url).href;
globalThis.fetch = async (input) => new Response(await readFile(new URL(base + String(input))));

// Kurisu 04 is the default. Only a saved choice changes it.
const values = new Map<string, string>();
const storage = { getItem: (key: string) => values.get(key) ?? null };
Object.defineProperty(globalThis, "localStorage", { configurable: true, value: storage });
assert.equal(readMode(), "portrait");
for (const mode of ["full", "classic", "portrait"] as const) {
  values.set(MODE_KEY, mode);
  assert.equal(readMode(), mode);
}
values.set(MODE_KEY, "unknown");
assert.equal(readMode(), "portrait");

// Every touch reaches her with the 18+ switch on. None of the adult ones does with it off.
const real = new Kurisu04Backend("portrait");
let reached: readonly ResolvedCue[] = [];
const backend = {
  capabilities: () => real.capabilities(), apply() {}, reset() {},
  playReaction: (cues: readonly ResolvedCue[]) => { reached = cues; return "started"; },
} as unknown as AvatarBackend<never>;
const director = new AvatarDirector(backend);
const metadata = { hidden_trust: 110, items: {} } as Parameters<typeof makeTouchCue>[3];
const spots: TouchSpot[] = [
  ...Object.keys(interactions) as InteractionName[],
  ...(Object.keys(TOUCH_MENU_TUNABLES.items) as MenuItemId[]).map((id) => `menu:${id}` as const),
];
let adultTouches = 0;
for (const spot of spots) for (const phase of ["quick", "hold_start"] as const) {
  const cue = makeTouchCue(spot, phase, undefined, metadata);
  director.setPreferences({ ...DEFAULT_PREFERENCES, adult: true });
  assert.ok(real.capabilities().supports(cue), `${spot} ${phase} has its own reaction`);
  assert.equal(director.openSource("touch", null).pulse(0, cue), "started", spot);
  assert.deepEqual(reached, [cue]);
  if (cueRating(cue) !== "adult") continue;
  adultTouches++;
  reached = [];
  director.setPreferences({ ...DEFAULT_PREFERENCES, adult: false });
  director.openSource("touch", null).pulse(0, cue);
  assert.ok(reached.every((part) => cueRating(part) !== "adult"), `${spot} stays behind the 18+ switch`);
}
assert.ok(adultTouches > 20);

// Each spot is centred on itself, for the mouse and for a finger.
const stage = { left: 0, top: 0, width: 570, height: 760 };
for (const mode of ["portrait", "full"] as const) {
  const aim = aimSpots((name) => spotPosition(mode, name));
  for (const spot of Object.keys(interactions) as InteractionName[]) {
    const position = spotPosition(mode, spot);
    assert.ok(position, `${mode} shows ${spot}`);
    for (const pointerType of ["mouse", "touch"]) {
      assert.equal(resolveTouchSpot(stage, {
        clientX: parseFloat(position.left) / 100 * stage.width,
        clientY: parseFloat(position.top) / 100 * stage.height, pointerType,
      }, aim), spot, `${mode} ${pointerType} ${spot}`);
    }
  }
}

// The mood arrives weak. Her face still has to say which mood it is.
const expressions = await loadFaces("/live2d/Kurisu04/", new AbortController().signal);
const FACE = ["MouthForm", "BrowLY", "BrowRY", "BrowLAngle", "BrowRAngle", "EyeLOpen", "EyeROpen"].map((id) => "Param" + id);
const ids = [...new Set([...FACE, ...[...expressions.values()].flatMap((face) => face.Parameters.map(({ Id }) => Id))])];
function pose(cues: readonly Cue[]) {
  const rig = new Kurisu04Backend("portrait");
  const now: number[] = [];
  const model = {
    getParameterValueByIndex: (i: number) => now[i],
    setParameterValueByIndex: (i: number, value: number, weight = 1) => { now[i] += (value - now[i]) * weight; },
    addParameterValueByIndex: (i: number, value: number) => { now[i] += value; },
    multiplyParameterValueByIndex: (i: number, value: number, weight = 1) => { now[i] *= 1 + (value - 1) * weight; },
  };
  const inside = rig as unknown as {
    indices: Map<string, number>; expressions: typeof expressions;
    state: ResolvedState; animate(model: unknown, priority: number, dt: number): void;
  };
  inside.indices = new Map(ids.map((id, i) => [id, i]));
  inside.expressions = expressions;
  const step = (next: readonly Cue[], seconds: number) => {
    const channels: ResolvedState["channels"] = {};
    for (const cue of next) if (cue.group === "emotion" || cue.group === "activity") Object.assign(channels, { [cue.group]: cue });
    inside.state = { epoch: 0, channels, preferences: { liveliness: "subtle", adult: false }, micro: { ...REST_POSE, eyeOpen: 1 } };
    ids.forEach((id, i) => { now[i] = /Eye[LR]Open/.test(id) ? 1 : 0; });
    inside.animate(model, 1, seconds);
    return { face: faceFor(channels).face, values: FACE.map((id) => now[ids.indexOf(id)]) };
  };
  return { step, ...step(cues, 10) };
}
const still = { mood: 0, irritation: 0, worry: 0, playfulness: 0 };
// 15 is the weakest mood that is sent at all.
for (const level of [15, 50, 100]) {
  const looks = Object.entries({
    calm: pose([]),
    happy: pose(moodCues({ ...still, mood: level })),
    sad: pose(moodCues({ ...still, mood: -level })),
    worried: pose(moodCues({ ...still, worry: level })),
    irritated: pose(moodCues({ ...still, irritation: level })),
  });
  assert.deepEqual(looks.map(([, look]) => look.face), ["calm", "pleased", "sad", "worried", "annoyed"]);
  looks.forEach(([name, look], i) => looks.slice(i + 1).forEach(([other, next]) => {
    const distance = Math.hypot(...look.values.map((value, k) => value - next.values[k]));
    assert.ok(distance > 0.2, `${name} and ${other} look alike at ${level} (${distance.toFixed(2)})`);
  }));
}

// She still looks thoughtful while thinking in a low mood, at the usual strength.
const thinking: Cue = { group: "activity", id: "thinking" };
const mood = moodCues({ ...still, mood: -15 });
assert.equal(pose([...mood, thinking]).face, "thinking");
assert.deepEqual(pose([...mood, thinking]).values, pose([thinking]).values);
assert.equal(pose([...mood, { group: "activity", id: "waiting for your reply" }]).face, "sad");

// A mood that ends only fades. It never gets stronger first.
const rest = pose([]).values;
const recovering = pose(mood);
const away = (values: number[]) => Math.abs(values[FACE.indexOf("ParamBrowLAngle")] - rest[FACE.indexOf("ParamBrowLAngle")]);
let last = away(recovering.values);
assert.ok(last > 0.2);
for (let i = 0; i < 40; i++) {
  const next = away(recovering.step([], 1 / 60).values);
  assert.ok(next <= last + 1e-6, "a fading mood flares up");
  last = next;
}
assert.ok(last < 0.02);
console.log("PASS: Kurisu 04 default view, touch coverage, 18+ gate, aiming and distinct mood faces");
