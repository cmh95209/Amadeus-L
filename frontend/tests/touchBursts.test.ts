import assert from "node:assert/strict";
import { TOUCH_TUNABLES, TouchBursts, TouchHold } from "../src/touchBursts";
import type { TouchBurst } from "../src/touchBursts";
import { latestRealUserId, mergeTouchRows, touchLines } from "../src/touchMessages";
import type { MemoryMessage } from "../src/api";
import ja from "../src/lang/ja.json";
import fr from "../src/lang/fr.json";

function setup() {
  type Timer = ReturnType<typeof setTimeout>;
  let now = 0;
  let sequence = 0;
  const timers = new Map<Timer, { at: number; run: () => void }>();
  const clock = {
    now: () => now,
    set: (run: () => void, delay: number) => {
      const timer = ++sequence as unknown as Timer;
      timers.set(timer, { at: now + delay, run });
      return timer;
    },
    clear: (timer: Timer) => { timers.delete(timer); },
  };
  return {
    bursts: new TouchBursts(clock),
    hold: new TouchHold(clock),
    advance(ms: number, runTimers = true) {
      now += ms;
      if (runTimers) {
        for (const job of timers.values()) {
          if (job.at <= now) job.run();
        }
      }
    },
  };
}

{
  const { hold, bursts, advance } = setup();
  const got: TouchBurst[][] = [];
  hold.start("left_hand", () => {});
  advance(TOUCH_TUNABLES.holdCapMs + 1);
  hold.cancel("left_hand");
  assert.equal(hold.release("left_hand"), undefined);
  assert.equal(hold.consumeClick("left_hand"), false);
  bursts.tap("left_hand", (batch) => got.push(batch));
  advance(TOUCH_TUNABLES.windowMs);
  assert.equal(got[0][0].hold_ms, undefined);
  assert.equal(got[0][0].count, 1);

  hold.start("left_hand", () => {});
  advance(TOUCH_TUNABLES.holdCapMs + 1);
  assert.equal(hold.release("left_hand"), TOUCH_TUNABLES.holdCapMs);
  assert.equal(hold.consumeClick("left_hand"), true);
  assert.equal(hold.consumeClick("left_hand"), false);
}

{
  const real = { role: "user", id: 4, content: "Hi." };
  const pair = [
    { role: "user", id: 5, content: "", is_touch: true },
    { role: "assistant", id: 6, content: "Hey.", is_touch: true },
  ];
  const draft: MemoryMessage = { role: "user", content: "Next message" };
  const shown = mergeTouchRows([real, draft], pair, new Set());
  assert.deepEqual(shown, [real, ...pair, draft]);
  assert.equal(mergeTouchRows(shown, pair, new Set()), shown);
  assert.equal(latestRealUserId(shown), real.id);
  assert.equal(latestRealUserId(pair), 0);
  assert.deepEqual(mergeTouchRows([real], pair, new Set([5, 6])), [real]);
}

{
  const original = [
    { spot: "head", count: 3 },
    { spot: "left_hand", count: 1, hold_ms: 2340 },
  ] as const;
  const reloaded = JSON.parse(JSON.stringify(original));
  const localize = (page: Record<string, string>) => (key: string, vars?: Record<string, string>) =>
    (page[key] ?? key).replace(/\{(\d+)\}/g, (match, slot) => vars?.[slot] ?? match);
  assert.deepEqual(touchLines(reloaded, localize({}), "en"),
    ["You patted her head (x3)", "You held her left hand for 2.3 s"]);
  assert.deepEqual(touchLines(reloaded, localize(ja.page), "ja"),
    ["頭をぽんぽんとたたいた（3回）", "左手を2.3秒間握った"]);
  assert.deepEqual(touchLines(reloaded, localize(fr.page), "fr"),
    ["Tu lui as tapoté la tête (×3)", "Tu lui as tenu la main gauche pendant 2,3 s"]);
  assert.deepEqual(touchLines(undefined, localize(ja.page), "ja"), ["彼女に触れた"]);
}

{
  const { bursts, advance } = setup();
  const got: TouchBurst[][] = [];
  bursts.tap("head", (burst) => got.push(burst));
  advance(400);
  bursts.tap("head", () => assert.fail("A later tap replaced the first callback"));
  bursts.tap("neck", () => assert.fail("Another spot should join the first window"));
  advance(600);
  bursts.tap("head", () => assert.fail("A later tap opened a new head burst"));
  advance(499);
  assert.equal(got.length, 0);
  advance(1);
  assert.deepEqual(got, [[
    { spot: "head", count: 3, elapsed_ms: 1000, since_ms: null },
    { spot: "neck", count: 1, elapsed_ms: 0, since_ms: null },
  ]]);
  advance(400);
  assert.equal(got.length, 1);
}

{
  const { bursts, advance } = setup();
  const got: TouchBurst[][] = [];
  const deliver = (batch: TouchBurst[]) => got.push(batch);
  bursts.tap("head", deliver);
  advance(TOUCH_TUNABLES.windowMs, false);
  bursts.tap("head", deliver);
  assert.equal(got.length, 1, "a late timer cannot extend the original window");
  advance(TOUCH_TUNABLES.windowMs);
  assert.equal(got[1][0].count, 1);
  assert.equal(got[1][0].since_ms, TOUCH_TUNABLES.windowMs);
}

{
  const { bursts, advance } = setup();
  bursts.motionStarted("head");
  assert.equal(bursts.canStartMotion("head"), false);
  assert.equal(bursts.canStartMotion("neck"), true);
  bursts.tap("head");
  advance(120);
  bursts.tap("head");
  assert.equal(bursts.previousBusyTaps(), 2);
  advance(280);
  const got: TouchBurst[][] = [];
  bursts.tap("head", (burst) => got.push(burst));
  advance(TOUCH_TUNABLES.windowMs);
  assert.equal(got[0][0].since_ms, 280, "taps while speaking still update recency");
  assert.equal(got[0][0].count, 1, "taps while speaking do not open a burst");
  bursts.acknowledgeBusyTaps(2);
  bursts.tap("belly");
  assert.equal(bursts.previousBusyTaps(), 1, "keep taps received after request submission");
  bursts.restoreBusyTaps(2);
  assert.equal(bursts.previousBusyTaps(), 3, "return reserved interruption counts after failure");
  assert.equal(bursts.canStartMotion("head"), false);
  advance(TOUCH_TUNABLES.motionCooldownMs);
  assert.equal(bursts.canStartMotion("head"), true);
}

{
  const { bursts, advance } = setup();
  bursts.tap("belly", () => assert.fail("A canceled burst was delivered"));
  bursts.tap("head");
  bursts.reset();
  advance(TOUCH_TUNABLES.windowMs);
  assert.equal(bursts.previousBusyTaps(), 0);

  const got: TouchBurst[][] = [];
  const deliver = (batch: TouchBurst[]) => got.push(batch);
  for (let i = 0; i < TOUCH_TUNABLES.maxTaps + 2; i++) bursts.tap("belly", deliver);
  advance(TOUCH_TUNABLES.windowMs);
  assert.equal(got[0][0].count, TOUCH_TUNABLES.maxTaps);
  assert.equal(got[0][0].since_ms, null);
}

{
  // A hold joins the window like a tap, is capped, and a longer second hold on the same spot wins.
  const { bursts, advance } = setup();
  const got: TouchBurst[][] = [];
  bursts.hold("left_hand", 2_000, (b) => got.push(b));
  advance(300);
  bursts.hold("left_hand", 9_999, () => assert.fail("A second hold opened a new window"));
  bursts.tap("head", () => assert.fail("A tap should join the hold's window"));
  advance(TOUCH_TUNABLES.windowMs);
  assert.equal(got.length, 1);
  const hand = got[0].find((b) => b.spot === "left_hand");
  assert.equal(hand?.hold_ms, TOUCH_TUNABLES.holdCapMs);
  assert.equal(got[0].find((b) => b.spot === "head")?.hold_ms, undefined);
}
