import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { AvatarBackend, ResolvedState } from "../src/avatar/backend";
import type { Liveliness } from "../src/avatar/contract";
import { REST_POSE } from "../src/avatar/microLife";
import { Kurisu04Backend, POSTURE_EVERY } from "../src/kurisu04/Kurisu04Backend";
import { gesturesFor, TALK_TUNABLES, TalkGestures } from "../src/kurisu04/talkGestures";

// Every gesture exists in its models and lasts as long as listed.
const folder = new URL("../public/live2d/", import.meta.url);
for (const manifest of ["Kurisu04/Kurisu04", "Kurisu08/Kurisu08-Holly", "Kurisu08/Kurisu08-Buttoned", "Kurisu08/Kurisu08-Open", "Kurisu08/Kurisu08-Classic"]) {
  const at = new URL(manifest + ".model3.json", folder);
  const motions = JSON.parse(readFileSync(at, "utf8")).FileReferences.Motions;
  for (const [group, index, seconds] of gesturesFor(manifest.startsWith("Kurisu04") ? "04" : "08")) {
    const file = motions[group]?.[index]?.File;
    assert.ok(file, `${manifest}: missing ${group}[${index}]`);
    const clip = JSON.parse(readFileSync(new URL(file, at), "utf8"));
    assert.ok(seconds >= clip.Meta.Duration && seconds < clip.Meta.Duration + 0.1, `${file} lasts ${clip.Meta.Duration} s`);
  }
}

// A steady "random" makes the timing repeatable.
let seed = 7;
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const STEP = 1 / 60;
function talk(seconds: number, level: Liveliness, options: { free?: (t: number) => boolean; speaking?: (t: number) => boolean; gestures?: TalkGestures } = {}) {
  const gestures = options.gestures ?? new TalkGestures(random);
  const played: { at: number; clip: string }[] = [], settled: number[] = [];
  for (let t = 0; t < seconds; t += STEP) {
    gestures.update(STEP, options.speaking?.(t) ?? true, options.free?.(t) ?? true, level,
      ([group, index]) => { played.push({ at: t, clip: group + index }); return true; }, () => settled.push(t));
  }
  return { played, settled, gestures };
}
const length = (clip: string) => gesturesFor("08").find(([group, index]) => group + index === clip)![2];

// A long line keeps her moving from its start to its end, and never repeats a clip at once.
for (const level of ["subtle", "lively"] as const) {
  const { played } = talk(54, level);
  assert.ok(played[0].at < 0.5, "she starts with her voice");
  const longest = TALK_TUNABLES.pause[level][1] + 2 * STEP;
  played.forEach(({ at, clip }, i) => {
    const next = played[i + 1];
    if (!next) return assert.ok(at + length(clip) + longest >= 54 - STEP);
    const still = next.at - at - length(clip);
    assert.ok(still >= 0 && still <= longest, `${level}: still for ${still.toFixed(2)} s`);
    assert.notEqual(next.clip, clip);
  });
  assert.ok(new Set(played.map(({ clip }) => clip)).size >= 6, "varied");
}
assert.deepEqual(talk(54, "off").played, [], "Off stays off");
assert.deepEqual(talk(20, "lively", { speaking: () => false }).played, [], "silent");

// The gesture ends with her voice.
const end = talk(10, "lively", { speaking: (t) => t < 5 });
assert.ok(end.played.every(({ at }) => at < 5));
assert.equal(end.settled.length, 1);
assert.ok(end.settled[0] - 5 < 2 * STEP);

// Her voice pauses while more of it is made: she moves again soon after, whatever was cut short.
for (let start = 0.5; start < 12; start += 0.7) {
  const gap = talk(20, "subtle", { speaking: (t) => t < start || t > start + 1 });
  const next = gap.played.find(({ at }) => at > start + 1)!;
  assert.ok(next.at - start - 1 <= TALK_TUNABLES.pause.subtle[1] + 0.1, `still for ${next.at - start - 1} s after a pause`);
}
// Idle weight shifts never cut each other short.
const shifts = gesturesFor("08").filter(([group]) => group === "Posture").map(([, , seconds]) => seconds);
assert.ok(Math.min(...Object.values(POSTURE_EVERY)) > Math.max(...shifts));

// Touches and reactions go first. She carries on after them.
const shared = talk(12, "subtle", { free: (t) => t < 2 || t > 6 });
assert.ok(shared.played.every(({ at }) => at < 2 || at > 6));
assert.ok(shared.played.some(({ at }) => at > 6 && at < 6 + TALK_TUNABLES.pause.subtle[0] + 0.1));

// A clip's body moves her more, its expression not at all. Everything eases out after her voice.
const ids = ["ParamAngleX", "ParamReachR", "ParamMouthForm", "ParamEyeBallX", "ParamSilence", "ParamA", "ParamBreath"];
const indices = new Map(ids.map((id, i) => [id, i]));
const rest = [0, 0, 0, 0, 1, 0, 0], clip = [6, 0.4, 0.8, 0.5, 0, 0.7, 0.3];
let values: number[] = [];
const rig = {
  getParameterDefaultValue: (i: number) => rest[i], getParameterMaximumValue: (i: number) => i ? 1 : 30, getParameterValueByIndex: (i: number) => values[i],
  setParameterValueByIndex: (i: number, value: number, weight = 1) => { values[i] += (value - values[i]) * weight; },
};
const shaped = new TalkGestures(random);
const shape = (seconds: number) => { for (let t = 0; t < seconds; t += STEP) { values = [...clip]; shaped.shape(rig, indices, STEP); } };
shape(1); assert.deepEqual(values, clip, "nothing changes without a gesture");
shaped.update(1, true, true, "subtle", () => true, () => {}); shape(1);
assert.ok(values[0] > 6 && values[0] < 30 && values[1] > 0.4 && values[1] < 1);
assert.deepEqual(values.slice(2), [0, 0, 1, 0, 0.3]);
shaped.update(STEP, false, true, "subtle", () => true, () => {}); shape(1);
assert.deepEqual(values, clip);

// Every value a gesture's clip moves is enlarged or muted. Only her breath is left as it is.
for (const [edition, manifest] of [["04", "Kurisu04/Kurisu04"], ["08", "Kurisu08/Kurisu08-Holly"], ["08", "Kurisu08/Kurisu08-Buttoned"]] as const) {
  const folder = new URL("../public/live2d/" + manifest.split("/")[0] + "/", import.meta.url);
  const motions = JSON.parse(readFileSync(new URL("../" + manifest + ".model3.json", folder), "utf8")).FileReferences.Motions;
  for (const [group, index] of gesturesFor(edition)) {
    const { Curves } = JSON.parse(readFileSync(new URL(motions[group][index].File, folder), "utf8"));
    const moved = (Curves as { Id: string }[]).map((curve) => curve.Id);
    const all = new Map(moved.map((id, i) => [id, i])), pose = moved.map(() => 0.3);
    const talk = new TalkGestures(random);
    talk.update(1, true, true, "subtle", () => true, () => {});
    talk.shape({ getParameterDefaultValue: () => 0, getParameterMaximumValue: () => 1, getParameterValueByIndex: (i) => pose[i],
      setParameterValueByIndex: (i, value) => { pose[i] = value; } }, all, 1);
    assert.deepEqual(moved.filter((_, i) => pose[i] === 0.3 && moved[i] !== "ParamBreath"), [], `${edition} ${group}[${index}]`);
  }
}

// The backend plays them as background clips while she speaks.
const backend = new Kurisu04Backend("full") as unknown as AvatarBackend<never>;
const calls: unknown[][] = [];
let priority = 1;
Object.assign(backend, { controller: {
  get motionPriority() { return priority; }, playMotion: (...args: unknown[]) => { calls.push(args); return "started"; },
  setSpeaking() {}, setLipSyncValue() {}, resetMotion() {},
} });
const state = (speaking: boolean): ResolvedState => ({
  epoch: 0, preferences: { adult: false, liveliness: "subtle" }, micro: REST_POSE,
  channels: speaking ? { speech: { group: "speech", speaking: true, level: 0.5 } } : {},
});
for (let t = 0; t < 3; t += STEP) backend.apply(state(true), STEP);
assert.ok(calls.length && calls.every((args) => args[2] === false && args[3] === true));
calls.length = 0; backend.apply(state(false), STEP);
assert.deepEqual(calls, [["Idle"]]);
calls.length = 0; priority = 2;
for (let t = 0; t < 10; t += STEP) backend.apply(state(true), STEP);
assert.deepEqual(calls, [], "a reaction is never cut short by a gesture");
console.log("PASS: gestures for a whole spoken line, both models, liveliness, touches and reactions first");
