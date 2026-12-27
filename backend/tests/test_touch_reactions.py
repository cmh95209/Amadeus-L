"""Offline route and persistence coverage for both Live2D touch modes."""

import asyncio
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime
import json
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
import time
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

import httpx
import openai

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_greeting_regenerate import _Base, _FakeLLM  # noqa: E402


class TouchReactionTests(_Base):
    def setUp(self):
        super().setUp()
        self.touch = self.api.touch_reactions
        self.addCleanup(self.touch._generation.shutdown, wait=True, cancel_futures=True)
        recall = patch.object(self.chat.cross_tab, "prepare_search", return_value=None)
        self.local_recall = recall.start()
        self.addCleanup(recall.stop)
        # Her passing thought is one more call after the line (test_inner_thoughts.py).
        quiet = patch.object(self.chat.inner_thoughts, "is_on", return_value=False)
        quiet.start()
        self.addCleanup(quiet.stop)

    def burst(self, **changes):
        return {"spot": "head", "count": 4, "elapsed_ms": 620, "since_ms": 2100,
                "busy_taps": 3, "mode": "natural",
                "after_user_id": self.memory.latest_user_message_id(self.tab_a), **changes}

    def post(self, conv=None, **changes):
        conv = self.tab_a if conv is None else conv
        return self.api.application.test_client().post(f"/conversations/{conv}/touch", json=self.burst(**changes))

    def stream_event(self, frames):
        frame = next(frames)
        self.assertTrue(frame.startswith(b"data: "), frame)
        return json.loads(frame[6:])

    def live_history(self):
        return self.client.post("/getMemory", json={"conversation_id": self.tab_a}).json

    def cancel(self, job_id):
        return self.client.post(f"/conversations/{self.tab_a}/reply-jobs/{job_id}/cancel").json["state"]

    @contextmanager
    def local_model(self, *lines, language="en"):
        dispatch = Mock(side_effect=[line if isinstance(line, Exception) else SimpleNamespace(content=line)
                                     for line in lines])
        model = SimpleNamespace(
            invoke=dispatch, ainvoke=AsyncMock(side_effect=dispatch),
            bind_tools=Mock(side_effect=AssertionError("Local touch offered a reply form")),
        )
        translator = SimpleNamespace(invoke=Mock(return_value=SimpleNamespace(content="That tickles.")))
        translator.ainvoke = AsyncMock(side_effect=translator.invoke)
        with self.patched(model), patch.object(self.chat, "_is_local", return_value=True), \
                patch.object(self.chat.display_lang, "get", return_value=language), \
                patch.object(self.chat, "_translation_llm", return_value=translator) as translation:
            yield model, translator, translation

    def test_local_touch_reuses_typed_system_prefix_and_translates_in_the_job(self):
        spoken = "ちょっと、くすぐったいよ。"
        jobs = self.api.reply_jobs
        with self.local_model(spoken, spoken) as (model, translator, translation), \
                patch.object(self.touch, "TOUCH_TIMEOUT_S", 0), \
                patch.object(self.touch._generation, "submit") as submit, \
                patch.object(self.chat, "_web_off_honesty_net", side_effect=lambda pack: pack):
            context = self.memory.build_prompt_messages(conversation_id=self.tab_a)
            self.chat.getResponsePackedVoiceFirst(context)

            def translate(messages, *, timeout):
                self.assertGreater(jobs.remaining(), 90)
                self.assertGreater(timeout, 90)
                self.assertLessEqual(timeout, 600)
                self.assertIn(spoken, messages[0]["content"])
                return SimpleNamespace(content="That tickles.")

            translator.invoke.side_effect = translate
            with closing(self.post(stream=True, live_reply=True, spot="neck")) as response:
                frames = iter(response.response)
                self.assertEqual(self.stream_event(frames)["phase"], "accepted")
                events = [json.loads(frame[6:]) for frame in frames if frame.startswith(b"data: ")]
            self.assertIn("writing_english", [event.get("step") for event in events])
            self.assertEqual((events[-1]["phase"], events[-1]["response"]), ("reply", "That tickles."))
            submit.assert_not_called()
            translation.assert_called_once_with()
            model.bind_tools.assert_not_called()
            typed, touch = (call.args[0][0]["content"] for call in model.invoke.call_args_list)
            rules = self.chat._lang_rules(self.chat._PLAIN_RULES_JA)["content"]
            self.assertIn(rules, typed)
            self.assertIn(rules, touch)
            self.assertEqual(typed.partition(rules)[:2], touch.partition(rules)[:2])
            self.assertNotIn("assistant_reply_JPS", touch)

    def test_local_touch_skips_translation_for_japanese(self):
        spoken = "ちょっと、くすぐったいよ。"
        with self.local_model(spoken, language="ja") as (model, _, translation):
            response = self.post(spot="neck")
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["response"], spoken)
        model.invoke.assert_called_once()
        translation.assert_not_called()

    def test_local_touch_retries_unusable_line_then_records_failure(self):
        original = self.rows()
        with self.local_model("", "") as (model, _, translation):
            with closing(self.post(spot="neck", stream=True, live_reply=True)) as response:
                events = [json.loads(line[6:]) for line in response.get_data().splitlines()
                          if line.startswith(b"data: ")]
        self.assertEqual(events[-1]["status_code"], 502)
        self.assertIn("asking_again", [event.get("step") for event in events])
        self.assertEqual(model.invoke.call_count, 2)
        translation.assert_not_called()
        self.assertEqual(self.rows(), original)
        outcome, = self.live_history()["touch_outcomes"]
        self.assertEqual(outcome["outcome"], "failed")

    def test_local_touch_sdk_timeout_reports_504_without_retry(self):
        request = httpx.Request("POST", "https://model.example/v1/chat/completions")
        for timeout in (openai.APITimeoutError(request=request), httpx.ReadTimeout("model timed out")):
            with self.subTest(timeout=type(timeout).__name__), self.local_model(timeout) as (model, _, translation):
                response = self.post(spot="neck")
                self.assertEqual(response.status_code, 504, response.json)
                self.assertEqual(response.json["message"], "Touch reaction timed out")
                model.ainvoke.assert_awaited_once()
                translation.assert_not_called()

    def test_local_cancel_closes_the_model_request_and_unblocks_joined_and_queued_taps(self):
        planning, planned, invoked, closed = Event(), Event(), Event(), Event()
        plan_history = self.chat.context_window.plan_history
        original = self.rows()
        spoken = "ちょっと、くすぐったいよ。"
        second_spoken = "はい、聞いてるわ。"

        def plan(*args, **kwargs):
            if not planning.is_set():
                planning.set()
                self.assertTrue(planned.wait(5))
            return plan_history(*args, **kwargs)

        async def invoke(messages, *, timeout):
            if invoked.is_set():
                self.assertTrue(closed.is_set(), "The queue advanced before the cancelled HTTP call closed")
                return SimpleNamespace(content=second_spoken)
            self.assertTrue(90 < timeout <= 600)
            invoked.set()
            try:
                await asyncio.sleep(5)
                return SimpleNamespace(content=spoken)
            finally:
                closed.set()

        with self.local_model(language="ja") as (model, _, _), \
                patch.object(self.chat.context_window, "plan_history", side_effect=plan), \
                closing(self.post(stream=True, live_reply=True, spot="neck")) as first:
            model.ainvoke.side_effect = invoke
            first_frames = iter(first.response)
            job = self.stream_event(first_frames)["job_id"]
            self.assertTrue(planning.wait(3))
            try:
                with closing(self.post(stream=True, live_reply=True, spot="belly")) as joined:
                    joined_frames = iter(joined.response)
                    accepted = self.stream_event(joined_frames)
                    self.assertTrue(accepted["joined"])
                    self.assertEqual(accepted["job_id"], job)
                    planned.set()
                    self.assertTrue(invoked.wait(3))
                    with closing(self.post(stream=True, live_reply=True, spot="neck")) as queued:
                        queued_frames = iter(queued.response)
                        self.assertFalse(self.stream_event(queued_frames)["joined"])
                        self.assertEqual(self.cancel(job), "cancelled")
                        self.assertTrue(closed.wait(2))
                        self.assertTrue(any(b'"phase": "cancelled"' in frame for frame in first_frames))
                        self.assertTrue(any(b'"phase": "cancelled"' in frame for frame in joined_frames))
                        self.assertTrue(any(b'"phase": "reply"' in frame for frame in queued_frames))
            finally:
                planned.set()
        self.assertEqual(len(self.rows()), len(original) + 2)
        history = self.live_history()
        self.assertEqual(history["messages"][-1]["japanese"], second_spoken)
        self.assertEqual(history["touch_outcomes"][0]["outcome"], "cancelled")

    def test_local_touch_translation_timeout_persists_and_can_translate_again(self):
        spoken = "ちょっと、くすぐったいよ。"
        jobs = self.api.reply_jobs

        async def timeout(messages, **options):
            jobs.active_job().deadline = time.monotonic() - 1
            raise httpx.ReadTimeout("translation timed out")

        with self.local_model(spoken) as (model, translator, _):
            translator.ainvoke.side_effect = timeout
            response = self.post(spot="neck")
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json["japanese"], spoken)
            self.assertTrue(response.json["speech_id"])
            self.assertTrue(response.json["translation_failed"])
            history = self.live_history()
            self.assertEqual(history["touch_outcomes"], [])
            self.assertTrue(history["messages"][-1]["translation_failed"])
            assistant_id = response.json["response_id"]
            fixed = self.client.post(f"/messages/{assistant_id}/translate")
            self.assertEqual(fixed.json["response"], "That tickles.")
            row = self.live_history()["messages"][-1]
            self.assertNotIn("translation_failed", row)
            self.assertEqual(row["japanese"], spoken)
            model.ainvoke.assert_awaited_once()

    def test_local_touch_cancellation_between_japanese_and_translation(self):
        original = self.rows()
        jobs = self.api.reply_jobs
        write = self.chat._plain_reply

        def write_then_cancel(*args, **kwargs):
            line = write(*args, **kwargs)
            self.assertEqual(jobs.cancel(self.tab_a, jobs.active_job().id), "cancelled")
            return line

        with self.local_model("ちょっと、くすぐったいよ。") as (_, _, translation), \
                patch.object(self.chat, "_plain_reply", side_effect=write_then_cancel), \
                closing(self.post(stream=True, live_reply=True, spot="neck")) as response:
            self.assertIn(b'"phase": "cancelled"', response.get_data())
        translation.assert_not_called()
        self.assertEqual(self.rows(), original)

    def test_local_touch_asks_for_loop_rescue(self):
        write = self.chat._plain_reply
        with self.local_model("ちょっと、くすぐったいよ。"), \
                patch.object(self.chat, "_plain_reply", side_effect=write) as plain:
            response = self.post(spot="neck")
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(plain.call_args.kwargs["loop_rescue"])
        self.assertTrue(plain.call_args.kwargs["raise_unusable"])

    def test_retry_uses_recorded_mode_and_clears_the_outcome(self):
        with self.local_model("", ""):
            self.assertEqual(self.post().status_code, 502)
        outcome, = self.live_history()["touch_outcomes"]
        self.touch.save_mode("pre-recorded")
        url = f"/conversations/{self.tab_a}/touch-outcomes/{outcome['id']}"
        with patch.object(self.chat, "generate_touch_pack") as generate:
            body = self.client.post(url).get_data()
        generate.assert_not_called()
        self.assertIn(b'"phase": "reply"', body)
        self.assertIn(b'"audio_url": "/reaction_audio/', body)
        self.assertEqual(self.live_history()["touch_outcomes"], [])
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_cancel_queued_touch_and_retry_the_saved_gesture(self):
        dispatched, release = Event(), Event()
        original_rows = self.rows()
        pack = self.chat.AmadeusPack(assistant_reply_JPS="ちょっとね。", assistant_reply_ENG="Hey now.")
        prompts = []

        def generate(_conv, read_event, _deadline, _retries):
            revision, event = read_event()
            self.assertIsNone(read_event(revision))
            prompts.append(event)
            if not dispatched.is_set():
                dispatched.set()
                self.assertTrue(release.wait(5))
            return pack, event

        with (
            patch.object(self.chat, "generate_touch_pack", side_effect=generate),
            patch("builtins.print") as printed,
            closing(self.post(stream=True, live_reply=True, spot="neck")) as first,
        ):
            try:
                self.assertTrue(dispatched.wait(3))
                with closing(self.post(stream=True, live_reply=True, spot="belly", interrupted=True)) as queued:
                    frames = iter(queued.response)
                    accepted = self.stream_event(frames)
                    self.assertFalse(accepted["joined"])
                    self.assertEqual(self.stream_event(frames)["step"], "queued")
                    self.assertEqual(self.cancel(accepted["job_id"]), "cancelled")
                    self.assertEqual(self.stream_event(frames)["phase"], "cancelled")
                    self.assertEqual(len(prompts), 1)
                    self.assertEqual(self.rows(), original_rows)
                    marker, = self.live_history()["touch_outcomes"]
                    self.assertEqual((marker["id"], marker["outcome"]), (accepted["job_id"], "cancelled"))
                    self.assertEqual(marker["detail"][0]["spot"], "belly")
                    history = self.memory.build_prompt_messages(conversation_id=self.tab_a)
                    self.assertNotIn("belly", str(history))
                release.set()
                self.assertIn(b'"phase": "reply"', first.get_data())
                retry = self.client.post(f"/conversations/{self.tab_a}/touch-outcomes/{marker['id']}")
                self.assertIn(b'"phase": "reply"', retry.get_data())
                self.assertEqual(self.live_history()["touch_outcomes"], [])
                self.assertEqual(len(prompts), 2)
                self.assertIn("rubbed your belly", prompts[-1])
            finally:
                release.set()

        lines = [str(call.args[0]) for call in printed.call_args_list
                 if call.args and str(call.args[0]).startswith("[Touch]")]
        received = next(line for line in lines if "spot=belly" in line)
        group = received.split()[1]
        self.assertIn("joined=False queued=True interrupted=True", received)
        self.assertTrue(any(f"{group} queue wait ended wait_s=" in line for line in lines))
        self.assertIn(f"[Touch] {group} cancelled", lines)
        self.assertTrue(any("saved duration_s=" in line for line in lines))
        self.assertNotIn(pack.assistant_reply_ENG, "\n".join(lines))

    def touch_jobs(self):
        return self.client.get(f"/conversations/{self.tab_a}/touch-jobs").json["jobs"]

    def failed_touch(self, spot="neck"):
        with patch.object(self.chat, "generate_touch_pack", side_effect=RuntimeError("model down")):
            self.post(stream=True, live_reply=True, spot=spot).get_data()
        marker, = self.live_history()["touch_outcomes"]
        self.assertEqual(marker["outcome"], "failed")
        return marker

    def test_running_touches_are_listed_for_a_reloaded_page(self):
        dispatched, release = Event(), Event()
        pack = self.chat.AmadeusPack(assistant_reply_JPS="ちょっとね。", assistant_reply_ENG="Hey now.")

        def generate(_conv, read_event, _deadline, _retries):
            revision, event = read_event()
            self.assertIsNone(read_event(revision))
            if not dispatched.is_set():
                dispatched.set()
                self.assertTrue(release.wait(5))
            return pack, event

        with patch.object(self.chat, "generate_touch_pack", side_effect=generate):
            try:
                with closing(self.post(stream=True, live_reply=True, spot="neck")) as first:
                    frames = iter(first.response)
                    accepted = self.stream_event(frames)
                    # Alone in the queue: straight to "thinking", never "queued".
                    self.assertEqual(self.stream_event(frames)["step"], "thinking")
                    self.assertTrue(dispatched.wait(3))
                    with closing(self.post(stream=True, live_reply=True, spot="belly")) as second:
                        second_frames = iter(second.response)
                        queued = self.stream_event(second_frames)
                        self.assertEqual(self.stream_event(second_frames)["step"], "queued")
                        jobs = self.touch_jobs()
                        self.assertEqual([(j["job_id"], j["step"], j["detail"][0]["spot"], j["retry_id"])
                                          for j in jobs],
                                         [(accepted["job_id"], "thinking", "neck", None),
                                          (queued["job_id"], "queued", "belly", None)])
                        release.set()
                        self.assertIn(b'"phase": "reply"', second.get_data())
                    # Its request must be over before the test's database goes.
                    self.assertTrue(any(b'"phase": "reply"' in frame for frame in frames))
            finally:
                release.set()
        self.assertEqual(self.touch_jobs(), [])

    def test_touch_jobs_needs_an_existing_chat(self):
        self.assertEqual(self.client.get("/conversations/999999/touch-jobs").status_code, 404)

    def test_delete_during_a_retry_cancels_the_retry_then_removes_the_bubble(self):
        marker = self.failed_touch()
        before = self.rows()
        dispatched, release, returned = Event(), Event(), Event()
        pack = self.chat.AmadeusPack(assistant_reply_JPS="ちょっとね。", assistant_reply_ENG="Hey now.")

        def generate(*_args):
            dispatched.set()
            if release.wait(10):
                returned.set()
            return pack, "event"

        url = f"/conversations/{self.tab_a}/touch-outcomes/{marker['id']}"
        with patch.object(self.touch, "_generate", side_effect=generate):
            try:
                with closing(self.client.post(url)) as retry:
                    frames = iter(retry.response)
                    self.assertEqual(self.stream_event(frames)["phase"], "accepted")
                    self.assertTrue(dispatched.wait(3))
                    self.assertEqual(self.touch_jobs()[0]["retry_id"], marker["id"])
                    self.assertEqual(self.client.delete(url).status_code, 200)
                    # Let the cancelled call return a real late answer.
                    release.set()
                    events = [self.stream_event(frames) for _ in range(2)]
                    self.assertIn("cancelled", [e["phase"] for e in events])
            finally:
                release.set()
            self.touch._generation.shutdown(wait=True)
        self.assertTrue(returned.is_set(), "the generator timed out before deletion")
        self.assertEqual(self.rows(), before)
        self.assertEqual(self.live_history()["touch_outcomes"], [])
        self.assertEqual(self.touch_jobs(), [])

    def test_outcome_keeps_the_place_where_the_touch_happened(self):
        anchor = self.memory.latest_message_id(self.tab_a)
        marker = self.failed_touch()
        self.assertEqual(marker["anchor_id"], anchor)
        self.memory.append_message("user", "Later message", conversation_id=self.tab_a)
        with patch.object(self.chat, "generate_touch_pack", side_effect=RuntimeError("still down")):
            self.client.post(f"/conversations/{self.tab_a}/touch-outcomes/{marker['id']}").get_data()
        again, = self.live_history()["touch_outcomes"]
        self.assertEqual((again["id"], again["anchor_id"]), (marker["id"], anchor))
        self.assertIsNotNone(marker["touched_at"])
        self.assertEqual(again["touched_at"], marker["touched_at"])

    def test_a_timed_out_touch_frees_the_queue_at_once(self):
        hung, release = Event(), Event()
        self.addCleanup(release.set)
        pack = self.chat.AmadeusPack(assistant_reply_JPS="ちょっとね。", assistant_reply_ENG="Hey now.")
        calls = []

        def generate(_conv, read_event, _deadline, _retries):
            revision, event = read_event()
            read_event(revision)
            calls.append(1)
            if len(calls) == 1:
                hung.set()
                release.wait(10)
            return pack, event

        with patch.object(self.chat, "generate_touch_pack", side_effect=generate), \
                patch.object(self.touch, "TOUCH_TIMEOUT_S", 0.3):
            with closing(self.post(stream=True, live_reply=True, spot="neck")) as first:
                self.assertTrue(hung.wait(3))
                with closing(self.post(stream=True, live_reply=True, spot="belly")) as second:
                    self.assertIn(b"Touch reaction timed out", first.get_data())
                    started = time.monotonic()
                    self.assertIn(b'"phase": "reply"', second.get_data())
                    # The hung call is still running: the queue did not wait for it.
                    self.assertFalse(release.is_set())
                    self.assertLess(time.monotonic() - started, 3)
            release.set()

    def test_disconnected_touch_finishes_and_logs_the_disconnect(self):
        dispatched, release = Event(), Event()
        pack = self.chat.AmadeusPack(assistant_reply_JPS="ちょっとね。", assistant_reply_ENG="Hey now.")

        def generate(*_args):
            dispatched.set()
            self.assertTrue(release.wait(5))
            return pack, "event"

        finished = Event()
        terminal = self.api._touch_terminal_event

        def track_finish(*args, **kwargs):
            try:
                return terminal(*args, **kwargs)
            finally:
                finished.set()

        with (
            patch.object(self.touch, "_generate", side_effect=generate),
            patch.object(self.api, "_touch_terminal_event", side_effect=track_finish),
            patch("builtins.print") as printed,
        ):
            try:
                with closing(self.post(stream=True, live_reply=True)) as response:
                    self.assertEqual(self.stream_event(iter(response.response))["phase"], "accepted")
                    self.assertTrue(dispatched.wait(3))
            finally:
                release.set()
                self.assertTrue(finished.wait(3))
            lines = [str(call.args[0]) for call in printed.call_args_list if call.args]
            self.assertTrue(any("client disconnected" in line and line.startswith("[Touch] #") for line in lines))

    def test_natural_interruption_uses_only_a_literal_true_and_preserves_the_legacy_event(self):
        line = "This touch interrupted you while you were still speaking."
        with patch.object(self.touch, "datetime") as clock:
            clock.now.return_value.astimezone.return_value = datetime(2026, 11, 30, 13, 15)

            def event(**changes):
                request = self.touch.validate_burst(self.burst(**changes))
                return self.touch._event(request.bursts, request.busy_taps, request.interrupted)

            legacy = ("[Touch event - The user patted your head (4 taps over 620 ms). "
                      "Time since previous touch on this spot: 2.1 seconds.\n"
                      "Earlier interruption: 3 taps while you were speaking. "
                      "Those were separate from the current burst, and their pace is unknown.\n"
                      "Local time: 13:15.]")
            self.assertEqual(event(), legacy)
            self.assertEqual(event(interrupted=True), legacy.replace("Local time:", f"{line}\nLocal time:"))
            for value in (False, None, 1, "true", [], {}):
                with self.subTest(value=value):
                    self.assertEqual(event(interrupted=value), legacy)

    def test_stream_accepts_the_resolved_detail_while_the_model_reply_is_pending(self):
        release = Event()
        fake = _FakeLLM(eng="Hey, careful.", jps="ちょっと、気をつけて。")
        invoke = fake.invoke

        def wait_for_acceptance(messages):
            self.assertTrue(release.wait(5))
            return invoke(messages)

        fake.invoke = Mock(side_effect=wait_for_acceptance)
        detail = [{"spot": "chest", "count": 2, "hold_ms": None},
                  {"spot": "lips", "count": 1, "hold_ms": None}]
        bursts = [
            {"spot": "left_breast", "count": 2, "elapsed_ms": 200},
            {"spot": "lips", "count": 1, "elapsed_ms": 0, "hold_ms": 650},
        ]
        before = self.rows()
        with self.patched(fake), patch.object(self.touch.stats, "load_stat", return_value=109):
            try:
                with closing(self.post(stream=True, bursts=bursts)) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.mimetype, "text/event-stream")
                    frames = iter(response.response)
                    self.assertEqual(self.stream_event(frames),
                                     {"phase": "accepted", "touch_detail": detail, "joined": False})
                    self.assertEqual(self.rows(), before)
                    release.set()
                    reply = self.stream_event(frames)
                    self.assertIsNone(next(frames, None))
            finally:
                release.set()
        self.assertEqual(reply["phase"], "reply")
        self.assertEqual(reply["status"], "ok")
        self.assertEqual(reply["touch_detail"], detail)
        self.assertIn("speech_id", reply)
        self.assertEqual(self.memory.load_memory_raw(self.tab_a)[-2]["id"], reply["event_id"])
        fake.invoke.assert_called_once()

    def test_stream_distinguishes_joined_and_queued_groups(self):
        planning = Event()
        allow_dispatch = Event()
        dispatched = Event()
        release = Event()
        pack = self.chat.AmadeusPack(assistant_reply_JPS="ちょっとね。", assistant_reply_ENG="Hey now.")
        prompts = []

        def generate(_conversation_id, read_event, _deadline, _retries):
            if not planning.is_set():
                planning.set()
                self.assertTrue(allow_dispatch.wait(5))
                revision, event = read_event()
                prompts.append(event)
                self.assertIsNone(read_event(revision))
                dispatched.set()
                self.assertTrue(release.wait(5))
            else:
                revision, event = read_event()
                prompts.append(event)
                self.assertIsNone(read_event(revision))
            return pack, "event"

        with patch.object(self.chat, "generate_touch_pack", side_effect=generate) as call:
            try:
                with closing(self.post(stream=True, spot="chest")) as first:
                    first_frames = iter(first.response)
                    self.assertFalse(self.stream_event(first_frames)["joined"])
                    self.assertTrue(planning.wait(5))
                    with closing(self.post(stream=True, spot="neck", interrupted=True)) as second:
                        second_frames = iter(second.response)
                        self.assertEqual(self.stream_event(second_frames), {
                            "phase": "accepted", "joined": True,
                            "touch_detail": [{"spot": "neck", "count": 4, "hold_ms": None}],
                        })
                        allow_dispatch.set()
                        self.assertTrue(dispatched.wait(5))
                        with closing(self.post(stream=True, spot="belly")) as third:
                            third_frames = iter(third.response)
                            self.assertFalse(self.stream_event(third_frames)["joined"])
                            call.assert_called_once()
                            release.set()
                            original = self.stream_event(first_frames)
                            joined = self.stream_event(second_frames)
                            queued = self.stream_event(third_frames)
            finally:
                allow_dispatch.set()
                release.set()
        self.assertEqual(original["response_id"], joined["response_id"])
        self.assertEqual(original["touch_detail"], joined["touch_detail"])
        self.assertIn("speech_id", original)
        self.assertNotIn("speech_id", joined)
        self.assertGreater(queued["response_id"], original["response_id"])
        self.assertEqual(call.call_count, 2)
        line = "This touch interrupted you while you were still speaking."
        self.assertEqual(prompts[0].count(line), 1)
        self.assertNotIn(line, prompts[1])

    def test_stream_superseded_by_a_newer_user_message(self):
        fake = _FakeLLM(eng="Hey, careful.", jps="ちょっと、気をつけて。",
                        before=lambda: self.memory.append_message("user", "New turn",
                                                                  conversation_id=self.tab_a))
        with self.patched(fake), closing(self.post(stream=True, spot="neck")) as response:
            frames = iter(response.response)
            self.assertEqual(self.stream_event(frames)["phase"], "accepted")
            self.assertEqual(self.stream_event(frames),
                             {"phase": "superseded", "superseded": True, "status_code": 409})
        self.assertFalse(any(row.get("is_touch") for row in self.memory.load_memory_raw(self.tab_a)))

    def test_stream_errors_report_the_json_status_without_saving(self):
        before = self.rows()
        for error, status_code, message in [
            (ValueError(), 502, "Touch reaction failed"),
            (TimeoutError(), 504, "Touch reaction timed out"),
        ]:
            with (
                self.subTest(status_code=status_code),
                patch.object(self.touch, "_generate", side_effect=error),
                patch("builtins.print") as printed,
            ):
                with closing(self.post(stream=True)) as response:
                    frames = iter(response.response)
                    self.assertEqual(self.stream_event(frames)["phase"], "accepted")
                    self.assertEqual(self.stream_event(frames),
                                     {"phase": "error", "status_code": status_code, "message": message})
                label = "timed out" if status_code == 504 else "failed error_type=ValueError"
                self.assertTrue(any(call.args and str(call.args[0]).endswith(label)
                                    and str(call.args[0]).startswith("[Touch] #")
                                    for call in printed.call_args_list))
        self.assertEqual(self.rows(), before)
        with closing(self.post(stream=True, count=0)) as response:
            self.assertEqual(self.stream_event(iter(response.response)),
                             {"phase": "error", "status_code": 400, "message": "Invalid touch burst"})

    def test_touch_stream_requires_natural_mode_and_explicit_opt_in(self):
        fake = _FakeLLM(eng="Hey, careful.", jps="ちょっと、気をつけて。")
        with self.patched(fake):
            response = self.post(spot="neck")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(set(response.json), {
            "status", "response", "japanese", "audio_url", "speech_id", "event_id",
            "response_id", "conversation_id", "touch_detail",
        })
        self.touch.save_mode("pre-recorded")
        with closing(self.post(stream=True)) as response:
            self.assertEqual(self.stream_event(iter(response.response)), {
                "phase": "superseded", "status_code": 409, "superseded": True, "mode": "pre-recorded",
            })
        recorded = self.post(mode="pre-recorded", stream=True)
        self.assertEqual(recorded.status_code, 200)
        self.assertEqual(recorded.mimetype, "application/json")
        self.assertIn("/reaction_audio/", recorded.json["audio_url"])
        self.assertNotIn("speech_id", recorded.json)

    def test_natural_one_call_in_en_ja_zh(self):
        spoken = "ちょっと、くすぐったいよ。"
        for code, translated in (("en", "That tickles."), ("ja", spoken), ("zh", "有点痒呢。")):
            with self.subTest(language=code):
                fake = _FakeLLM(eng=translated, jps=spoken)
                fake.invoke = Mock(wraps=fake.invoke)
                recall = {"role": "system", "content": "A remembered preference."}
                with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value=code), \
                        patch.object(self.chat.cm_bridge, "fetch_memory_block", return_value=recall) as lookup:
                    response = self.post()
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json["response"], translated)
                self.assertEqual(response.json["japanese"], spoken)
                self.assertIn("speech_id", response.json)
                fake.invoke.assert_called_once()
                lookup.assert_called_once()
                self.assertEqual(lookup.call_args.args, (self.tab_a,))
                self.assertEqual(lookup.call_args.kwargs["max_chars"], 3600)
                self.assertTrue(lookup.call_args.kwargs["visible_message_ids"])
                prompt = self.prompt_text(fake)
                for fact in ("ALPHA-USER-LINE", "patted your head (4 taps over 620 ms).",
                             "\nEarlier interruption: 3 taps while you were speaking.",
                             "Those were separate from the current burst, and their pace is unknown.",
                             "2.1 seconds", "A remembered preference."):
                    self.assertIn(fact, prompt)

    def test_cloud_touch_reminder_ends_the_prompt_for_other_readers_only(self):
        # Translation-language fix (2026-12-05): the reminder sits INSIDE the
        # text already at the end - never an extra message.
        spoken = "ちょっと、くすぐったいよ。"
        for code, translated in (("en", "That tickles."), ("ja", spoken), ("zh", "有点痒呢。"),
                                 ("ms", "Gelilah.")):
            with self.subTest(language=code):
                fake = _FakeLLM(eng=translated, jps=spoken)
                # Cloud providers always use prompt order B (the RIGHT NOW note last).
                with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value=code), \
                        patch.object(self.chat, "_right_now_note", return_value=True):
                    response = self.post()
                    tail = self.chat.reply_lang.tail_line()
                self.assertEqual(response.status_code, 200, response.json)
                prompt = self.prompt_text(fake)
                if code in ("en", "ja"):
                    self.assertEqual(tail, "")
                    self.assertNotIn("Write assistant_reply_ENG in", prompt)
                else:
                    self.assertIn(tail, str(fake.messages[-1]["content"]))
                    self.assertEqual(prompt.count(tail), 1)
                    users = [m for m in fake.messages if m.get("role") == "user"]
                    self.assertNotIn(tail, str(users[0]["content"]))

    def test_wrong_language_translation_is_repaired_like_replies(self):
        # Tester 2026-12-04 (Vertex, Chinese): the model wrote the translation
        # line in English; replies were repaired, every touch failed.
        spoken = "ちょっと、くすぐったいよ。"
        for repaired, ok in (("有点痒呢。", True), ("That tickles.", False)):
            with self.subTest(repaired=repaired):
                fake = _FakeLLM(eng="That tickles.", jps=spoken)
                touch_call = fake.invoke
                calls = []

                def invoke(messages, _touch=touch_call, _out=repaired):
                    calls.append(messages)
                    if len(calls) == 1:
                        return _touch(messages)
                    return SimpleNamespace(content=_out)

                fake.invoke = invoke
                with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value="zh"):
                    response = self.post()
                self.assertEqual(len(calls), 2)
                self.assertIn(spoken, calls[1][-1]["content"])
                if ok:
                    self.assertEqual(response.status_code, 200, response.json)
                    self.assertEqual(response.json["response"], repaired)
                    self.assertEqual(response.json["japanese"], spoken)
                else:
                    self.assertNotEqual(response.status_code, 200)

    def test_chest_prompt_keeps_chat_voice_and_describes_the_tap(self):
        fake = _FakeLLM(eng="Hey. Hands off.", jps="ちょっと。そこはやめて。")
        persona = [{"role": "system", "content": "Saved personality."}]
        with patch.object(self.chat, "get_llm", return_value=fake), \
                patch.object(self.chat.display_lang, "get", return_value="en"), \
                patch.object(self.chat.stats, "load_stat", return_value=62), \
                patch.object(self.chat.feelings, "feelings_line", return_value="Measured feeling."), \
                patch.object(self.chat.concerns, "prompt_line", return_value="Current concern."), \
                patch.object(self.memory, "load_default_personality_messages", return_value=persona), \
                patch.object(self.memory, "load_username", return_value="Alex"), \
                patch.object(self.memory, "load_username_reading", return_value="アレックス"), \
                patch.object(self.memory, "load_address", return_value="kun"):
            response = self.post(spot="chest", count=1, elapsed_ms=0, busy_taps=0)
        self.assertEqual(response.status_code, 200, response.json)
        event = fake.messages[-1]["content"]
        self.assertRegex(event, r"^\[Touch event - The user touched your chest\. "
                                r"Time since previous touch on this spot: 2\.1 seconds\.\n"
                                r"Local time: \d{2}:\d{2}\.\]$")
        prompt = self.prompt_text(fake)
        for fact in ("Saved personality.", "VOICE / 声", "Current closeness tier: Familiar",
                     "trust 62 out of 100", "ADDRESSING THE USER: always call them アレックスくん",
                     "Measured feeling.", "Current concern."):
            self.assertIn(fact, prompt)

    def test_touch_waits_for_the_normal_sidecar_lookup(self):
        fake = _FakeLLM(eng="That tickles.", jps="くすぐったいよ。")
        fake.invoke = Mock(wraps=fake.invoke)
        late_context = "Memory that arrived too late."

        def slow_sidecar(conversation_id, **kwargs):
            self.assertEqual(conversation_id, self.tab_a)
            time.sleep(0.4)
            return {"role": "system", "content": late_context}

        with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value="en"), \
                patch.object(self.chat.cm_bridge, "fetch_memory_block", side_effect=slow_sidecar) as lookup:
            response = self.post()
        lookup.assert_called_once()
        self.assertEqual(lookup.call_args.args, (self.tab_a,))
        self.assertEqual(lookup.call_args.kwargs["max_chars"], 3600)
        self.assertTrue(lookup.call_args.kwargs["visible_message_ids"])
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["response"], "That tickles.")
        fake.invoke.assert_called_once()
        self.assertIn(late_context, self.prompt_text(fake))

    def test_touch_uses_chat_history_budget_and_cross_tab_context(self):
        older_line = "Details " * 85 + "END-OF-LONG-HISTORY-LINE"
        self.memory.append_message("user", older_line, conversation_id=self.tab_a)
        for i in range(5):
            self.memory.append_message("user", f"More context {i}", conversation_id=self.tab_a)
            self.memory.append_message("assistant", f"I remember {i}", conversation_id=self.tab_a)
        fake = _FakeLLM(eng="What is it?", jps="どうしたの？")
        catch_up = {"role": "system", "content": "An update from another tab."}
        planner = self.chat.context_window
        with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value="en"), \
                patch.object(self.chat.cross_tab, "catch_up_block", return_value=catch_up) as catch_up_call, \
                patch.object(planner, "plan_history", wraps=planner.plan_history) as plan:
            response = self.post(spot="neck")
        self.assertEqual(response.status_code, 200, response.json)
        catch_up_call.assert_called_once_with(self.tab_a)
        self.assertIn("An update from another tab.", self.prompt_text(fake))
        self.assertIn(older_line, self.prompt_text(fake))
        self.assertIsInstance(plan.call_args.args[1], planner.HistoryDraft)
        self.assertEqual(self.local_recall.call_args.args[1], self.tab_a)
        self.assertIsNone(self.local_recall.call_args.kwargs["answering_id"])

    def test_second_spot_merges_during_planning_and_awards_head_trust_once(self):
        planned = Event()
        joined = Event()
        release = Event()
        planner = self.chat.context_window
        plan_history = planner.plan_history
        fake = _FakeLLM(eng="Hey, careful.", jps="ちょっと、気をつけて。")
        fake.invoke = Mock(wraps=fake.invoke)
        stats = self.touch.stats
        stats.set_stat("trust", 10)

        def pause_first_plan(*args, **kwargs):
            plan = plan_history(*args, **kwargs)
            if not planned.is_set():
                planned.set()
                release.wait(5)
            return plan

        with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value="en"), \
                patch.object(planner, "plan_history", side_effect=pause_first_plan), \
                ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.post, spot="chest", interrupted=True)
            try:
                self.assertTrue(planned.wait(3))
                pending = self.touch._queues[self.tab_a][0]
                wait_for_result = pending.result.result

                def wait_for_merged_reply():
                    joined.set()
                    return wait_for_result()

                with patch.object(pending.result, "result", side_effect=wait_for_merged_reply):
                    second = pool.submit(self.post, spot="head")
                    self.assertTrue(joined.wait(3))
                    release.set()
                    result = second.result(timeout=5)
            finally:
                release.set()
            original = first.result(timeout=5)
        self.assertEqual((original.status_code, result.status_code), (200, 200))
        self.assertEqual(original.json["response_id"], result.json["response_id"])
        self.assertEqual(original.json["event_id"], result.json["event_id"])
        self.assertEqual(original.json["touch_detail"], result.json["touch_detail"])
        self.assertEqual(original.json["touch_detail"], [
            {"spot": "chest", "count": 4, "hold_ms": None},
            {"spot": "head", "count": 4, "hold_ms": None},
        ])
        visible = self.memory.load_memory_raw(self.tab_a)
        self.assertEqual(visible[-2]["id"], original.json["event_id"])
        self.assertEqual(visible[-2]["touch_detail"], original.json["touch_detail"])
        self.assertIn("speech_id", original.json)
        self.assertNotIn("speech_id", result.json)
        fake.invoke.assert_called_once()
        self.assertEqual(self.prompt_text(fake).count("This touch interrupted you while you were still speaking."), 1)
        self.assertIn("touched your chest", self.prompt_text(fake))
        self.assertIn("patted your head", self.prompt_text(fake))
        self.assertAlmostEqual(stats.load_stat("trust"), 10.025)

    def test_second_spot_queues_after_model_dispatch(self):
        invoked = Event()
        waiting = Event()
        release = Event()
        fake = _FakeLLM(eng="What is it?", jps="どうしたの？")
        invoke = fake.invoke
        create_pending = self.touch._PendingReaction

        def pause_first_call(messages):
            if not invoked.is_set():
                invoked.set()
                release.wait(5)
            return invoke(messages)

        def track_queue(*args, **kwargs):
            pending = create_pending(*args, **kwargs)
            wait_until_ready = pending.ready.wait

            def mark_waiting():
                if not pending.ready.is_set():
                    waiting.set()
                return wait_until_ready()

            pending.ready.wait = mark_waiting
            return pending

        fake.invoke = Mock(side_effect=pause_first_call)
        with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value="en"), \
                patch.object(self.touch, "_PendingReaction", side_effect=track_queue), \
                ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.post, spot="neck")
            try:
                self.assertTrue(invoked.wait(3))
                second = pool.submit(self.post, spot="belly")
                self.assertTrue(waiting.wait(3))
                fake.invoke.assert_called_once()
            finally:
                release.set()
            original, following = first.result(timeout=5), second.result(timeout=5)
        self.assertEqual((original.status_code, following.status_code), (200, 200))
        self.assertLess(original.json["response_id"], following.json["response_id"])
        self.assertIn("speech_id", following.json)
        first_call, second_call = fake.invoke.call_args_list
        self.assertIn("tickled your neck", first_call.args[0][-1]["content"])
        self.assertIn("rubbed your belly", second_call.args[0][-1]["content"])
        self.assertIn({"role": "user", "content": "[Touch event - the user tickled your neck (4 times).]"},
                      second_call.args[0][:-1])
        self.assertNotIn("Time since previous touch", str(second_call.args[0][:-1]))

    def test_burst_validation_rejects_bad_inputs_before_generation(self):
        invalid = (
            {"spot": "finger"}, {"spot": []}, {"count": True}, {"count": 33},
            {"elapsed_ms": 1501}, {"count": 1}, {"since_ms": -1},
            {"busy_taps": 65}, {"after_user_id": None},
            {"bursts": []}, {"bursts": [{}] * (self.touch.MAX_BURSTS_PER_REACTION + 1)},
            {"chest_burst": {"spot": "chest", "count": 1, "elapsed_ms": 0}},
        )
        with patch.object(self.chat, "get_llm") as llm:
            for changes in invalid:
                with self.subTest(changes=changes):
                    self.assertEqual(self.post(**changes).status_code, 400)
        llm.assert_not_called()

    def test_hand_and_waist_taps_and_holds_are_described_truthfully(self):
        cases = (
            ({"spot": "left_hand", "count": 1, "elapsed_ms": 0}, "touched your left hand."),
            ({"spot": "right_hand", "count": 1, "elapsed_ms": 0, "hold_ms": 2340},
             "held your right hand for 2.3 seconds."),
            ({"spot": "left_waist", "count": 1, "elapsed_ms": 0, "hold_ms": 3000},
             "held the left side of your waist for 3 seconds."),
            ({"spot": "right_waist", "count": 2, "elapsed_ms": 500},
             "touched the right side of your waist (2 taps over 500 ms)."),
        )
        for changes, fact in cases:
            with self.subTest(changes=changes):
                fake = _FakeLLM(eng="Hm?", jps="ん？")
                with self.patched(fake):
                    response = self.post(busy_taps=0, **changes)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertIn(fact, self.prompt_text(fake))
                self.assertEqual(response.json["touch_detail"], [{
                    "spot": changes["spot"], "count": changes["count"], "hold_ms": changes.get("hold_ms"),
                }])

    def test_lips_and_paired_spot_tap_wording(self):
        self.touch.stats.set_stat("trust", 110)
        cases = {
            "left_breast": "brushed their hand against your left breast",
            "right_breast": "brushed their hand against your right breast",
            "lips": "touched your lips gently",
            "left_cheek": "poked your left cheek",
            "right_cheek": "poked your right cheek",
            "left_arm": "poked your left arm",
            "right_arm": "poked your right arm",
            "left_shoulder": "poked your left shoulder",
            "right_shoulder": "poked your right shoulder",
            "left_hand": "touched your left hand",
            "right_hand": "touched your right hand",
            "left_waist": "touched the left side of your waist",
            "right_waist": "touched the right side of your waist",
        }
        for spot, action in cases.items():
            with self.subTest(spot=spot):
                fake = _FakeLLM()
                with self.patched(fake):
                    response = self.post(spot=spot, count=1, elapsed_ms=0, busy_taps=0)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertIn(f"The user {action}.", self.prompt_text(fake))
                self.assertEqual(response.json["touch_detail"], [
                    {"spot": spot, "count": 1, "hold_ms": None},
                ])

    def test_hold_wording_and_bounds_for_each_hold_spot(self):
        self.touch.stats.set_stat("trust", 110)
        cases = {
            "chest": "held their hand over your chest",
            "left_breast": "touched your left breast",
            "right_breast": "touched your right breast",
            "lips": "gently brushed their finger across your lips",
            "left_cheek": "caressed your left cheek",
            "right_cheek": "caressed your right cheek",
            "head": "stroked your head",
            "left_arm": "held your left arm",
            "right_arm": "held your right arm",
            "neck": "caressed your neck",
            "belly": "rubbed your belly",
            "left_shoulder": "massaged your left shoulder",
            "right_shoulder": "massaged your right shoulder",
            "left_hand": "held your left hand",
            "right_hand": "held your right hand",
            "left_waist": "held the left side of your waist",
            "right_waist": "held the right side of your waist",
        }
        for spot, action in cases.items():
            with self.subTest(spot=spot):
                changes = {"spot": spot, "count": 1, "elapsed_ms": 0}
                for ms in (1, self.touch.MAX_HOLD_MS):
                    request = self.touch.validate_burst(self.burst(hold_ms=ms, **changes))
                    self.assertEqual(request.bursts[0].hold_ms, ms)
                for ms in (0, self.touch.MAX_HOLD_MS + 1, True, 400.5):
                    with self.assertRaisesRegex(ValueError, "Invalid touch burst"):
                        self.touch.validate_burst(self.burst(hold_ms=ms, **changes))
                fake = _FakeLLM()
                with self.patched(fake):
                    response = self.post(hold_ms=2340, busy_taps=0, **changes)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertIn(f"The user {action} for 2.3 seconds.", self.prompt_text(fake))
                self.assertEqual(response.json["touch_detail"], [
                    {"spot": spot, "count": 1, "hold_ms": 2340},
                ])

    def test_legacy_arm_rejects_holds(self):
        with patch.object(self.chat, "get_llm") as llm:
            self.assertEqual(self.post(spot="arm", count=1, elapsed_ms=0, hold_ms=1000).status_code, 400)
        llm.assert_not_called()

    def test_below_110_breasts_use_chest_wording_and_lips_hold_becomes_tap(self):
        stats = self.touch.stats
        stats.set_stat("trust", 109.99)
        cases = (
            ("left_breast", None, "chest", None, "touched your chest"),
            ("right_breast", 2340, "chest", 2340, "held their hand over your chest for 2.3 seconds"),
            ("lips", 2340, "lips", None, "touched your lips gently"),
            ("lips", None, "lips", None, "touched your lips gently"),
        )
        for spot, hold_ms, saved_spot, saved_hold, action in cases:
            with self.subTest(spot=spot, hold_ms=hold_ms):
                fake = _FakeLLM()
                with self.patched(fake):
                    response = self.post(spot=spot, count=1, elapsed_ms=0, hold_ms=hold_ms, busy_taps=0)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertIn(f"The user {action}.", self.prompt_text(fake))
                expected = [{"spot": saved_spot, "count": 1, "hold_ms": saved_hold}]
                self.assertEqual(response.json["touch_detail"], expected)
                self.assertEqual(self.memory.load_memory_raw(self.tab_a)[-2]["touch_detail"], expected)
        self.assertAlmostEqual(stats.load_stat("trust"), 109.99)

    def test_breast_taps_merge_with_chest_only_below_110(self):
        bursts = [
            {"spot": spot, "count": 1, "elapsed_ms": 0, "since_ms": None}
            for spot in ("left_breast", "chest", "right_breast")
        ]
        chest = {"spot": "chest", "count": 3, "elapsed_ms": 510, "since_ms": 2200}
        self.touch.stats.set_stat("trust", 109.99)
        raw = self.touch.validate_burst(self.burst(bursts=bursts))
        self.assertEqual(self.touch._natural_bursts(raw), (self.touch.Burst("chest", 3, 0, None),))
        for trust in (109.99, 110):
            with self.subTest(trust=trust):
                self.touch.stats.set_stat("trust", trust)
                fake = _FakeLLM()
                with self.patched(fake):
                    response = self.post(bursts=bursts, chest_burst=chest, busy_taps=0)
                self.assertEqual(response.status_code, 200, response.json)
                if trust == 110:
                    expected = [{"spot": b["spot"], "count": 1, "hold_ms": None} for b in bursts]
                    event = fake.messages[-1]["content"]
                    self.assertIn("brushed their hand against your left breast", event)
                    self.assertIn("brushed their hand against your right breast", event)
                else:
                    expected = [{"spot": "chest", "count": 3, "hold_ms": None}]
                    event = fake.messages[-1]["content"]
                    self.assertIn("The user touched your chest (3 taps over 510 ms). "
                                  "Time since previous touch on this spot: 2.2 seconds.", event)
                    self.assertNotIn("breast", event)
                self.assertEqual(response.json["touch_detail"], expected)
                self.assertEqual(self.memory.load_memory_raw(self.tab_a)[-2]["touch_detail"], expected)

    def test_two_head_holds_in_one_reaction_award_trust_once(self):
        stats = self.touch.stats
        stats.set_stat("trust", 10)
        head_hold = {"spot": "head", "count": 1, "elapsed_ms": 0, "hold_ms": 1300}
        fake = _FakeLLM()
        with self.patched(fake):
            response = self.post(bursts=[head_hold, {**head_hold, "hold_ms": 1900}])
        self.assertEqual(response.status_code, 200, response.json)
        self.assertIn("The user stroked your head for 1.3 seconds.", self.prompt_text(fake))
        self.assertAlmostEqual(stats.load_stat("trust"), 10 + self.touch.HEAD_TRUST_DELTA)

    def test_pre_recorded_has_no_line_for_face_hands_or_waist(self):
        self.client.post("/touchReactionSetting", json={"value": "pre-recorded"})
        before = self.rows()
        with patch.object(self.chat, "get_llm") as llm:
            for spot in ("lips", "left_cheek", "right_cheek", "left_hand", "right_waist"):
                with self.subTest(spot=spot):
                    for hold_ms in (None, 1000):
                        response = self.post(spot=spot, mode="pre-recorded", count=1,
                                             elapsed_ms=0, hold_ms=hold_ms)
                        self.assertEqual(response.status_code, 400)
                        self.assertEqual(response.json["message"], "No recorded line for this spot")
        llm.assert_not_called()
        self.assertEqual(self.rows(), before)

    def test_pre_recorded_holds_use_tap_lines_and_breasts_use_chest_lines(self):
        self.touch.stats.set_stat("trust", 10)
        self.touch.save_mode("pre-recorded")
        clips = Path(self.directory.name) / "touch_clips"
        clips.mkdir()
        filenames = {
            "chest": "special", "left_breast": "special", "right_breast": "special",
            "head": "head", "neck": "neck", "belly": "belly", "left_arm": "arm",
            "right_arm": "arm", "left_shoulder": "arm", "right_shoulder": "arm",
        }
        for name in set(filenames.values()):
            (clips / f"kurisu_{name}_1.wav").touch()
        with patch.object(self.chat, "get_llm") as llm, \
                patch.object(self.touch.random, "choice", side_effect=lambda variants: variants[0]), \
                patch.object(self.api.voice_lang, "REACTION_AUDIO_DIR", clips), \
                patch.object(self.api.voice_lang, "get", return_value="ja"):
            for spot, name in filenames.items():
                with self.subTest(spot=spot):
                    changes = {"spot": spot, "mode": "pre-recorded", "count": 1, "elapsed_ms": 0}
                    tap = self.post(**changes)
                    hold = self.post(hold_ms=1500, **changes)
                    self.assertEqual((tap.status_code, hold.status_code), (200, 200))
                    self.assertEqual(tap.json["audio_url"], f"/reaction_audio/kurisu_{name}_1.wav")
                    self.assertEqual(hold.json["audio_url"], tap.json["audio_url"])
                    self.assertEqual(hold.json["japanese"], tap.json["japanese"])
                    self.assertEqual(hold.json["touch_detail"], [{"spot": spot, "count": 1, "hold_ms": 1500}])
        llm.assert_not_called()

    def test_legacy_arm_alias_and_recorded_shoulders(self):
        clips = Path(self.directory.name) / "touch_clips"
        clips.mkdir()
        (clips / "kurisu_arm_1.wav").touch()
        (clips / "kurisu_arm_1_yue.wav").touch()
        with patch.object(self.chat, "get_llm") as llm, \
                patch.object(self.touch.random, "choice", side_effect=lambda variants: variants[0]), \
                patch.object(self.api.voice_lang, "REACTION_AUDIO_DIR", clips), \
                patch.object(self.api.voice_lang, "get", return_value="yue") as voice:
            legacy = self.client.post("/doSpecialInteraction", json={"interaction_value": 3})
            self.assertEqual(legacy.status_code, 200)
            self.assertEqual(set(legacy.json), {
                "status", "response", "japanese", "audio_url", "event_id", "response_id", "conversation_id",
            })
            self.assertEqual(legacy.json["audio_url"], "/reaction_audio/kurisu_arm_1_yue.wav")
            self.assertEqual(legacy.json["japanese"], "ん？どうしたの？")
            self.client.post("/touchReactionSetting", json={"value": "pre-recorded"})
            shoulder = self.post(spot="left_shoulder", mode="pre-recorded", count=1, elapsed_ms=0)
            self.assertEqual(shoulder.status_code, 200)
            self.assertEqual(shoulder.json["audio_url"], legacy.json["audio_url"])
            voice.return_value = "ko"
            arm = self.post(spot="arm", mode="pre-recorded", count=1, elapsed_ms=0)
            self.assertEqual(arm.status_code, 200)
            self.assertEqual(arm.json["audio_url"], "/reaction_audio/kurisu_arm_1.wav")
        llm.assert_not_called()

    def test_rows_are_visible_and_excluded_from_index_and_regenerate(self):
        from transcript_vector_index import source_rows

        tab = self.memory.create_conversation()
        response = self.post(conv=tab, after_user_id=0, mode="pre-recorded")
        self.assertEqual(response.status_code, 409)  # persisted mode still Natural
        self.touch.save_mode("pre-recorded")
        response = self.post(conv=tab, after_user_id=0, mode="pre-recorded")
        self.assertEqual(response.status_code, 200)
        reply = response.json
        with closing(self.memory._connect_db()) as conn:
            marked = conn.execute("SELECT role, touch FROM messages WHERE conversation_id = ? ORDER BY id",
                                  (tab,)).fetchall()
            self.assertEqual(marked, [("user", "head"), ("assistant", "head")])
            self.assertEqual(source_rows(conn, [reply["event_id"], reply["response_id"]]), [])
        event, answer = self.memory.load_memory_raw(tab)
        self.assertTrue(event["is_touch"] and answer["is_touch"])
        self.assertEqual((event["id"], answer["id"]), (reply["event_id"], reply["response_id"]))
        self.assertEqual(event["touch_detail"], reply["touch_detail"])
        self.assertIn("reaction_audio", answer["audio_url"])
        with self.assertRaisesRegex(ValueError, "Nothing to regenerate"):
            self.chat.regenerateReply()
        self.memory.append_message("user", "The actual first message", conversation_id=tab)
        title = next(row["title"] for row in self.memory.list_conversations() if row["id"] == tab)
        self.assertEqual(title, "The actual first message")

    def test_two_consecutive_touches_share_the_real_user_anchor_and_delete_from_either_side(self):
        self.touch.save_mode("pre-recorded")
        real_id = self.memory.latest_user_message_id(self.tab_a)
        first = self.post(mode="pre-recorded", after_user_id=real_id)
        second = self.post(mode="pre-recorded", after_user_id=real_id, spot="neck")
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(self.memory.latest_user_message_id(self.tab_a), real_id)
        for response, half in ((first, "event_id"), (second, "response_id")):
            removed = self.client.delete(f"/memory/{response.json[half]}")
            self.assertEqual(removed.status_code, 200)
            self.assertCountEqual(removed.json["deleted_ids"],
                                  [response.json["event_id"], response.json["response_id"]])
        self.assertFalse(any(row.get("is_touch") for row in self.memory.load_memory_raw(self.tab_a)))

    def test_legacy_event_is_visible_without_structured_detail_and_compacted_for_history(self):
        event_id, _ = self.memory.append_touch_reaction(
            self.tab_a, "head",
            "[Interaction event: The user patted your head (3 taps over 500 ms). "
            "Time since previous touch on this spot: unknown.\nLocal time: 13:15.]",
            "That tickles.", "くすぐったいよ。",
        )
        event = self.memory.load_memory_raw(self.tab_a)[-2]
        self.assertEqual(event["id"], event_id)
        self.assertTrue(event["is_touch"])
        self.assertNotIn("touch_detail", event)
        saved = self.memory.load_memory_for_prompt(self.tab_a)[-2]
        self.assertEqual(saved["content"], "[Touch event - the user patted your head (3 times).]")

    def test_generation_stays_pinned_and_yields_to_a_newer_user_turn(self):
        tab_b = self.memory.create_conversation("Other chat")
        fake = _FakeLLM(eng="Hey, careful.", jps="ちょっと、気をつけて。")
        with self.patched(fake):
            pinned = self.post(spot="neck")
        self.assertEqual(pinned.status_code, 200)
        self.assertEqual(pinned.json["conversation_id"], self.tab_a)
        self.assertEqual(self.memory.load_memory_raw(tab_b), [])

        fake = _FakeLLM(eng="Hey, careful.", jps="ちょっと、気をつけて。",
                        before=lambda: self.memory.append_message("user", "Newer", conversation_id=self.tab_a))
        before = len(self.rows())
        with self.patched(fake):
            response = self.post(spot="neck")
        self.assertEqual(response.status_code, 409)
        self.assertTrue(response.json["superseded"])
        self.assertEqual(len(self.rows()), before + 1)

    def test_no_repair_or_fallback_for_an_invalid_pack(self):
        fake = _FakeLLM(eng="", jps="")
        fake.invoke = Mock(wraps=fake.invoke)
        before = self.rows()
        with self.patched(fake):
            response = self.post()
        self.assertEqual(response.status_code, 502)
        fake.invoke.assert_called_once()
        self.assertEqual(self.rows(), before)

    def test_filtered_or_truncated_reply_uses_the_normal_touch_failure(self):
        before = self.rows()
        for reason in ("content_filter", "SAFETY", "length"):
            with self.subTest(reason=reason):
                fake = _FakeLLM(eng="Hey, careful.", jps="ちょっと、気をつけて。")
                reply = fake.invoke([])
                reply.response_metadata = {"finish_reason": reason}
                fake.invoke = Mock(return_value=reply)
                with self.patched(fake):
                    response = self.post(spot="chest")
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.json, {"message": "Touch reaction failed"})
                fake.invoke.assert_called_once()
        self.assertEqual(self.rows(), before)

    def test_longer_reply_is_saved_and_reused_as_plain_context(self):
        spoken = ("ちょっと、急に触られるとびっくりするのよ。\n"
                  "何か話したいことでもあったの？次からは声をかけてちょうだい。")
        display = ("Hey, that startled me. Did you want to talk about something? "
                   "Just say so next time.")
        fake = _FakeLLM(eng=display, jps=spoken)
        fake.invoke = Mock(wraps=fake.invoke)
        with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value="en"):
            response = self.post(spot="chest")
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["japanese"], spoken)
        self.assertEqual(response.json["response"], display)
        fake.invoke.assert_called_once()
        self.assertEqual(self.memory.get_message_japanese(response.json["response_id"]), spoken)

        next_reply = _FakeLLM(eng="What is it?", jps="どうしたの？")
        with self.patched(next_reply), patch.object(self.chat.display_lang, "get", return_value="en"):
            self.assertEqual(self.post(spot="neck").status_code, 200)
        self.assertIn({"role": "assistant", "content": spoken}, next_reply.messages)

    def test_generation_future_timeout_maps_to_builtin_timeout(self):
        future = Future()
        future.set_running_or_notify_cancel()
        burst = self.touch.validate_burst(self.burst())
        try:
            with patch.object(self.touch._generation, "submit", return_value=future), \
                    patch.object(self.touch, "TOUCH_TIMEOUT_S", 0):
                with self.assertRaisesRegex(TimeoutError, "Touch reaction timed out"):
                    self.touch.natural_reaction(self.tab_a, burst)
        finally:
            future.set_result(None)

    def test_timed_out_worker_does_not_save(self):
        blocked = Event()
        release = Event()
        self.addCleanup(release.set)
        before = self.rows()
        pack = self.chat.AmadeusPack(assistant_reply_JPS="ちょっとね。", assistant_reply_ENG="Hey now.")

        def generate(*_args):
            blocked.set()
            release.wait(5)
            return pack, "late event"

        with patch.object(self.touch, "_generate", side_effect=generate), \
                patch.object(self.touch, "TOUCH_TIMEOUT_S", 0.2):
            response = self.post()
            self.assertEqual(response.status_code, 504, response.json)
            self.assertEqual(response.json, {"message": "Touch reaction timed out"})
            self.assertTrue(blocked.is_set())
            release.set()
            self.touch._generation.shutdown(wait=True)
        self.assertEqual(self.rows(), before)

    def test_expired_commit_saves_neither_row(self):
        before = self.rows()
        with self.assertRaises(TimeoutError):
            self.memory.append_touch_reaction(self.tab_a, "head", "Event", "Reply", "ね。",
                                              deadline=time.monotonic() - 1)
        self.assertEqual(self.rows(), before)

    def test_each_successful_head_reaction_awards_point_zero_two_five(self):
        stats = self.touch.stats
        stats.set_stat("trust", 10)
        fake = _FakeLLM(eng="Don't treat me like a child.", jps="子供扱いしないで。")
        with self.patched(fake):
            self.assertEqual(self.post().status_code, 200)
            self.assertEqual(self.post(spot="chest").status_code, 200)
        self.assertAlmostEqual(stats.load_stat("trust"), 10.025)
        self.assertEqual(self.client.post("/doSpecialInteraction", json={"interaction_value": 2}).status_code, 200)
        self.assertAlmostEqual(stats.load_stat("trust"), 10.05)

    def test_concurrent_stat_adjustments_do_not_lose_a_head_pat(self):
        stats = self.touch.stats
        stats.set_stat("trust", 10)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: stats.adjust_stat("trust", self.touch.HEAD_TRUST_DELTA), range(40)))
        self.assertAlmostEqual(stats.load_stat("trust"), 11.0)

    def test_setting_default_round_trip_and_validation(self):
        self.assertEqual(self.client.get("/touchReactionSetting").json["value"], "natural")
        response = self.client.post("/touchReactionSetting", json={"value": "pre-recorded"})
        self.assertEqual(response.json["value"], "pre-recorded")
        self.assertEqual(self.client.post("/touchReactionSetting", json={"value": True}).status_code, 400)
        self.assertEqual(self.client.get("/touchReactionSetting").json["value"], "pre-recorded")
        self.touch._setting_path().write_text("invalid\n", encoding="utf-8")
        self.assertEqual(self.client.get("/touchReactionSetting").json["value"], "natural")


class SingleCallClientTests(TestCase):
    def test_async_single_request_closes_its_sdk_transport_on_timeout(self):
        import llm
        import reply_jobs

        sdk = AsyncMock()
        sdk.__aenter__.return_value = sdk
        transport = object()
        began = Event()

        async def slow(*args, **kwargs):
            began.set()
            await asyncio.sleep(5)

        core = SimpleNamespace(root_async_client=Mock(), model_copy=Mock())
        core.root_async_client.with_options.return_value = sdk
        core.model_copy.return_value = SimpleNamespace(ainvoke=AsyncMock(side_effect=slow))
        with patch.object(llm.openai, "DefaultAsyncHttpxClient", return_value=transport):
            with self.assertRaises((TimeoutError, asyncio.TimeoutError)):
                reply_jobs.run_model_request(
                    lambda: llm._ThoughtFreeChatOpenAI.ainvoke_single(
                        core, ["Hello"], timeout=0.2,
                    ), 0.2,
                )
        self.assertTrue(began.is_set())
        core.root_async_client.with_options.assert_called_once_with(
            http_client=transport, max_retries=0, timeout=0.2,
        )
        sdk.__aexit__.assert_awaited_once()

    def test_filtered_or_empty_provider_choices_fail_cleanly_on_one_request(self):
        import httpx
        import llm

        for choices in ([{"index": 0, "finish_reason": "content_filter", "message": None}], []):
            with self.subTest(choices=choices):
                respond = Mock(return_value=httpx.Response(200, json={
                    "id": "test", "object": "chat.completion", "created": 0,
                    "model": "test", "choices": choices,
                }))
                with httpx.Client(transport=httpx.MockTransport(respond)) as http_client:
                    client = llm._SingleCallChatOpenAI(
                        model="test", api_key="unused", base_url="http://localhost:1/v1",
                        max_retries=0, http_client=http_client,
                    )
                    with self.assertRaisesRegex(ValueError, "Touch reaction returned no message"):
                        client.invoke("test")
                respond.assert_called_once()


class TouchBlockRetryTests(TestCase):
    """Provider blocks log numbered attempts and the actual retry decision."""

    def _run(self, outcomes, retries):
        import time as _time
        from types import SimpleNamespace
        from unittest.mock import patch
        import chat
        import llm
        import reply_jobs
        from touch_reactions import TouchLog

        class Context(list):
            reply_recall = None

        good = SimpleNamespace(response_metadata={"finish_reason": "tool_calls"}, tool_calls=[{
            "name": "AmadeusPack",
            "args": {"assistant_reply_JPS": "ちょっと、何してるの。", "assistant_reply_ENG": "Hey, what are you doing?"},
        }])
        calls = []

        def invoke(*_a, **_k):
            calls.append(1)
            outcome = outcomes[len(calls) - 1]
            if outcome == "blocked":
                raise llm.TouchBlocked(["content_filter"], {"promptFeedback": "x"})
            if outcome == "safety":
                return SimpleNamespace(response_metadata={"finish_reason": "SAFETY"}, tool_calls=[])
            return good

        fake_client = SimpleNamespace(bind_tools=Mock(return_value=object()))
        with patch.object(chat.store, "load_internal_context", return_value=""), \
                patch.object(chat.store, "build_prompt_messages", return_value=Context([{"role": "user", "content": ""}])), \
                patch.object(chat, "_reply_memory_block", return_value=""), \
                patch.object(chat, "_reply_llm", return_value=fake_client), \
                patch.object(chat, "_llm_module", llm), \
                patch.object(chat, "_conversation_reply_prompt", return_value=[]), \
                patch.object(chat, "_display_is_japanese", return_value=False), \
                patch.object(chat, "_invoke_prompt", side_effect=invoke), \
                patch("builtins.print") as printed, \
                reply_jobs.work(reply_jobs.Job(1, None, None), trace=TouchLog()):
            try:
                result = chat.generate_touch_pack(
                    1, lambda revision=None: (1, "[Touch event - the user patted your head.]"),
                    _time.monotonic() + 30, retries)
            except llm.TouchBlocked:
                result = None
        fake_client.bind_tools.assert_called_once()
        tools, = fake_client.bind_tools.call_args.args
        self.assertEqual([tool["function"]["name"] for tool in tools], ["AmadeusPack"])
        self.assertEqual(fake_client.bind_tools.call_args.kwargs["tool_choice"], "required")
        lines = [str(c.args[0]) for c in printed.call_args_list if c.args]
        logged = [line for line in lines if " blocked attempt=" in line]
        self.assertEqual(sum(" model call started attempt=" in line for line in lines), len(calls))
        self.assertNotIn("promptFeedback", "\n".join(lines))
        return result, len(calls), logged

    def test_one_block_is_retried_and_logged(self):
        result, calls, logged = self._run(["blocked", "ok"], retries=1)
        self.assertIsNotNone(result)
        self.assertEqual(calls, 2)
        self.assertEqual(len(logged), 1)
        self.assertRegex(logged[0], r"^\[Touch\] #\d+ blocked attempt=1 retry=True$")

    def test_safety_finish_reason_counts_as_a_block(self):
        result, calls, logged = self._run(["safety", "ok"], retries=1)
        self.assertIsNotNone(result)
        self.assertEqual((calls, len(logged)), (2, 1))

    def test_second_block_gives_up(self):
        result, calls, logged = self._run(["blocked", "blocked", "ok"], retries=1)
        self.assertIsNone(result)
        self.assertEqual((calls, len(logged)), (2, 2))

    def test_no_retry_when_disabled(self):
        result, calls, _ = self._run(["blocked", "ok"], retries=0)
        self.assertIsNone(result)
        self.assertEqual(calls, 1)
