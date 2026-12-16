"""Her thoughts in the chat (thoughts.py, 2026-12-17).

Covers: the switch (off by default, saved next to memory.db), the per-reply
collector (does nothing while off; joins, sums, labels and caps), reading
one model answer (each usage shape), only her main reply's calls counting,
the local stream keeping its reasoning on the message, the reasoning keeper
labelling OpenRouter summaries, saving / loading with the reply row, the
history list (existing columns unchanged, never for learning), the reply
payloads and the /show_thoughts routes. A temp database; no network.
"""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from langchain_core.messages import AIMessage  # noqa: E402

import api  # noqa: E402
import call_log  # noqa: E402
import chat  # noqa: E402
import llm  # noqa: E402
import memory as store  # noqa: E402
import thoughts  # noqa: E402
import test_plain_reply as tpr  # noqa: E402


def _answer(reasoning=None, kind=None, tokens=None, usage_shape="openai"):
    extra = {}
    if reasoning is not None:
        extra["reasoning"] = reasoning
    if kind is not None:
        extra["reasoning_kind"] = kind
    meta = {}
    if tokens is not None and usage_shape == "openai":
        meta = {"token_usage": {"completion_tokens_details": {"reasoning_tokens": tokens}}}
    if tokens is not None and usage_shape == "gemini":
        extra["gemini_usage"] = {"thoughtsTokenCount": tokens}
    message = AIMessage(content="reply", additional_kwargs=extra, response_metadata=meta)
    if tokens is not None and usage_shape == "langchain":
        message.usage_metadata = {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3,
                                  "output_token_details": {"reasoning": tokens}}
    return message


class _Home(unittest.TestCase):
    """A temp memory.db (and so a temp show_thoughts.json next to it)."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.db = str(Path(self._dir.name) / "memory.db")
        for p in (patch.object(store, "PATH_TO_MEMORY", self.db),
                  patch.object(store, "PATH_TO_ACTIVE_CONV",
                               str(Path(self._dir.name) / "active_conversation.txt"))):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(thoughts.take)

    def switch(self, on):
        thoughts.save(on)


class SwitchTests(_Home):
    def test_off_by_default_and_saved_next_to_memory(self):
        self.assertFalse(thoughts.is_on())
        self.assertEqual(Path(thoughts.setting_path()).parent, Path(self.db).parent)
        self.assertEqual(thoughts.save(True), {"on": True})
        self.assertTrue(thoughts.is_on())
        self.assertEqual(json.loads(Path(thoughts.setting_path()).read_text()), {"on": True})
        thoughts.save(False)
        self.assertFalse(thoughts.is_on())

    def test_bad_values(self):
        with self.assertRaises(ValueError):
            thoughts.save("yes")
        Path(thoughts.setting_path()).write_text("not json")
        self.assertFalse(thoughts.is_on())
        Path(thoughts.setting_path()).write_text('{"on": "true"}')
        self.assertFalse(thoughts.is_on())

    def test_native_thoughts_only_for_her_reply_while_on(self):
        self.switch(True)
        with call_log.tag("reply"):
            self.assertTrue(thoughts.wants_native_thoughts())
        for job in ("translation", "web_triage", "greeting", "other"):
            with call_log.tag(job):
                self.assertFalse(thoughts.wants_native_thoughts(), job)
        self.switch(False)
        with call_log.tag("reply"):
            self.assertFalse(thoughts.wants_native_thoughts())


class ReadAnswerTests(unittest.TestCase):
    def test_each_usage_shape(self):
        self.assertEqual(thoughts.thinking_tokens(_answer(tokens=608)), 608)
        self.assertEqual(thoughts.thinking_tokens(_answer(tokens=752, usage_shape="gemini")), 752)
        self.assertEqual(thoughts.thinking_tokens(_answer(tokens=40, usage_shape="langchain")), 40)
        self.assertIsNone(thoughts.thinking_tokens(_answer()))
        self.assertIsNone(thoughts.thinking_tokens(SimpleNamespace()))

    def test_from_message(self):
        self.assertEqual(thoughts.from_message(_answer(" hmm ", tokens=5)),
                         {"text": "hmm", "kind": "full", "tokens": 5})
        self.assertEqual(thoughts.from_message(_answer("plan", kind="summary")),
                         {"text": "plan", "kind": "summary", "tokens": None})
        self.assertEqual(thoughts.from_message(_answer(tokens=1182)),
                         {"text": None, "kind": None, "tokens": 1182})
        self.assertIsNone(thoughts.from_message(_answer("   ")))
        self.assertIsNone(thoughts.from_message(_answer(tokens=0)))
        self.assertIsNone(thoughts.from_message(object()))


class CollectorTests(_Home):
    def test_does_nothing_while_off(self):
        thoughts.begin()
        thoughts.add(_answer("secret", tokens=9), 3.0)
        self.assertIsNone(thoughts.take())

    def test_joins_sums_and_labels(self):
        self.switch(True)
        thoughts.begin()
        thoughts.add(_answer("look it up?", tokens=10), 1.25)
        thoughts.add(_answer(tokens=5), 0.5)                    # no text, still counts
        thoughts.add(_answer("**Plan**\nanswer warmly", kind="summary", tokens=20), 2.0)
        self.assertEqual(thoughts.take(), {
            "text": "look it up?\n\n**Plan**\nanswer warmly", "kind": "summary",
            "seconds": 3.8, "tokens": 35})
        self.assertIsNone(thoughts.take())                       # take ends the turn
        thoughts.add(_answer("late"), 1.0)                       # not armed any more
        self.assertIsNone(thoughts.take())

    def test_only_tokens_and_nothing(self):
        self.switch(True)
        thoughts.begin()
        thoughts.add(_answer(tokens=608), 24.0)
        self.assertEqual(thoughts.take(), {"text": None, "kind": None, "seconds": 24.0, "tokens": 608})
        thoughts.begin()
        thoughts.add(_answer(), 2.0)
        self.assertIsNone(thoughts.take())

    def test_cap(self):
        self.switch(True)
        thoughts.begin()
        thoughts.add(_answer("x" * (thoughts.MAX_THOUGHT_CHARS + 500)), 1.0)
        entry = thoughts.take()
        self.assertEqual(len(entry["text"]), thoughts.MAX_THOUGHT_CHARS + len(thoughts.CUT_MARK))
        self.assertTrue(entry["text"].endswith(thoughts.CUT_MARK))

    def test_for_ui(self):
        self.assertIsNone(thoughts.for_ui(None))
        self.assertIsNone(thoughts.for_ui({"text": " ", "tokens": 0}))
        self.assertEqual(thoughts.for_ui({"text": "t", "kind": "odd", "seconds": True, "tokens": -3}),
                         {"text": "t", "kind": "full", "seconds": None, "tokens": None})
        self.assertEqual(thoughts.for_ui({"text": None, "kind": "summary", "seconds": 2, "tokens": 7}),
                         {"text": None, "kind": None, "seconds": 2.0, "tokens": 7})


class ReplyCallTests(_Home):
    """chat._invoke_prompt counts only her main reply's calls."""

    def run_prompt(self, job):
        answer = _answer("why", tokens=3)
        with patch.object(chat, "_invoke_reply_model", return_value=answer):
            if job is None:
                return chat._invoke_prompt(object(), [{"role": "user", "content": "hi"}])
            with call_log.tag(job):
                return chat._invoke_prompt(object(), [{"role": "user", "content": "hi"}])

    def test_reply_counts_helpers_do_not(self):
        self.switch(True)
        for job, counted in ((None, True), ("reply", True), ("translation", False),
                             ("web_triage", False), ("greeting", False), ("touch_reaction", False)):
            thoughts.begin()
            self.assertEqual(self.run_prompt(job).content, "reply")
            entry = thoughts.take()
            if counted:
                self.assertEqual(entry["text"], "why", job)
            else:
                self.assertIsNone(entry, job)

    def test_off_changes_nothing(self):
        thoughts.begin()
        self.assertEqual(self.run_prompt(None).content, "reply")
        self.assertIsNone(thoughts.take())


class LocalStreamTests(_Home):
    """The built-in model's streamed plain line keeps its reasoning on the message."""

    MESSAGES = tpr.PlainStreamTests.MESSAGES

    def setUp(self):
        super().setUp()
        self.client = llm._ThoughtFreeChatOpenAI(
            model="test", base_url=tpr.LOCAL, api_key="fake", timeout=llm.REPLY_TIMEOUT,
            max_tokens=llm.BUILTIN_MAX_TOKENS)
        self.client._amadeus_builtin = True
        self.streams = []
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(
            llm.openai, "DefaultAsyncHttpxClient",
            side_effect=lambda: httpx.AsyncClient(transport=httpx.MockTransport(self.respond))))
        stack.enter_context(patch.object(llm.call_log, "emit"))
        llm.timing.start_reports()
        self.addCleanup(llm.timing.take_reports)

    def respond(self, request):
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              stream=self.streams.pop(0))

    def test_reasoning_reaches_her_thoughts(self):
        self.switch(True)
        self.streams.append(tpr._ReplyEvents([
            {"reasoning_content": "She sounds tired. "}, {"reasoning_content": "Keep it short."},
            "JA: 「", tpr.JA, "」"]))
        thoughts.begin()
        self.assertEqual(chat._plain_jps(self.client, self.MESSAGES), tpr.JA)
        entry = thoughts.take()
        self.assertEqual(entry["text"], "She sounds tired. Keep it short.")
        self.assertEqual(entry["kind"], "full")
        self.assertGreater(entry["seconds"], 0)

    def test_switch_off_same_reply(self):
        self.streams.append(tpr._ReplyEvents([{"reasoning_content": "x"}, "JA: 「", tpr.JA, "」"]))
        thoughts.begin()
        self.assertEqual(chat._plain_jps(self.client, self.MESSAGES), tpr.JA)
        self.assertIsNone(thoughts.take())


class KeepReasoningTests(unittest.TestCase):
    def test_summary_label(self):
        result = SimpleNamespace(generations=[SimpleNamespace(message=AIMessage(content="x"))
                                              for _ in range(3)])
        llm._keep_reasoning_text({"choices": [
            {"message": {"content": "x", "reasoning_content": "raw"}},
            {"message": {"content": "x", "reasoning_details": [
                {"type": "reasoning.summary", "summary": "short"}]}},
            {"message": {"content": "x", "reasoning": "own", "reasoning_details": [
                {"type": "reasoning.text", "text": "own"}]}}]}, result)
        kinds = [g.message.additional_kwargs.get("reasoning_kind") for g in result.generations]
        self.assertEqual(kinds, ["full", "summary", "full"])


class StorageTests(_Home):
    def make_turn(self):
        conv = store.load_active_conversation()
        user = store.append_message("user", "hello", conversation_id=conv)
        her = store.append_message("assistant", "hi", japanese="やあ", conversation_id=conv, reply_to=user)
        return conv, user, her

    def test_save_load_and_history(self):
        conv, user, her = self.make_turn()
        store.set_message_sources(her, [{"kind": "weather", "place": "Town", "url": "https://open-meteo.com/"}])
        store.set_message_thoughts(her, None)          # nothing to store
        self.assertIsNone(store.load_message_thoughts(her))
        store.set_message_thoughts(her, {"text": "**Plan**\nbe kind", "kind": "summary",
                                         "seconds": 4.2, "tokens": 30})
        self.assertEqual(store.load_message_thoughts(her),
                         {"text": "**Plan**\nbe kind", "kind": "summary", "seconds": 4.2, "tokens": 30})
        rows = store.load_memory_raw(conv)
        mine = [m for m in rows if m["id"] == her][0]
        self.assertEqual(mine["thoughts"]["kind"], "summary")
        # the existing fields read by position are unchanged
        self.assertEqual(mine["sources"][0]["place"], "Town")
        self.assertEqual(mine["japanese"], "やあ")
        self.assertNotIn("thoughts", [m for m in rows if m["id"] == user][0])
        # never for learning (summaries, memory)
        learning = store.load_memory_raw(conv, for_learning=True)
        self.assertNotIn("thoughts", [m for m in learning if m["id"] == her][0])

    def test_prompt_history_never_has_thoughts(self):
        conv, _user, her = self.make_turn()
        store.set_message_thoughts(her, {"text": "SECRET-THOUGHT", "kind": "full",
                                         "seconds": 1.0, "tokens": 3})
        prompt = store.build_prompt_messages(conversation_id=conv)
        self.assertNotIn("SECRET-THOUGHT", json.dumps(prompt, default=str, ensure_ascii=False))

    def test_broken_row(self):
        _conv, _user, her = self.make_turn()
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE messages SET thoughts = 'not json' WHERE id = ?", (her,))
        conn.commit()
        conn.close()
        self.assertIsNone(store.load_message_thoughts(her))


class ApiTests(_Home):
    def setUp(self):
        super().setUp()
        self.client = api.application.test_client()

    def test_switch_routes(self):
        self.assertEqual(self.client.get("/show_thoughts").get_json(), {"on": False})
        self.assertEqual(self.client.post("/show_thoughts", json={"on": True}).get_json(), {"on": True})
        self.assertTrue(thoughts.is_on())
        self.assertEqual(self.client.post("/show_thoughts", json={"on": "yes"}).status_code, 400)
        self.assertEqual(self.client.post("/show_thoughts", data="x").status_code, 400)
        self.assertTrue(thoughts.is_on())

    def test_reply_payload_field(self):
        conv = store.load_active_conversation()
        user = store.append_message("user", "hello", conversation_id=conv)
        her = store.append_message("assistant", "hi", conversation_id=conv, reply_to=user)
        with patch.object(api, "_mint_speech_id_text", return_value=None):
            self.assertNotIn("thoughts", api._reply_payload(conv, user, her, "hi", ""))
            store.set_message_thoughts(her, {"text": None, "kind": None, "seconds": 30.0, "tokens": 1182})
            self.assertEqual(api._reply_payload(conv, user, her, "hi", "")["thoughts"],
                             {"text": None, "kind": None, "seconds": 30.0, "tokens": 1182})


if __name__ == "__main__":
    unittest.main()
