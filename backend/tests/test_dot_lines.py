# -*- coding: utf-8 -*-
"""Her old "……" lines in the prompt (live run 4, 2026-12-12): dot runs become
one "…", dot-only lines one "…", the same text always the same result; what is
stored and shown is unchanged. Also: a reply needs real letters to be saved."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import dot_lines  # noqa: E402


class PromptLineTests(unittest.TestCase):
    def test_runs_collapse(self):
        cases = {
            "……。": "…",
            "……": "…",
            "… … …": "…",
            "……。……。……。": "…",
            "ふふ……。ちょっと、そんなところを……。": "ふふ…。ちょっと、そんなところを…。",
            "そうね......考えてみる": "そうね…考えてみる",
            "……\n……。\n……\nそうね。": "…\nそうね。",
            "……そんなに……。\n……。": "…そんなに…。\n…",
            "ん…": "ん…",
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(dot_lines.prompt_line(text), want)

    def test_never_empty_and_deterministic(self):
        for text in ("……。\n\n……", "   ……   ", "…"):
            with self.subTest(text=text):
                once = dot_lines.prompt_line(text)
                self.assertEqual(once, dot_lines.prompt_line(text))
                self.assertTrue(once.strip())

    def test_lines_without_dot_runs_are_unchanged(self):
        for text in ("", "今日はいい天気ね。", "3.14 です", "ジョン・スミス", "v3.5.1",
                     "Hello. Fine!", "？！\n…まあね", "It is 9.30."):
            with self.subTest(text=text):
                want = text if text != "？！\n…まあね" else text
                self.assertEqual(dot_lines.prompt_line(text), want)


class HasWordsTests(unittest.TestCase):
    def test_real_short_replies(self):
        for text in ("ええ", "はい?", "何よ?", "OK…", "ん……", "Saya…", "हाँ…", "好…"):
            with self.subTest(text=text):
                self.assertTrue(dot_lines.has_words(text))

    def test_dots_and_gasps(self):
        for text in ("… … …", "……。", "っ……！", "ー……", "...?", "", "・・・"):
            with self.subTest(text=text):
                self.assertFalse(dot_lines.has_words(text))


class PromptSnapshotTests(unittest.TestCase):
    """Her stored lines keep their dots; only the prompt copy is collapsed."""

    def setUp(self):
        import memory
        self.memory = memory
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        previous = os.getcwd()
        os.chdir(directory.name)            # memory.py's data folder is relative
        self.addCleanup(os.chdir, previous)
        os.makedirs("data", exist_ok=True)

    def test_old_assistant_lines_are_collapsed_in_the_prompt_only(self):
        m = self.memory
        conv = m.load_active_conversation()
        m.append_message("user", "Hi.", conversation_id=conv)
        dotted = "……。\n……\nふふ……。そうね……。"
        aid = m.append_message("assistant", "Heh... right.", conversation_id=conv, japanese=dotted)
        m.append_message("user", "……。", conversation_id=conv)
        prompt = m.load_memory_for_prompt(conversation_id=conv)
        mine = next(p for p in prompt if p["id"] == aid)
        self.assertTrue(mine["content"].endswith("…\nふふ…。そうね…。"))
        self.assertEqual(prompt, m.load_memory_for_prompt(conversation_id=conv))
        # The user's own words are left as written.
        self.assertTrue(prompt[-1]["content"].endswith("……。"))
        import sqlite3
        with sqlite3.connect("data/memory.db") as db:
            stored = db.execute("SELECT japanese FROM messages WHERE id = ?", (aid,)).fetchone()[0]
        self.assertEqual(stored, dotted)


class RepeatPenaltyNameTests(unittest.TestCase):
    """Settings -> Sampling "repetition_penalty": her llama-server (b11400)
    reads only "repeat_penalty" and ignored the other name."""

    def build(self, builtin):
        from unittest.mock import patch
        import llm
        sampling = {"repetition_penalty": {"enabled": True, "value": 1.1}}
        with patch.object(llm.memory, "load_sampling", return_value=sampling):
            client, sent = llm._build_client("http://127.0.0.1:8091/v1", "x", "m", "off",
                                             builtin=builtin, reply_cap=512)
        return client.extra_body or {}, sent

    def test_builtin_sends_repeat_penalty(self):
        extra, sent = self.build(True)
        self.assertEqual(extra.get("repeat_penalty"), 1.1)
        self.assertNotIn("repetition_penalty", extra)
        self.assertIn("repetition_penalty", sent)     # Settings still lists its own name

    def test_other_servers_keep_the_name(self):
        extra, _ = self.build(False)
        self.assertEqual(extra.get("repetition_penalty"), 1.1)


if __name__ == "__main__":
    unittest.main()
