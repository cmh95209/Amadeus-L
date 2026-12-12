"""Chat organization against a temporary database and Flask test client."""
import os
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import api
import attachments
import memory as store


class ChatOrganizationTests(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        folder = resources.enter_context(tempfile.TemporaryDirectory())
        self.db = os.path.join(folder, "memory.db")
        resources.enter_context(patch.object(store, "PATH_TO_MEMORY", self.db))
        resources.enter_context(patch.object(store, "PATH_TO_ACTIVE_CONV", os.path.join(folder, "active.txt")))
        resources.enter_context(patch.object(store, "effective_context_budget", return_value=16000))
        self.client = api.application.test_client()

    def snapshot(self):
        response = self.client.get("/conversations")
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def organize(self, chat, change):
        return self.client.patch(f"/conversations/{chat}/organization", json=change)

    def test_migrate_existing_chats_to_ungrouped(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                         "title TEXT, created_at TEXT, updated_at TEXT)")
            conn.execute("INSERT INTO conversations VALUES (3, 'Existing', '2026-01-01', '2026-01-01')")
        snapshot = self.snapshot()
        self.assertEqual(snapshot["active_id"], 3)
        self.assertEqual(snapshot["groups"], [])
        self.assertEqual(snapshot["conversations"][0]["title"], "Existing")
        self.assertIsNone(snapshot["conversations"][0]["group_id"])
        self.assertFalse(snapshot["conversations"][0]["archived"])

    def test_archive_and_restore_preserve_group_transcript_and_attachment(self):
        chat = self.snapshot()["active_id"]
        group = self.client.post("/conversation-groups", json={"name": "Trips"}).get_json()["groups"][0]["id"]
        self.assertEqual(self.organize(chat, {"group_id": group}).status_code, 200)
        file = attachments.save_upload("notes.txt", b"Sample route notes", chat)
        message = store.append_message("user", "A sample route", conversation_id=chat)
        attachments.claim([file["id"]], message, chat)
        with patch.object(api.reply_jobs, "current", return_value=object()):
            self.assertEqual(self.organize(chat, {"archived": True}).status_code, 409)
        response = self.organize(chat, {"archived": True})
        self.assertEqual(response.status_code, 200)
        active = response.get_json()["active_id"]
        self.assertNotEqual(active, chat)
        self.assertEqual(self.snapshot()["active_id"], active)
        self.assertEqual(self.client.post(f"/conversations/{chat}/activate").status_code, 404)
        self.assertEqual(self.client.delete(f"/conversations/{active}").status_code, 400)
        transcript = self.client.post("/getMemory", json={"conversation_id": chat}).get_json()
        self.assertEqual(transcript["messages"][0]["id"], message)
        search = self.client.get("/conversations/search?q=sample+route").get_json()
        self.assertEqual([hit["id"] for hit in search["results"]], [message])
        gallery = self.client.get("/gallery").get_json()
        self.assertEqual([item["id"] for item in gallery["items"]], [file["id"]])
        self.assertEqual(self.organize(chat, {"archived": False}).status_code, 200)
        restored = next(row for row in self.snapshot()["conversations"] if row["id"] == chat)
        self.assertEqual(restored["group_id"], group)
        self.assertFalse(restored["archived"])
        self.assertEqual(self.snapshot()["active_id"], active)

    def test_group_rename_and_removal_preserve_open_and_archived_chats(self):
        first = self.snapshot()["active_id"]
        second = store.create_conversation("Second")
        group = self.client.post("/conversation-groups", json={"name": "Trips"}).get_json()["groups"][0]["id"]
        for chat in (first, second):
            self.assertEqual(self.organize(chat, {"group_id": group}).status_code, 200)
        self.assertEqual(self.organize(second, {"archived": True}).status_code, 200)
        updated = self.client.patch(f"/conversation-groups/{group}", json={"name": "旅行"}).get_json()
        self.assertEqual(updated["groups"], [{"id": group, "name": "旅行"}])
        self.assertEqual(self.client.delete(f"/conversation-groups/{group}").status_code, 200)
        snapshot = self.snapshot()
        self.assertEqual(snapshot["groups"], [])
        self.assertEqual({row["id"]: (row["group_id"], row["archived"]) for row in snapshot["conversations"]},
                         {first: (None, False), second: (None, True)})
        self.assertEqual(self.organize(first, {"group_id": group}).status_code, 404)
        self.assertEqual(self.organize(first, {"group_id": False}).status_code, 400)
        self.assertEqual(self.organize(first, {"archived": 1}).status_code, 400)

    def test_concurrent_archive_and_retry_leave_one_open_chat(self):
        first = self.snapshot()["active_id"]
        second = store.create_conversation("Second")
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(lambda chat: store.set_conversation_archived(chat, True),
                                           [first, second])), [True, True])
        self.assertEqual(self.organize(second, {"archived": True}).status_code, 200)
        snapshot = self.snapshot()
        self.assertEqual(len(snapshot["conversations"]), 3)
        open_chats = [row["id"] for row in snapshot["conversations"] if not row["archived"]]
        self.assertEqual(open_chats, [snapshot["active_id"]])
