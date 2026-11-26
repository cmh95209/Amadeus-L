import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ReleaseMarkdown } from "../src/components/ReleaseMarkdown";
import { UpdateDot, UpdatePanel } from "../src/components/UpdatePanel";
import type { UpdatesHook } from "../src/useUpdates";

const notes = renderToStaticMarkup(createElement(ReleaseMarkdown, {
  markdown: [
    "## A faster startup",
    "- **Improved** launch",
    "- [Read the docs](https://example.org/docs)",
    "<img src='https://example.org/banner.png'>",
    "<script>alert(1)</script>",
    "[unsafe](javascript:alert(1))",
  ].join("\n"),
}));
assert.match(notes, /<h6>.*A faster startup.*<\/h6>/);
assert.match(notes, /<ul><li><strong>/);
assert.match(notes, /href="https:\/\/example.org\/docs" target="_blank" rel="noopener noreferrer"/);
assert.match(notes, /&lt;script&gt;/);
assert.doesNotMatch(notes, /<script|<img|href="javascript:/);

const status: NonNullable<UpdatesHook["status"]> = {
  version: "v3.3.1",
  release: null,
  unseen: false,
  checked_at: "2026-11-26T12:00:00+00:00",
  check_error: false,
  check_at_start: false,
  can_update: false,
  update_session: "session",
  update_restarting: false,
  update_download_failed: false,
};
const noop = async () => {};
const renderPanel = (next: UpdatesHook["status"]) => renderToStaticMarkup(createElement(UpdatePanel, {
  updates: {
    status: next, busy: false, updating: false, error: "",
    check: noop, setAtStart: noop, start: noop,
  },
}));
assert.equal(renderPanel({ ...status, version: null }), "");
const current = renderPanel(status);
assert.match(current, /You have the latest version/);
assert.match(current, /role="switch" aria-checked="false"/);

const available = renderPanel({
  ...status,
  release: {
    tag: "v3.3.2", title: "A faster startup", url: "https://example.org/releases/v3.3.2",
    body: "**Startup fixes**", banner: null,
  },
  can_update: true,
});
assert.match(available, /Update available/);
assert.match(available, /A faster startup/);
assert.match(available, /Update now/);
assert.doesNotMatch(available, /You have the latest version/);
assert.match(renderToStaticMarkup(createElement(UpdateDot, { unseen: true })), /update-dot/);
assert.equal(renderToStaticMarkup(createElement(UpdateDot, { unseen: false })), "");
