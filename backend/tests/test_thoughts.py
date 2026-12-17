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
        self.assertFalse(thoughts.is_on())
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
        self.assertFalse(thoughts.is_on())
        Path(thoughts.setting_path()).write_text('{"on": "true"}')
        self.assertFalse(thoughts.is_on())


class MainReplyTests(_Home):
    """wants_native_reply: her main reply, switch on or off; wants_native_thoughts:
    the same call, only while the switch is on."""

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
        self.in_reply()
        self.assertEqual(self.check(), (True, False))
        self.switch(True)
        self.in_reply()
        self.assertEqual(self.check(), (True, True))

    def test_helpers_and_other_jobs_never(self):
        self.switch(True)
        self.in_reply()
        self.assertEqual(self.check(her_reply=False), (False, False))
        for job in ("translation", "web_triage", "greeting", "other"):
            self.assertEqual(self.check(job=job), (False, False), job)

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
    def test_does_nothing_while_off(self):
        thoughts.begin()
        _add(_answer("secret", tokens=9), 3.0)
        self.assertIsNone(thoughts.take())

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

    def test_cap(self):
        self.switch(True)
        thoughts.begin()
        _add(_answer("x" * (thoughts.MAX_THOUGHT_CHARS + 500)), 1.0)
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
        self.assertIsNone(thoughts.for_ui({"text": "t", "seconds": float("inf")})["seconds"])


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
                             ("web_triage", False), ("greeting", False), ("touch_reaction", False)):
            thoughts.begin()
            self.assertEqual(self.run_prompt(job).content, "reply")
            entry = thoughts.take()
            if counted:
                self.assertEqual(entry["text"], "why", job)
            else:
                self.assertIsNone(entry, job)

    def test_off_changes_nothing_but_still_marks_her_reply(self):
        seen = []
        thoughts.begin()
        self.assertEqual(self.run_prompt(None, seen).content, "reply")
        self.assertIsNone(thoughts.take())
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
        # switch off: the history carries no thoughts at all
        rows = store.load_memory_raw(conv)
        self.assertNotIn("thoughts", [m for m in rows if m["id"] == her][0])
        self.switch(True)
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
        self.assertIsNone(store.load_message_thoughts(her))


class ApiTests(_Home):
    def setUp(self):
        super().setUp()
        self.client = api.application.test_client()

    def test_switch_routes(self):
        got = self.client.get("/show_thoughts")
        self.assertEqual(got.get_json(), {"on": False})
        self.assertEqual(got.headers.get("Cache-Control"), "no-store")
        self.assertEqual(self.client.post("/show_thoughts", json={"on": True}).get_json(), {"on": True})
        self.assertTrue(thoughts.is_on())
        self.assertEqual(self.client.post("/show_thoughts", json={"on": "yes"}).status_code, 400)
        self.assertEqual(self.client.post("/show_thoughts", data="x").status_code, 400)
        self.assertTrue(thoughts.is_on())

    def test_reply_payload_field_only_while_on(self):
        conv = store.load_active_conversation()
        user = store.append_message("user", "hello", conversation_id=conv)
        her = store.append_message("assistant", "hi", conversation_id=conv, reply_to=user)
        store.set_message_thoughts(her, {"text": None, "kind": None, "seconds": 30.0, "tokens": 1182})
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

    def test_include_thoughts_only_for_her_reply_while_on(self):
        self.assertEqual(self.cfg("reply")["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": False})
        self.switch(True)
        self.assertEqual(self.cfg("reply")["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": True})
        self.assertFalse(self.cfg("reply", main_reply=False)["thinkingConfig"]["includeThoughts"])
        for job in ("translation", "web_triage", "summary", "touch_reaction"):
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

    def test_her_reply_switch_off_goes_native_without_thoughts(self):
        self.answers.append(tgc._fake_response(200, NATIVE_ANSWER))
        msg = self.call({"messages": USER}).generations[0].message
        self.assertEqual(msg.content, "You're not overreacting.")
        self.assertEqual(self.posts[0]["body"]["generationConfig"]["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": False})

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
        call_box = []
        thoughts.begin()                                       # switch off
        with thoughts.reply_call(True) as call:
            thoughts.note_raw(_answer("x"), 1.0)
            call_box.append(call)
        self.assertIsNone(call_box[0].answer)
        thoughts.end()
        self.switch(True)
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

    def test_switch_off_end_to_end_native_and_nothing_saved(self):
        post, entry = self.run_reply()
        self.assertIsNone(entry)
        self.assertFalse(post.call_args.kwargs["json"]["generationConfig"]["thinkingConfig"]["includeThoughts"])


if __name__ == "__main__":
    unittest.main()
