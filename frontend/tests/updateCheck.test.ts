import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ReleaseMarkdown } from "../src/components/ReleaseMarkdown";
import { SystemPanel } from "../src/components/SystemPanel";
import { UpdateDot, UpdatePanel } from "../src/components/UpdatePanel";
import type { SystemStatusHook } from "../src/useSystemStatus";
import type { UpdatesHook } from "../src/useUpdates";

const notes = renderToStaticMarkup(createElement(ReleaseMarkdown, {
  markdown: [
    "### A faster startup",
    "- **Use `Update Amadeus.bat`** for a faster launch",
    "- [Read the docs](https://example.org/docs)",
    "<img src='https://example.org/banner.png'>",
    "![Screenshot](https://example.org/preview_(1).png)",
    "[![Badge](https://example.org/badge.png)](https://example.org/join)",
    "Keep <b>these words</b>.",
    "<script>alert(1)</script>",
    "[unsafe](javascript:alert(1))",
  ].join("\n"),
}));
assert.match(notes, /<h6>.*A faster startup.*<\/h6>/);
assert.match(notes, /<ul><li><strong>/);
assert.match(notes, /<code>Update Amadeus\.bat<\/code>/);
assert.match(notes, /href="https:\/\/example.org\/docs" target="_blank" rel="noopener noreferrer"/);
assert.match(notes, /Keep these words/);
assert.doesNotMatch(notes, /`|!\[|&lt;\/?[a-z]|<script|<img|href="javascript:|badge\.png|preview_\(1\)/);

const status: NonNullable<UpdatesHook["status"]> = {
  app_version: "v3.3.1",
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
const hook = (next: UpdatesHook["status"]): UpdatesHook => ({
  status: next, busy: false, updating: false, error: "",
  check: noop, setAtStart: noop, start: noop,
});
const renderPanel = (next: UpdatesHook["status"]) => renderToStaticMarkup(createElement(UpdatePanel, { updates: hook(next) }));
const visible = (html: string) => html.replace(/<[^>]*>/g, "");
assert.equal(renderPanel({ ...status, version: null }), "");
const current = renderPanel(status);
assert.match(visible(current), /You have the latest version/);
assert.doesNotMatch(visible(current), /Amadeus v3\.3\.1/);
assert.match(current, /role="switch" aria-checked="false"/);
assert.doesNotMatch(current, /Update now/);
const unchecked = renderPanel({ ...status, checked_at: null });
assert.match(unchecked, /Never checked/);
assert.doesNotMatch(unchecked, /You have the latest version/);
const failed = renderPanel({ ...status, check_error: true });
assert.match(failed, /role="alert".*Could not check for updates\./);
assert.doesNotMatch(failed, /You have the latest version/);

const release = {
  tag: "v3.3.9", title: "A faster startup", url: "https://example.org/releases/v3.3.9",
  intro: "Use `--fast` to start faster.\n![Image](https://example.org/image.png)\n<br>Enjoy.",
  banner: "https://example.org/banner.png",
};
const availableStatus = { ...status, release, can_update: true };
const available = renderPanel(availableStatus);
assert.match(visible(available), /Update available: v3\.3\.9/);
assert.doesNotMatch(visible(available), /Amadeus v3\.3\.1/);
assert.match(available, /Use .*<code>--fast<\/code>.*to start faster/s);
assert.match(available, /class="chat-link" href="https:\/\/example\.org\/releases\/v3\.3\.9".*Read the full change log/s);
assert.doesNotMatch(available, /You have the latest version|`|!\[|&lt;\/?[a-z]/);
const order = ["Check for updates", "Update now", "Check at start", "Last checked", 'alt="Release banner"',
  "A faster startup", 'class="release-markdown"', "Read the full change log"].map((part) => available.indexOf(part));
assert.ok(order.every((position, i) => position >= 0 && (i === 0 || order[i - 1] < position)));
assert.match(renderPanel({ ...availableStatus, can_update: false }), /<button[^>]*disabled=""[^>]*>Update now<\/button>/);
const withoutIntro = renderPanel({ ...availableStatus, release: { ...release, intro: "" } });
assert.match(withoutIntro, /A faster startup/);
assert.match(withoutIntro, /Read the full change log/);
assert.doesNotMatch(withoutIntro, /release-markdown/);

const sys: SystemStatusHook = {
  status: { launcher: true, parts: { brain: "ready", voice: "ready", memory: "ready" }, restart: null },
  unreachable: false, restarting: false, otherRestart: false, gaveUp: false, requesting: false,
  error: "", elapsedMs: 0, restart: noop,
};
const renderSystem = (next: UpdatesHook["status"]) => renderToStaticMarkup(createElement(SystemPanel, {
  sys, updates: hook(next),
}));
const system = renderSystem(availableStatus);
assert.match(visible(system), /Live status Amadeus v3\.3\.1/);
assert.ok(system.indexOf("Live status") < system.indexOf("Restart Amadeus"));
assert.ok(system.indexOf("Restart Amadeus") < system.indexOf(">Updates<"));
const sideBranch = renderSystem({
  ...status,
  version: null,
});
assert.match(visible(sideBranch), /Live status Amadeus v3\.3\.1/);
assert.doesNotMatch(sideBranch, />Updates</);
assert.doesNotMatch(renderSystem({ ...status, version: null, app_version: null }), /Amadeus v3\.3\.1/);
assert.match(renderToStaticMarkup(createElement(UpdateDot, { unseen: true })), /update-dot/);
assert.equal(renderToStaticMarkup(createElement(UpdateDot, { unseen: false })), "");
