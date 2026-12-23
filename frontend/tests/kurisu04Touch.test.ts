import assert from "node:assert/strict";
import type { Touch } from "../src/avatar/contract";
import { makeTouchCue } from "../src/avatar/touchCues";
import { spotPosition } from "../src/kurisu04/view";
import { TouchResponse } from "../src/kurisu04/TouchResponse";
import { TOUCH_MENU_TUNABLES } from "../src/touchMenu";
import { TouchHold, TOUCH_TUNABLES } from "../src/touchBursts";

function sample(layer: TouchResponse) {
  const values: Record<string, number> = {};
  for (const secondary of [false, true]) layer.apply(secondary, (id, value) => {
    assert.equal(secondary, /^Param(Hair|Tie|Breeze)/.test(id));
    assert.ok(Number.isFinite(value));
    assert.ok(!/MouthOpen|LipPose|Silence/.test(id));
    assert.ok(!Object.hasOwn(values, id));
    values[id] = value;
  });
  return values;
}
const contact = makeTouchCue("left_hand", "hold_start");
const release = makeTouchCue("left_hand", "hold_release");
const layer = new TouchResponse();
for (const zone of ["hand", "arm", "shoulder", "hair", "cheek", "leg"] as const) {
  const read = (side: Touch["side"]) => {
    layer.reset();
    layer.trigger({ ...contact, zone, side });
    layer.advance(0.42);
    return sample(layer);
  };
  const a = read("left"), b = read("right");
  assert.ok(a.ParamAngleX && a.ParamAngleX === -b.ParamAngleX);
  assert.equal(a.ParamEyeBallX, -b.ParamEyeBallX);
  if (zone === "hand") {
    assert.equal(a.ParamCurlL, b.ParamCurlR);
    assert.ok(a.ParamCurlL > 0.7 && !a.ParamCurlR && !b.ParamCurlL);
  }
  if (zone === "cheek") assert.ok(a.ParamEyeLOpen > a.ParamEyeROpen && b.ParamEyeLOpen < b.ParamEyeROpen);
  if (zone === "hair") assert.equal(a.ParamHairSide, -b.ParamHairSide);
  if (zone === "leg") assert.ok(a.ParamHeelL > 0 && b.ParamHeelR > 0);
}
// A short press and a quick cue should leave the same lingering cheek pose.
for (const side of ["left", "right"] as const) {
  const spot = side === "left" ? "left_cheek" : "right_cheek";
  for (const phase of ["hold_start", "quick"] as const) {
    layer.reset();
    layer.trigger(makeTouchCue(spot, phase));
    layer.advance(0.08);
    if (phase === "hold_start") layer.trigger(makeTouchCue(spot, "hold_release"));
    layer.advance(0.92);
    assert.ok(Math.abs(sample(layer).ParamAngleX) > 9);
    layer.advance(0.45);
    const returning = Math.abs(sample(layer).ParamAngleX);
    assert.ok(returning > 3 && returning < 7);
    layer.advance(0.7);
    assert.ok(!layer.active);
  }
  const hand = spotPosition("portrait", side === "left" ? "left_hand" : "right_hand");
  assert.ok(hand);
  assert.ok(parseFloat(hand.height) > 10);
  assert.ok(parseFloat(hand.top) + parseFloat(hand.height) / 2 < 98);
  assert.equal(parseFloat(hand.left) > 50, side === "left");
}
// Pinches and cheek cups keep their shorter timing.
for (const kind of ["pinch", "cup"] as const) {
  layer.trigger({ ...makeTouchCue("left_cheek", "quick"), kind });
  layer.advance(1.15);
  assert.ok(!layer.active);
}

// Direct holds can outlive both the chat cap and its cooldown.
layer.reset();
layer.trigger(contact);
layer.advance(5);
const held = sample(layer);
assert.ok(held.ParamCurlL > 0.7);
layer.trigger(makeTouchCue("right_hand", "hold_release"));
layer.advance(1);
assert.ok(layer.active);
const before = sample(layer);
layer.trigger(release);
assert.deepEqual(sample(layer), before);
layer.advance(0.23);
assert.ok(sample(layer).ParamCurlL > 0 && sample(layer).ParamCurlL < before.ParamCurlL);
layer.advance(0.4);
assert.ok(!layer.active);
assert.deepEqual(sample(layer), {});

// A switch preserves the previous frame, then drops the old arm.
layer.trigger(contact);
layer.advance(0.4);
const previous = sample(layer);
layer.trigger(makeTouchCue("right_cheek", "hold_start"));
assert.deepEqual(sample(layer), previous);
layer.advance(0.4);
assert.ok(!sample(layer).ParamCurlL && sample(layer).ParamEyeROpen > 0);
layer.reset();
assert.deepEqual(sample(layer), {});

// Short mouse clicks and keyboard clicks both get a legible response.
for (const phase of ["hold_start", "quick"] as const) {
  layer.trigger({ ...contact, phase });
  if (phase === "hold_start") layer.trigger(release);
  layer.advance(0.24);
  assert.ok(sample(layer).ParamCurlL > 0.5);
  layer.advance(1);
  assert.ok(!layer.active);
}
const menu = makeTouchCue("menu:upper_back", "hold_start", undefined,
  { hidden_trust: 110, items: { upper_back: { min_trust: 0, tier: null } } });
layer.trigger({ ...menu, durationMs: TOUCH_MENU_TUNABLES.MENU_HOLD_MS });
layer.advance(2.46);
assert.ok(sample(layer).ParamAngleX > 16);
layer.advance(0.7);
assert.ok(!layer.active);

function atHalfSecond(fps: number) {
  layer.reset();
  layer.trigger({ ...contact, zone: "hair" });
  for (let i = 0; i < fps / 2; i++) layer.advance(1 / fps);
  return sample(layer);
}
const slow = atHalfSecond(24), fast = atHalfSecond(120);
for (const id of Object.keys(slow)) assert.ok(Math.abs(slow[id] - fast[id]) < 1e-8);

let ms = 0;
const hold = new TouchHold({ now: () => ms, set: () => assert.fail("delayed live pose"), clear: () => assert.fail() });
const events: string[] = [];
const begin = () => hold.start("head", () => events.push("start"), () => events.push("end"));
begin();
assert.deepEqual(events, ["start"]);
ms += 55;
assert.equal(hold.release("head"), undefined);
assert.equal(hold.consumeClick("head"), false);
begin();
ms += 5000;
assert.equal(hold.release("head"), TOUCH_TUNABLES.holdCapMs);
assert.equal(hold.consumeClick("head"), true);
assert.equal(hold.consumeClick("head"), false);
begin();
hold.cancel();
hold.cancel();
assert.deepEqual(events, ["start", "end", "start", "end", "start", "end"]);
console.log("PASS: Kurisu 04 touch symmetry, timing, blending, release and cancellation");
