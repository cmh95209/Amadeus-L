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


class NativeConfigTests(_Home):
    def cfg(self, job, effort="high"):
        endpoint = gemini_cache.parse_endpoint(VERTEX, "google/gemini-4-argon", "tok")
        client = tgc._fake_client(base_url=VERTEX, extra_body={"reasoning_effort": effort})
        with call_log.tag(job):
            return gemini_cache._build_generation_config(endpoint, {}, client)

    def test_include_thoughts_only_for_her_reply_while_on(self):
        self.assertEqual(self.cfg("reply")["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": False})
        self.switch(True)
        self.assertEqual(self.cfg("reply")["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": True})
        for job in ("translation", "web_triage", "summary", "touch_reaction"):
            self.assertFalse(self.cfg(job)["thinkingConfig"]["includeThoughts"], job)

    def test_parse_marks_summary(self):
        endpoint = gemini_cache.parse_endpoint(VERTEX, "google/gemini-4-argon", "tok")
        with patch.object(gemini_cache.timing, "note_server_report"):
            msg = gemini_cache._parse_generate_response(NATIVE_ANSWER, endpoint).generations[0].message
        self.assertEqual(msg.content, "You're not overreacting.")
        self.assertEqual(msg.additional_kwargs["reasoning_kind"], "summary")
        self.assertEqual(thoughts.from_message(msg),
                         {"text": "**My Assessment**\nHe is hurt. Be on his side.", "kind": "summary",
                          "tokens": 752})


class NativeReplyTests(_Home):
    def setUp(self):
        super().setUp()
        self.switch(True)
        self.posts = []
        self.answers = []
        p = patch.object(gemini_cache.requests, "post", side_effect=self.post)
        p.start()
        self.addCleanup(p.stop)
        q = patch.object(gemini_cache.timing, "note_server_report")
        q.start()
        self.addCleanup(q.stop)

    def post(self, url, headers=None, json=None, timeout=None):
        self.posts.append({"url": url, "body": json, "headers": headers})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def call(self, payload, job="reply", **client_kw):
        client = tgc._fake_client(base_url=VERTEX, model="google/gemini-4-argon",
                                  extra_body={"reasoning_effort": "high"}, payload=payload, **client_kw)
        with call_log.tag(job):
            return gemini_cache.try_generate_native_reply(client, [], timeout=60)

    def test_reply_with_thought_summary(self):
        self.answers.append(tgc._fake_response(200, NATIVE_ANSWER))
        result = self.call({"messages": USER})
        msg = result.generations[0].message
        self.assertEqual(msg.content, "You're not overreacting.")
        self.assertEqual(msg.additional_kwargs["reasoning_kind"], "summary")
        sent = self.posts[0]
        self.assertTrue(sent["url"].endswith("/publishers/google/models/gemini-4-argon:generateContent"))
        self.assertEqual(sent["body"]["generationConfig"]["thinkingConfig"],
                         {"thinkingLevel": "HIGH", "includeThoughts": True})
        self.assertEqual(sent["body"]["systemInstruction"], {"parts": [{"text": "You are her."}]})
        self.assertEqual(sent["headers"]["Authorization"], "Bearer vertex-token-1")

    def test_forced_reply_form(self):
        self.answers.append(tgc._fake_response(200, FORM_ANSWER))
        payload = {"messages": USER, "tools": [tgc._amadeus_reply_tool()],
                   "tool_choice": {"type": "function", "function": {"name": "AmadeusReply"}}}
        msg = self.call(payload).generations[0].message
        self.assertEqual(msg.tool_calls[0]["name"], "reply_form")
        self.assertEqual(msg.tool_calls[0]["args"]["english"], "It's fine.")
        self.assertEqual(msg.additional_kwargs["reasoning"], "Plan the answer.")
        cfg = self.posts[0]["body"]["toolConfig"]["functionCallingConfig"]
        self.assertEqual(cfg["mode"], "ANY")

    def test_falls_back_cleanly(self):
        for answer in (tgc._fake_response(400, {"error": {"message": "bad"}}),
                       tgc._fake_response(500, {"error": {"message": "oops"}}),
                       tgc._fake_response(200, None, text="<html>"),
                       requests_error()):
            self.answers.append(answer)
            self.assertIsNone(self.call({"messages": USER}))

    def test_busy_raises_for_cloud_retry(self):
        self.answers.append(tgc._fake_response(429, {"error": {"message": "exhausted"}}))
        with self.assertRaises(gemini_cache.GeminiHttpError):
            self.call({"messages": USER})

    def test_never_when_it_should_not(self):
        # switch off / other job / built-in / not Google / tool round in flight: no request at all
        self.switch(False)
        self.assertIsNone(self.call({"messages": USER}))
        self.switch(True)
        self.assertIsNone(self.call({"messages": USER}, job="translation"))
        self.assertIsNone(self.call({"messages": USER}, builtin=True))
        client = tgc._fake_client(base_url="https://openrouter.ai/api/v1", payload={"messages": USER})
        with call_log.tag("reply"):
            self.assertIsNone(gemini_cache.try_generate_native_reply(client, []))
        in_flight = USER + [
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "results"}]
        self.assertIsNone(self.call({"messages": in_flight}))
        self.assertEqual(self.posts, [])


def requests_error():
    return gemini_cache.requests.ConnectionError("down")


class NativeRoutingTests(_Home):
    """llm._timed_generate: the native reply route only while on, for her reply."""

    def setUp(self):
        super().setUp()
        self.client = llm._ThoughtFreeChatOpenAI(model="google/gemini-4-argon", base_url=VERTEX,
                                                 api_key="tok", timeout=60)
        self.normal = ChatResult(generations=[ChatGeneration(message=AIMessage(content="normal"))])
        self.native = ChatResult(generations=[ChatGeneration(message=AIMessage(content="native"))])

    def run_call(self, job, native):
        with patch.object(gemini_cache, "try_generate_native_reply", return_value=native) as route, \
             patch.object(llm.ChatOpenAI, "_generate", return_value=self.normal) as normal, \
             call_log.tag(job):
            out = self.client._timed_generate([], None, None)
        return out.generations[0].message.content, route.called, normal.called

    def test_off_is_todays_path(self):
        self.assertEqual(self.run_call("reply", self.native), ("normal", False, True))

    def test_on_uses_native_and_falls_back(self):
        self.switch(True)
        self.assertEqual(self.run_call("reply", self.native), ("native", True, False))
        self.assertEqual(self.run_call("reply", None), ("normal", True, True))
        self.assertEqual(self.run_call("translation", self.native), ("normal", False, True))


class RawAnswerTests(_Home):
    """The cloud reply form drops the reasoning when it turns the answer into
    her reply fields; catch_raw keeps the model's own answer (live check
    2026-12-17: native thoughts came back but were not saved before this)."""

    def test_catch_raw_only_while_armed(self):
        with thoughts.catch_raw() as raw:
            thoughts.note_raw(_answer("x"))
        self.assertEqual(raw, [])
        self.switch(True)
        thoughts.begin()
        with thoughts.catch_raw() as raw:
            thoughts.note_raw(ChatResult(generations=[ChatGeneration(message=_answer("first"))]))
            thoughts.note_raw(_answer("second"))
        thoughts.note_raw(_answer("outside"))          # after the call: ignored
        self.assertEqual([m.additional_kwargs["reasoning"] for m in raw], ["first", "second"])
        self.assertEqual(thoughts.answer_of(raw, "parsed").additional_kwargs["reasoning"], "second")
        self.assertEqual(thoughts.answer_of([], "parsed"), "parsed")

    def test_cloud_reply_form_end_to_end(self):
        import reply_lang
        self.switch(True)
        name = reply_lang.pack_schema(chat.AmadeusPack).__name__
        answer = json.loads(json.dumps(FORM_ANSWER))
        answer["candidates"][0]["content"]["parts"][1]["functionCall"] = {
            "name": name, "args": {"assistant_reply_JPS": "大丈夫よ。", "assistant_reply_ENG": "It's fine."}}
        client = llm._ThoughtFreeChatOpenAI(model="google/gemini-4-argon", base_url=VERTEX,
                                            api_key="tok", timeout=60,
                                            extra_body={"reasoning_effort": "high"})
        with patch.object(gemini_cache.requests, "post", return_value=tgc._fake_response(200, answer)), \
             patch.object(gemini_cache.timing, "note_server_report"):
            thoughts.begin()
            pack = chat._structured(client, chat.AmadeusPack, USER)
        self.assertEqual(pack.assistant_reply_JPS, "大丈夫よ。")
        entry = thoughts.take()
        self.assertEqual(entry["text"], "Plan the answer.")
        self.assertEqual(entry["kind"], "summary")
        self.assertEqual(entry["tokens"], 40)


if __name__ == "__main__":
    unittest.main()
