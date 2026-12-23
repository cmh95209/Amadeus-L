import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { normalizeThoughts, thoughtItOverLabel, thoughtLines } from "../src/thoughts";
import { ThoughtsBar } from "../src/components/ThoughtsBar";

// "Her thoughts" under her reply (backend thoughts.py): the server's field is
// checked, a summary is labelled, and "She thought it over" shows when only
// the fact that she thought came back.

// --- normalizeThoughts
assert.equal(normalizeThoughts(null), undefined);
assert.equal(normalizeThoughts("text"), undefined);
assert.equal(normalizeThoughts({}), undefined);
assert.equal(normalizeThoughts({ text: "   ", tokens: 0 }), undefined);
assert.deepEqual(normalizeThoughts({ text: "Hmm.", kind: "full", seconds: 3.2, tokens: 120 }),
  { text: "Hmm.", kind: "full", seconds: 3.2, tokens: 120 });
assert.deepEqual(normalizeThoughts({ text: "Plan", kind: "summary" }),
  { text: "Plan", kind: "summary", seconds: null, tokens: null });
// Unknown kind with text = her own thinking; no text = no kind.
assert.equal(normalizeThoughts({ text: "x", kind: "weird" })?.kind, "full");
assert.deepEqual(normalizeThoughts({ text: null, kind: "summary", seconds: 30, tokens: 608 }),
  { text: null, kind: null, seconds: 30, tokens: 608 });
// Junk numbers are dropped.
assert.deepEqual(normalizeThoughts({ text: "x", seconds: -1, tokens: 2.5 }),
  { text: "x", kind: "full", seconds: null, tokens: null });
assert.equal(normalizeThoughts({ text: "y".repeat(50000) })?.text?.length, 50000);   // shown whole

// --- lines and labels
assert.deepEqual(thoughtLines("**My Assessment**\nShe is upset.\n\nTell the truth."), [
  { heading: true, text: "My Assessment" },
  { heading: false, text: "She is upset." },
  { heading: false, text: "" },
  { heading: false, text: "Tell the truth." },
]);
assert.deepEqual(thoughtLines("not **a** heading"), [{ heading: false, text: "not **a** heading" }]);
assert.deepEqual(thoughtLines("**Part 1** and **Part 2**"),
  [{ heading: false, text: "**Part 1** and **Part 2**" }]);
assert.equal(thoughtItOverLabel(29.6), "She thought it over · 30 s");
assert.equal(thoughtItOverLabel(0.2), "She thought it over · 1 s");
assert.equal(thoughtItOverLabel(null), "She thought it over");

// --- ThoughtsBar
const folded = renderToStaticMarkup(createElement(ThoughtsBar, {
  thoughts: { text: "**Plan**\n<b>hi</b>", kind: "summary", seconds: 4, tokens: 10 },
}));
assert.match(folded, /Reasoning summary/);   // a provider's summary is labelled plainly
assert.doesNotMatch(folded, /Model reasoning/);
assert.match(folded, /aria-expanded="false"/);
assert.doesNotMatch(folded, /aria-controls/);   // no panel to point at while folded
assert.doesNotMatch(folded, /thoughts-panel/);

const open = renderToStaticMarkup(createElement(ThoughtsBar, {
  thoughts: { text: "**Plan**\n<b>hi</b>", kind: "summary", seconds: 4, tokens: 10 },
  defaultOpen: true,
}));
assert.match(open, /thoughts-panel/);
assert.match(open, /aria-controls=/);
assert.match(open, /translate="no"/);
assert.match(open, /class="thoughts-heading">Plan</);
assert.match(open, /&lt;b&gt;hi&lt;\/b&gt;/);   // her text is text, never HTML

const full = renderToStaticMarkup(createElement(ThoughtsBar, {
  thoughts: { text: "raw", kind: "full", seconds: null, tokens: null },
}));
assert.match(full, /Model reasoning/);
assert.doesNotMatch(full, /Reasoning summary/);

const quiet = renderToStaticMarkup(createElement(ThoughtsBar, {
  thoughts: { text: null, kind: null, seconds: 24.3, tokens: 608 },
}));
assert.match(quiet, /She thought it over · 24 s/);
assert.doesNotMatch(quiet, /button/);

const nothing = renderToStaticMarkup(createElement(ThoughtsBar, {
  thoughts: { text: null, kind: null, seconds: 5, tokens: null },
}));
assert.equal(nothing, "");

// --- Translation reasoning: its own section, whatever the kind
const translation = renderToStaticMarkup(createElement(ThoughtsBar, {
  thoughts: { text: "how to say it", kind: "summary", seconds: 2, tokens: 50 }, part: "translation",
}));
assert.match(translation, /Translation reasoning/);
assert.doesNotMatch(translation, /Reasoning summary|Model reasoning/);
assert.match(translation, /Show the translation reasoning/);
const translationQuiet = renderToStaticMarkup(createElement(ThoughtsBar, {
  thoughts: { text: null, kind: null, seconds: 3.4, tokens: 90 }, part: "translation",
}));
assert.match(translationQuiet, /Thought about the translation · 3 s/);

// --- Reasoning on, no thinking reported (MH 2026-12-18): a grey line for her own part only
assert.deepEqual(normalizeThoughts({ none: true }), { text: null, kind: null, seconds: null, tokens: null, none: true });
assert.equal(normalizeThoughts({ none: "yes" }), undefined);
assert.equal(normalizeThoughts({ none: true, tokens: 12 })?.none, undefined);   // a count wins
const instant = renderToStaticMarkup(createElement(ThoughtsBar, { thoughts: normalizeThoughts({ none: true })! }));
assert.match(instant, /thoughts-quiet/);
assert.match(instant, /replied instantly \(no thinking reported\)/);
assert.equal(renderToStaticMarkup(createElement(ThoughtsBar, {
  thoughts: normalizeThoughts({ none: true })!, part: "translation",
})), "");

console.log("thoughts.test.ts: ok");
