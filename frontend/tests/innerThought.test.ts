import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { normalizeInnerThought, type InnerThought } from "../src/innerThought";
import { InnerThoughtNote } from "../src/components/InnerThoughtNote";
import { sendMessage, thoughtFields } from "../src/api";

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
const leaked = normalizeInnerThought({ locked: true, text: "secret", ja: "内緒", can_ask: true })!;
assert.doesNotMatch(JSON.stringify(leaked), /secret|内緒/);
assert.equal(leaked.canAsk, true);

// --- InnerThoughtNote
const show = (thought: InnerThought, more = {}) =>
  renderToStaticMarkup(createElement(InnerThoughtNote, { thought, asking: false, onAsk: () => undefined, ...more }));
assert.match(show(shared), /I(&#x27;|')m happy\./);
assert.doesNotMatch(show(shared), /嬉しい|button/);
assert.match(show(shared, { showJapanese: true }), /嬉しい/);
assert.match(show(shared), /translate="no"/);

const locked = normalizeInnerThought({ locked: true, refused: false, can_ask: true })!;
assert.match(show(locked), /She kept this one to herself/);
assert.match(show(locked), /<button[^>]*>Ask to see it</);
assert.doesNotMatch(show(locked, { asking: true }), /<button/);
assert.match(show(locked, { asking: true }), /She is thinking about it/);

const refused = normalizeInnerThought({ locked: true, refused: true, can_ask: false, answer: "No. It's a secret." })!;
assert.match(show(refused), /secret/);
assert.doesNotMatch(show(refused), /<button/);
assert.match(show({ ...refused, canAsk: true }), /Ask again/);
assert.match(show({ ...refused, answer: "" }), /She would rather not show it/);

const opened = normalizeInnerThought({ locked: false, opened: true, text: "I'm happy.", answer: "Fine, just this once." })!;
assert.match(show(opened), /happy[\s\S]*just this once/);

// --- it arrives with the text of a voice-first reply
const events = [
  { phase: "voice", speech_id: "s", user_id: 1, assistant_id: 2, conversation_id: 1, japanese: "やあ" },
  { phase: "text", assistant_id: 2, response: "Hey", inner_thought: { locked: true, refused: false, can_ask: true } },
];
const realFetch = globalThis.fetch;
globalThis.fetch = (async () => new Response(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
  { headers: { "Content-Type": "text/event-stream" } })) as typeof fetch;
try {
  const turn = await sendMessage("hi");
  assert.equal(await turn.text, "Hey");
  assert.equal(turn.textInnerThought?.()?.locked, true);
} finally {
  globalThis.fetch = realFetch;
}
assert.deepEqual(thoughtFields({ innerThought: shared }), { inner_thought: shared });
assert.deepEqual(thoughtFields({}), {});

console.log("innerThought.test.ts: ok");
