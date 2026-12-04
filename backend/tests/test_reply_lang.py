# -*- coding: utf-8 -*-
"""Her translation line in the reader's language on the FIRST cloud call
(reply_lang.py; tester 2026-12-04, Vertex + Simplified Chinese: greetings and
touches came back in English). English and Japanese readers: nothing changes."""
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from langchain_core.utils.function_calling import convert_to_openai_tool  # noqa: E402

import chat  # noqa: E402
import display_lang  # noqa: E402
import reply_lang  # noqa: E402

OTHERS = {"zh": ("Simplified Chinese", True), "ms": ("Malay", False),
          "ta": ("Tamil", True), "hi": ("Hindi", True)}


class _Lang(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "language.txt")
        display_lang.set_path_for_tests(self.path)

    def tearDown(self):
        display_lang.set_path_for_tests(None)
        self.tmp.cleanup()

    def use(self, code):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(code + "\n")


class UnchangedReadersTests(_Lang):
    def test_english_and_japanese_get_the_same_form_rules_and_no_reminder(self):
        original = json.dumps(convert_to_openai_tool(chat.AmadeusPack), sort_keys=False)
        for code in ("en", "ja"):
            with self.subTest(code=code):
                self.use(code)
                self.assertIs(reply_lang.pack_schema(chat.AmadeusPack), chat.AmadeusPack)
                self.assertEqual(json.dumps(chat._pack_tool(), sort_keys=False), original)
                self.assertEqual(reply_lang.tail_line(), "")
                self.assertEqual(reply_lang.with_tail("[arrival]"), "[arrival]")
        self.use("en")
        self.assertIs(chat._lang_rules(chat._PACK_RULES), chat._PACK_RULES)
        self.assertIs(chat._lang_rules(chat._PLAIN_RULES_JA), chat._PLAIN_RULES_JA)


class OtherReadersTests(_Lang):
    def test_form_names_the_language(self):
        for code, (name, own_script) in OTHERS.items():
            with self.subTest(code=code):
                self.use(code)
                tool = chat._pack_tool()
                fn = tool["function"]
                self.assertEqual(fn["name"], "AmadeusPack")
                props = fn["parameters"]["properties"]
                self.assertEqual(list(props), ["assistant_reply_JPS", "assistant_reply_ENG"])
                self.assertEqual(fn["parameters"]["required"], ["assistant_reply_JPS", "assistant_reply_ENG"])
                eng, jps = props["assistant_reply_ENG"]["description"], props["assistant_reply_JPS"]["description"]
                self.assertIn(f"write this field in {name}, not English", eng)
                self.assertEqual("own script" in eng, own_script)
                self.assertIn(f"the {name} translation", jps)
                self.assertNotIn("the English translation", jps)
                self.assertNotIn("English belongs", jps)
                self.assertNotIn("$defs", json.dumps(tool))
                # A parsed answer is still an AmadeusPack.
                made = reply_lang.pack_schema(chat.AmadeusPack)(
                    assistant_reply_JPS="ちょっと。", assistant_reply_ENG="x")
                self.assertIsInstance(made, chat.AmadeusPack)

    def test_reminder_names_the_language(self):
        for code, (name, own_script) in OTHERS.items():
            with self.subTest(code=code):
                self.use(code)
                line = reply_lang.tail_line()
                self.assertIn(f"in {name}", line)
                self.assertEqual("own script" in line, own_script)
                self.assertTrue(reply_lang.with_tail("[arrival]").endswith(line))

    def test_reminder_switch(self):
        self.use("zh")
        old = reply_lang.TAIL_REMINDER
        reply_lang.TAIL_REMINDER = False
        try:
            self.assertEqual(reply_lang.tail_line(), "")
        finally:
            reply_lang.TAIL_REMINDER = old

    def test_rules_lose_the_leftover_english_lines(self):
        for code, (name, own_script) in OTHERS.items():
            with self.subTest(code=code):
                self.use(code)
                c = chat._lang_rules(chat._PACK_RULES)["content"]
                self.assertIn(f"as a {name} translation", c)
                self.assertNotIn("append the English translation", c)
                self.assertNotIn("translation from English", c)
                self.assertEqual("own script" in c, own_script)

    def test_local_rules_do_not_change(self):
        # The built-in model never sees the form: its prompt keeps the
        # pre-existing language swap only (same prompt cache as before).
        self.use("zh")
        p = chat._lang_rules(chat._PLAIN_RULES_JA)["content"]
        self.assertIn("translation from English", p)
        self.assertNotIn("own script", p)
        self.assertNotIn(reply_lang.tail_line(), p)

    def test_structured_cloud_call_uses_the_language_form(self):
        self.use("zh")
        seen = {}

        class Client:
            def with_structured_output(self, schema, method=None):
                seen["schema"] = schema
                return SimpleNamespace(invoke=lambda messages: schema(
                    assistant_reply_JPS="ちょっとね。", assistant_reply_ENG="有点。"))

        result = chat._structured(Client(), chat.AmadeusPack, [{"role": "user", "content": "x"}])
        self.assertIsInstance(result, chat.AmadeusPack)
        props = convert_to_openai_tool(seen["schema"])["function"]["parameters"]["properties"]
        self.assertIn("Simplified Chinese", props["assistant_reply_ENG"]["description"])


if __name__ == "__main__":
    unittest.main()
