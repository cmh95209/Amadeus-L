import assert from "node:assert/strict";
import { enterSends } from "../src/components/ComposerBox";

const enter = { key: "Enter", shiftKey: false };
// A real keyboard: Enter sends, Shift+Enter is a line break.
assert.equal(enterSends(enter, false), true);
assert.equal(enterSends({ ...enter, shiftKey: true }, false), false);
// A phone's on-screen keyboard: Enter is a line break; the Send button sends.
assert.equal(enterSends(enter, true), false);
// An input method still composing a word (Japanese, Chinese) never sends.
assert.equal(enterSends({ ...enter, isComposing: true }, false), false);
assert.equal(enterSends({ ...enter, keyCode: 229 }, false), false);
// Other keys never send.
assert.equal(enterSends({ key: "a", shiftKey: false }, false), false);
console.log("composerEnter.test.ts: ok");
