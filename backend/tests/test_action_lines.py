"""Typed actions stay situational in the prompt and out of durable history."""

from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_greeting_regenerate import _Base

import action_lines


class RuleTests(unittest.TestCase):
    def test_line_any_span_and_off(self):
        text = "Hello, *really* good.\n  *hands you a coffee*  \nThanks."
        self.assertEqual(action_lines.prompt(text), (
            "Hello, really good.\n  [User-described action - hands you a coffee]  \nThanks."
        ))
        self.assertEqual(action_lines.dialogue(text), "Hello, really good.\nThanks.")
        with patch.object(action_lines, "ACTION_RULE", "any_span"):
            self.assertEqual(action_lines.prompt(text), (
                "Hello, [User-described action - really] good.\n"
                "  [User-described action - hands you a coffee]  \nThanks."
            ))
            self.assertEqual(action_lines.dialogue(text), "Hello,  good.\nThanks.")
        with patch.object(action_lines, "ACTION_RULE", "off"):
            self.assertEqual(action_lines.prompt(text), text)
            self.assertEqual(action_lines.dialogue(text), text)

    def test_one_word_cjk_and_literal_markup(self):
        literals = (r"\*escaped\*" + "\n**bold**\n*unmatched\n"
                    "[*label*](https://example.com/a*b*c)\nhttps://example.com/a*b*c")
        self.assertEqual(action_lines.prompt(literals), literals)
        self.assertEqual(action_lines.prompt("*頷く*\n*笑*\n*一* *二*"),
                         "[User-described action - 頷く]\n[User-described action - 笑]\n一 二")


class PersistenceTests(_Base):
    def test_migration_captures_cutoff_once_without_rewriting_rows(self):
        legacy = "legacy-actions.sqlite"
        with closing(sqlite3.connect(legacy)) as conn:
            conn.execute(
                "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, "
                "content TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, conversation_id INTEGER)"
            )
            conn.execute("INSERT INTO messages (id, role, content, conversation_id) "
                         "VALUES (8, 'user', '*legacy text*', 1), (12, 'user', 'deleted', 1)")
            conn.execute("DELETE FROM messages WHERE id = 12")
            conn.commit()

        with patch.object(self.memory, "PATH_TO_MEMORY", legacy):
            old, = self.memory.load_memory_for_prompt(1)
            self.assertEqual(old["content"], "*legacy text*")
            current = self.memory.append_message("user", "*waves*", conversation_id=1)
            self.assertGreater(current, 12)
            history = self.memory.load_memory_for_prompt(1)
            self.assertEqual([row["content"] for row in history], [
                "*legacy text*", "[User-described action - waves]",
            ])
            with closing(self.memory._connect_db()) as conn:
                self.assertEqual(self.memory.action_line_cutoff(conn), 12)
            self.assertEqual(self.memory.load_memory_raw(1)[0]["content"], "*legacy text*")
            with patch.object(action_lines, "APPLY_TO_HISTORY", True):
                old = self.memory.load_memory_for_prompt(1)[0]
            self.assertEqual(old["content"], "[User-described action - legacy text]")

    def test_history_fallback_summary_edit_and_translation_use_the_correct_text(self):
        text = "*waves hello*\nThe date is *Friday*."
        user = self.memory.append_message("user", text, conversation_id=self.tab_a)
        answer = self.memory.append_message("assistant", "Okay.", conversation_id=self.tab_a)
        self.memory.append_message("user", "*bows*", conversation_id=self.tab_a)
        self.memory.append_message("assistant", "I could see you bow.", conversation_id=self.tab_a)
        drafts = self.memory.build_prompt_messages(conversation_id=self.tab_a)
        expected = "[User-described action - waves hello]\nThe date is Friday."
        self.assertEqual(drafts[-4]["content"], expected)
        self.assertIn("user: " + expected, self.chat._voice_first_context_lines(drafts))
        self.assertEqual(self.memory.get_reply_edit_context(answer)["prev_user"], expected)
        self.assertEqual(self.memory.load_memory_raw(self.tab_a)[-4]["content"], text)
        self.assertEqual(drafts[-4]["_window_ids"], (user,))

        self.memory.append_touch_reaction(self.tab_a, "head",
                                          "[Touch event - the user patted your head.]",
                                          "My head!", "頭だよ。")
        drafts = self.memory.build_prompt_messages(conversation_id=self.tab_a)
        chunk = "\n".join(drafts.summary.texts.values())
        with patch.object(self.memory, "_summary_merger", None):
            fallback = self.memory._merge_summary_text("", chunk, 4000)
        self.assertIn("The date is Friday.", fallback)
        for incidental in ("waves hello", "bows", "see you bow", "patted", "頭だよ"):
            self.assertNotIn(incidental, fallback)

    def test_cross_tab_and_switch_summary_use_action_notes(self):
        other = self.memory.create_conversation("Coffee")
        self.memory.append_message("user", "*hands you a coffee*\nReady?",
                                   conversation_id=other)
        with patch.object(self.chat.cross_tab, "store", self.memory), \
                patch.object(self.chat.cross_tab, "catch_up_on", return_value=True):
            context = self.chat.cross_tab.catch_up_block(self.tab_a, budget=1000)["content"]
        self.assertIn("[User-described action - hands you a coffee]", context)
        summary = self.memory.load_previous_tab_summary(other, self.tab_a)
        self.assertEqual(summary["last_message"],
                         "[User-described action - hands you a coffee] Ready?")

    def test_title_waits_for_dialogue(self):
        tab = self.memory.create_conversation()
        self.memory.append_message("user", "*頷く*", conversation_id=tab)
        self.memory.append_message("assistant", "Okay.", conversation_id=tab)
        title = lambda: next(r["title"] for r in self.memory.list_conversations() if r["id"] == tab)
        self.assertEqual(title(), "New chat")
        self.memory.append_message("user", "*waves*\nLet's talk about *coffee*.", conversation_id=tab)
        self.assertEqual(title(), "Let's talk about coffee.")

    def test_both_reply_paths_mirror_only_dialogue_and_skip_action_only_turns(self):
        pack = self.chat.AmadeusPack(assistant_reply_ENG="Okay.", assistant_reply_JPS="そうね。")
        with patch.object(self.chat.cm_bridge, "save_turn", create=True) as mirror, \
                patch.object(self.chat, "getResponsePacked", return_value=pack), \
                patch.object(self.chat, "getResponsePackedVoiceFirst", return_value=pack), \
                patch.object(self.chat, "_translation_llm", return_value=None), \
                patch.object(self.chat, "_note_reply_feelings"), \
                patch.object(self.chat, "maybe_schedule_trust_rescore"):
            for send in (self.chat.getOutputPacked, self.chat.getOutputPackedVoiceFirst):
                mirror.reset_mock()
                send("*waves*\nThis is *important*.")
                self.assertEqual([call.args[1:] for call in mirror.call_args_list],
                                 [("user", "This is important."), ("assistant", "そうね。")])
                mirror.reset_mock()
                send("*waves*")
                mirror.assert_not_called()

    def test_attachment_mirror_retains_labels(self):
        text = "*waves*\nHere is the picture."
        user_id = self.memory.append_message("user", text, conversation_id=self.tab_a)
        cards = [{"kind": "image", "caption": "A blue cup"}]
        with patch.object(self.chat.cm_bridge, "save_turn", create=True) as mirror, \
                patch.object(self.chat.attachments, "caption_message", return_value=cards), \
                patch.object(self.chat.attachments, "title_from_picture"), \
                patch.object(self.chat, "_translation_llm", return_value=None):
            with patch.object(self.chat.threading, "Thread") as thread:
                self.chat._after_picture_turn(self.tab_a, user_id, text, "そうね。")
                work = thread.call_args.kwargs["target"]
            work()
        self.assertEqual([call.args[1:] for call in mirror.call_args_list], [
            ("user", "Here is the picture. [The user showed you a picture: A blue cup]"),
            ("assistant", "そうね。"),
        ])
