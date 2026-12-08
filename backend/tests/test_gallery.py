"""Tests for Gallery listing, Amadeus labels, detached delete choice (1A), and cleanup."""
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image

import api
import attachments
import gallery
import memory as store


def make_jpeg(color=(180, 50, 50)):
    img = Image.new("RGB", (64, 48), color)
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


class GalleryTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self._dir.name, "memory.db")
        self._patches = [
            patch.object(store, "PATH_TO_MEMORY", self.db),
            patch.object(store, "PATH_TO_ACTIVE_CONV", os.path.join(self._dir.name, "active_conv.txt")),
            patch.object(store, "load_active_conversation", return_value=1),
            patch.object(store, "effective_context_budget", return_value=16000),
        ]
        for p in self._patches:
            p.start()
        self.client = api.application.test_client()
        # Seed default conversation
        store.list_conversations()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self._dir.cleanup()

    def _send_picture(self, name="photo.jpg", conv=1, caption="A sunny park"):
        row = attachments.save_upload(name, make_jpeg(), conv)
        mid = store.append_message("user", f"Here is {name}", conversation_id=conv)
        claimed = attachments.claim([row["id"]], mid, conv)[0]
        if caption:
            conn = store._connect_db()
            try:
                conn.execute("UPDATE attachments SET caption = ? WHERE id = ?", (caption, claimed["id"]))
                conn.commit()
            finally:
                conn.close()
        return claimed["id"], mid

    def _send_doc(self, name="notes.txt", text="Hello world\nSecond line", conv=1):
        row = attachments.save_upload(name, text.encode("utf-8"), conv)
        mid = store.append_message("user", f"Read {name}", conversation_id=conv)
        claimed = attachments.claim([row["id"]], mid, conv)[0]
        return claimed["id"], mid

    def test_lists_sent_only_with_amadeus_labels_and_counts(self):
        pic_id, pic_msg = self._send_picture("cat.jpg", conv=1, caption="Orange cat sleeping")
        doc_id, doc_msg = self._send_doc("report.txt", conv=1)
        # Unsent composer card must NOT appear in Gallery.
        unsent = attachments.save_upload("draft.jpg", make_jpeg((10, 120, 200)), 1)

        res = self.client.get("/gallery")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["counts"], {"all": 2, "photos": 1, "videos": 0, "documents": 1, "media": 0})
        by_id = {item["id"]: item for item in data["items"]}
        self.assertNotIn(unsent["id"], by_id)
        self.assertEqual(by_id[pic_id]["amadeus_label"], "Picture 1")
        self.assertEqual(by_id[pic_id]["message_id"], pic_msg)
        self.assertTrue(by_id[pic_id]["message_exists"])
        self.assertEqual(by_id[doc_id]["amadeus_label"], "Document 1")
        self.assertEqual(by_id[doc_id]["message_id"], doc_msg)

    def test_filter_by_amadeus_label_conversation_category_and_unicode(self):
        conv2 = store.create_conversation("Travel")
        self._send_picture("tokyo.jpg", conv=1, caption="東京タワーの夜景")
        p2, _ = self._send_picture("ramen.jpg", conv=conv2, caption="豚骨ラーメンと餃子")
        self._send_doc("plan.txt", conv=conv2)

        # Filter by exact Amadeus label in chat 2
        res = self.client.get(f"/gallery?conversation_id={conv2}&q=Picture+1")
        data = res.get_json()
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["id"], p2)
        self.assertEqual(data["items"][0]["conversation_title"], "Travel")

        # Filter by Japanese caption across all chats
        ja_res = self.client.get("/gallery?q=ラーメン").get_json()
        self.assertEqual(len(ja_res["items"]), 1)
        self.assertEqual(ja_res["items"][0]["id"], p2)

        # Category filter keeps total counts intact across categories
        doc_res = self.client.get(f"/gallery?conversation_id={conv2}&category=documents").get_json()
        self.assertEqual(len(doc_res["items"]), 1)
        self.assertEqual(doc_res["items"][0]["amadeus_label"], "Document 1")
        self.assertEqual(doc_res["counts"]["photos"], 1)
        self.assertEqual(doc_res["counts"]["documents"], 1)

    def test_keep_attachments_on_delete_detaches_safely_and_survives_cleanup(self):
        pic_id, msg_id = self._send_picture("keep-me.jpg", conv=1)
        original_file = attachments.file_path(pic_id)
        self.assertTrue(original_file and os.path.isfile(original_file))

        # Delete message with keep_attachments=1 (Option 1A unchecked)
        resp = self.client.delete(f"/memory/{msg_id}?keep_attachments=1")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(store.message_row_exists(msg_id))
        self.assertTrue(os.path.isfile(original_file))

        # Must be off her desk, NOT treated as a pending unsent card, and survive cleanup_unsent
        self.assertEqual(attachments.desk(1), [])
        self.assertEqual(attachments.pending([pic_id]), [])
        cleaned = attachments.cleanup_unsent(now=datetime.now() + timedelta(days=10))
        self.assertEqual(cleaned, 0)
        self.assertTrue(os.path.isfile(original_file))

        # Gallery still lists it as detached with message_exists=False
        gal = self.client.get("/gallery").get_json()
        self.assertEqual(len(gal["items"]), 1)
        item = gal["items"][0]
        self.assertEqual(item["id"], pic_id)
        self.assertEqual(item["amadeus_label"], "Picture 1")
        self.assertTrue(item["detached"])
        self.assertFalse(item["message_exists"])
        self.assertIsNone(item["message_id"])

        # Detached file can be permanently deleted from Gallery
        del_resp = self.client.delete(f"/gallery/{pic_id}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(os.path.isfile(original_file))
        self.assertEqual(self.client.get("/gallery").get_json()["items"], [])

    def test_gallery_refuses_deleting_live_attached_file(self):
        pic_id, _ = self._send_picture("live.jpg", conv=1)
        del_resp = self.client.delete(f"/gallery/{pic_id}")
        self.assertEqual(del_resp.status_code, 409)
        self.assertEqual(len(self.client.get("/gallery").get_json()["items"]), 1)

    def test_attachment_delete_removes_detached_file_without_reaction(self):
        pic_id, msg_id = self._send_picture("detached.jpg")
        file_path = attachments.file_path(pic_id)
        self.assertTrue(store.delete_message(msg_id, keep_attachments=True))

        with patch.object(api, "has_api_key") as check_key:
            response = self.client.delete(f"/attachments/{pic_id}?react=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok", "result": "deleted"})
        check_key.assert_not_called()
        self.assertIsNone(attachments.get(pic_id))
        self.assertFalse(os.path.exists(file_path))
        self.assertEqual(self.client.get("/gallery").get_json()["items"], [])

    def test_delete_reply_reports_all_removed_versions(self):
        _, question = self._send_picture()
        older = store.append_message("assistant", "An older reply", conversation_id=1, reply_to=question)
        newer = store.append_message("assistant", "A newer reply", conversation_id=1, reply_to=question)
        with patch.object(api, "_unlink_voice") as cleanup:
            response = self.client.delete(f"/memory/{older}")
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(response.get_json()["deleted_ids"], [older, newer])
        self.assertCountEqual([call.args[0] for call in cleanup.call_args_list], [older, newer])
        self.assertTrue(store.message_row_exists(question))

    def test_pagination_and_sort_orders(self):
        p1, _ = self._send_picture("small.jpg", conv=1)
        p2, _ = self._send_picture("big.jpg", conv=1)
        conn = store._connect_db()
        try:
            conn.execute("UPDATE attachments SET bytes = 100, created_at = '2026-10-01 10:00:00' WHERE id = ?", (p1,))
            conn.execute("UPDATE attachments SET bytes = 9000, created_at = '2026-12-01 10:00:00' WHERE id = ?", (p2,))
            conn.commit()
        finally:
            conn.close()

        oldest = self.client.get("/gallery?sort=oldest&limit=1&offset=0").get_json()
        self.assertEqual([i["id"] for i in oldest["items"]], [p1])
        self.assertTrue(oldest["has_more"])

        page2 = self.client.get("/gallery?sort=oldest&limit=1&offset=1").get_json()
        self.assertEqual([i["id"] for i in page2["items"]], [p2])
        self.assertFalse(page2["has_more"])

        largest = self.client.get("/gallery?sort=largest").get_json()
        self.assertEqual([i["id"] for i in largest["items"]], [p2, p1])


if __name__ == "__main__":
    unittest.main()
