"""Offline route and persistence coverage for both Live2D touch modes."""

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sys
from threading import Event
import time
from unittest import TestCase
from unittest.mock import Mock, patch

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

    def burst(self, **changes):
        return {"spot": "head", "count": 4, "elapsed_ms": 620, "since_ms": 2100,
                "busy_taps": 3, "mode": "natural",
                "after_user_id": self.memory.latest_user_message_id(self.tab_a), **changes}

    def post(self, conv=None, **changes):
        conv = self.tab_a if conv is None else conv
        return self.api.application.test_client().post(f"/conversations/{conv}/touch", json=self.burst(**changes))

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
                lookup.assert_called_once_with(self.tab_a)
                prompt = self.prompt_text(fake)
                for fact in ("ALPHA-USER-LINE", "patted your head (4 taps over 620 ms).",
                             "\nEarlier interruption: 3 taps while you were speaking.",
                             "Those were separate from the current burst, and their pace is unknown.",
                             "2.1 seconds", "A remembered preference."):
                    self.assertIn(fact, prompt)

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

        def slow_sidecar(conversation_id):
            self.assertEqual(conversation_id, self.tab_a)
            time.sleep(0.4)
            return {"role": "system", "content": late_context}

        with self.patched(fake), patch.object(self.chat.display_lang, "get", return_value="en"), \
                patch.object(self.chat.cm_bridge, "fetch_memory_block", side_effect=slow_sidecar) as lookup:
            response = self.post()
        lookup.assert_called_once_with(self.tab_a)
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
            first = pool.submit(self.post, spot="chest")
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

        def track_queue(*args):
            pending = create_pending(*args)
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
             "held your waist for 3 seconds."),
            ({"spot": "right_waist", "count": 2, "elapsed_ms": 500}, "touched your waist (2 taps over 500 ms)."),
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

    def test_holds_are_capped_and_only_for_hands_and_waist(self):
        with patch.object(self.chat, "get_llm") as llm:
            for changes in ({"spot": "left_hand", "count": 1, "elapsed_ms": 0, "hold_ms": 3001},
                            {"spot": "left_hand", "count": 1, "elapsed_ms": 0, "hold_ms": 0},
                            {"spot": "head", "count": 1, "elapsed_ms": 0, "hold_ms": 1000}):
                with self.subTest(changes=changes):
                    self.assertEqual(self.post(**changes).status_code, 400)
        llm.assert_not_called()

    def test_pre_recorded_has_no_line_for_hands_or_waist(self):
        self.client.post("/touchReactionSetting", json={"value": "pre-recorded"})
        before = self.rows()
        with patch.object(self.chat, "get_llm") as llm:
            for spot in ("left_hand", "right_waist"):
                with self.subTest(spot=spot):
                    response = self.post(spot=spot, mode="pre-recorded", count=1, elapsed_ms=0)
                    self.assertEqual(response.status_code, 400)
        llm.assert_not_called()
        self.assertEqual(self.rows(), before)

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
                    patch.object(self.chat, "reply_timeout", return_value=0):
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
                patch.object(self.chat, "reply_timeout", return_value=0.2):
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
