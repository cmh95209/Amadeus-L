import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { HELD_POLLS, MAX_HELD, normalizeInnerThought, pollInnerThought, type InnerThought } from "../src/innerThought";
import { InnerThoughtNote } from "../src/components/InnerThoughtNote";
import { sendMessage, thoughtFields, waitForInnerThought } from "../src/api";

// Her passing thought under her reply (backend inner_thoughts.py): shared,
// kept to herself, asked for.

// --- normalizeInnerThought
for (const junk of [null, "x", {}, { text: "no lock field" }, { locked: false }, { locked: false, text: " " },
  { locked: "true" }]) {
  assert.equal(normalizeInnerThought(junk), undefined);
}
const shared = normalizeInnerThought({ locked: false, text: "I'm happy.", ja: "嬉しい。" })!;
assert.deepEqual([shared.locked, shared.text, shared.ja, shared.opened], [false, "I'm happy.", "嬉しい。", false]);
assert.equal(normalizeInnerThought({ locked: false, text: "", ja: "嬉しい。" })?.text, "嬉しい。");
// A locked one never carries text, even if a server sent some by mistake.
const leaked = normalizeInnerThought({ locked: true, text: "secret", ja: "内緒", reason: "secret why", can_ask: true })!;
assert.doesNotMatch(JSON.stringify(leaked), /secret|内緒/);
assert.equal(leaked.canAsk, true);

// --- InnerThoughtNote
const show = (thought: InnerThought, more = {}) =>
  renderToStaticMarkup(createElement(InnerThoughtNote, { thought, asking: false, defaultOpen: true, onAsk: () => undefined, ...more }));
assert.match(show(shared), /I(&#x27;|')m happy\./);
assert.doesNotMatch(show(shared), /嬉しい|inner-thought-ask|Why she/);
// Folded until you click, also a shared one: nothing of it is in the page's text.
const folded = show(shared, { defaultOpen: false });
assert.match(folded, /<button[^>]*aria-expanded="false"[^>]*>.*Her thought/);
assert.doesNotMatch(folded, /happy|svg/);
const why = { locked: false, text: "I'm happy.", ja: "嬉しい。", reason: "You'd be glad too.", reason_ja: "喜ぶと思って。" };
assert.match(show(normalizeInnerThought(why)!), /happy[\s\S]*Why she let you read it[\s\S]*be glad too/);
assert.match(show(normalizeInnerThought(why)!, { showJapanese: true }), /喜ぶと思って/);
assert.match(show(normalizeInnerThought({ ...why, opened: true })!), /Why she kept it to herself/);
assert.match(show(shared, { showJapanese: true }), /嬉しい/);
assert.match(show(shared), /translate="no"/);

const locked = normalizeInnerThought({ locked: true, refused: false, can_ask: true })!;
assert.match(show(locked), /She kept this one to herself/);
assert.match(show(locked), /<button[^>]*>Ask to see it</);
assert.match(show(locked, { defaultOpen: false }), /svg/);
assert.doesNotMatch(show(locked, { defaultOpen: false }), /Ask to see it<|Why she/);
assert.doesNotMatch(show(locked), /Why she/);
assert.doesNotMatch(show(locked, { asking: true }), /inner-thought-ask/);
assert.match(show(locked, { asking: true }), /She is thinking about it/);

const refused = normalizeInnerThought({ locked: true, refused: true, can_ask: false, answer: "No. It's a secret." })!;
assert.match(show(refused), /secret/);
assert.doesNotMatch(show(refused), /inner-thought-ask|Why she/);
assert.match(show({ ...refused, canAsk: true }), /Ask again/);
assert.match(show({ ...refused, answer: "" }), /She would rather not show it/);

const opened = normalizeInnerThought({ locked: false, opened: true, text: "I'm happy.", answer: "Fine, just this once." })!;
assert.match(show(opened), /happy[\s\S]*just this once/);

// --- it arrives with the text of a voice-first reply
const events = [
  { phase: "voice", speech_id: "s", user_id: 1, assistant_id: 2, conversation_id: 1, japanese: "やあ" },
  { phase: "text", assistant_id: 2, response: "Hey", inner_thought_pending: true },
];
const realFetch = globalThis.fetch;
globalThis.fetch = (async () => new Response(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
  { headers: { "Content-Type": "text/event-stream" } })) as typeof fetch;
try {
  const turn = await sendMessage("hi");
  assert.equal(await turn.text, "Hey");
  assert.deepEqual(thoughtFields(turn.textInnerThought!()), { inner_thought_pending: true });
  // ... and is fetched once it is written.
  for (const [body, want] of [
    [{ inner_thought_pending: true }, "pending"], [{}, undefined],
    [{ inner_thought: { locked: true, can_ask: true } }, true]] as const) {
    globalThis.fetch = (async () => Response.json(body)) as typeof fetch;
    const got = await waitForInnerThought(2);
    assert.equal(typeof got === "object" ? got.locked : got, want);
  }
} finally {
  globalThis.fetch = realFetch;
}
assert.deepEqual(thoughtFields({ innerThought: shared }), { inner_thought: shared });
assert.deepEqual(thoughtFields({}), {});

// A late thought: held open only at first, then short asks, for over an hour.
const poll = async (answer: (n: number) => InnerThought | "pending" | undefined) => {
  const holds: boolean[] = [];
  let slept = 0;
  const got = await pollInnerThought(async (hold) => (holds.push(hold), answer(holds.length)), async (ms) => { slept += ms; });
  return { got, asks: holds.length, holds: holds.filter(Boolean).length, slept };
};
assert.deepEqual(await poll(() => shared), { got: shared, asks: 1, holds: 1, slept: 0 });
assert.deepEqual(await poll((n) => (n === 6 ? shared : "pending")), { got: shared, asks: 6, holds: HELD_POLLS, slept: 45_000 });
const never = await poll(() => "pending");
assert.equal(never.got, "pending");
assert.ok(never.slept > 65 * 60_000 && never.asks < 120, JSON.stringify(never));
assert.equal((await poll(() => undefined)).got, undefined);
// A few failed asks (no Wi-Fi) do not end it; an app that stays away does.
assert.equal((await poll((n) => { if (n < 6) throw new Error("offline"); return shared; })).got, shared);
await assert.rejects(poll(() => { throw new Error("gone"); }), /gone/);
// Many at once: only MAX_HELD of the whole page are ever held open.
let open = 0, most = 0;
await Promise.all(Array.from({ length: 8 }, () => {
  let n = 0;
  return pollInnerThought(async (hold) => {
    if (hold) { open++; most = Math.max(most, open); }
    await new Promise((done) => setTimeout(done, 2));
    if (hold) open--;
    return ++n > 4 ? shared : "pending";
  }, async () => undefined);
}));
assert.equal(most, MAX_HELD);

console.log("innerThought.test.ts: ok");
