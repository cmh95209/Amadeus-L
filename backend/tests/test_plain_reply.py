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
import asyncio
import json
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


class RepetitionTests(unittest.TestCase):
    def test_kana_free_loops(self):
        for text in ("……。\n" * 15, "……\n" * 20, "春風拂柳明月映窗" * 7):
            with self.subTest(text=text):
                self.assertIsNotNone(chat._repetition_cut(text))

    def test_ordinary_prose_stays_clean(self):
        lines = (
            "そうね……窓を開けたら、雨の匂いがしたの。さっきまで暑かったのに不思議ね。"
            "……今日は無理して出かけなくてもいいんじゃない？ 温かいお茶でも淹れようか。",
            "あれ……机の端に置いたと思ってたのに。昨日読んでいた本、見なかった？"
            "……あ、見つけた。あなたが貸してくれた栞も挟んであるわ。続きは夕飯のあとに読もうかな。",
            "うん……そこまで考えてくれたんだ。ちょっと驚いたけど、嬉しい。"
            "私なら先に連絡しておくかな……急がなくても大丈夫よ。落ち着いたら一緒に考えよう。",
            "傍晚的雨停了，路燈照著濕漉漉的石板。店主把門口的花盆搬回窗下，"
            "孩子們沿著河邊追逐，一艘小船慢慢轉進巷口。她站在橋上聽了一會兒風聲，才往車站走去。",
            "The rain stopped just before sunset, so we waited on the porch until the steps "
            "dried. I left the spare umbrella by the door because the forecast still looked uncertain.",
        )
        for text in lines:
            with self.subTest(text=text):
                self.assertIsNone(chat._repetition_cut(text))

    def test_latin_names_and_one_ellipsis_are_left_to_the_word_check(self):
        # Review 2026-12-04: a lone "…" or a product name inside a Japanese
        # line must not turn on character matching over Latin words.
        ja = ("iPhone 18 Pro Maxの発売日についてだけど、iPhone 18 Pro Maxは9月に発表されて、"
              "iPhone 18 Pro Maxの価格は少し上がるみたいね。")
        en = ("Well… understanding takes time: https://www.a.example https://www.b.example "
              "https://www.c.example, and Genshin Impact, Genshin Impact, Genshin Impact.")
        for text in (ja, en):
            with self.subTest(text=text):
                self.assertIsNone(chat._repetition_cut(text))
                self.assertIsNone(chat._repetition_cut(text, min_hits=chat._PLAIN_STREAM_MIN_HITS))

    def test_live_check_lets_a_name_repeat_three_times(self):
        text = ("フューチャーガジェット研究所の話ね。フューチャーガジェット研究所は昔からあるの。"
                "フューチャーガジェット研究所に行く？")
        self.assertIsNone(chat._repetition_cut(text, min_hits=chat._PLAIN_STREAM_MIN_HITS))
        self.assertIsNotNone(chat._repetition_cut("……。\n" * 20, min_hits=chat._PLAIN_STREAM_MIN_HITS))


class LoopSalvageTests(unittest.TestCase):
    LOOP = "……。\n" * 30

    def test_keeps_lines_with_real_words(self):
        text = "……。\nふふ……。\nちょっと、そんなところを……。\n" + self.LOOP
        self.assertEqual(chat._loop_salvage(text), "ふふ……。\nちょっと、そんなところを……。")

    def test_dots_and_gasps_alone_are_not_kept(self):
        for head in ("……！\n", "……っ、\n……。\nちょっと、……。\n……ふ、……。\n", ""):
            with self.subTest(head=head):
                self.assertEqual(chat._loop_salvage(head + self.LOOP), "")

    def test_chinese_start_is_not_her_japanese(self):
        self.assertEqual(chat._loop_salvage("春风拂面，明月照窗，我真的很想你。\n" + self.LOOP), "")


class _ReplyEvents(httpx.AsyncByteStream):
    def __init__(self, parts, *, finish="stop", stall=None):
        self.parts = parts
        self.finish = finish
        self.stall = stall
        self.sent = 0
        self.closed = False
        self._events = None

    def __aiter__(self):
        # One pass, like a real connection: a second read (openai >= 3.6x
        # drains the body after [DONE]) finds only what is left, never a replay.
        if self._events is None:
            self._events = self._produce()
        return self._events

    async def _produce(self):
        for part in self.parts:
            self.sent += 1
            delta = part if isinstance(part, dict) else {"content": part}
            yield self.event([{"index": 0, "delta": delta}])
        if self.stall is not None:
            await self.stall()
        yield self.event([{"index": 0, "delta": {}, "finish_reason": self.finish}],
                         timings={"prompt_n": 12, "cache_n": 34, "predicted_n": 9})
        yield self.event([], usage={"prompt_tokens": 46, "completion_tokens": 9, "total_tokens": 55})
        yield b"data: [DONE]\n\n"

    @staticmethod
    def event(choices, **extra):
        data = {"id": "test", "object": "chat.completion.chunk", "created": 0,
                "model": "test", "choices": choices, **extra}
        return ("data: " + json.dumps(data) + "\n\n").encode()

    async def aclose(self):
        self.closed = True


class PlainStreamTests(unittest.TestCase):
    MESSAGES = [{"role": "system", "content": "Answer in Japanese."},
                {"role": "user", "content": "こんにちは。"}]

    def setUp(self):
        llm = chat._llm_module
        self.client = llm._ThoughtFreeChatOpenAI(
            model="test", base_url=LOCAL, api_key="fake", timeout=llm.REPLY_TIMEOUT,
            max_tokens=llm.BUILTIN_MAX_TOKENS,
        )
        self.client._amadeus_builtin = True
        self.streams = []
        self.payloads = []
        self.timeouts = []
        self.connects = []
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(
            llm.openai, "DefaultAsyncHttpxClient",
            side_effect=lambda: httpx.AsyncClient(transport=httpx.MockTransport(self.respond)),
        ))
        self.log = stack.enter_context(patch.object(llm.call_log, "emit"))
        llm.timing.start_reports()
        self.addCleanup(llm.timing.take_reports)

    def respond(self, request):
        self.payloads.append(json.loads(request.content))
        self.timeouts.append(request.extensions["timeout"]["read"])
        self.connects.append(request.extensions["timeout"]["connect"])
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              stream=self.streams[len(self.payloads) - 1])

    def test_loop_closes_and_raises(self):
        stream = _ReplyEvents(["……。\n"] * 200)
        self.streams.append(stream)
        with self.assertRaisesRegex(ValueError, "plain reply unusable \\(repetition loop in the reply\\)"):
            chat._plain_jps(self.client, self.MESSAGES)
        self.assertTrue(stream.closed)
        self.assertLess(stream.sent, 30)
        self.assertEqual(len(self.payloads), 1)
        self.assertEqual(self.log.call_args.kwargs["provider"], "builtin")
        self.assertIsNotNone(self.log.call_args.kwargs["error_kind"])

    def test_tool_call_text_closes_before_the_length_threshold(self):
        stream = _ReplyEvents(["<|tool_", "call>", JA])
        self.streams.append(stream)
        with self.assertRaisesRegex(ValueError, "tool-call text in the reply"):
            chat._plain_jps(self.client, self.MESSAGES)
        self.assertTrue(stream.closed)
        self.assertEqual(stream.sent, 2)

    def test_retry_pauses_after_close_and_reuses_prompt(self):
        first = _ReplyEvents(["……\n"] * 200)
        second = _ReplyEvents(["<think>", *["……。\n"] * 40, "</think>", "JA: 「", JA, "」"])
        self.streams.extend((first, second))
        with patch.object(chat.time, "sleep", side_effect=lambda _: self.assertTrue(first.closed)) as sleep:
            self.assertEqual(chat._plain_reply(self.client, self.MESSAGES, "Test", raise_unusable=True), JA)
        sleep.assert_called_once_with(chat._PLAIN_STREAM_RETRY_PAUSE_S)
        # The same request; only the newest turn gains the real-words note
        # (live run 4: a retry without it looped again).
        self.assertEqual({k: v for k, v in self.payloads[0].items() if k != "messages"},
                         {k: v for k, v in self.payloads[1].items() if k != "messages"})
        self.assertEqual(self.payloads[1]["messages"][:-1], self.MESSAGES[:-1])
        self.assertTrue(self.payloads[1]["messages"][-1]["content"].endswith(chat._LOOP_RETRY_NOTE))
        self.assertEqual(self.payloads[0]["messages"], self.MESSAGES)
        self.assertTrue(self.payloads[0]["stream"])
        self.assertEqual(self.payloads[0]["stream_options"], {"include_usage": True})
        self.assertNotIn("tools", self.payloads[0])
        self.assertEqual(self.payloads[0].get("max_completion_tokens",
                                              self.payloads[0].get("max_tokens")), 1536)
        self.assertTrue(second.closed)
        self.assertEqual(second.sent, len(second.parts))
        report = self.log.call_args.kwargs["report"]
        self.assertEqual((report["new"], report["reused"], report["wrote"]), (12, 34, 9))

    # Tester 2026-12-04 (built-in Gemma 4 12B, a neck touch): a real flustered
    # start, then "……。" lines until the loop check closed the stream.
    TOUCH_LOOP = ["……。\n", "ふふ……。\n", "ちょっと、そんなところを……。\n", "……そんなに……。\n",
                  *["……。\n"] * 40]

    def test_touch_loop_keeps_the_clean_start(self):
        stream = _ReplyEvents(self.TOUCH_LOOP)
        self.streams.append(stream)
        line = chat._plain_reply(self.client, self.MESSAGES, "Touch", raise_unusable=True,
                                 strict=True, loop_rescue=True)
        self.assertEqual(line, "ふふ……。\nちょっと、そんなところを……。\n……そんなに……。")
        self.assertTrue(stream.closed)
        self.assertEqual(len(self.payloads), 1)

    def test_touch_dots_only_loop_retries_with_a_note(self):
        self.streams.extend((_ReplyEvents(["……！\n", *["……。\n"] * 40]), _ReplyEvents([JA])))
        with patch.object(chat.time, "sleep"):
            line = chat._plain_reply(self.client, self.MESSAGES, "Touch", raise_unusable=True,
                                     strict=True, loop_rescue=True)
        self.assertEqual(line, JA)
        self.assertEqual(len(self.payloads), 2)
        self.assertEqual(self.payloads[0]["messages"], self.MESSAGES)
        # Same prompt start; only the newest turn gains the note.
        self.assertEqual(self.payloads[1]["messages"][:-1], self.MESSAGES[:-1])
        self.assertTrue(self.payloads[1]["messages"][-1]["content"].endswith(chat._LOOP_RETRY_NOTE))

    def test_touch_two_dots_only_loops_still_fail(self):
        self.streams.extend(_ReplyEvents(["……。\n"] * 40) for _ in range(2))
        with patch.object(chat.time, "sleep"), \
                self.assertRaisesRegex(ValueError, "repetition loop in the reply"):
            chat._plain_reply(self.client, self.MESSAGES, "Touch", raise_unusable=True,
                              strict=True, loop_rescue=True)
        self.assertEqual(len(self.payloads), 2)

    # Live run 4 (2026-12-12, built-in 12B): "… … …" was saved as her reply.
    def test_dots_only_reply_is_never_used_and_the_retry_asks_for_words(self):
        self.streams.extend((_ReplyEvents(["… … …"]), _ReplyEvents(["ええ"])))
        self.assertEqual(chat._plain_reply(self.client, self.MESSAGES, "Reply",
                                           raise_unusable=True), "ええ")
        self.assertEqual(len(self.payloads), 2)
        self.assertTrue(self.payloads[1]["messages"][-1]["content"].endswith(chat._LOOP_RETRY_NOTE))

    def test_short_real_replies_are_kept(self):
        for line in ("ええ", "はい?", "何よ?", "ん……そうね。"):
            with self.subTest(line=line):
                self.streams.append(_ReplyEvents([line]))
                self.assertEqual(chat._plain_jps(self.client, self.MESSAGES), line)

    def test_two_dots_only_replies_fail(self):
        self.streams.extend((_ReplyEvents(["……。"]), _ReplyEvents(["っ……！"])))
        with self.assertRaisesRegex(ValueError, "no words, only dots"):
            chat._plain_reply(self.client, self.MESSAGES, "Reply", raise_unusable=True)

    def test_normal_reply_loop_retry_note_goes_inside_the_right_now_note(self):
        right_now = {"role": "system", "content": chat._RIGHT_NOW_LABEL + "It is 21:00."}
        messages = [*self.MESSAGES, right_now]
        self.streams.extend((_ReplyEvents(["……。\n"] * 200), _ReplyEvents([JA])))
        with patch.object(chat.time, "sleep"):
            self.assertEqual(chat._plain_reply(self.client, messages, "Reply",
                                               raise_unusable=True), JA)
        sent = self.payloads[1]["messages"]
        self.assertEqual(len(sent), len(messages))
        self.assertEqual(sent[:-1], self.payloads[0]["messages"][:-1])
        self.assertEqual(sent[-1]["role"], "system")
        self.assertEqual(sent[-1]["content"],
                         right_now["content"] + "\n\n" + chat._LOOP_RETRY_NOTE)

    def test_builtin_reply_carries_the_dry_sampler(self):
        self.client.extra_body = {"chat_template_kwargs": {"enable_thinking": False}, "min_p": 0.1}
        self.streams.append(_ReplyEvents([JA]))
        chat._plain_jps(self.client, self.MESSAGES)
        sent = self.payloads[0]
        for name, value in chat._BUILTIN_REPLY_SAMPLING.items():
            if name != "min_p":
                self.assertEqual(sent[name], value)
        self.assertEqual(sent["min_p"], 0.1)          # the user's own setting wins
        self.assertEqual(sent["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(self.client.extra_body["min_p"], 0.1)   # shared client untouched
        self.assertNotIn("dry_multiplier", self.client.extra_body)

    def test_other_local_server_gets_no_dry_sampler(self):
        self.client._amadeus_builtin = False
        self.streams.append(_ReplyEvents([JA]))
        chat._plain_jps(self.client, self.MESSAGES)
        self.assertNotIn("dry_multiplier", self.payloads[0])

    def test_finish_reason_and_job_timeout_are_preserved(self):
        self.streams.append(_ReplyEvents([JA], finish="length"))
        job = chat.reply_jobs.Job(1, None, time.monotonic() + 480)
        with chat.reply_jobs.work(job), self.assertRaisesRegex(ValueError, "cut off at the output limit"):
            chat._plain_jps(self.client, self.MESSAGES)
        self.assertLessEqual(self.timeouts[0], 480)
        self.assertGreater(self.timeouts[0], 470)

    def test_structured_tool_call_closes_at_once(self):
        call = {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                                "function": {"name": "search", "arguments": ""}}]}
        stream = _ReplyEvents([call, *[JA] * 50])
        self.streams.append(stream)
        with self.assertRaisesRegex(ValueError, "unexpected tool call"):
            chat._plain_jps(self.client, self.MESSAGES)
        self.assertTrue(stream.closed)
        self.assertEqual(stream.sent, 1)

    def test_settings_test_client_keeps_its_short_connect_wait(self):
        llm = chat._llm_module
        quick = llm._ThoughtFreeChatOpenAI(
            model="test", base_url=LOCAL, api_key="fake", timeout=httpx.Timeout(240.0, connect=5.0),
            max_tokens=llm.BUILTIN_MAX_TOKENS,
        )
        self.streams.append(_ReplyEvents([JA]))
        self.assertEqual(chat._plain_jps(quick, self.MESSAGES, strict=True), JA)
        self.assertEqual(self.connects[0], 5.0)
        self.assertLessEqual(self.timeouts[0], 240.0)
        self.assertGreater(self.timeouts[0], 230.0)

    def test_touch_cancel_closes_stream_and_propagates_without_retry(self):
        jobs = chat.reply_jobs
        job = jobs.Job(1, None, time.monotonic() + 480, interrupt_model=True)
        jobs.cancellable(job, None)
        self.addCleanup(jobs.finish, job)

        async def cancel():
            self.assertEqual(jobs.cancel(1, job.id), "cancelled")
            await asyncio.sleep(0)

        stream = _ReplyEvents([JA], stall=cancel)
        self.streams.append(stream)
        with jobs.work(job), self.assertRaises(jobs.Cancelled):
            chat._plain_reply(self.client, self.MESSAGES, "Touch")
        self.assertTrue(stream.closed)
        self.assertIsNone(job.cancel_request)
        self.assertEqual(len(self.payloads), 1)

    def test_cloud_and_initial_reply_do_not_stream(self):
        client = SimpleNamespace(openai_api_base="https://model.example/v1",
                                 invoke=Mock(return_value=SimpleNamespace(content=JA)),
                                 astream_single=Mock())
        self.assertEqual(chat._plain_jps(client, self.MESSAGES), JA)
        client.invoke.assert_called_once_with(self.MESSAGES)
        client.astream_single.assert_not_called()
        initial = SimpleNamespace(content=JA)
        self.assertEqual(chat._plain_jps(self.client, self.MESSAGES, initial_reply=initial), JA)
        self.assertEqual(self.payloads, [])


class RepeatRetryTests(unittest.TestCase):
    PREVIOUS = "ふふ、いいよ。そう言ってもらえるのは、私にとっても嬉しいことだから。"

    def test_note_follows_either_prompt_order(self):
        right_now = {"role": "system", "content": chat._RIGHT_NOW_LABEL + "Today is Friday."}
        for trailing in ([], [right_now]):
            with self.subTest(trailing=trailing):
                prompt = [{"role": "system", "content": "Instructions"},
                          {"role": "assistant", "content": self.PREVIOUS},
                          {"role": "user", "content": "Tell me more."}, *trailing]
                fake = _LocalFake(plain_script=[self.PREVIOUS, JA])
                self.assertEqual(chat._plain_reply(fake, prompt, "Test"), JA)
                original, retry = fake.invoked
                self.assertEqual(original, prompt)
                if trailing:
                    # Order B: inside the RIGHT NOW note, never a stray user
                    # message after it (2026-12-12).
                    self.assertEqual(retry[:-1], original[:-1])
                    self.assertEqual(retry[-1], {"role": "system", "content": right_now["content"]
                                                 + "\n\n" + chat._REPEAT_RETRY_NOTE})
                    self.assertEqual(prompt[-1], right_now)
                else:
                    self.assertEqual(retry[:-1], original[:-1])
                    self.assertEqual(retry[-1]["content"], "Tell me more.\n\n" + chat._REPEAT_RETRY_NOTE)
                    self.assertEqual(prompt[-1]["content"], "Tell me more.")

    # Live run 6 (built-in 12B): one paragraph came back several replies apart,
    # each time after a different opening line.
    PARAGRAPH = ("私の手を握って、ずっと離さないで。あなたの手の温もりが伝わってくるのは、"
                 "私にとっても……とても嬉しいことだから。今夜は、何も考えなくていいわ。")

    def _chat_with_paragraph(self):
        return [{"role": "system", "content": "Instructions"},
                {"role": "assistant", "content": "ふふ、甘えたいなら、いいわよ。\n" + self.PARAGRAPH},
                {"role": "user", "content": "ありがとう。"},
                {"role": "assistant", "content": "どういたしまして。明日も早いの？"},
                {"role": "user", "content": "うん、六時起き。"},
                {"role": "assistant", "content": "それなら早く寝なさい。目覚ましは二つね。"},
                {"role": "user", "content": "もう少しだけ話そう。"}]

    def test_a_paragraph_from_an_older_reply_counts_as_a_repeat(self):
        history = self._chat_with_paragraph()
        again = "……ん、もう。そんなに……。\n" + self.PARAGRAPH.replace("……", "…") + "\nおやすみ。"
        self.assertTrue(chat._repeats_last_line(again, history))
        # A shared phrase is not a repeat.
        self.assertFalse(chat._repeats_last_line(
            "私の手を握って、少しだけ星の話をしましょうか。昨日の観測データ、面白かったのよ。", history))
        # Only her newest replies in the prompt are compared.
        with patch.object(chat, "_REPEAT_LOOKBACK", 2):
            self.assertFalse(chat._repeats_last_line(again, history))

    def test_older_paragraph_repeat_retries_with_the_note(self):
        prompt = self._chat_with_paragraph()
        fake = _LocalFake(plain_script=["ねえ……。\n" + self.PARAGRAPH, JA])
        self.assertEqual(chat._plain_reply(fake, prompt, "Test", raise_unusable=True), JA)
        self.assertTrue(fake.invoked[1][-1]["content"].endswith(chat._REPEAT_RETRY_NOTE))

    def test_a_second_repeat_is_kept_rather_than_failing(self):
        prompt = self._chat_with_paragraph()
        second = "うん……。\n" + self.PARAGRAPH
        fake = _LocalFake(plain_script=["ねえ……。\n" + self.PARAGRAPH, second])
        self.assertEqual(chat._plain_reply(fake, prompt, "Test", raise_unusable=True), second)
        self.assertEqual(len(fake.invoked), 2)

    def test_note_survives_a_refresh_and_keeps_the_history_owner(self):
        window = chat.context_window
        owner = window.HistoryDraft(8, [], summary=None)
        prompt = [{"role": "system", "content": "Instructions", "_window_owner": owner},
                  {"role": "assistant", "content": self.PREVIOUS},
                  {"role": "user", "content": "Tell me more."}]
        refreshed = [*prompt[:-1], {"role": "user", "content": "Tell me about your day."}]
        fake = _LocalFake(plain_script=[self.PREVIOUS, JA])
        refresh = Mock(side_effect=[None, refreshed, None])
        with patch.object(chat._llm_module, "context_limits", return_value=window.LOCAL_UNKNOWN_LIMITS), \
                patch.object(window, "encoding_for", return_value=None), \
                patch.object(store, "load_context_budget", return_value=0), \
                patch.object(chat.prompt_reuse, "needs_append_only", return_value=False):
            self.assertEqual(chat._plain_reply(fake, prompt, "Test", refresh=refresh), JA)
        self.assertEqual(fake.invoked[1][:-1], fake.invoked[0][:-1])
        self.assertEqual(fake.invoked[1][-1]["content"],
                         "Tell me about your day.\n\n" + chat._REPEAT_RETRY_NOTE)
        self.assertEqual(owner.last_history.messages, fake.invoked[1])
        self.assertEqual(owner.last_history.conversation_id, 8)
        self.assertEqual(refreshed[-1]["content"], "Tell me about your day.")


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

    def test_two_step_pack_propagates_an_expired_reply(self):
        job = chat.reply_jobs.Job(1, None, time.monotonic() - 1)
        with patch.object(chat, "_plain_reply", return_value=JA), chat.reply_jobs.work(job), \
                patch.object(chat, "_translate_reply_en") as translate, \
                self.assertRaises(chat.reply_jobs.Deadline):
            chat._two_step_pack(None, [], [], "Test")
        translate.assert_not_called()

    def test_the_english_repair_leaves_time_to_save_her_line(self):
        kept = AmadeusPack(assistant_reply_JPS=JA, assistant_reply_ENG=JA)
        for seconds, tried in ((100, 1), (chat.TRANSLATION_SAVE_S - 1, 0)):
            limits = []

            def repair(*_, **__):
                limits.append(chat.reply_jobs.remaining())
                raise TimeoutError()

            job = chat.reply_jobs.Job(1, None, time.monotonic() + seconds)
            with patch.object(chat.display_lang, "get", return_value="en"), chat.reply_jobs.work(job), \
                    patch.object(chat, "_repair_translation", side_effect=repair):
                pack = chat._ensure_english(kept, None)
            self.assertEqual((pack.assistant_reply_JPS, pack.assistant_reply_ENG), (JA, JA))
            self.assertEqual(len(limits), tried)
            self.assertTrue(all(left <= seconds - chat.TRANSLATION_SAVE_S for left in limits))

    def test_a_translation_that_takes_too_long_keeps_her_line(self):
        def slow(*_):
            limits.append(chat.reply_jobs.remaining())
            raise chat.reply_jobs.Deadline()

        for pack in (lambda: chat._two_step_pack(None, [], [], "Test"),
                     lambda: chat._plain_display_pack(JA, [])):
            limits = []
            job = chat.reply_jobs.Job(1, None, time.monotonic() + 100)
            deadline = job.deadline
            with patch.object(chat.display_lang, "get", return_value="en"), \
                    patch.object(chat, "_plain_reply", return_value=JA), chat.reply_jobs.work(job), \
                    patch.object(chat, "_translate_reply_en", side_effect=slow), \
                    patch.object(chat, "_translation_llm"):
                result = pack()
            self.assertEqual((result.assistant_reply_JPS, result.assistant_reply_ENG), (JA, JA))
            self.assertLessEqual(limits[0], 100 - chat.TRANSLATION_SAVE_S)
            self.assertEqual(job.deadline, deadline)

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

    def test_local_greeting_survives_a_translation_sdk_timeout(self):
        request = httpx.Request("POST", "https://model.example/v1/chat/completions")
        for seconds, calls in ((60, 2), (10, 1)):   # 10 s: only time left to save her line
            fake = _GreetFake([JA] + [openai.APITimeoutError(request=request)])
            job = chat.reply_jobs.Job(1, None, time.monotonic() + seconds)
            with patch.object(chat, "reply_timeout", return_value=600), chat.reply_jobs.work(job):
                pack = self.greet(fake)
            self.assertEqual((pack.assistant_reply_JPS, pack.assistant_reply_ENG), (JA, JA))
            self.assertEqual(fake.calls, calls)
            self.assertTrue(all(0 < timeout <= seconds for timeout in fake.timeouts))
            # Translating leaves time to save her line.
            self.assertTrue(all(t <= seconds - chat.TRANSLATION_SAVE_S for t in fake.timeouts[1:]))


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
