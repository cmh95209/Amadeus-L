import assert from "node:assert/strict";

import { fileExtensionBadge, formatBytes, formatMonthLabel, groupGalleryByMonth } from "../src/gallery";
import type { GalleryItem } from "../src/gallery";

function makeItem(id: number, created_at: string): GalleryItem {
  return {
    id,
    kind: "picture",
    name: `img-${id}.jpg`,
    caption: "",
    on_desk: false,
    number: id,
    turn: id,
    thumb_url: `/attachments/${id}/thumb`,
    url: `/attachments/${id}/file`,
    amadeus_label: `Picture ${id}`,
    conversation_id: 1,
    conversation_title: "General",
    message_id: id * 10,
    message_exists: true,
    detached: false,
    bytes: 1024 * id,
    created_at,
    gallery_category: "photos",
  };
}

assert.equal(formatBytes(0), "0 B");
assert.equal(formatBytes(512), "512 B");
assert.equal(formatBytes(1536), "1.5 KB");
assert.equal(formatBytes(15 * 1024), "15 KB");
assert.equal(formatBytes(2.5 * 1024 * 1024), "2.5 MB");
assert.equal(formatBytes(null), "");

assert.equal(formatMonthLabel("2026-12"), "December 2026");
assert.equal(formatMonthLabel("2026-01"), "January 2026");
assert.equal(formatMonthLabel("unknown"), "Earlier");

assert.equal(fileExtensionBadge("Quarterly Report.pdf"), "PDF");
assert.equal(fileExtensionBadge("notes"), "FILE");

const grouped = groupGalleryByMonth([
  makeItem(3, "2026-12-06 10:00:00"),
  makeItem(2, "2026-12-01 08:00:00"),
  makeItem(1, "2026-11-28 21:15:00"),
]);
assert.equal(grouped.length, 2);
assert.equal(grouped[0].label, "December 2026");
assert.deepEqual(grouped[0].items.map((i) => i.id), [3, 2]);
assert.equal(grouped[1].label, "November 2026");
assert.deepEqual(grouped[1].items.map((i) => i.id), [1]);

console.log("gallery.test.ts: ok");
