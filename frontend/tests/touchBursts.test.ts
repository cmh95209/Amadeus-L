import assert from "node:assert/strict";
import { canHold, hasRecording, interactions } from "../src/interactions";
import type { InteractionName } from "../src/interactions";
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
  advance(TOUCH_TUNABLES.motionCooldownMs);
  assert.equal(bursts.canStartMotion("head"), true);
}

{
  const { bursts, advance } = setup();
  const got: { detail: TouchBurst[]; interrupted: boolean }[] = [];
  const deliver = (detail: TouchBurst[], _chest: TouchBurst | undefined, interrupted: boolean) => {
    got.push({ detail, interrupted });
  };
  assert.equal(bursts.tap("head", deliver), true);
  advance(100);
  assert.equal(bursts.hold("neck", 500, deliver, true), false);
  advance(100);
  assert.equal(bursts.tap("head", deliver), false);
  advance(TOUCH_TUNABLES.windowMs);
  assert.deepEqual(got, [{
    detail: [
      { spot: "head", count: 2, elapsed_ms: 200, since_ms: null },
      { spot: "neck", count: 1, elapsed_ms: 0, since_ms: null, hold_ms: 500 },
    ],
    interrupted: true,
  }]);
  assert.equal(bursts.tap("head", deliver), true);
  advance(TOUCH_TUNABLES.windowMs);
  assert.equal(got[1].interrupted, false);
}

{
  const { bursts, advance } = setup();
  bursts.tap("belly", () => assert.fail("A canceled burst was delivered"));
  bursts.reset();
  advance(TOUCH_TUNABLES.windowMs);

  const got: TouchBurst[][] = [];
  const deliver = (batch: TouchBurst[]) => got.push(batch);
  for (let i = 0; i < TOUCH_TUNABLES.maxTaps + 2; i++) bursts.tap("belly", deliver);
  advance(TOUCH_TUNABLES.windowMs);
  assert.equal(got[0][0].count, TOUCH_TUNABLES.maxTaps);
  assert.equal(got[0][0].since_ms, null);
}

{
  const { bursts, advance } = setup();
  bursts.tap("head", () => assert.fail("A pre-Send group was delivered"), true);
  bursts.cancelPending();
  assert.equal(bursts.tap("neck", (detail, _chest, interrupted) => {
    assert.equal(detail[0].spot, "neck");
    assert.equal(interrupted, false);
  }), true);
  advance(TOUCH_TUNABLES.windowMs);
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

{
  for (const part of ["hand", "arm", "shoulder", "waist", "cheek", "breast"] as const) {
    assert.ok(parseFloat(interactions[`left_${part}`].position.left) > 50, `left_${part}`);
    assert.ok(parseFloat(interactions[`right_${part}`].position.left) < 50, `right_${part}`);
  }
}

{
  const motionOnly = new Set(["left_hand", "right_hand", "left_waist", "right_waist",
    "lips", "left_cheek", "right_cheek"]);
  for (const spot of Object.keys(interactions) as InteractionName[]) {
    assert.equal(canHold(spot), true, spot);
    assert.equal(hasRecording(spot), !motionOnly.has(spot), spot);
  }
  for (const spot of ["lips", "left_cheek", "right_cheek", "left_breast", "right_breast"] as const) {
    const { hold, bursts, advance } = setup();
    const got: TouchBurst[][] = [];
    let motions = 0;
    hold.start(spot, () => motions++);
    advance(TOUCH_TUNABLES.holdMinMs);
    assert.equal(motions, 1);
    const held = hold.release(spot);
    assert.equal(held, TOUCH_TUNABLES.holdMinMs);
    assert.equal(hold.consumeClick(spot), true);
    bursts.hold(spot, held!, (batch) => got.push(batch));
    advance(TOUCH_TUNABLES.windowMs);
    assert.deepEqual(got, [[{
      spot, count: 1, elapsed_ms: 0, since_ms: null, hold_ms: TOUCH_TUNABLES.holdMinMs,
    }]]);
  }
}

{
  const { bursts, advance } = setup();
  const received: { spots: TouchBurst[]; chest?: TouchBurst }[] = [];
  const deliver = (spots: TouchBurst[], chest?: TouchBurst) => received.push({ spots, chest });
  bursts.tap("right_breast", deliver);
  const sinceFirstTapMs = TOUCH_TUNABLES.windowMs + 130;
  advance(sinceFirstTapMs);
  assert.deepEqual(received, [{
    spots: [{ spot: "right_breast", count: 1, elapsed_ms: 0, since_ms: null }],
    chest: { spot: "chest", count: 1, elapsed_ms: 0, since_ms: null },
  }]);
  bursts.tap("left_breast", deliver);
  advance(230);
  bursts.tap("chest", deliver);
  advance(170);
  bursts.hold("right_breast", 1800, deliver);
  advance(300);
  bursts.tap("right_breast", deliver);
  advance(TOUCH_TUNABLES.windowMs);
  assert.deepEqual(received.slice(1), [{
    spots: [
      { spot: "left_breast", count: 1, elapsed_ms: 0, since_ms: null },
      { spot: "chest", count: 1, elapsed_ms: 0, since_ms: null },
      { spot: "right_breast", count: 2, elapsed_ms: 300, since_ms: sinceFirstTapMs + 400, hold_ms: 1800 },
    ],
    chest: { spot: "chest", count: 3, elapsed_ms: 700, since_ms: sinceFirstTapMs, hold_ms: 1800 },
  }]);
}

{
  const translate = (key: string, vars?: Record<string, string>) =>
    (fr.page[key as keyof typeof fr.page] ?? key).replace("{1}", vars?.["1"] ?? "{1}");
  assert.deepEqual(touchLines([
    { spot: "chest", count: 1, hold_ms: 2340 },
    { spot: "lips", count: 1 },
    { spot: "head", count: 1, hold_ms: 2340 },
    { spot: "right_cheek", count: 1 },
    { spot: "left_breast", count: 1, hold_ms: 2340 },
    { spot: "left_waist", count: 1 },
    { spot: "right_arm", count: 1, hold_ms: 2340 },
    { spot: "left_shoulder", count: 1, hold_ms: 2340 },
  ], translate, "fr"), [
    "Tu as gardé la main au-dessus de sa poitrine pendant 2,3 s",
    "Tu lui as touché les lèvres doucement",
    "Tu lui as caressé la tête pendant 2,3 s",
    "Tu lui as donné un petit coup de doigt sur la joue droite",
    "Tu lui as touché le sein gauche pendant 2,3 s",
    "Tu lui as touché le côté gauche de la taille",
    "Tu lui as tenu le bras droit pendant 2,3 s",
    "Tu lui as massé l’épaule gauche pendant 2,3 s",
  ]);
}
