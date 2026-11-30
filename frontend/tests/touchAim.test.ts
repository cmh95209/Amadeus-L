import assert from "node:assert/strict";
import { readTouchFeedback, resolveTouchSpot, saveTouchFeedback } from "../src/touchAim";

const stage = { left: 40, top: 20, width: 300, height: 400 };
const press = (x: number, y: number, pointerType = "touch", rect = stage) => ({
  clientX: rect.left + rect.width * x,
  clientY: rect.top + rect.height * y,
  pointerType,
});

assert.equal(resolveTouchSpot(stage, press(0.671, 0.69)), "left_arm",
  "the arm box wins even though the hand center is closer");
assert.equal(resolveTouchSpot(stage, press(0.518, 0.253)), "left_cheek",
  "the later button wins where boxes overlap on the same layer");
assert.equal(resolveTouchSpot(stage, press(0.51, 0.275)), "lips");
assert.equal(resolveTouchSpot(stage, press(0.51, 0.275, "pen")), "lips");
assert.equal(resolveTouchSpot(stage, press(0.9, 0.5)), undefined);
assert.equal(resolveTouchSpot(stage, press(-0.01, 0.5)), undefined);
assert.equal(resolveTouchSpot(stage, press(0.51, 0.275, "mouse")), undefined);
assert.equal(resolveTouchSpot(stage, press(0.50, 0.255, "mouse")), "lips");

const tall = { ...stage, height: 600 };
const wide = { ...stage, height: 150 };
assert.equal(resolveTouchSpot(tall, press(0.53, 0.262, "touch", tall)), "lips");
assert.equal(resolveTouchSpot(wide, press(0.53, 0.262, "touch", wide)), "left_cheek");

const values = new Map<string, string>();
const storage = () => ({
  getItem: (key: string) => values.get(key) ?? null,
  setItem: (key: string, value: string) => { values.set(key, value); },
});
assert.equal(readTouchFeedback(storage), true);
saveTouchFeedback(false, storage);
assert.equal(readTouchFeedback(storage), false);
saveTouchFeedback(true, storage);
assert.equal(readTouchFeedback(storage), true);

const denied = () => { throw new Error("Storage is blocked"); };
const unavailable = () => ({ getItem: denied, setItem: denied });
assert.equal(readTouchFeedback(denied), true);
assert.equal(readTouchFeedback(unavailable), true);
assert.doesNotThrow(() => saveTouchFeedback(false, denied));
assert.doesNotThrow(() => saveTouchFeedback(false, unavailable));
