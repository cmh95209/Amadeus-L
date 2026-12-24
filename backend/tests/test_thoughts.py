"""Her thoughts in the chat (thoughts.py, 2026-12-17).

Covers: the switch (off by default, saved whole next to memory.db), which
calls are her main reply (Google's own API for it, switch on or off; the
thought summary only while on), the per-reply collector (does nothing while
off; joins, sums, labels, caps, rolls back thrown-away attempts), reading one
model answer (each usage shape), the local stream keeping its reasoning on
the message, the reasoning keeper labelling summaries, saving / loading with
the reply row (sent to the page only while on, never for learning), the reply
payloads and the /show_thoughts routes, and the native Google reply route
(stop reasons, fallbacks, remembered refusals, routing, end to end through
the cloud reply form). A temp database; no network.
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

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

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


    def in_reply(self):
        """Her main reply has begun in this thread (chat.getResponsePacked)."""
        thoughts.begin()
        self.addCleanup(thoughts.end)


def _add(message, seconds=0.0):
    """One of her reply's calls answered with `message` (chat._invoke_prompt)."""
    with thoughts.reply_call(True) as call:
        pass
    thoughts.add(call, message, seconds)


class SwitchTests(_Home):
    def test_off_by_default_and_saved_next_to_memory(self):
        self.assertFalse(thoughts.is_on())                   # 2026-12-23: her own thoughts are what shows
        self.assertEqual(Path(thoughts.setting_path()).parent, Path(self.db).parent)
        self.assertEqual(thoughts.save(True), {"on": True})
        self.assertTrue(thoughts.is_on())
        self.assertEqual(json.loads(Path(thoughts.setting_path()).read_text()), {"on": True})
        thoughts.save(False)
        self.assertFalse(thoughts.is_on())
        # saved whole: no temp file left next to it
        self.assertEqual(sorted(p.name for p in Path(self.db).parent.iterdir()
                                if p.name.startswith(".show_thoughts")), [])

    def test_bad_values(self):
        with self.assertRaises(ValueError):
            thoughts.save("yes")
        Path(thoughts.setting_path()).write_text("not json")
        self.assertFalse(thoughts.is_on())                   # the default (off)
        Path(thoughts.setting_path()).write_text('{"on": "true"}')
        self.assertFalse(thoughts.is_on())


class MainReplyTests(_Home):
    """wants_native_reply / wants_native_thoughts: her reply and greeting calls,
    switch on or off (saving follows Reasoning, MH 2026-12-17)."""

    def check(self, job="reply", her_reply=True):
        with thoughts.reply_call(her_reply), call_log.tag(job):
            return thoughts.wants_native_reply(), thoughts.wants_native_thoughts()

    def test_outside_a_reply_nothing(self):
        self.switch(True)
        with call_log.tag("reply"):
            self.assertEqual((thoughts.wants_native_reply(), thoughts.wants_native_thoughts()),
                             (False, False))
        self.assertEqual(self.check(), (False, False))       # no begin(): not her reply

    def test_main_reply_switch_off_and_on(self):
        self.switch(False)
        self.in_reply()
        self.assertEqual(self.check(), (True, True))         # the switch only shows or hides
        self.switch(True)
        self.in_reply()
        self.assertEqual(self.check(), (True, True))
        self.in_reply()
        self.assertEqual(self.check(job="greeting"), (True, True))

    def test_helpers_and_other_jobs_never(self):
        self.switch(True)
        self.in_reply()
        self.assertEqual(self.check(her_reply=False), (False, False))
        for job in ("translation", "web_triage", "other"):
            self.in_reply()
            self.assertEqual(self.check(job=job), (False, False), job)
        for job in ("touch_reaction", "attach_reaction"):        # MH 2026-12-17: native too
            self.in_reply()
            self.assertEqual(self.check(job=job), (True, True), job)

    def test_end_and_take_close_the_reply(self):
        self.switch(True)
        thoughts.begin()
        thoughts.end()
        self.assertEqual(self.check(), (False, False))
        thoughts.begin()
        thoughts.take()
        self.assertEqual(self.check(), (False, False))


class ReadAnswerTests(unittest.TestCase):
    def test_each_usage_shape(self):
        self.assertEqual(thoughts.thinking_tokens(_answer(tokens=608)), 608)
        self.assertEqual(thoughts.thinking_tokens(_answer(tokens=752, usage_shape="gemini")), 752)
        self.assertEqual(thoughts.thinking_tokens(_answer(tokens=40, usage_shape="langchain")), 40)
        self.assertIsNone(thoughts.thinking_tokens(_answer()))
        self.assertIsNone(thoughts.thinking_tokens(SimpleNamespace()))

    def test_a_zero_does_not_hide_a_later_count(self):
        message = _answer(tokens=0)
        message.additional_kwargs["gemini_usage"] = {"thoughtsTokenCount": 77}
        self.assertEqual(thoughts.thinking_tokens(message), 77)
        self.assertEqual(thoughts.thinking_tokens(_answer(tokens=0)), 0)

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
    def test_kept_while_the_switch_is_off(self):
        self.switch(False)
        thoughts.begin()
        _add(_answer("secret", tokens=9), 3.0)
        self.assertEqual(thoughts.take(), {"text": "secret", "kind": "full", "seconds": 3.0, "tokens": 9})

    def test_joins_sums_and_labels(self):
        self.switch(True)
        thoughts.begin()
        _add(_answer("look it up?", tokens=10), 1.25)
        _add(_answer(tokens=5), 0.5)                    # no text, still counts
        _add(_answer("**Plan**\nanswer warmly", kind="summary", tokens=20), 2.0)
        self.assertEqual(thoughts.take(), {
            "text": "look it up?\n\n**Plan**\nanswer warmly", "kind": "summary",
            "seconds": 3.8, "tokens": 35})
        self.assertIsNone(thoughts.take())                       # take ends the turn
        _add(_answer("late"), 1.0)                               # not armed any more
        self.assertIsNone(thoughts.take())

    def test_only_tokens_and_nothing(self):
        self.switch(True)
        thoughts.begin()
        _add(_answer(tokens=608), 24.0)
        self.assertEqual(thoughts.take(), {"text": None, "kind": None, "seconds": 24.0, "tokens": 608})
        thoughts.begin()
        _add(_answer(), 2.0)
        self.assertIsNone(thoughts.take())

    def test_a_call_without_thinking_adds_no_time(self):
        self.switch(True)
        thoughts.begin()
        _add(_answer("why", tokens=3), 2.0)
        _add(_answer(), 30.0)                              # a translation-like call: no thoughts
        self.assertEqual(thoughts.take()["seconds"], 2.0)

    def test_the_clients_answer_and_time_win(self):
        self.switch(True)
        thoughts.begin()
        with thoughts.reply_call(True) as call:
            thoughts.note_raw(ChatResult(generations=[ChatGeneration(message=_answer("raw", tokens=4))]),
                              1.5)
        thoughts.add(call, "parsed reply fields", 9.0)    # 9 s includes waits; 1.5 s was the model
        self.assertEqual(thoughts.take(), {"text": "raw", "kind": "full", "seconds": 1.5, "tokens": 4})

    def test_rollback_discard_and_end(self):
        self.switch(True)
        thoughts.begin()
        _add(_answer("search first", tokens=2), 1.0)
        point = thoughts.mark()
        _add(_answer("unusable attempt", tokens=50), 9.0)
        thoughts.rollback(point)
        _add(_answer("final", tokens=3), 2.0)
        self.assertEqual(thoughts.take(), {"text": "search first\n\nfinal", "kind": "full",
                                           "seconds": 3.0, "tokens": 5})
        thoughts.begin()
        _add(_answer("claimed a search", tokens=3), 1.0)
        thoughts.discard()                                  # the honest line replaced it
        self.assertIsNone(thoughts.take())
        thoughts.begin()
        _add(_answer("failed reply", tokens=3), 1.0)
        thoughts.end()
        self.assertIsNone(thoughts.take())
        thoughts.rollback(point)                            # nothing armed: no error

    def test_no_length_limit_of_our_own(self):
        thoughts.begin()
        _add(_answer("x" * 60000), 1.0)                      # the model's token limit bounds it
        entry = thoughts.take()
        self.assertEqual(len(entry["text"]), 60000)
        self.assertEqual(len(thoughts.for_ui(entry)["text"]), 60000)

    def test_for_ui(self):
        self.assertIsNone(thoughts.for_ui(None))
        self.assertIsNone(thoughts.for_ui({"text": " ", "tokens": 0}))
        self.assertEqual(thoughts.for_ui({"text": "t", "kind": "odd", "seconds": True, "tokens": -3}),
                         {"text": "t", "kind": "full", "seconds": None, "tokens": None})
        self.assertEqual(thoughts.for_ui({"text": None, "kind": "summary", "seconds": 2, "tokens": 7}),
                         {"text": None, "kind": None, "seconds": 2.0, "tokens": 7})
        self.assertIsNone(thoughts.for_ui({"text": "t", "seconds": float("inf")})["seconds"])
        self.assertEqual(thoughts.for_ui({"none": True}),
                         {"text": None, "kind": None, "seconds": None, "tokens": None, "none": True})
        self.assertIsNone(thoughts.for_ui({"none": "yes"}))
        self.assertNotIn("none", thoughts.for_ui({"none": True, "tokens": 5}))   # a count wins


class ReplyCallTests(_Home):
    """chat._invoke_prompt counts only her main reply's calls."""

    def run_prompt(self, job, seen=None):
        answer = _answer("why", tokens=3)

        def model(*_a, **_k):
            if seen is not None:
                with call_log.tag("reply") if call_log.current_job() == "other" else ExitStack():
                    seen.append(thoughts.wants_native_reply())
            return answer

        with patch.object(chat, "_invoke_reply_model", side_effect=model):
            if job is None:
                return chat._invoke_prompt(object(), [{"role": "user", "content": "hi"}])
            with call_log.tag(job):
                return chat._invoke_prompt(object(), [{"role": "user", "content": "hi"}])

    def test_reply_counts_helpers_do_not(self):
        self.switch(True)
        for job, counted in ((None, True), ("reply", True), ("translation", False),
                             ("web_triage", False), ("greeting", True), ("touch_reaction", True),
                             ("attach_reaction", True), ("caption", False)):
            thoughts.begin()
            self.assertEqual(self.run_prompt(job).content, "reply")
            entry = thoughts.take()
            if counted:
                self.assertEqual(entry["text"], "why", job)
            else:
                self.assertIsNone(entry, job)

    def test_switch_off_still_keeps_and_marks_her_reply(self):
        self.switch(False)
        seen = []
        thoughts.begin()
        self.assertEqual(self.run_prompt(None, seen).content, "reply")
        self.assertEqual(thoughts.take()["text"], "why")       # saving follows Reasoning
        self.assertEqual(seen, [True])                       # her reply goes Google's own way
        seen.clear()
        self.run_prompt(None, seen)                           # no begin(): not her main reply
        self.assertEqual(seen, [False])

    def test_honest_lines_keep_no_thoughts(self):
        self.switch(True)
        for honest in (lambda: chat._honest_plain_failure_pack("repetition loop"),
                       lambda: chat._honest_search_failure_pack(detail="empty"),
                       chat._honest_no_lookup_pack):
            thoughts.begin()
            _add(_answer("a bad attempt", tokens=4), 1.0)
            honest()
            self.assertIsNone(thoughts.take())

    def test_unused_rewrite_and_unused_forced_retry(self):
        self.switch(True)
        tool_reply = AIMessage(content="", tool_calls=[{"name": "AmadeusPack", "args": {}, "id": "c"}])
        answers = iter([(_answer("plain answer", tokens=2), "plain"), (tool_reply, "forced")])

        def prompt(*_a, **_k):
            message, _label = next(answers)
            _add(message, 1.0)
            return message

        bound = SimpleNamespace(bind=lambda **_k: bound)
        thoughts.begin()
        with patch.object(chat, "_invoke_prompt", side_effect=prompt), \
             patch.object(chat, "_without_thinking", return_value=bound), \
             patch.object(chat, "FORCED_FORM_WITH_REASONING", "thinking_first"):
            self.assertIs(chat._forced_without_reasoning(bound, []), tool_reply)
        self.assertIsNone(thoughts.take())                  # the plain answer was not used

    def test_cut_keeps_what_came_before_and_after(self):
        self.switch(True)
        thoughts.begin()
        _add(_answer("first"), 1.0)
        start = thoughts.mark()
        _add(_answer("middle"), 2.0)
        end = thoughts.mark()
        _add(_answer("last"), 4.0)
        thoughts.cut(start, end)
        kept = thoughts.take()
        self.assertIn("first", kept["text"])
        self.assertIn("last", kept["text"])
        self.assertNotIn("middle", kept["text"])
        self.assertAlmostEqual(kept["seconds"], 5.0)

    def test_a_used_forced_retry_keeps_its_own_thoughts(self):
        self.switch(True)
        forced = _answer("the forced call's own thinking")
        forced.tool_calls = [{"name": "AmadeusPack", "args": {}, "id": "c"}]
        answers = iter([_answer("plain attempt thinking"), forced])

        def prompt(*_a, **_k):
            message = next(answers)
            _add(message, 2.0)
            return message

        bound = SimpleNamespace(bind=lambda **_k: bound)
        thoughts.begin()
        with patch.object(chat, "_invoke_prompt", side_effect=prompt), \
             patch.object(chat, "_without_thinking", return_value=bound), \
             patch.object(chat, "FORCED_FORM_WITH_REASONING", "thinking_first"):
            self.assertIs(chat._forced_without_reasoning(bound, []), forced)
        kept = thoughts.take()
        self.assertIn("the forced call's own thinking", kept["text"])
        self.assertNotIn("plain attempt", kept["text"])
        self.assertAlmostEqual(kept["seconds"], 2.0)

    def test_plain_reply_drops_an_unusable_attempt(self):
        self.switch(True)
        tries = iter([("bad try", ValueError("unusable")), ("good try", None)])

        def plain(*_a, **_k):
            text, error = next(tries)
            _add(_answer(text, tokens=1), 1.0)
            if error:
                raise error
            return "line"

        thoughts.begin()
        with patch.object(chat, "_plain_jps", side_effect=plain):
            self.assertEqual(chat._plain_reply(object(), [], "Reply"), "line")
        self.assertEqual(thoughts.take()["text"], "good try")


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
        # A fake stream can finish before the clock moves (None) or round to 0.0.
        self.assertTrue(entry["seconds"] is None or entry["seconds"] >= 0, entry["seconds"])

    def test_switch_off_same_reply_still_kept(self):
        self.switch(False)
        self.streams.append(tpr._ReplyEvents([{"reasoning_content": "x"}, "JA: 「", tpr.JA, "」"]))
        thoughts.begin()
        self.assertEqual(chat._plain_jps(self.client, self.MESSAGES), tpr.JA)
        self.assertEqual(thoughts.take()["text"], "x")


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

    def test_summary_only_model_families(self):
        openrouter = "https://openrouter.ai/api/v1"
        local = "http://127.0.0.1:1234/v1"
        for base, model, kind in ((openrouter, "anthropic/claude-x", "summary"),
                                  (openrouter, "google/gemini-x", "summary"),
                                  (openrouter, "openai/gpt-x", "summary"),
                                  (openrouter, "openai/gpt-oss-120b", "full"),   # open weights
                                  (openrouter, "google/gemma-5-27b", "full"),
                                  (openrouter, "deepseek/deepseek-r9", "full"),
                                  (local, "openai/gpt-oss-20b", "full"),         # a local server's name
                                  (local, "google/gemini-x", "full")):
            result = SimpleNamespace(generations=[SimpleNamespace(message=AIMessage(content="x"))])
            llm._keep_reasoning_text({"model": model, "choices": [
                {"message": {"content": "x", "reasoning": "thinking"}}]}, result, base_url=base)
            self.assertEqual(result.generations[0].message.additional_kwargs["reasoning_kind"], kind,
                             (base, model))
        # no model name in the answer: the app's own model name decides
        result = SimpleNamespace(generations=[SimpleNamespace(message=AIMessage(content="x"))])
        llm._keep_reasoning_text({"choices": [{"message": {"content": "x", "reasoning": "thinking"}}]},
                                 result, base_url=openrouter, model="anthropic/claude-x")
        self.assertEqual(result.generations[0].message.additional_kwargs["reasoning_kind"], "summary")


class NeverBackToTheModelTests(_Home):
    """Guard (MH 2026-12-17): her saved thinking is only ever shown. No code
    may read it back into a prompt, her memory upkeep or chat search."""

    CANARY = "CANARY-THOUGHT-7f3a"
    # The only functions that may name the thought columns in SQL.
    ALLOWED = {"load_memory_raw", "load_message_thoughts", "set_message_thoughts",
               "_ensure_messages_table",
               # inner_thoughts.py: her passing thoughts, for the page and the next thought only
               "set_inner_thought", "load_inner_thought", "recent_inner_thoughts"}

    def test_no_sql_reads_the_thought_columns(self):
        import ast
        import re
        backend = Path(store.__file__).parent
        word = re.compile(r"\b(?:(?:translation_)?thoughts|inner_thought)\b")
        star = re.compile(r"SELECT\s+(?:\w+\.)?\*", re.I)
        found = []
        for path in sorted(backend.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for fn in ast.walk(tree):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                docs = {id(fn.body[0].value)} if fn.body and isinstance(fn.body[0], ast.Expr) else set()
                texts = [n.value for n in ast.walk(fn) if isinstance(n, ast.Constant)
                         and isinstance(n.value, str) and id(n) not in docs]
                sql = " ".join(texts)
                if not re.search(r"\b(?:FROM|UPDATE|INTO)\s+messages\b|\"messages\"", sql + " " + " ".join(
                        f'"{t}"' for t in texts if t == "messages")):
                    continue
                if star.search(sql):
                    found.append(f"{path.name}:{fn.name} selects * from messages")
                if word.search(sql) and fn.name not in self.ALLOWED:
                    found.append(f"{path.name}:{fn.name} names a thought column")
        self.assertEqual(found, [])

    def test_prompt_memory_and_lines_never_carry_thoughts(self):
        self.switch(True)
        conv = store.load_active_conversation()
        user = store.append_message("user", "hello", conversation_id=conv)
        her = store.append_message("assistant", "hi", japanese="やあ", conversation_id=conv, reply_to=user)
        entry = {"text": self.CANARY, "kind": "full", "seconds": 1.0, "tokens": 3}
        store.set_message_thoughts(her, entry)
        store.set_message_thoughts(her, entry, part="translation")
        self.assertIn(self.CANARY, repr(store.load_memory_raw(conv)))       # the page does see it
        for name, read in (
                ("prompt", lambda: store.load_memory_for_prompt(conv)),
                ("learning", lambda: store.load_memory_raw(conv, for_learning=True)),
                ("last line", lambda: store.load_last_assistant_line(conv)),
                ("asides", lambda: store.recent_aside_lines(conv)),
                ("anchor", lambda: store.load_conversation_anchor(conv))):
            try:
                got = read()
            except TypeError:
                continue   # a reader with other required arguments: covered by the SQL guard
            self.assertNotIn(self.CANARY, repr(got), name)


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
        self.assertEqual(store.load_message_thoughts(her), {})
        store.set_message_thoughts(her, {"text": "**Plan**\nbe kind", "kind": "summary",
                                         "seconds": 4.2, "tokens": 30})
        store.set_message_thoughts(her, {"text": "how to say it", "kind": "full",
                                         "seconds": 1.0, "tokens": 5}, part="translation")
        self.assertEqual(store.load_message_thoughts(her), {
            "thoughts": {"text": "**Plan**\nbe kind", "kind": "summary", "seconds": 4.2, "tokens": 30},
            "translation_thoughts": {"text": "how to say it", "kind": "full", "seconds": 1.0, "tokens": 5}})
        # switch off: the history carries no thoughts at all
        self.switch(False)
        rows = store.load_memory_raw(conv)
        self.assertNotIn("thoughts", [m for m in rows if m["id"] == her][0])
        self.switch(True)
        rows = store.load_memory_raw(conv)
        mine = [m for m in rows if m["id"] == her][0]
        self.assertEqual(mine["thoughts"]["kind"], "summary")
        self.assertEqual(mine["translation_thoughts"]["text"], "how to say it")
        # the existing fields read by position are unchanged
        self.assertEqual(mine["sources"][0]["place"], "Town")
        self.assertEqual(mine["japanese"], "やあ")
        self.assertNotIn("thoughts", [m for m in rows if m["id"] == user][0])
        # never for learning (summaries, memory)
        learning = store.load_memory_raw(conv, for_learning=True)
        self.assertNotIn("thoughts", [m for m in learning if m["id"] == her][0])
        self.assertNotIn("translation_thoughts", [m for m in learning if m["id"] == her][0])

    def test_prompt_history_never_has_thoughts(self):
        self.switch(True)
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
        self.assertEqual(store.load_message_thoughts(her), {})


class ApiTests(_Home):
    def setUp(self):
        super().setUp()
        self.client = api.application.test_client()

    def test_switch_routes(self):
        got = self.client.get("/show_thoughts")
        self.assertEqual(got.get_json(), {"on": False})             # off by default
        self.assertEqual(got.headers.get("Cache-Control"), "no-store")
        self.assertEqual(self.client.post("/show_thoughts", json={"on": False}).get_json(), {"on": False})
        self.assertFalse(thoughts.is_on())
        self.assertEqual(self.client.post("/show_thoughts", json={"on": "yes"}).status_code, 400)
        self.assertEqual(self.client.post("/show_thoughts", data="x").status_code, 400)
        self.assertFalse(thoughts.is_on())

    def test_reply_payload_field_only_while_on(self):
        conv = store.load_active_conversation()
        user = store.append_message("user", "hello", conversation_id=conv)
        her = store.append_message("assistant", "hi", conversation_id=conv, reply_to=user)
        store.set_message_thoughts(her, {"text": None, "kind": None, "seconds": 30.0, "tokens": 1182})
        self.switch(False)
        with patch.object(api, "_mint_speech_id_text", return_value=None):
            with patch.object(store, "load_message_thoughts") as read:
                self.assertNotIn("thoughts", api._reply_payload(conv, user, her, "hi", ""))
            read.assert_not_called()                          # no database read while off
            self.switch(True)
            self.assertEqual(api._reply_payload(conv, user, her, "hi", "")["thoughts"],
                             {"text": None, "kind": None, "seconds": 30.0, "tokens": 1182})


# ---------- Phase 2: Google thought summaries via the native route ----------

import gemini_cache  # noqa: E402
import test_gemini_cache as tgc  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402

VERTEX = "https://aiplatform.googleapis.com/v1/projects/demo/locations/global/endpoints/openapi"
NATIVE_ANSWER = {
    "candidates": [{"content": {"role": "model", "parts": [
        {"text": "**My Assessment**\nHe is hurt. Be on his side.", "thought": True},
        {"text": "You're not overreacting.", "thoughtSignature": "sig"},
    ]}}],
    "usageMetadata": {"promptTokenCount": 186, "candidatesTokenCount": 30, "thoughtsTokenCount": 752,
                      "trafficType": "ON_DEMAND"},
}
FORM_ANSWER = {
    "candidates": [{"content": {"role": "model", "parts": [
        {"text": "Plan the answer.", "thought": True},
        {"functionCall": {"name": "reply_form", "args": {"japanese": "大丈夫。", "english": "It's fine."}},
         "thoughtSignature": "sig"},
    ]}}],
    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 40},
}
USER = [{"role": "system", "content": "You are her."}, {"role": "user", "content": "am I overreacting?"}]


class _GoogleHome(_Home):
    def setUp(self):
        super().setUp()
        gemini_cache.reset_unsupported_models()
        self.addCleanup(gemini_cache.reset_unsupported_models)


class NativeConfigTests(_GoogleHome):
    def cfg(self, job, effort="high", main_reply=True):
        endpoint = gemini_cache.parse_endpoint(VERTEX, "google/gemini-4-argon", "tok")
        client = tgc._fake_client(base_url=VERTEX,
                                  extra_body={"reasoning_effort": effort} if effort else {})
        thoughts.begin()
        self.addCleanup(thoughts.end)
        with thoughts.reply_call(main_reply), call_log.tag(job):
            return gemini_cache._build_generation_config(endpoint, {}, client)

    def test_include_thoughts_for_her_reply_and_greeting_switch_on_or_off(self):
        self.switch(False)
        self.assertEqual(self.cfg("reply")["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": True})
        self.switch(True)
        self.assertEqual(self.cfg("reply")["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": True})
        for job in ("greeting", "touch_reaction", "attach_reaction"):
            self.assertTrue(self.cfg(job)["thinkingConfig"]["includeThoughts"], job)
        self.assertFalse(self.cfg("reply", main_reply=False)["thinkingConfig"]["includeThoughts"])
        for job in ("translation", "web_triage", "summary"):
            self.assertFalse(self.cfg(job)["thinkingConfig"]["includeThoughts"], job)

    def test_no_thinking_level_no_thinking_config(self):
        self.switch(True)
        self.assertNotIn("thinkingConfig", self.cfg("reply", effort=None))

    def test_parse_marks_summary_and_stop_reason(self):
        endpoint = gemini_cache.parse_endpoint(VERTEX, "google/gemini-4-argon", "tok")
        with patch.object(gemini_cache.timing, "note_server_report"):
            msg = gemini_cache._parse_generate_response(NATIVE_ANSWER, endpoint).generations[0].message
        self.assertEqual(msg.content, "You're not overreacting.")
        self.assertEqual(msg.additional_kwargs["reasoning_kind"], "summary")
        self.assertEqual(thoughts.from_message(msg),
                         {"text": "**My Assessment**\nHe is hurt. Be on his side.", "kind": "summary",
                          "tokens": 752})
        self.assertNotIn("finish_reason", msg.response_metadata)   # Google gave none here

    def test_stop_reasons_in_openai_words(self):
        f = gemini_cache._finish_reason
        self.assertEqual(f("STOP", False), "stop")
        self.assertEqual(f("STOP", True), "tool_calls")
        self.assertEqual(f("MAX_TOKENS", False), "length")
        for blocked in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"):
            self.assertEqual(f(blocked, False), "content_filter", blocked)
        self.assertEqual(f("OTHER", False), "other")
        self.assertIsNone(f(None, False))


class TouchClientNativeTests(_GoogleHome):
    """Her touch reaction's one-call client tries Google's own API first
    (MH 2026-12-17), and falls back to today's route when it gives None."""

    def run_touch_call(self, native_answer, *, collect=True):
        import llm
        client = llm.get_llm_for(VERTEX, "test-key", "google/gemini-4-argon", reasoning="high",
                                 single_call_timeout=30)
        self.assertIsInstance(client, llm._SingleCallChatOpenAI)
        natives, plain = [], []
        fallback = ChatResult(generations=[ChatGeneration(message=AIMessage(content="old route"))])

        def native(_client, _messages, stop=None, **kw):
            natives.append(kw.get("timeout"))
            return native_answer
        with patch.object(gemini_cache, "should_handle", return_value=False), \
             patch.object(gemini_cache, "try_generate_native_reply", side_effect=native), \
             patch.object(llm.ChatOpenAI, "_generate", side_effect=lambda *a, **k: plain.append(1) or fallback), \
             patch.object(llm.call_log, "emit"):
            if not collect:
                with call_log.tag("touch_reaction"):
                    return client._generate([HumanMessage(content="[pat]")]), natives, plain
            thoughts.begin()
            try:
                with thoughts.reply_call(True), call_log.tag("touch_reaction"):
                    return client._generate([HumanMessage(content="[pat]")]), natives, plain
            finally:
                thoughts.end()

    def test_native_first(self):
        answer = ChatResult(generations=[ChatGeneration(message=AIMessage(content="native"))])
        got, natives, plain = self.run_touch_call(answer)
        self.assertEqual(got.generations[0].message.content, "native")
        self.assertEqual((len(natives), plain), (1, []))

    def test_falls_back_when_native_gives_none(self):
        got, natives, plain = self.run_touch_call(None)
        self.assertEqual(got.generations[0].message.content, "old route")
        self.assertEqual((len(natives), plain), (1, [1]))

    def test_outside_her_message_never_native(self):
        got, natives, plain = self.run_touch_call(None, collect=False)
        self.assertEqual((natives, plain), ([], [1]))


class NativeReplyTests(_GoogleHome):
    def setUp(self):
        super().setUp()
        self.posts = []
        self.answers = []
        p = patch.object(gemini_cache.requests, "post", side_effect=self.post)
        p.start()
        self.addCleanup(p.stop)
        q = patch.object(gemini_cache.timing, "note_server_report")
        q.start()
        self.addCleanup(q.stop)

    def post(self, url, headers=None, json=None, timeout=None):
        self.posts.append({"url": url, "body": json, "headers": headers, "timeout": timeout})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def call(self, payload, job="reply", main_reply=True, **client_kw):
        client = tgc._fake_client(base_url=VERTEX, model="google/gemini-4-argon",
                                  extra_body={"reasoning_effort": "high"}, payload=payload, **client_kw)
        thoughts.begin()
        try:
            with thoughts.reply_call(main_reply), call_log.tag(job):
                return gemini_cache.try_generate_native_reply(client, [], timeout=60)
        finally:
            thoughts.end()

    def test_her_reply_switch_off_goes_native_and_still_asks_for_thoughts(self):
        self.switch(False)
        self.answers.append(tgc._fake_response(200, NATIVE_ANSWER))
        msg = self.call({"messages": USER}).generations[0].message
        self.assertEqual(msg.content, "You're not overreacting.")
        self.assertEqual(self.posts[0]["body"]["generationConfig"]["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": True})

    def test_reply_with_thought_summary(self):
        self.switch(True)
        answer = json.loads(json.dumps(NATIVE_ANSWER))
        answer["candidates"][0]["finishReason"] = "STOP"
        self.answers.append(tgc._fake_response(200, answer))
        result = self.call({"messages": USER})
        msg = result.generations[0].message
        self.assertEqual(msg.content, "You're not overreacting.")
        self.assertEqual(msg.additional_kwargs["reasoning_kind"], "summary")
        self.assertEqual(msg.response_metadata["finish_reason"], "stop")
        sent = self.posts[0]
        self.assertTrue(sent["url"].endswith("/publishers/google/models/gemini-4-argon:generateContent"))
        self.assertEqual(sent["body"]["generationConfig"]["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": True})
        self.assertEqual(sent["body"]["systemInstruction"], {"parts": [{"text": "You are her."}]})
        self.assertEqual(sent["headers"]["Authorization"], "Bearer vertex-token-1")
        # a short limit to reach Google, the reply's full time to answer
        self.assertEqual(sent["timeout"], (gemini_cache.NATIVE_REPLY_CONNECT_TIMEOUT_S, 60))

    def test_forced_reply_form(self):
        self.answers.append(tgc._fake_response(200, FORM_ANSWER))
        payload = {"messages": USER, "tools": [tgc._amadeus_reply_tool()],
                   "tool_choice": {"type": "function", "function": {"name": "AmadeusReply"}}}
        msg = self.call(payload).generations[0].message
        self.assertEqual(msg.tool_calls[0]["name"], "reply_form")   # parsed as Google sent it
        self.assertEqual(msg.tool_calls[0]["args"]["english"], "It's fine.")
        self.assertEqual(msg.additional_kwargs["reasoning"], "Plan the answer.")
        cfg = self.posts[0]["body"]["toolConfig"]["functionCallingConfig"]
        self.assertEqual(cfg["mode"], "ANY")

    def test_falls_back_cleanly(self):
        thought_only = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"role": "model", "parts": [
            {"text": "still thinking", "thought": True}]}}]}
        empty = {"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]}
        for answer in (tgc._fake_response(500, {"error": {"message": "oops"}}),
                       tgc._fake_response(200, None, text="<html>"),
                       tgc._fake_response(200, thought_only),
                       tgc._fake_response(200, empty),
                       tgc._fake_response(200, {"candidates": []}),
                       requests_error()):
            self.answers.append(answer)
            self.assertIsNone(self.call({"messages": USER}))
        self.assertEqual(len(self.posts), 6)                   # none of these is remembered

    def test_a_refusal_is_remembered(self):
        # one bad request (say, a picture Google can't read) is not remembered
        self.answers.append(tgc._fake_response(400, {"error": {"message": "Unable to process input image."}}))
        self.assertIsNone(self.call({"messages": USER}))
        self.assertEqual(len(self.posts), 1)
        # the model refusing the route is
        self.answers.append(tgc._fake_response(
            400, {"error": {"message": 'Invalid JSON payload received. Unknown name "thinkingLevel"'}}))
        self.assertIsNone(self.call({"messages": USER}))
        self.assertIsNone(self.call({"messages": USER}))      # skipped: no further request
        self.assertEqual(len(self.posts), 2)
        gemini_cache.reset_unsupported_models()
        # an attachment's error is never the model's refusal, whatever it says
        self.answers.append(tgc._fake_response(400, {"error": {"message": "Unsupported MIME type: image/heic"}}))
        self.assertIsNone(self.call({"messages": USER}))
        self.assertFalse(gemini_cache._native_refusal_lasts(400, "Unknown name thinkingLevel", has_media=True))
        self.assertTrue(gemini_cache._contents_have_media(
            [{"role": "user", "parts": [{"text": "x"}, {"inlineData": {"mimeType": "image/png", "data": ""}}]}]))
        self.assertFalse(gemini_cache._contents_have_media([{"role": "user", "parts": [{"text": "x"}]}]))
        self.answers.append(tgc._fake_response(200, NATIVE_ANSWER))
        self.assertIsNotNone(self.call({"messages": USER}))   # not remembered: tried again
        self.answers.append(tgc._fake_response(200, NATIVE_ANSWER))
        self.assertIsNotNone(self.call({"messages": USER}))

    def test_a_new_connection_forgets_refusals(self):
        self.answers.append(tgc._fake_response(404, {"error": {"message": "model not found"}}))
        self.assertIsNone(self.call({"messages": USER}))
        self.assertIsNone(self.call({"messages": USER}))      # remembered
        self.assertEqual(len(self.posts), 1)
        llm.reset_llm()
        self.answers.append(tgc._fake_response(200, NATIVE_ANSWER))
        self.assertIsNotNone(self.call({"messages": USER}))

    def test_other_makers_models_on_vertex_keep_the_old_route(self):
        client = tgc._fake_client(base_url=VERTEX, model="meta/llama-5-maverick",
                                  extra_body={}, payload={"messages": USER})
        thoughts.begin()
        try:
            with thoughts.reply_call(True), call_log.tag("reply"):
                self.assertIsNone(gemini_cache.try_generate_native_reply(client, [], timeout=60))
        finally:
            thoughts.end()
        self.assertEqual(self.posts, [])

    def test_busy_raises_for_cloud_retry(self):
        self.answers.append(tgc._fake_response(429, {"error": {"message": "exhausted"}}))
        with self.assertRaises(gemini_cache.GeminiHttpError):
            self.call({"messages": USER})

    def test_never_when_it_should_not(self):
        # not her main reply / other job / built-in / not Google / tool round /
        # reply format: no request at all
        self.switch(True)
        self.assertIsNone(self.call({"messages": USER}, main_reply=False))
        self.assertIsNone(self.call({"messages": USER}, job="translation"))
        self.assertIsNone(self.call({"messages": USER}, builtin=True))
        client = tgc._fake_client(base_url="https://openrouter.ai/api/v1", payload={"messages": USER})
        thoughts.begin()
        with thoughts.reply_call(True), call_log.tag("reply"):
            self.assertIsNone(gemini_cache.try_generate_native_reply(client, []))
        thoughts.end()
        in_flight = USER + [
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "results"}]
        self.assertIsNone(self.call({"messages": in_flight}))
        # her "right now" note goes out as a user message after the tool round
        self.assertIsNone(self.call({"messages": in_flight + [
            {"role": "user", "content": "RIGHT NOW: evening"}]}))
        self.assertIsNone(self.call({"messages": USER, "response_format": {"type": "json_schema"}}))
        self.assertEqual(self.posts, [])


def requests_error():
    return gemini_cache.requests.ConnectionError("down")


class NativeRoutingTests(_GoogleHome):
    """llm._timed_generate: her main reply goes Google's own way, switch on or off."""

    def setUp(self):
        super().setUp()
        self.client = llm._ThoughtFreeChatOpenAI(model="google/gemini-4-argon", base_url=VERTEX,
                                                 api_key="tok", timeout=60)
        self.normal = ChatResult(generations=[ChatGeneration(message=AIMessage(content="normal"))])
        self.native = ChatResult(generations=[ChatGeneration(message=AIMessage(content="native"))])

    def run_call(self, job, native, main_reply=True):
        thoughts.begin()
        self.addCleanup(thoughts.end)
        with patch.object(gemini_cache, "try_generate_native_reply", return_value=native) as route, \
             patch.object(llm.ChatOpenAI, "_generate", return_value=self.normal) as normal, \
             patch.object(gemini_cache, "should_handle", return_value=True), \
             patch.object(gemini_cache, "try_generate", return_value=None), \
             patch.object(gemini_cache, "maybe_warm") as warm, \
             thoughts.reply_call(main_reply), call_log.tag(job):
            out = self.client._timed_generate([], None, None)
        self.warmed = warm.called
        return out.generations[0].message.content, route.called, normal.called

    def test_her_reply_native_switch_off_and_on(self):
        self.assertEqual(self.run_call("reply", self.native), ("native", True, False))
        self.assertTrue(self.warmed)                          # the prompt cache still warms
        self.switch(True)
        self.assertEqual(self.run_call("reply", self.native), ("native", True, False))

    def test_falls_back_to_todays_route(self):
        self.assertEqual(self.run_call("reply", None), ("normal", True, True))
        self.assertEqual(self.run_call("translation", self.native), ("normal", False, True))
        self.assertEqual(self.run_call("reply", self.native, main_reply=False), ("normal", False, True))

    def test_fallback_gets_the_time_that_is_left(self):
        left = iter([50.0, 20.0, 20.0, 20.0])
        with patch.object(llm.reply_jobs, "remaining", side_effect=lambda *a: next(left, 20.0)), \
             patch.object(llm.ChatOpenAI, "_generate", return_value=self.normal) as normal, \
             patch.object(gemini_cache, "try_generate_native_reply", return_value=None), \
             patch.object(gemini_cache, "should_handle", return_value=False):
            thoughts.begin()
            self.addCleanup(thoughts.end)
            with thoughts.reply_call(True), call_log.tag("reply"):
                self.client._timed_generate([], None, None)
        budget = 20.0 / (1 + (self.client.max_retries or 0))
        self.assertAlmostEqual(normal.call_args.kwargs["timeout"], budget)


class RawAnswerTests(_GoogleHome):
    """The cloud reply form drops the reasoning when it turns the answer into
    her reply fields; the client notes the answer that won (live check
    2026-12-17: native thoughts came back but were not saved before this)."""

    def test_note_raw_only_while_collecting(self):
        with thoughts.reply_call(True) as call:                 # no begin(): nothing collected
            thoughts.note_raw(_answer("x"), 1.0)
        self.assertIsNone(call)
        thoughts.begin()
        with thoughts.reply_call(True) as call:
            thoughts.note_raw(ChatResult(generations=[ChatGeneration(message=_answer("first"))]), 2.0)
            thoughts.note_raw(_answer("second"), float("nan"))
        thoughts.note_raw(_answer("outside"))          # after the call: ignored
        self.assertEqual(call.answer.additional_kwargs["reasoning"], "second")
        self.assertEqual(call.seconds, 2.0)            # a bad time is not kept
        thoughts.end()

    def form_answer(self):
        import reply_lang
        name = reply_lang.pack_schema(chat.AmadeusPack).__name__
        answer = json.loads(json.dumps(FORM_ANSWER))
        answer["candidates"][0]["content"]["parts"][1]["functionCall"] = {
            "name": name, "args": {"assistant_reply_JPS": "大丈夫よ。", "assistant_reply_ENG": "It's fine."}}
        return answer

    def run_reply(self):
        client = llm._ThoughtFreeChatOpenAI(model="google/gemini-4-argon", base_url=VERTEX,
                                            api_key="tok", timeout=60,
                                            extra_body={"reasoning_effort": "high"})
        with patch.object(gemini_cache.requests, "post",
                          return_value=tgc._fake_response(200, self.form_answer())) as post, \
             patch.object(gemini_cache.timing, "note_server_report"), \
             patch.object(llm.ChatOpenAI, "_generate", side_effect=AssertionError("old route")):
            thoughts.begin()
            pack = chat._structured(client, chat.AmadeusPack, USER)
        self.assertEqual(pack.assistant_reply_JPS, "大丈夫よ。")
        return post, thoughts.take()

    def test_cloud_reply_form_end_to_end(self):
        self.switch(True)
        post, entry = self.run_reply()
        self.assertEqual(entry["text"], "Plan the answer.")
        self.assertEqual(entry["kind"], "summary")
        self.assertEqual(entry["tokens"], 40)
        self.assertTrue(post.call_args.kwargs["json"]["generationConfig"]["thinkingConfig"]["includeThoughts"])

    def test_switch_off_end_to_end_native_and_still_saved(self):
        self.switch(False)
        post, entry = self.run_reply()
        self.assertEqual(entry["kind"], "summary")
        self.assertTrue(post.call_args.kwargs["json"]["generationConfig"]["thinkingConfig"]["includeThoughts"])


# ---------- Phase 3: her other messages and the translations of her lines ----------

import api as _api  # noqa: E402
import test_greeting as tg  # noqa: E402
from fake_models import GreetingLLM  # noqa: E402
import touch_reactions  # noqa: E402
import voice_gate  # noqa: E402


def _translated(text, seconds=1.0):
    """A used translation of her line answered (chat._translate_reply_en)."""
    thoughts.add_translation(_answer(text), seconds)


class _Saved(_Home):
    """Her rows in a temp memory.db, and what was saved with them."""

    def setUp(self):
        super().setUp()
        self.conv = store.load_active_conversation()
        level = patch.object(chat, "_reasoning_level", return_value="medium")
        level.start()
        self.addCleanup(level.stop)

    def her_row(self, text="hi", japanese="やあ"):
        return store.append_message("assistant", text, japanese=japanese, conversation_id=self.conv)

    def saved(self, message_id):
        conn = sqlite3.connect(self.db)
        try:
            row = conn.execute("SELECT thoughts, translation_thoughts FROM messages WHERE id = ?",
                               (message_id,)).fetchone()
        finally:
            conn.close()
        return tuple(("NONE REPORTED" if json.loads(raw) == thoughts.NONE_REPORTED else json.loads(raw)["text"])
                     if raw else None for raw in row)


class MessageThoughtsTests(_Saved):
    """chat._message_thoughts: collect while the line is written, save with its row."""

    def test_both_parts_saved_with_the_row_and_the_collection_ends(self):
        @chat._message_thoughts("greeting")
        def line():
            _add(_answer("her own"), 2.0)
            _translated("how to say it")
            return "pack", self.her_row(), self.conv
        _pack, her, _conv = line()
        self.assertEqual(self.saved(her), ("her own", "how to say it"))
        self.assertFalse(thoughts.active())

    def test_a_failure_ends_the_collection_and_saves_nothing(self):
        @chat._message_thoughts("greeting")
        def line():
            _add(_answer("thrown away"))
            raise ValueError("unusable")
        with self.assertRaises(ValueError):
            line()
        self.assertFalse(thoughts.active())

    def test_inside_another_message_the_outer_collection_is_kept(self):
        @chat._message_thoughts("greeting")
        def line():
            _add(_answer("inner"))
            return "pack", self.her_row(), self.conv
        thoughts.begin()
        _add(_answer("outer"))
        _pack, her, _conv = line()
        self.assertTrue(thoughts.active())
        self.assertEqual(thoughts.take()["text"], "outer")
        self.assertEqual(self.saved(her), (None, None))

    def test_reasoning_on_and_no_thinking_reported_saves_the_mark(self):
        # MH 2026-12-18: the page then shows "replied instantly (no thinking reported)"
        @chat._message_thoughts("greeting", reasoning="low")
        def line():
            return "pack", self.her_row(), self.conv
        _pack, her, _conv = line()
        self.assertEqual(self.saved(her), ("NONE REPORTED", None))
        self.assertEqual(store.load_message_thoughts(her)["thoughts"]["none"], True)

    def test_reasoning_off_or_a_fixed_line_saves_no_mark(self):
        @chat._message_thoughts("attach_reaction", reasoning="off")
        def off():
            return "pack", self.her_row(), self.conv

        @chat._message_thoughts("greeting", reasoning="high")
        def fixed():
            _add(_answer("thought about a line that was not used"))
            thoughts.discard()
            return "pack", self.her_row(), self.conv
        self.assertEqual(self.saved(off()[1]), (None, None))
        self.assertEqual(self.saved(fixed()[1]), (None, None))

    def test_a_touch_pack_carries_its_fixed_line_to_the_save(self):
        her = self.her_row()
        pack = chat.AmadeusPack(assistant_reply_JPS="x", assistant_reply_ENG="x")
        pack._thoughts_fixed = True
        with patch.object(chat, "_reasoning_level", return_value="high"):
            chat.save_pack_thoughts(her, pack, job="touch_reaction")
            self.assertEqual(self.saved(her), (None, None))
            pack._thoughts_fixed = False
            chat.save_pack_thoughts(her, pack, job="touch_reaction")
        self.assertEqual(self.saved(her), ("NONE REPORTED", None))

    def test_a_later_thought_replaces_the_mark(self):
        her = self.her_row()
        thoughts.save_for(her, None, reasoning="low")
        thoughts.save_for(her, {"text": "on second thought", "tokens": 4}, reasoning="low")
        self.assertEqual(self.saved(her), ("on second thought", None))

    def test_the_log_line_names_the_job_and_part_never_the_text(self):
        @chat._message_thoughts("attach_reaction", reasoning="off")
        def line():
            _add(_answer("SECRET-THOUGHT"))
            _translated("SECRET-TRANSLATION")
            return "pack", self.her_row(), self.conv
        with patch("builtins.print") as printed:
            line()
        lines = "\n".join(str(c.args[0]) for c in printed.call_args_list if c.args)
        self.assertIn("job=attach_reaction kind=full", lines)
        self.assertIn("job=attach_reaction/translation kind=full", lines)
        self.assertNotIn("SECRET", lines)


class GreetingThoughtsTests(_Saved):
    """generate_greeting keeps only the shipped line's thoughts."""

    def greet(self, script=(), said=("first",), verdicts=None):
        fake = GreetingLLM(script=list(script))
        said = list(said)
        verdicts = list(verdicts or ())

        def forced(bound, messages):
            _add(_answer(said.pop(0)), 1.0)
            return bound.invoke(messages)

        with patch.object(chat, "get_llm", lambda *a, **k: fake), \
             patch.object(chat, "reset_llm"), \
             patch.object(chat, "_finalize", lambda pack, llm: pack), \
             patch.object(chat, "_is_local", return_value=False), \
             patch.object(chat, "_invoke_forced", side_effect=forced), \
             patch.object(chat, "ja_voice", SimpleNamespace(
                 build_closeness_context=lambda trust: {"role": "system", "content": "C"},
                 build_voice_rules=lambda: {"role": "system", "content": "V"})), \
             patch.object(chat, "stats", SimpleNamespace(load_stat=lambda key: 62.0)), \
             patch.object(chat, "cm_bridge", SimpleNamespace(fetch_memory_block=lambda *a, **k: None)), \
             patch.object(store, "load_default_personality_messages",
                          return_value=[{"role": "system", "content": "P"}]), \
             patch.object(store, "build_prompt_messages", return_value=tg._fake_store_messages()), \
             patch.object(store, "compute_greeting_situation",
                          return_value={"situation": "unknown"} if verdicts else None), \
             patch.object(store, "load_internal_context",
                          return_value={"role": "system", "content": "TIMING"}), \
             patch.object(chat, "_greeting_time_lie_check",
                          side_effect=lambda *a: verdicts.pop(0) if verdicts else None):
            pack, her, _conv = chat.generate_greeting(conversation_id=self.conv)
        self.assertFalse(thoughts.active())
        return pack, self.saved(her)

    def test_the_shipped_line_keeps_its_thoughts(self):
        _pack, saved = self.greet()
        self.assertEqual(saved, ("first", None))

    def test_a_failed_first_try_keeps_none(self):
        _pack, saved = self.greet(script=[ValueError("clipped")], said=("failed try", "retry"))
        self.assertEqual(saved, ("retry", None))

    def test_a_corrected_line_keeps_only_the_correction(self):
        _pack, saved = self.greet(said=("time lie", "corrected"), verdicts=["claimed a week"])
        self.assertEqual(saved, ("corrected", None))

    def test_the_fixed_fallback_line_keeps_none(self):
        pack, saved = self.greet(said=("time lie", "still a lie"),
                                 verdicts=["claimed a week", "claimed a day"])
        self.assertEqual(pack.assistant_reply_JPS,
                         chat._greeting_fallback_pack({"situation": "unknown"}).assistant_reply_JPS)
        self.assertEqual(saved, (None, None))


class AttachReactionThoughtsTests(_Saved):
    def test_local_line_and_its_translation(self):
        def plain(_client, _messages):
            _add(_answer("about the file"))
            return "見せて。"

        def translate(_llm, jps, _ctx):
            _translated("the display line")
            return "Show me."

        def stored(pack, conv, **_k):
            return self.her_row(pack.assistant_reply_ENG, pack.assistant_reply_JPS), conv

        with patch.object(chat, "get_llm", return_value=object()), \
             patch.object(chat, "_is_local", return_value=True), \
             patch.object(chat, "_ordered_prompt", return_value=[]), \
             patch.object(chat, "_plain_jps", side_effect=plain), \
             patch.object(chat, "_translation_llm", return_value=object()), \
             patch.object(chat, "_translate_reply_en", side_effect=translate), \
             patch.object(chat, "_finalize", lambda pack, llm: pack), \
             patch.object(chat, "_store_greeting_line", side_effect=stored), \
             patch.object(chat.attachments, "note_reaction"), \
             patch.object(store, "load_internal_context", return_value=""):
            _pack, her, _conv = chat._attach_line(self.conv, [], "[attached]", chat.ATTACH_REACTION_INSTRUCTION)
        self.assertEqual(self.saved(her), ("about the file", "the display line"))
        self.assertFalse(thoughts.active())


class TouchThoughtsTests(_Saved):
    """generate_touch_pack carries its thoughts on the pack; a blocked attempt keeps none."""

    def run_touch(self, outcomes, retries=1):
        import time as _time
        import reply_jobs

        class Context(list):
            reply_recall = None

        good = SimpleNamespace(response_metadata={"finish_reason": "tool_calls"}, tool_calls=[{
            "name": "AmadeusPack",
            "args": {"assistant_reply_JPS": "ちょっと、何してるの。", "assistant_reply_ENG": "Hey, what are you doing?"},
        }])
        calls = []

        def invoke(*_a, **_k):
            outcome = outcomes[len(calls)]
            calls.append(outcome)
            _add(_answer(f"thinking for {outcome} {len(calls)}"), 1.0)
            if outcome == "safety":
                return SimpleNamespace(response_metadata={"finish_reason": "SAFETY"}, tool_calls=[])
            return good

        fake_client = SimpleNamespace(bind_tools=lambda *a, **k: object())
        with patch.object(chat.store, "load_internal_context", return_value=""), \
             patch.object(chat.store, "build_prompt_messages", return_value=Context([{"role": "user", "content": ""}])), \
             patch.object(chat, "_reply_memory_block", return_value=""), \
             patch.object(chat, "_reply_llm", return_value=fake_client), \
             patch.object(chat, "_is_local", return_value=False), \
             patch.object(chat, "_conversation_reply_prompt", return_value=[]), \
             patch.object(chat, "_display_is_japanese", return_value=False), \
             patch.object(chat, "_invoke_prompt", side_effect=invoke), \
             patch("builtins.print"), \
             reply_jobs.work(reply_jobs.Job(1, None, None), trace=touch_reactions.TouchLog()):
            try:
                return chat.generate_touch_pack(
                    self.conv, lambda revision=None: (1, "[Touch event]"), _time.monotonic() + 30, retries)
            except chat._llm_module.TouchBlocked:   # the class chat raises (another test may reload llm)
                return None
            finally:
                self.assertFalse(thoughts.active())

    def test_a_blocked_attempt_keeps_none_and_the_pack_carries_the_rest(self):
        pack, _event = self.run_touch(["safety", "ok"])
        self.assertEqual(pack._thoughts["text"], "thinking for ok 2")
        self.assertIsNone(pack._translation_thoughts)
        her = self.her_row()
        chat.save_pack_thoughts(her, pack, job="touch_reaction")
        self.assertEqual(self.saved(her), ("thinking for ok 2", None))

    def test_blocked_to_the_end_ends_the_collection(self):
        self.assertIsNone(self.run_touch(["safety"], retries=0))

    def test_a_local_touch_line_carries_its_translation(self):
        def touch(*_a, **_k):
            _add(_answer("tickles"))
            _translated("the touch line")
            return chat.AmadeusPack(assistant_reply_JPS="くすぐったい。", assistant_reply_ENG="That tickles."), "e"
        with patch.object(chat, "_touch_pack", side_effect=touch):
            pack, _event = chat.generate_touch_pack(self.conv, None, 0)
        self.assertEqual((pack._thoughts["text"], pack._translation_thoughts["text"]),
                         ("tickles", "the touch line"))

    def test_the_route_sends_them_with_the_reaction(self):
        self.switch(True)
        her = self.her_row()
        store.set_message_thoughts(her, {"text": "a touch thought", "kind": "full",
                                         "seconds": 1.0, "tokens": 2})
        reply = {"response": "Hey", "japanese": "ちょっと", "response_id": her, "event_id": her - 1}
        with patch.object(touch_reactions, "natural_reaction", return_value=(reply, False)), \
             patch.object(_api.memory, "load_ceremony_state", return_value=store.CEREMONY_DONE), \
             patch.object(_api, "has_api_key", return_value=True):
            payload, status = _api._touch_result(self.conv, SimpleNamespace(), touch_reactions.NATURAL)
        self.assertEqual(status, 200)
        self.assertEqual(payload["thoughts"]["text"], "a touch thought")


class AsideThoughtsTests(_Saved):
    """Her hold-on line, written in its own thread: a repeated line that was
    asked again keeps none; saved before the page hears of the line."""

    def tearDown(self):
        chat._turn.aside_emit = None
        chat._turn.aside_run = None
        super().tearDown()

    def test_saved_before_the_event_and_the_repeat_dropped(self):
        import threading
        self.switch(True)
        store.append_message("assistant", "Hang on.", conversation_id=self.conv,
                             japanese="ちょっと待って、今調べてみるわね。", aside=True)
        packs = [chat.AmadeusPack(assistant_reply_JPS="ちょっと待って、今調べてみるわね。",
                                  assistant_reply_ENG="Hang on."),
                 chat.AmadeusPack(assistant_reply_JPS="バナー？今見てみるわ。",
                                  assistant_reply_ENG="The banner? Let me look.")]
        tries = []

        def two_step(_client, _messages, _context, _label):
            tries.append(1)
            _add(_answer(f"try {len(tries)}"), 1.0)
            _translated(f"translation {len(tries)}")
            return packs[len(tries) - 1]

        seen = []
        done = threading.Event()

        def emit(aid, _pack):
            seen.append(_api._thoughts_field(aid))
            done.set()

        chat._begin_turn_sources(self.conv)
        chat._turn.reply_context = [{"role": "user", "content": "Who is on the banner?"}]
        chat._turn.aside_emit = emit
        with patch.object(chat, "get_llm", return_value=SimpleNamespace(bind=lambda **k: "client")), \
             patch.object(chat, "_is_local", return_value=True), \
             patch.object(chat, "_two_step_pack", side_effect=two_step):
            chat._maybe_start_aside("the banner")
            self.assertTrue(done.wait(5))
            chat._turn.aside_run.thread.join(5)
        chat.close_aside()
        self.assertEqual(len(tries), 2)
        self.assertEqual(seen[0]["thoughts"]["text"], "try 2")
        self.assertEqual(seen[0]["translation_thoughts"]["text"], "translation 2")

    def test_the_aside_event_carries_them(self):
        self.switch(True)
        her = self.her_row()
        store.set_message_thoughts(her, {"text": "x", "kind": "full", "seconds": None, "tokens": None})
        events = []
        with patch.object(_api, "_register_speech"):
            _api._emit_aside(events.append, her, chat.AmadeusPack(assistant_reply_JPS="あ", assistant_reply_ENG="a"))
        self.assertEqual(events[0]["thoughts"]["text"], "x")


class TranslationThoughtsTests(_Saved):
    """The translation of her main reply keeps its own thinking."""

    def test_single_call_reply_saves_its_translation_part(self):
        user = store.append_message("user", "hello", conversation_id=self.conv)
        store.append_message("assistant", "old", japanese="古い", conversation_id=self.conv, reply_to=user)

        def reply(*_a, **_k):
            thoughts.begin()
            _add(_answer("her reply"))
            _translated("her display line")
            return chat.AmadeusPack(assistant_reply_JPS="新しい", assistant_reply_ENG="new")

        with patch.object(chat, "getResponsePacked", side_effect=reply), \
             patch.object(store, "load_internal_context", return_value=""), \
             patch.object(store, "build_prompt_messages", return_value=[]):
            _pack, new_id = chat.regenerateReply(self.conv)
        self.assertEqual(self.saved(new_id), ("her reply", "her display line"))
        self.assertFalse(thoughts.active())

    def test_voice_first_backfill_saves_before_the_line_is_published(self):
        her = self.her_row("", "こんにちは")
        turn = chat.VoiceFirstTurn(chat.AmadeusPack(assistant_reply_JPS="こんにちは", assistant_reply_ENG=""),
                                   1, her, self.conv)
        at_publish = []
        real_set = turn._set_en

        def set_en(text, failed=False):
            at_publish.append(self.saved(her))
            real_set(text, failed=failed)
        turn._set_en = set_en

        def translate(_llm, _jps, _ctx):
            _translated("hello, thought out")
            return "Hello"
        with patch.object(voice_gate, "on_processor", return_value=False), \
             patch.object(chat, "_translate_reply_en", side_effect=translate):
            chat._backfill_english(turn, object(), [])
        self.assertEqual(at_publish, [(None, "hello, thought out")])
        self.assertEqual(turn.wait_en(0), "Hello")
        self.assertFalse(thoughts.active())

    def test_a_failed_backfill_saves_nothing(self):
        her = self.her_row("", "こんにちは")
        turn = chat.VoiceFirstTurn(chat.AmadeusPack(assistant_reply_JPS="こんにちは", assistant_reply_ENG=""),
                                   1, her, self.conv)
        with patch.object(voice_gate, "on_processor", return_value=False), \
             patch.object(chat, "_translate_reply_en", side_effect=RuntimeError("down")), \
             patch.object(chat.helper_llm, "effective_mode", return_value="same"), \
             patch("builtins.print"):
            chat._backfill_english(turn, object(), [])
        self.assertEqual(self.saved(her), (None, None))
        self.assertFalse(thoughts.active())

    def test_a_rejected_translation_keeps_no_reasoning(self):
        thoughts.begin()
        _add(_answer("her line"))

        def translate(_llm, _jps, _ctx):
            _translated("thought about a bad line")
            return "x"                                   # not a usable display line
        with patch.object(chat, "_translation_llm", return_value=object()), \
             patch.object(chat, "_translate_reply_en", side_effect=translate), \
             patch.object(chat, "_display_is_japanese", return_value=False), \
             patch.object(chat, "_display_line_ok", return_value=False), \
             patch("builtins.print"):
            pack = chat._plain_display_pack("ちょっと、何してるの。", [], keep_japanese=True)
        self.assertEqual(pack.assistant_reply_ENG, "")
        own, translation = thoughts.take_all()
        self.assertEqual(own["text"], "her line")
        self.assertIsNone(translation)

    def test_translate_again_without_thinking_clears_the_old_reasoning(self):
        her = self.her_row("こんにちは", "こんにちは")
        store.set_message_thoughts(her, {"text": "old", "kind": "full", "seconds": 1.0, "tokens": 2},
                                   part="translation")
        with patch.object(chat, "_translation_llm", return_value=object()), \
             patch.object(chat, "_translate_reply_en", return_value="Hello"), \
             patch.object(store, "build_prompt_messages", return_value=[]):
            self.assertEqual(chat.retranslate_message(her), "Hello")
        self.assertEqual(self.saved(her), (None, None))
        self.assertFalse(thoughts.active())

    def test_translate_again_saves_and_returns_it(self):
        self.switch(True)
        her = self.her_row("こんにちは", "こんにちは")

        def translate(_llm, _jps, _ctx):
            _translated("second try")
            return "Hello"
        with patch.object(chat, "_translation_llm", return_value=object()), \
             patch.object(chat, "_translate_reply_en", side_effect=translate), \
             patch.object(store, "build_prompt_messages", return_value=[]), \
             patch.object(_api, "has_api_key", return_value=True):
            got = _api.application.test_client().post(f"/messages/{her}/translate").get_json()
        self.assertEqual(got["response"], "Hello")
        self.assertEqual(got["translation_thoughts"]["text"], "second try")
        self.assertFalse(thoughts.active())

    def test_translate_again_keeps_the_main_models_reasoning_when_the_helper_fails(self):
        her = self.her_row("こんにちは", "こんにちは")

        def translate(client, _jps, _ctx):
            if client == "helper":
                raise RuntimeError("down")
            _translated("the main model's try")
            return "Hello"
        with patch.object(chat.helper_llm, "effective_mode", return_value="provider_model"), \
             patch.object(chat, "_translation_llm", return_value="helper"), \
             patch.object(chat, "get_llm", return_value="main"), \
             patch.object(chat, "_translate_reply_en", side_effect=translate), \
             patch.object(store, "build_prompt_messages", return_value=[]), \
             patch("builtins.print"):
            self.assertEqual(chat.retranslate_message(her), "Hello")
        self.assertEqual(self.saved(her), (None, "the main model's try"))
        self.assertFalse(thoughts.active())


if __name__ == "__main__":
    unittest.main()
