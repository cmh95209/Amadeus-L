"""Outfit-change reaction tests (2026-12-25).

Verifies:
- outfit_reaction normalization and prompt arrival lines
- local models use plain Japanese (_PLAIN_RULES_JA) with NO forced tools (REFERENCE §33)
- cloud models use the forced AmadeusPack path (and greeting tag -> native Google API)
- POST /conversations/<id>/outfit-reaction validates inputs, claims reply_jobs,
  drops quietly when superseded, and marks outfit lines non-regenerable
"""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ceremony import _FreshAppTests  # noqa: E402


class _CloudLLM:
    def __init__(self, eng="This merlot coat is surprisingly warm.",
                 jps="このメルローのコート、意外と暖かいのね。", before=None):
        self.eng, self.jps, self.before = eng, jps, before
        self.bound = False
        self.messages = None

    def bind_tools(self, tools, tool_choice=None):
        self.bound = True
        return self

    def invoke(self, messages):
        self.messages = messages
        if self.before:
            self.before()
            self.before = None
        return SimpleNamespace(
            content="", tool_call_chunks=None,
            tool_calls=[{"name": "AmadeusPack", "args": {
                "assistant_reply_JPS": self.jps,
                "assistant_reply_ENG": self.eng}}])


class _LocalLLM:
    def __init__(self, jps="へえ、クリスマス仕様のコートにしたのね。"):
        self.jps = jps
        self.bound = False
        self.messages = None

    def bind_tools(self, tools, tool_choice=None):
        self.bound = True
        raise AssertionError("Local outfit reaction must never force tools")

    def invoke(self, messages, **_kwargs):
        self.messages = messages
        return SimpleNamespace(content=self.jps, tool_calls=None)


class OutfitReactionUnitTests(unittest.TestCase):
    def test_normalize_and_arrival_lines(self):
        import outfit_reaction
        self.assertEqual(outfit_reaction.normalize_outfit(" Holly "), "holly")
        self.assertEqual(outfit_reaction.normalize_outfit("buttoned"), "buttoned")
        self.assertIsNone(outfit_reaction.normalize_outfit("unknown"))
        self.assertIsNone(outfit_reaction.normalize_outfit(123))

        changed = outfit_reaction.arrival_line("buttoned", "holly")
        self.assertIn("buttoned white lab coat", changed)
        self.assertIn("Holly in Merlot Christmas outfit", changed)

        same_or_none = outfit_reaction.arrival_line(None, "jacket")
        self.assertIn("classic brown jacket", same_or_none)
        self.assertNotIn("from ", same_or_none)


class OutfitReactionRouteTests(_FreshAppTests):
    def setUp(self):
        super().setUp()
        self.memory.save_ceremony_state("done")
        self.chat.setKey("sk-test")
        self.conv = self.memory.load_active_conversation()
        self.memory.append_message("user", "Hey Amadeus.", conversation_id=self.conv)
        self.memory.append_message(
            "assistant", "Yes?", japanese="なあに？", conversation_id=self.conv)

    def test_cloud_route_stores_non_regenerable_outfit_line(self):
        fake = _CloudLLM()
        with patch.object(self.api, "model_ready", return_value={"ready": True, "reason": ""}), \
             patch.object(self.chat, "_reply_llm", return_value=fake), \
             patch.object(self.chat, "_is_local", return_value=False), \
             patch.object(self.chat, "_start_line_thought"):
            res = self.client.post(
                f"/conversations/{self.conv}/outfit-reaction",
                json={"previous_outfit": "buttoned", "outfit": "holly"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["ready"])
        self.assertIn("merlot", data["response"].lower())
        self.assertTrue(fake.bound)
        tail = fake.messages[-1]["content"] if isinstance(fake.messages[-1], dict) else str(fake.messages[-1])
        self.assertIn("Holly in Merlot", tail)
        # Outfit reactions must not inject startup greeting SITUATION lines
        joined = "\n".join(m["content"] if isinstance(m, dict) else str(m) for m in fake.messages)
        self.assertNotIn("SITUATION:", joined)

        # Stored as kind='outfit' and never regenerable
        row = self.memory.load_greeting_row(data["assistant_id"])
        self.assertEqual(row["kind"], self.memory.GREETING_KIND_OUTFIT)
        mem = self.client.post("/getMemory", json={"conversation_id": self.conv}).get_json()["messages"]
        last = mem[-1]
        self.assertTrue(last["is_greeting"])
        self.assertFalse(last["greeting_regenerable"])
        with self.assertRaises(ValueError):
            self.chat.regenerate_greeting(data["assistant_id"])

    def test_local_path_uses_plain_japanese_without_forced_tools(self):
        fake = _LocalLLM()
        with patch.object(self.api, "model_ready", return_value={"ready": True, "reason": ""}), \
             patch.object(self.chat, "_reply_llm", return_value=fake), \
             patch.object(self.chat, "_is_local", return_value=True), \
             patch.object(self.chat, "_translate_with_fallback", return_value="Oh, a Christmas coat?"), \
             patch.object(self.chat, "_start_line_thought"):
            res = self.client.post(
                f"/conversations/{self.conv}/outfit-reaction",
                json={"previous_outfit": "coat", "outfit": "holly"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["ready"])
        self.assertEqual(data["response"], "Oh, a Christmas coat?")
        self.assertFalse(fake.bound)
        lead = fake.messages[0]["content"] if isinstance(fake.messages[0], dict) else str(fake.messages[0])
        self.assertIn("Japanese", lead)

    def test_validation_busy_and_superseded(self):
        bad = self.client.post(
            f"/conversations/{self.conv}/outfit-reaction",
            json={"previous_outfit": "coat", "outfit": "spacesuit"})
        self.assertEqual(bad.status_code, 400)

        same = self.client.post(
            f"/conversations/{self.conv}/outfit-reaction",
            json={"previous_outfit": "holly", "outfit": "holly"})
        self.assertEqual(same.status_code, 200)
        self.assertFalse(same.get_json()["ready"])

        # Busy reply_jobs refuses cleanly without touching the LLM
        import reply_jobs
        held = reply_jobs.claim(self.conv)
        self.assertIsNotNone(held)
        try:
            with patch.object(self.api, "model_ready", return_value={"ready": True, "reason": ""}):
                busy = self.client.post(
                    f"/conversations/{self.conv}/outfit-reaction",
                    json={"previous_outfit": "coat", "outfit": "holly"})
            self.assertEqual(busy.status_code, 200)
            self.assertTrue(busy.get_json().get("busy"))
        finally:
            reply_jobs.finish(held)

        # User speaks while she is generating -> superseded cleanly
        fake = _CloudLLM(before=lambda: self.memory.append_message(
            "user", "Wait, never mind.", conversation_id=self.conv))
        with patch.object(self.api, "model_ready", return_value={"ready": True, "reason": ""}), \
             patch.object(self.chat, "_reply_llm", return_value=fake), \
             patch.object(self.chat, "_is_local", return_value=False), \
             patch.object(self.chat, "_start_line_thought"):
            sup = self.client.post(
                f"/conversations/{self.conv}/outfit-reaction",
                json={"previous_outfit": "jacket", "outfit": "holly"})
        self.assertEqual(sup.status_code, 200)
        self.assertTrue(sup.get_json().get("superseded"))

        # Cancelled job returns clean 200 (not 502)
        with patch.object(self.api, "model_ready", return_value={"ready": True, "reason": ""}), \
             patch.object(self.api, "generate_greeting", side_effect=reply_jobs.Cancelled()):
            cancelled = self.client.post(
                f"/conversations/{self.conv}/outfit-reaction",
                json={"previous_outfit": "jacket", "outfit": "holly"})
        self.assertEqual(cancelled.status_code, 200)
        self.assertTrue(cancelled.get_json().get("cancelled"))


if __name__ == "__main__":
    unittest.main()
