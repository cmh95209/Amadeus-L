import assert from "node:assert/strict";

import { meaningNoticeText, requiredShownCount, stepMatchIndex } from "../src/chatSearch";
import { splitHighlightRuns } from "../src/searchHighlight";

// Highlight splitting: ASCII case-insensitive, regex metacharacters, JA/ZH/MS/TA/HI
assert.deepEqual(splitHighlightRuns("Hello Coffee coffee!", "coffee"), [
  { text: "Hello ", hit: false },
  { text: "Coffee", hit: true },
  { text: " ", hit: false },
  { text: "coffee", hit: true },
  { text: "!", hit: false },
]);

assert.deepEqual(splitHighlightRuns("price is $10 (net)", "$10 (net)"), [
  { text: "price is ", hit: false },
  { text: "$10 (net)", hit: true },
]);

assert.deepEqual(splitHighlightRuns("私はドクターペッパーが好き", "ドクターペッパー"), [
  { text: "私は", hit: false },
  { text: "ドクターペッパー", hit: true },
  { text: "が好き", hit: false },
]);

assert.deepEqual(splitHighlightRuns("晚上吃麻辣火锅吧", "麻辣火锅"), [
  { text: "晚上吃", hit: false },
  { text: "麻辣火锅", hit: true },
  { text: "吧", hit: false },
]);

assert.deepEqual(splitHighlightRuns("வணக்கம் நண்பரே", "வணக்கம்"), [
  { text: "வணக்கம்", hit: true },
  { text: " நண்பரே", hit: false },
]);

assert.deepEqual(splitHighlightRuns("No match here", ""), [{ text: "No match here", hit: false }]);
assert.deepEqual(splitHighlightRuns("📍 Straße", "STRASSE"), [
  { text: "📍 ", hit: false },
  { text: "Straße", hit: true },
]);
assert.deepEqual(splitHighlightRuns("ß", "s"), [{ text: "ß", hit: true }]);

// Arrow stepping wrap-around
assert.equal(stepMatchIndex(0, 5, -1), 4);
assert.equal(stepMatchIndex(4, 5, 1), 0);
assert.equal(stepMatchIndex(2, 5, -1), 1);
assert.equal(stepMatchIndex(-1, 5, -1), 4);
assert.equal(stepMatchIndex(0, 0, 1), -1);

// Window expansion for jumping past the newest 150 messages
assert.equal(requiredShownCount(500, 10, 150), 500);
assert.equal(requiredShownCount(500, 480, 150), 150);
assert.equal(requiredShownCount(500, 300, 150), 224);

// Meaning fallback notice
assert.equal(meaningNoticeText("ok"), "");
assert.equal(meaningNoticeText(null), "");
assert.ok(meaningNoticeText("unavailable").includes("offline"));
assert.ok(meaningNoticeText("busy").includes("busy"));

console.log("chatSearch.test.ts: ok");
