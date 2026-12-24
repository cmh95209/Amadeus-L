import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import type { AvatarBackend, PulseResult, ResolvedCue, ResolvedState } from "../src/avatar/backend";
import type { Cue } from "../src/avatar/contract";
import { AvatarDirector } from "../src/avatar/director";
import { FEELING_CUES, LiveCues, QUIET_CUES } from "../src/avatar/liveCues";
import { appearance, changeAppearance, chosenAppearance, fallBackTo04, modelPath, rigKey, standingIn } from "../src/kurisu04/appearance";
import { clipsFor, type Edition } from "../src/kurisu04/clips";

const read = async (path: string) => readFile(new URL("../" + path, import.meta.url), "utf8");

// Every clip of both models has a moment of its own. No clip is preview-only.
const everyday: Cue[] = [
  ...Object.values(FEELING_CUES).map((cues) => cues[0]), ...QUIET_CUES,
  { group: "reaction", id: "greeting" }, { group: "reaction", id: "poke" },
  { group: "activity", id: "listening" }, { group: "activity", id: "looking at your picture" },
  { group: "activity", id: "interrupted" }, { group: "activity", id: "greeting" },
];
for (const [edition, manifest] of [["04", "Kurisu04/Kurisu04"], ["08", "Kurisu08/Kurisu08-Buttoned"],
  ["08", "Kurisu08/Kurisu08-Open"], ["08", "Kurisu08/Kurisu08-Classic"]] as [Edition, string][]) {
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
let asked: string[] = [];
const cues = new LiveCues(director, {
  enabled: () => enabled, speaking: () => speaking, replying: () => replying, now: () => clock,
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

  // Unknown or missing feelings, and empty lines, do nothing.
  for (const id of [null, "constructor", "unknown"]) { done = cues.reply("line " + id); answer(id); await done; }
  asked = []; await cues.reply(""); await cues.reply(undefined);
  assert.deepEqual([take(), asked], [[], []]);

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
changeAppearance({ outfit: "buttoned" });
assert.deepEqual([appearance().edition, standingIn()], ["08", false]);
changeAppearance({ finish: "reserved" });
if (browserStorage) Object.defineProperty(globalThis, "localStorage", browserStorage);
console.log("PASS: every clip has a trigger, reply feelings, typing, quiet moments, return, Off/Classic, temporary fallback");
