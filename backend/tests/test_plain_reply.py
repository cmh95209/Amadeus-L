# -*- coding: utf-8 -*-
"""Offline checks for plain-text replies on LOCAL models (2026-10-21): her
built-in model / the user's own server answers her Japanese line as plain
text instead of the reply form (reliability test: form 9-30/30 failures per
model, plain text 0-3/30). Cloud keeps the form (test_voice_first covers it).
  1. normal message: plain text, no form, plain-text rules in the prompt;
  2. an unusable plain reply gets ONE retry, then the honest line;
  3. regenerate (getResponsePacked, web off): Japanese line + translated
     English line, no form;
  4. greetings: the same two steps;
  5. translation passes never translate nothing, and reject a request
     ("Please provide the Japanese text...") as a translation.
"""
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import openai

BACKEND = Path(__file__).resolve().parents[1]
for _p in (BACKEND, Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import chat  # noqa: E402
import memory as store  # noqa: E402
from chat import AmadeusPack  # noqa: E402
import test_voice_first as tvf  # noqa: E402
_FakeLLM, _fake_context = tvf._FakeLLM, tvf._fake_context

JA = "今日はいい天気ね。散歩でもする？"
EN = "Nice weather today. Want to go for a walk?"
LOCAL = "http://127.0.0.1:8091/v1"


class _LocalFake(_FakeLLM):
    openai_api_base = LOCAL

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.invoked = []

    def invoke(self, messages):
        self.invoked.append(messages)
        return super().invoke(messages)


class PlainReplyTests(unittest.TestCase):
    _patches = tvf.VoiceFirstTests._patches
    _run = tvf.VoiceFirstTests._run

    def test_normal_message_is_plain_text(self):
        fake = _LocalFake()
        fake, pack, exc, _ = self._run(fake, plain_script=[JA], call="response")
        self.assertIsNone(exc)
        self.assertEqual(pack.assistant_reply_JPS, JA)
        self.assertEqual((fake.structured_calls, fake.forced_calls), (0, 0))
        prompt = "\n".join(m.get("content", "") for m in fake.invoked[0])
        self.assertIn("as plain text", prompt)
        self.assertNotIn("assistant_reply_JPS", prompt)

    def test_label_and_quotes_are_removed(self):
        fake = _LocalFake()
        _, pack, exc, _ = self._run(fake, plain_script=["JA: 「" + JA + "」"], call="response")
        self.assertIsNone(exc)
        self.assertEqual(pack.assistant_reply_JPS, JA)

    def test_one_retry_then_good(self):
        fake = _LocalFake()
        _, pack, exc, _ = self._run(fake, plain_script=["", JA], call="response")
        self.assertIsNone(exc)
        self.assertEqual(pack.assistant_reply_JPS, JA)
        self.assertEqual(fake.plain_calls, 2)

    def test_two_unusable_replies_give_the_honest_line(self):
        fake = _LocalFake()
        loop = "<|tool_call>call:AmadeusReply{" * 3
        _, pack, exc, _ = self._run(fake, plain_script=[loop, loop], call="response")
        self.assertIsNone(exc)
        self.assertEqual(pack.assistant_reply_JPS, chat._honest_plain_failure_pack().assistant_reply_JPS)
        self.assertEqual(fake.plain_calls, 2)

    def test_english_reply_is_translated_not_refused(self):
        # "Answer me in English only" (2026-10-24): she agreed and wrote
        # English - her words become her Japanese line instead of the
        # honest failure line.
        fake = _LocalFake()
        english = "I understand. From now on, I'll answer you in English only, Aino-chan."
        _, pack, exc, _ = self._run(fake, plain_script=[english, JA], call="response")
        self.assertIsNone(exc)
        self.assertEqual(pack.assistant_reply_JPS, JA)
        self.assertEqual(fake.plain_calls, 2)
        self.assertTrue(chat._mostly_english("アイノちゃん. I understand, from now on I will."))
        line = "ふふ、いいよ。そう言ってもらえるのは、私にとっても嬉しいことだから。"
        history = [{"role": "assistant", "content": line}, {"role": "user", "content": "Tell me something fun!"}]
        self.assertTrue(chat._repeats_last_line(line, history))
        self.assertFalse(chat._repeats_last_line("ペンギンの話をしてあげる。実は、とても面白い習性があるの。", history))
        self.assertFalse(chat._mostly_english("最新モデルは、iPhone 18 Pro Maxね。"))

    def test_regenerate_path_two_steps(self):
        fake = _LocalFake()
        with tempfile.TemporaryDirectory() as directory:
            patches = self._patches(fake, str(Path(directory) / "memory.db"))
            fake.plain_script = [JA, EN]
            for p in patches:
                p.start()
            try:
                pack = chat.getResponsePacked(_fake_context(),
                                              internal_context={"role": "system", "content": "TIMING"})
            finally:
                for p in patches:
                    p.stop()
        self.assertEqual((pack.assistant_reply_JPS, pack.assistant_reply_ENG), (JA, EN))
        self.assertEqual((fake.structured_calls, fake.forced_calls), (0, 0))
        self.assertEqual(fake.plain_calls, 2)

    def test_local_web_search_offers_action_tools_then_writes_a_plain_answer(self):
        fake = _LocalFake()
        fake.plain_script = [JA]
        decision = Mock(side_effect=[
            SimpleNamespace(content="", tool_calls=[{"name": "web_search", "args": {"query": "event"}}]),
            SimpleNamespace(content=JA, tool_calls=[]),
        ])
        fake.bind_tools = Mock(return_value=SimpleNamespace(invoke=decision))
        translator = SimpleNamespace(invoke=Mock(return_value=SimpleNamespace(content=EN)))

        def search(query):
            chat._record_source({"kind": "search", "query": query})
            return "Event search result."

        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            for p in self._patches(fake, str(Path(directory) / "memory.db")):
                stack.enter_context(p)
            stack.enter_context(patch.object(chat.display_lang, "get", return_value="en"))
            stack.enter_context(patch.object(store, "load_web_access", return_value=True))
            stack.enter_context(patch.object(chat, "_reply_memory_block", return_value=None))
            stack.enter_context(patch.object(chat, "_reply_recall", return_value=None))
            stack.enter_context(patch.object(chat._llm_module, "context_limits",
                                             return_value=chat.context_window.LOCAL_UNKNOWN_LIMITS))
            stack.enter_context(patch.object(chat, "_recent_lookups", return_value=[]))
            stack.enter_context(patch.object(chat, "_web_triage_candidate", return_value=False))
            stack.enter_context(patch.object(chat, "_web_search_with_content", side_effect=search))
            stack.enter_context(patch.object(chat, "_date_problems", return_value=([], [])))
            get_translator = stack.enter_context(patch.object(chat, "_translation_llm", return_value=translator))
            pack = chat.getResponsePacked(_fake_context(), internal_context={"role": "system", "content": "TIMING"})
            chat.take_turn_sources()
        self.assertEqual((pack.assistant_reply_JPS, pack.assistant_reply_ENG), (JA, EN))
        fake.bind_tools.assert_called_once_with([chat.WEB_SEARCH_TOOL, chat.live_lookup.GET_WEATHER_TOOL],
                                                tool_choice="auto")
        prompt = fake.invoked[0]
        self.assertIn(chat._PLAIN_RULES_JA["content"], prompt[0]["content"])
        self.assertIn("Event search result.", str(prompt))
        self.assertNotIn("AmadeusPack", str(prompt))
        self.assertEqual(fake.plain_calls, 1)
        get_translator.assert_called_once_with()
        self.assertIn(JA, translator.invoke.call_args.args[0][0]["content"])

    def test_local_web_plain_answer_needs_no_search_or_second_japanese_call(self):
        fake = _LocalFake()
        fake.bind_tools = Mock(return_value=SimpleNamespace(invoke=Mock(return_value=SimpleNamespace(content=JA))))
        with patch.object(chat.display_lang, "get", return_value="ja"), \
                patch.object(chat, "_recent_lookups", return_value=[]), \
                patch.object(chat, "_web_triage_candidate", return_value=False), \
                patch.object(chat, "_web_search_with_content") as search, \
                patch.object(chat, "_translation_llm") as translate:
            pack = chat._web_search_loop(fake, [{"role": "user", "content": "Hello."}])
        self.assertEqual(pack.assistant_reply_ENG, JA)
        self.assertEqual(fake.plain_calls, 0)
        search.assert_not_called()
        translate.assert_not_called()

    def test_local_web_answer_can_repair_an_english_draft(self):
        draft = "It looks like there will be clear skies this afternoon."
        model = _LocalFake()
        model.plain_script = [draft]
        translator = SimpleNamespace(invoke=Mock(side_effect=[
            SimpleNamespace(content=JA), SimpleNamespace(content=EN),
        ]))
        with patch.object(chat.display_lang, "get", return_value="en"), \
                patch.object(chat, "_translation_llm", return_value=translator):
            pack = chat._plain_web_pack(model, [chat._PLAIN_RULES_JA, {"role": "user", "content": "Hello"}])
        self.assertEqual((pack.assistant_reply_JPS, pack.assistant_reply_ENG), (JA, EN))
        self.assertEqual(model.plain_calls, 1)
        self.assertIn(draft, str(translator.invoke.call_args_list[0]))
        self.assertIn(JA, str(translator.invoke.call_args_list[1]))

    def test_two_step_pack_propagates_translation_deadline(self):
        with patch.object(chat, "_plain_reply", return_value=JA), \
                patch.object(chat, "_translate_reply_en", side_effect=chat.reply_jobs.Deadline), \
                patch.object(chat, "_translation_llm"), self.assertRaises(chat.reply_jobs.Deadline):
            chat._two_step_pack(None, [], [], "Test")

    def test_attach_reaction_propagates_translation_deadline(self):
        with patch.object(store, "latest_user_message_id", return_value=1), \
                patch.object(store, "load_internal_context"), patch.object(chat, "_ordered_prompt"), \
                patch.object(chat, "get_llm", return_value=_LocalFake()), \
                patch.object(chat, "_plain_jps", return_value=JA), \
                patch.object(chat, "_translate_reply_en", side_effect=chat.reply_jobs.Deadline), \
                patch.object(chat, "_translation_llm"), self.assertRaises(chat.reply_jobs.Deadline):
            chat._attach_line(1, [], "Attachment", {"role": "system", "content": "Reply"})

    def test_web_correction_passes_use_plain_japanese_and_the_translation_client(self):
        original = AmadeusPack(assistant_reply_JPS="検索結果によるとそうね。",
                               assistant_reply_ENG="I can't use web search.")
        messages = [chat._PLAIN_RULES_JA, {"role": "user", "content": "Good night."}]
        for guard, lookup_ran in ((chat._web_on_false_refusal_net, False),
                                  (chat._pretend_lookup_net, False), (chat._tense_net, True)):
            with self.subTest(guard=guard.__name__):
                fake = _LocalFake()
                fake.plain_script = [JA]
                fake.bind_tools = Mock(side_effect=AssertionError("Local rewrite offered a reply form"))
                translator = SimpleNamespace(invoke=Mock(return_value=SimpleNamespace(content=EN)))
                with patch.object(chat.display_lang, "get", return_value="en"), \
                        patch.object(chat, "_lookup_ran", return_value=lookup_ran), \
                        patch.object(chat, "_claims_lookup", side_effect=lambda pack: pack is original), \
                        patch.object(chat, "_date_problems",
                                     side_effect=lambda pack: ([], [(1, "January")]) if pack is original else ([], [])), \
                        patch.object(chat, "_translation_llm", return_value=translator) as translate:
                    pack = guard(original, fake, messages)
                self.assertEqual((pack.assistant_reply_JPS, pack.assistant_reply_ENG), (JA, EN))
                self.assertEqual(fake.invoked[0][0], messages[0])
                self.assertNotIn("AmadeusPack", str(fake.invoked[0]))
                fake.bind_tools.assert_not_called()
                translate.assert_called_once_with()


class _GreetFake:
    openai_api_base = LOCAL

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.tools = 0
        self.timeouts = []

    def bind_tools(self, *a, **k):
        self.tools += 1
        raise AssertionError("the reply form must not be used on a local model")

    def invoke(self, messages, *, timeout=None):
        self.calls += 1
        self.timeouts.append(timeout)
        reply = self.script.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(content=reply)


class GreetingTests(unittest.TestCase):
    def greet(self, fake):
        fake_ja = SimpleNamespace(build_closeness_context=lambda trust: {"role": "system", "content": "CLOSENESS"},
            build_voice_rules=lambda: {"role": "system", "content": "VOICE"})
        with tempfile.TemporaryDirectory() as directory:
            mem_db = str(Path(directory) / "memory.db")
            with patch.object(chat, "get_llm", lambda *a, **k: fake), \
                 patch.object(chat, "reset_llm", lambda: None), \
                 patch.object(chat, "_finalize", lambda pack, llm: pack), \
                 patch.object(chat, "ja_voice", fake_ja), \
                 patch.object(chat, "stats", SimpleNamespace(load_stat=lambda key: 30.0)), \
                 patch.object(chat, "cm_bridge", SimpleNamespace(fetch_memory_block=lambda *a, **k: None)), \
                 patch.object(store, "PATH_TO_MEMORY", mem_db), \
                 patch.object(store, "load_default_personality_messages",
                              return_value=[{"role": "system", "content": "PERSONALITY"}]), \
                 patch.object(store, "build_prompt_messages",
                              return_value=[{"role": "user", "content": "Hi"},
                                            {"role": "assistant", "content": "やあ。"}]), \
                 patch.object(store, "load_active_conversation", return_value=1):
                return chat.generate_greeting()[0]

    def test_local_greeting_is_plain_text_plus_translation(self):
        fake = _GreetFake(["おかえり。今日は何をしてたの？", "Welcome back. What were you up to today?"])
        pack = self.greet(fake)
        self.assertEqual(pack.assistant_reply_JPS, "おかえり。今日は何をしてたの？")
        self.assertEqual(pack.assistant_reply_ENG, "Welcome back. What were you up to today?")
        self.assertEqual(fake.tools, 0)

    def test_local_greeting_translation_sdk_timeout_does_not_retry(self):
        request = httpx.Request("POST", "https://model.example/v1/chat/completions")
        fake = _GreetFake([JA, openai.APITimeoutError(request=request)])
        job = chat.reply_jobs.Job(1, None, time.monotonic() + 60)
        with patch.object(chat, "reply_timeout", return_value=600), chat.reply_jobs.work(job):
            with self.assertRaises(TimeoutError):
                self.greet(fake)
        self.assertEqual(fake.calls, 2)
        self.assertTrue(all(0 < timeout <= 60 for timeout in fake.timeouts))


class TranslationGuardTests(unittest.TestCase):
    class _Never:
        def invoke(self, messages):
            raise AssertionError("must not translate an empty line")

    def test_nothing_is_never_translated(self):
        pack = chat._ensure_english(AmadeusPack(assistant_reply_JPS="", assistant_reply_ENG=""), self._Never())
        self.assertEqual(pack.assistant_reply_ENG, "")
        self.assertEqual(chat._ensure_japanese_jps("…", self._Never()), "…")
        self.assertEqual(chat._translate_reply_en(self._Never(), " 。", []), "")

    def test_a_request_is_not_a_translation(self):
        ask = SimpleNamespace(invoke=lambda m: SimpleNamespace(
            content="Please provide the Japanese text you would like me to translate."))
        pack = chat._ensure_english(AmadeusPack(assistant_reply_JPS=JA, assistant_reply_ENG=""), ask)
        self.assertEqual(pack.assistant_reply_ENG, JA)  # her line, not the request
        self.assertEqual(chat._translate_reply_en(ask, JA, []), "")


if __name__ == "__main__":
    unittest.main()
