import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import type { AvatarBackend, PulseResult, ResolvedCue, ResolvedState } from "../src/avatar/backend";
import type { Cue } from "../src/avatar/contract";
import { AvatarDirector } from "../src/avatar/director";
import { FEELING_CUES, LiveCues, PLAIN_CUES, QUIET_CUES } from "../src/avatar/liveCues";
import { splitLine } from "../src/avatar/lineParts";
import { appearance, blushAmount, changeAppearance, chosenAppearance, fallBackTo04, loadAppearance, modelPath, rigKey, standingIn } from "../src/kurisu04/appearance";
import { clipsFor, type Edition } from "../src/kurisu04/clips";

const read = async (path: string) => readFile(new URL("../" + path, import.meta.url), "utf8");

// Every clip of both models has a moment of its own. No clip is preview-only.
const everyday: Cue[] = [
  ...Object.values(FEELING_CUES).map((cues) => cues[0]), ...QUIET_CUES, ...PLAIN_CUES,
  { group: "reaction", id: "greeting" }, { group: "reaction", id: "poke" },
  { group: "activity", id: "listening" }, { group: "activity", id: "looking at your picture" },
  { group: "activity", id: "interrupted" }, { group: "activity", id: "greeting" },
];
for (const [edition, manifest] of [["04", "Kurisu04/Kurisu04"], ["08", "Kurisu08/Kurisu08-Holly"],
  ["08", "Kurisu08/Kurisu08-Buttoned"], ["08", "Kurisu08/Kurisu08-Open"], ["08", "Kurisu08/Kurisu08-Classic"]] as [Edition, string][]) {
  const motions = JSON.parse(await read(`public/live2d/${manifest}.model3.json`)).FileReferences.Motions as Record<string, unknown[]>;
  const played = new Set(everyday.flatMap((cue) => {
    const clips = clipsFor(cue, edition);
    assert.ok(clips.length, `${edition}: nothing to play for ${JSON.stringify(cue)}`);
    return clips.map(([group, index]) => {
      assert.ok(motions[group]?.[index], `${edition}: missing clip ${group}[${index}]`);
      return `${group}:${index}`;
    });
  }));
  for (const [group, files] of Object.entries(motions)) {
    if (group === "Idle" || group === "Posture") continue;   // the idle loop plays these by itself
    files.forEach((_, index) => assert.ok(played.has(`${group}:${index}`), `${edition}: ${group}[${index}] never plays`));
  }
}

// The page and the backend agree on the feelings.
const python = await read("../backend/reply_feeling.py");
const ids = [...python.split("FEELINGS = {")[1].split("\nPLAIN = [")[0].matchAll(/^ {4}"([a-z]+)": \[/gm)].map((match) => match[1]);
assert.deepEqual(ids.sort(), Object.keys(FEELING_CUES).sort());

// A line is cut between sentences, in any language, and nothing gets lost.
for (const sentence of ["\u4eca\u65e5\u306f\u672c\u5f53\u306b\u697d\u3057\u304b\u3063\u305f\u308f\u3002", "\u6211\u89c9\u5f97\u8fd9\u4e2a\u4e3b\u610f\u771f\u7684\u5f88\u4e0d\u9519\u3002", "That took a while, but it works now. ", "\u092f\u0939 \u092c\u0939\u0941\u0924 \u0905\u091a\u094d\u091b\u093e \u0939\u0948\u0964 "]) {
  assert.deepEqual(splitLine(sentence, "subtle"), [{ text: sentence.trim(), at: 0 }]);
  const long = sentence.repeat(20), calm = splitLine(long, "subtle"), lively = splitLine(long, "lively");
  assert.ok(calm.length >= 3 && lively.length > calm.length, `${calm.length} ${lively.length}`);
  assert.equal(calm.map((part) => part.text).join("").replace(/\s/g, ""), long.replace(/\s/g, ""));
  assert.ok(calm.every((part, i) => part.text.endsWith(sentence.trim()) && (i ? part.at > calm[i - 1].at : part.at === 0) && part.at < 1));
  assert.ok(splitLine(sentence.repeat(2000), "lively").length <= 25);
}
assert.equal(splitLine("...", "subtle").length, 1);

// Reserved is pale, but not when she blushes. The choice in Settings still wins.
assert.ok(blushAmount("auto", 1, true) < 0.4 && blushAmount("auto", 1, true, 0.8) > 0.8);
assert.equal(blushAmount("clear", 1, true, 1), 0);

// Triggers, with a clock and a model that only take notes.
let clock = 0, result: PulseResult = "started", speaking = false, replying = false, enabled = true;
let played: string[] = [];
const backend = {
  capabilities: () => caps, apply(state: ResolvedState) { shown = state.channels; }, reset() {},
  playReaction(cues: readonly ResolvedCue[]) {
    if (result === "started") played.push(cues.map((cue) => "id" in cue ? cue.id : cue.group).join());
    return result;
  },
} as unknown as AvatarBackend<never>;
const caps = { parameterIds: [], maxRating: "adult" as const, supports: () => true };
let shown: ResolvedState["channels"] = {};
const take = () => { const list = played; played = []; return list; };
const director = new AvatarDirector(backend, () => clock);
let answer: (id: string | null) => void = () => {};
let asked: string[] = [], said: number | null = 0;
const cues = new LiveCues(director, {
  enabled: () => enabled, speaking: () => speaking, replying: () => replying, now: () => clock,
  progress: () => said,
  feeling: (text) => { asked.push(text); return new Promise((resolve) => { answer = resolve; }); },
});
try {
  // A reply moves her and shows on her face for a while.
  let done = cues.reply("line one");
  answer("skeptical"); await done;
  assert.deepEqual(take(), ["skeptical"]);
  director.frame(0.016);
  assert.equal(shown.emotion?.id, "skeptical");
  clock += 12_001; director.frame(0.016);
  assert.equal(shown.emotion, undefined);

  // Only the newest line counts, and never one from another chat.
  const old = cues.reply("line two"), first = answer;
  done = cues.reply("line three");
  first("sad"); answer("happy"); await old; await done;
  assert.deepEqual(take(), ["happy"]);
  done = cues.reply("line four");
  director.setScene(2); cues.setScene(); answer("sad"); await done;
  assert.deepEqual(take(), []);

  // A running clip only delays the reaction. The newest one wins, and it does not wait forever.
  const pause = () => new Promise((resolve) => setTimeout(resolve, 300));
  result = "busy";
  done = cues.reply("line five"); answer("sad"); await done;
  cues.looking(); result = "started"; await pause();
  assert.deepEqual(take(), ["looking at your picture"]);
  result = "busy"; cues.looking(); clock += 8_001; await pause(); result = "started"; await pause();
  assert.deepEqual(take(), []);
  result = "busy"; cues.looking(); cues.setScene(); result = "started"; await pause();
  assert.deepEqual(take(), []);
  // Your next message drops what her last line still had waiting, not the look at your picture.
  result = "busy"; done = cues.reply("line five b"); answer("sad"); await done;
  cues.newTurn(); result = "started"; await pause();
  assert.deepEqual(take(), []);
  result = "busy"; cues.looking(); cues.newTurn(); result = "started"; await pause();
  assert.deepEqual(take(), ["looking at your picture"]);

  // The same line twice is one reaction, a new line ends the old face, and so does your next message.
  done = cues.reply("line six"); answer("sad"); await done; await cues.reply("line six");
  assert.deepEqual(take(), ["sad"]);
  done = cues.reply("line seven"); director.frame(0.016);
  assert.equal(shown.emotion, undefined);
  answer("happy"); await done; director.frame(0.016);
  assert.equal(shown.emotion?.id, "happy");
  cues.newTurn(); director.frame(0.016);
  assert.equal(shown.emotion, undefined);
  done = cues.reply("line eight"); cues.newTurn(); answer("sad"); await done;
  assert.deepEqual(take(), ["happy"]);

  // While she writes, typing and the quiet timer leave her alone.
  replying = true; cues.typing(); clock += 3_600_000; cues.checkQuiet(); replying = false;
  assert.deepEqual(take(), []);
  director.openSource("chat", director.scene).pulse(0, { group: "gesture", id: "nod" }); take();

  // Every line moves her, also without a clear feeling. Her face stays calm. Empty lines do nothing.
  for (const id of [null, "constructor", "unknown"]) { done = cues.reply("line " + id); answer(id); await done; }
  director.frame(0.016);
  assert.deepEqual([take(), shown.emotion], [["nod", "perking up", "tilt"], undefined]);
  asked = []; await cues.reply(""); await cues.reply(undefined);
  assert.deepEqual([take(), asked], [[], []]);

  // A spoken line: movement and face start with ITS sound, once.
  done = cues.reply("spoken 1", "/speech/1"); answer("happy"); await done; director.frame(0.016);
  assert.deepEqual([take(), shown.emotion], [[], undefined], "nothing before the sound");
  cues.soundStarted("/speech/aside"); assert.deepEqual(take(), [], "the line before it does not count");
  clock += 9_900; cues.soundStarted("/speech/1"); director.frame(0.016);
  assert.deepEqual([take(), shown.emotion?.id], [["happy"], "happy"]);
  cues.soundStarted("/speech/1"); cues.staysSilent("/speech/1"); assert.deepEqual(take(), []);
  // The sound may come before the feeling is known.
  done = cues.reply("spoken 2", "/speech/2"); cues.soundStarted("/speech/2"); assert.deepEqual(take(), []);
  answer("sad"); await done; assert.deepEqual(take(), ["sad"]);
  // No sound after all: she reacts at once.
  done = cues.reply("spoken 3", "/speech/3"); answer("curious"); await done;
  cues.staysSilent("/speech/3"); assert.deepEqual(take(), ["curious"]);
  // A new message, a cut-off line, another chat and a newer line cancel what waits.
  for (const [n, cancel] of [() => cues.newTurn(), () => cues.dropLine(), () => cues.setScene()].entries()) {
    done = cues.reply("cancelled " + n, "/speech/c" + n); answer("happy"); await done;
    cancel(); cues.soundStarted("/speech/c" + n); assert.deepEqual(take(), []);
  }
  done = cues.reply("older", "/speech/old"); answer("happy"); await done;
  done = cues.reply("newer", "/speech/new"); answer("sad"); await done;
  cues.soundStarted("/speech/old"); assert.deepEqual(take(), []);
  cues.soundStarted("/speech/new"); assert.deepEqual(take(), ["sad"]);
  // Her greeting wave waits too, and comes first. It is movement enough without a clear feeling.
  const wave: Cue = { group: "reaction", id: "greeting" };
  done = cues.reply("hello 1", "/speech/h1", wave); answer("happy"); await done; assert.deepEqual(take(), []);
  cues.soundStarted("/speech/h1"); assert.deepEqual(take(), ["greeting", "happy"]);
  done = cues.reply("hello 2", "/speech/h2", wave); cues.soundStarted("/speech/h2");
  answer(null); await done; assert.deepEqual(take(), ["greeting"]);
  // A very late voice: she reacts without it, but not while she still says the line before.
  const realTimeout = globalThis.setTimeout, timers: (() => void)[] = [];
  globalThis.setTimeout = ((run: () => void) => { timers.push(run); return 0; }) as unknown as typeof setTimeout;
  try {
    done = cues.reply("late", "/speech/late"); const late = timers[0]; answer("happy"); await done;
    speaking = true; late(); assert.deepEqual(take(), []);
    speaking = false; timers.at(-1)!(); assert.deepEqual(take(), ["happy"]);
    cues.soundStarted("/speech/late"); assert.deepEqual(take(), []);
  } finally { globalThis.setTimeout = realTimeout; }
  cues.newTurn();

  // A long line: a new reaction and face every few sentences, at the pace of her voice.
  const tick = () => new Promise((resolve) => setTimeout(resolve, 300)), flush = () => new Promise((resolve) => setImmediate(resolve));
  const long = "That took a while, but it works now. ".repeat(20), parts = splitLine(long, director.liveliness as "subtle");
  assert.ok(parts.length >= 5);
  const to = async (part: number) => { clock += 6_000; said = parts[part].at + 0.001; await tick(); director.frame(0.016); };
  said = 0; asked = [];
  done = cues.reply(long, "/speech/long");
  for (const id of ["happy", "bashful", null, "smug"]) { answer(id); await flush(); }
  assert.deepEqual(take(), [], "nothing before the sound");
  cues.soundStarted("/speech/long"); assert.deepEqual(take(), ["happy"]);
  await tick(); assert.deepEqual(take(), []);
  await to(1); assert.deepEqual([take(), shown.emotion?.id], [["bashful"], "bashful"]);
  // The face lasts as long as that part, however slowly she says it.
  for (let i = 0; i < 4; i++) { clock += 5_000; await tick(); director.frame(0.016); }
  assert.deepEqual([take(), shown.emotion?.id], [[], "bashful"]);
  // A plain part has no reaction of its own, and the face fades soon.
  await to(2); assert.deepEqual([take(), shown.emotion?.id], [[], "bashful"]);
  clock += 2_001; director.frame(0.016); assert.equal(shown.emotion, undefined);
  await to(3); assert.deepEqual(take(), ["smug"]);
  // A feeling that comes late still counts for the part she is saying.
  await to(4); assert.deepEqual(take(), []);
  answer("sad"); await flush(); assert.deepEqual(take(), ["sad"]);
  // Her voice ends: nothing follows, and no more questions.
  said = null; await tick(); const questions = asked.length; answer("happy"); await done;
  assert.deepEqual([take(), asked.length], [[], questions]);
  // Cut off in the middle, and muted: only what she had reached.
  for (const [n, stop] of [() => cues.dropLine(), () => cues.newTurn(), () => cues.staysSilent("/speech/stop2")].entries()) {
    said = 0; done = cues.reply(n + long, "/speech/stop" + n); answer("happy"); await flush(); answer("sad"); await flush();
    if (n < 2) cues.soundStarted("/speech/stop" + n);
    stop(); await to(2); answer("smug"); await done;
    assert.deepEqual(take(), ["happy"]);
  }
  // Held until you tap: she reacts once now, and the rest follows her voice after the tap.
  said = 0; done = cues.reply("tap " + long, "/speech/tap"); answer("happy"); await flush();
  cues.waitsForTap("/speech/other"); assert.deepEqual(take(), []);
  cues.waitsForTap("/speech/tap"); cues.waitsForTap("/speech/tap"); assert.deepEqual(take(), ["happy"]);
  answer("smug"); await flush(); clock += 60_000; director.frame(0.016);
  assert.deepEqual([take(), shown.emotion], [[], undefined], "nothing more before the tap");
  cues.soundStarted("/speech/tap"); await tick(); director.frame(0.016);
  assert.deepEqual([take(), shown.emotion?.id], [[], "happy"], "the face returns, the movement does not");
  clock += 6_000; said = (parts[1].at + parts[2].at) / 2; await tick(); director.frame(0.016);
  assert.deepEqual([take(), shown.emotion?.id], [["smug"], "smug"]);
  cues.newTurn(); answer("sad"); await done; assert.deepEqual(take(), []);
  said = 0; cues.newTurn();

  // Typing: the face stays while you type, the movement comes once in a while.
  cues.typing(); clock += 1_000; cues.typing();
  assert.deepEqual(take(), ["listening"]);
  director.frame(0.016);
  assert.equal(shown.activity?.id, "listening");
  clock += 5_001; director.frame(0.016);
  assert.equal(shown.activity, undefined);
  clock += 90_000; cues.typing();
  assert.deepEqual(take(), ["listening"]);
  director.setScene(3); cues.setScene(); cues.typing(); director.frame(0.016);
  assert.equal(shown.activity?.id, "listening");
  take();

  // Quiet: one thing of her own after 4 minutes, then after 8 more. Activity starts it over.
  clock += 239_000; cues.checkQuiet(); assert.deepEqual(take(), []);
  clock += 1_000; cues.checkQuiet(); assert.deepEqual(take(), ["reaching out"]);
  clock += 240_000; cues.checkQuiet(); assert.deepEqual(take(), []);
  clock += 240_000; cues.checkQuiet(); assert.deepEqual(take(), ["fidgeting"]);
  clock += 1_000; cues.interrupted(); assert.deepEqual(take(), ["interrupted"]);
  clock += 240_000; speaking = true; cues.checkQuiet(); assert.deepEqual(take(), []);
  speaking = false; cues.checkQuiet(); assert.deepEqual(take(), ["presenting"]);

  // Coming back after a long time away. Nothing happens while the page is hidden.
  cues.visible(false); clock += 599_000; cues.checkQuiet(); cues.visible(true); assert.deepEqual(take(), []);
  cues.visible(false); clock += 600_000; cues.visible(true); assert.deepEqual(take(), ["greeting"]);

  // Classic and "Off" stay as they were, and ask nothing.
  asked = [];
  const everything = async () => {
    await cues.reply("line"); cues.typing(); cues.looking(); cues.interrupted(); clock += 3_600_000; cues.checkQuiet();
    cues.visible(false); clock += 600_000; cues.visible(true);
  };
  enabled = false; await everything(); enabled = true;
  director.setPreferences({ liveliness: "off", adult: false }); await everything();
  assert.deepEqual([take(), asked], [[], []]);
  // The greeting wave plays at once there, as before.
  await cues.reply("hello", "/speech/off", wave); assert.deepEqual(take(), ["greeting"]);
} finally {
  cues.close();
}

// 04 stands in for a broken 08 without changing the saved choice.
const browserStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
const saved = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
  getItem: (key: string) => saved.get(key) ?? null, setItem: (key: string, value: string) => { saved.set(key, value); } } });
changeAppearance({ edition: "08", outfit: "coat" });
const before = [...saved.values()].join();
assert.match(modelPath(), /Kurisu08-Open/);
assert.equal(fallBackTo04(), true);
assert.deepEqual([appearance().edition, chosenAppearance().edition, standingIn(), rigKey()], ["04", "08", true, "04"]);
assert.equal([...saved.values()].join(), before);
assert.equal(fallBackTo04(), false, "04 gives way to Classic instead");
changeAppearance({ finish: "original" });
assert.equal(appearance().edition, "04");
assert.equal(JSON.parse([...saved.values()][0]).edition, "08");
changeAppearance({ outfit: "holly" });
assert.deepEqual([appearance().edition, appearance().outfit, standingIn()], ["08", "holly", false]);
assert.match(modelPath(), /Kurisu08-Holly/);
assert.equal(fallBackTo04(), true);
assert.equal(modelPath(), "/live2d/Kurisu04/Kurisu04.model3.json");
changeAppearance({ outfit: "buttoned" });
assert.deepEqual([appearance().edition, standingIn()], ["08", false]);
// One-time v3.7.1 holiday upgrade switches saved Kurisu 08 users to Holly once,
// preserving their lighting/blush/quality, and lets them switch back permanently.
saved.clear();
saved.set("amadeus.kurisu08.appearance.v1", JSON.stringify({ edition: "08", outfit: "buttoned", finish: "original", quality: "8k", blush: "warm" }));
const upgraded = loadAppearance();
assert.deepEqual(upgraded, { edition: "08", outfit: "holly", finish: "original", quality: "8k", blush: "warm" });
assert.equal(saved.get("amadeus.kurisu08.hollyDefault.v371"), "1");
saved.set("amadeus.kurisu08.appearance.v1", JSON.stringify({ edition: "08", outfit: "buttoned", finish: "original", quality: "8k", blush: "warm" }));
assert.equal(loadAppearance().outfit, "buttoned", "after the one-time switch, changing back sticks");
changeAppearance({ outfit: "holly", finish: "reserved" });
if (browserStorage) Object.defineProperty(globalThis, "localStorage", browserStorage);
console.log("PASS: every clip has a trigger, reply feelings, movement with the voice, typing, quiet moments, return, Off/Classic, temporary fallback");
