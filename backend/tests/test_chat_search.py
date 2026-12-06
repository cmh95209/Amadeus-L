"""Tests for Telegram/WhatsApp-style conversation search (keyword + meaning)."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image

import api
import attachments
import chat_search
import memory as store
import transcript_vector_index


def make_jpeg():
    img = Image.new("RGB", (32, 32), (40, 90, 180))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


class ChatSearchTests(unittest.TestCase):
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
        store.list_conversations()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self._dir.cleanup()

    def test_multilingual_keyword_search_en_ja_zh_ms_ta_hi(self):
        u_en = store.append_message("user", "Let's grab Coffee near Akihabara!", conversation_id=1)
        a_ja = store.append_message(
            "assistant",
            "Fine, but I'm getting Dr Pepper instead.",
            conversation_id=1,
            japanese="しょうがないわね、私はドクターペッパーにするから。",
        )
        u_zh = store.append_message("user", "晚上一起去吃麻辣火锅吧", conversation_id=1)
        u_ms = store.append_message("user", "Selamat pagi, jom makan nasi lemak", conversation_id=1)
        u_ta = store.append_message("user", "வணக்கம் நண்பரே, இன்று எப்படி இருக்கிறீர்கள்", conversation_id=1)
        u_hi = store.append_message("user", "नमस्ते, आज मौसम बहुत अच्छा है", conversation_id=1)

        # Case-insensitive English
        res = self.client.get("/conversations/search?q=coffee&conversation_id=1").get_json()
        self.assertEqual([r["id"] for r in res["results"]], [u_en])

        # Japanese substring inside assistant's japanese column (even when not in English content)
        res_ja = self.client.get("/conversations/search?q=ドクターペッパー&conversation_id=1").get_json()
        self.assertEqual([r["id"] for r in res_ja["results"]], [a_ja])
        self.assertIn("japanese", res_ja["results"][0]["matched_fields"])

        # Chinese / Malay / Tamil / Hindi substrings without word-space assumptions
        self.assertEqual([r["id"] for r in chat_search.search("麻辣火锅", conversation_id=1)["results"]], [u_zh])
        self.assertEqual([r["id"] for r in chat_search.search("NASI LEMAK", conversation_id=1)["results"]], [u_ms])
        self.assertEqual([r["id"] for r in chat_search.search("வணக்கம்", conversation_id=1)["results"]], [u_ta])
        self.assertEqual([r["id"] for r in chat_search.search("मौसम", conversation_id=1)["results"]], [u_hi])

    def test_ignores_inactive_regenerated_versions(self):
        u1 = store.append_message("user", "Tell me a secret", conversation_id=1)
        old_v = store.append_message("assistant", "Old secret banana version", conversation_id=1, japanese="バナナ")
        new_v = store.append_message("assistant", "New shiny apple version", conversation_id=1, japanese="りんご")
        store.set_message_active(old_v, False)
        store.set_message_active(new_v, True)

        self.assertEqual(chat_search.search("banana", conversation_id=1)["results"], [])
        hits = chat_search.search("apple", conversation_id=1)["results"]
        self.assertEqual([h["id"] for h in hits], [new_v])
        self.assertGreater(u1, 0)

    def test_matches_attachments_and_cross_chat_scope(self):
        conv2 = store.create_conversation("Work")
        row = attachments.save_upload("quarterly-budget.txt", b"Q4 numbers", conv2)
        msg_att = store.append_message("user", "Take a look", conversation_id=conv2)
        attachments.claim([row["id"]], msg_att, conv2)
        msg_c1 = store.append_message("user", "Checking the budget later", conversation_id=1)

        # Single-chat scope sees only chat 1
        c1 = chat_search.search("budget", conversation_id=1)
        self.assertEqual([r["id"] for r in c1["results"]], [msg_c1])

        # All-chats scope sees both chats (newest first) and flags attachment hit
        all_res = chat_search.search("budget", conversation_id=None)
        ids = {r["id"] for r in all_res["results"]}
        self.assertEqual(ids, {msg_c1, msg_att})
        att_hit = next(r for r in all_res["results"] if r["id"] == msg_att)
        self.assertIn("attachment", att_hit["matched_fields"])
        self.assertEqual(att_hit["conversation_title"], "Work")

    def test_meaning_mode_soft_fails_when_sidecar_offline_and_merges_when_online(self):
        m1 = store.append_message("user", "My orange kitten fell asleep on the keyboard", conversation_id=1)
        m2 = store.append_message("user", "Let's buy cat food tomorrow", conversation_id=1)

        # Offline / no worker -> soft-fails to keyword results with meaning_status='unavailable'
        with patch.object(transcript_vector_index, "begin_query", return_value=None):
            res = chat_search.search("cat", conversation_id=1, mode="meaning")
            self.assertEqual(res["meaning_status"], "unavailable")
            self.assertEqual([r["id"] for r in res["results"]], [m2])

        # Online -> merges exact keyword match (m2) and semantic match (m1)
        conn = store._connect_db()
        try:
            indexed = {r["id"]: r for r in transcript_vector_index.source_rows(conn, [m1, m2])}
        finally:
            conn.close()
        fake_hits = {
            m1: (transcript_vector_index.content_hash(indexed[m1]), 0.72),
            m2: (transcript_vector_index.content_hash(indexed[m2]), 0.81),
        }
        fake_job = SimpleNamespace(hits=lambda _excluded: fake_hits, status="ok")
        with patch.object(transcript_vector_index, "begin_query", return_value=fake_job):
            res = chat_search.search("cat", conversation_id=1, mode="meaning")
            self.assertEqual(res["meaning_status"], "ok")
            self.assertEqual([r["id"] for r in res["results"]], [m2, m1])
            self.assertEqual(res["results"][0]["match_kind"], "both")
            self.assertEqual(res["results"][1]["match_kind"], "meaning")

    def test_meaning_hash_matches_index_for_null_and_whitespace_japanese(self):
        user = store.append_message("user", "Look at that comet", conversation_id=1)
        japanese = "  彗星が見えるね。\n"
        assistant = store.append_message("assistant", "I see it too", conversation_id=1, japanese=japanese)
        conn = store._connect_db()
        try:
            indexed = {r["id"]: r for r in transcript_vector_index.source_rows(conn, [user, assistant])}
        finally:
            conn.close()
        self.assertIsNone(indexed[user]["japanese"])
        self.assertEqual(indexed[assistant]["japanese"], japanese)

        digests = {mid: transcript_vector_index.content_hash(row) for mid, row in indexed.items()}
        active = {r["id"]: r for r in chat_search._active_messages(1)}
        self.assertEqual({mid: transcript_vector_index.content_hash(active[mid]) for mid in digests}, digests)
        fake_hits = {user: (digests[user], 0.85), assistant: (digests[assistant], 0.80)}
        fake_job = SimpleNamespace(hits=lambda _excluded: fake_hits, status="ok")
        with patch.object(transcript_vector_index, "begin_query", return_value=fake_job):
            res = chat_search.search("astronomy", conversation_id=1, mode="meaning")
        self.assertEqual(res["meaning_status"], "ok")
        self.assertEqual([(r["id"], r["match_kind"]) for r in res["results"]],
                         [(user, "meaning"), (assistant, "meaning")])


if __name__ == "__main__":
    unittest.main()
