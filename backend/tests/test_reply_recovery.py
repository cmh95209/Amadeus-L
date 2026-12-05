"""Offline tests for conversation admission, device metadata, and replay."""

import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ceremony import _FreshAppTests
from test_greeting_regenerate import _Base as GreetingTests, _FakeLLM


def events(response):
    return [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines()
            if line.startswith("data: ")]


class ReplyRecoveryTests(_FreshAppTests):
    def setUp(self):
        super().setUp()
        self.conv = self.memory.load_active_conversation()
        self.body = {"conversation_id": self.conv, "user_input": "Hello",
                     "request_id": str(uuid4()), "client": "phone"}
        self.jobs = self.api.reply_jobs
        self.patch(self.api, "has_api_key", return_value=True)
        self.patch(self.memory, "load_web_access", return_value=True)
        self.patch(self.api, "SSE_KEEPALIVE", new=0.01)
        self.mirror = self.patch(self.chat.cm_bridge, "save_turn", create=True)
        self.patch(self.chat, "maybe_schedule_trust_rescore")
        self.patch(self.chat, "_note_reply_feelings")
        self.pack = self.chat.AmadeusPack(
            assistant_reply_ENG="Hi.", assistant_reply_JPS="こんにちは。")

    def patch(self, target, name, **kwargs):
        p = patch.object(target, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def status(self, request_id=None):
        query = {"request_id": request_id} if request_id else {}
        return self.client.get(f"/conversations/{self.conv}/reply-status",
                               query_string=query).get_json()

    def cancel(self, job_id):
        return self.client.post(f"/conversations/{self.conv}/reply-jobs/{job_id}/cancel").json["state"]

    def live_history(self):
        return self.client.post("/getMemory", json={"conversation_id": self.conv}).json["messages"]

    def test_voice_first_text_wait_uses_the_remaining_reply_deadline(self):
        turn = SimpleNamespace(pack=self.pack, job=self.jobs.Job(self.conv, None, 650),
                               user_id=1, assistant_id=2, conv_id=self.conv,
                               wait_en=Mock(return_value="Hi."))
        with patch.object(self.api, "_register_speech"), \
                patch.object(self.api.timing, "line_ready"), \
                patch.object(self.memory, "load_message_read_details", return_value={"doc_reads": ""}), \
                patch.object(self.api.time, "monotonic", return_value=100):
            first, second = list(self.api._voice_first_events(turn, {}, 90))
        self.assertEqual((first["phase"], second["phase"]), ("voice", "text"))
        turn.wait_en.assert_called_once_with(timeout=550)

    def test_cancel_during_the_model_call_survives_reload_and_retry(self):
        started, release, late_finished = threading.Event(), threading.Event(), threading.Event()
        save = self.api.getOutputPacked
        original = self.chat.AmadeusPack(assistant_reply_ENG="Discard this.", assistant_reply_JPS="遅い。")

        def generate(*args, **kwargs):
            if not started.is_set():
                started.set()
                self.assertTrue(release.wait(5))
                return original
            return self.pack

        def track_pipeline(text, *args, **kwargs):
            try:
                return save(text, *args, **kwargs)
            finally:
                if text == self.body["user_input"]:
                    late_finished.set()

        model = self.patch(self.chat, "getResponsePacked", side_effect=generate)
        self.patch(self.api, "getOutputPacked", side_effect=track_pipeline)
        response = self.client.post("/", json={**self.body, "live_reply": True}, buffered=False)
        try:
            self.assertTrue(started.wait(3))
            job_id = self.status(self.body["request_id"])["job_id"]
            self.assertEqual(self.cancel(job_id), "cancelled")
            self.assertEqual(events(response)[-1], {"phase": "cancelled"})
            self.assertEqual(self.status(self.body["request_id"])["state"], "cancelled")
            row, = self.live_history()
            self.assertEqual((row["role"], row["reply_outcome"]), ("user", "cancelled"))
            self.assertNotIn("reply_outcome", self.memory.load_memory_raw(self.conv, for_learning=True)[0])
            self.mirror.assert_not_called()
            self.assertFalse(self.api._speech_requests)
            self.assertEqual(self.client.patch(f"/memory/{row['id']}", json={"content": "Edited"}).status_code, 200)
            self.assertEqual(self.live_history()[0]["reply_outcome"], "cancelled")
            retry = self.client.post(self.ask_again_url(row["id"]), json={"live_reply": True})
            self.assertEqual(events(retry)[-1]["phase"], "reply")
            self.assertEqual(model.call_args.args[0][-1]["content"], "Edited")
            self.assertNotIn("cancelled", str(model.call_args.args[0]))
        finally:
            release.set()
            self.assertTrue(late_finished.wait(3))
            response.close()
        user, reply = self.live_history()
        self.assertNotIn("reply_outcome", user)
        self.assertEqual((reply["content"], reply["reply_to"]), ("Hi.", user["id"]))
        self.assertEqual([call.args[1:] for call in self.mirror.call_args_list],
                         [("user", "Edited"), ("assistant", "こんにちは。")])

    def test_cancel_after_sqlite_commit_leaves_the_reply_and_voice(self):
        committed, release = threading.Event(), threading.Event()
        sources = self.memory.set_message_sources

        def pause_after_save(*args):
            committed.set()
            self.assertTrue(release.wait(5))
            return sources(*args)

        self.patch(self.chat, "getResponsePacked", return_value=self.pack)
        self.patch(self.memory, "set_message_sources", side_effect=pause_after_save)
        response = self.client.post("/", json={**self.body, "live_reply": True}, buffered=False)
        try:
            self.assertTrue(committed.wait(3))
            job_id = self.jobs.current(self.conv).id
            self.assertEqual(self.cancel(job_id), "done")
        finally:
            release.set()
            event = events(response)[-1]
            response.close()
        self.assertEqual(event["phase"], "reply")
        self.assertTrue(event["speech_id"])
        self.assertEqual([row["role"] for row in self.live_history()], ["user", "assistant"])
        self.assertNotIn("reply_outcome", self.live_history()[0])

    def test_web_off_stream_reports_actual_steps_before_and_after_voice(self):
        self.patch(self.memory, "load_web_access", return_value=False)
        self.patch(self.chat, "_translation_llm", return_value=object())
        self.patch(self.chat.voice_gate, "on_processor", return_value=False)
        self.patch(self.chat, "_translate_reply_en", return_value="Hi.")

        def generate(*args, **kwargs):
            self.jobs.report("asking_again")
            self.jobs.report("standard_lane")
            return self.pack

        self.patch(self.chat, "getResponsePackedVoiceFirst", side_effect=generate)
        frames = events(self.client.post("/", json={**self.body, "live_reply": True}))
        self.assertEqual([event["phase"] for event in frames if event["phase"] != "status"],
                         ["ready", "voice", "text"])
        self.assertEqual([event["step"] for event in frames if event["phase"] == "status"],
                         ["thinking", "asking_again", "standard_lane", "preparing_voice", "writing_english"])

    def test_retry_of_older_failed_reply_keeps_newer_answer_visible(self):
        model = self.patch(self.chat, "getResponsePacked", side_effect=[RuntimeError("offline"), self.pack, self.pack])
        original = events(self.client.post("/", json={**self.body, "live_reply": True}))[-1]
        self.assertEqual(original["phase"], "error")
        failed, = self.live_history()
        self.assertEqual(failed["reply_outcome"], "failed")
        newer = {**self.body, "live_reply": True, "request_id": str(uuid4()), "user_input": "Next"}
        answer = events(self.client.post("/", json=newer))[-1]
        retried = events(self.client.post(self.ask_again_url(failed["id"]), json={"live_reply": True}))[-1]
        rows = self.live_history()
        self.assertEqual([row["id"] for row in rows if row["role"] == "assistant"],
                         [answer["assistant_id"], retried["assistant_id"]])
        self.assertEqual(model.call_args.args[0][-1]["content"], self.body["user_input"])

    def test_delete_dismisses_only_the_failed_reply(self):
        self.patch(self.chat, "getResponsePacked", side_effect=RuntimeError("offline"))
        events(self.client.post("/", json={**self.body, "live_reply": True}))
        failed, = self.live_history()
        response = self.client.delete(
            f"/conversations/{self.conv}/messages/{failed['id']}/reply-outcome")
        self.assertEqual(response.status_code, 200)
        user, = self.live_history()
        self.assertEqual((user["id"], user["content"], user["reply_outcome"]),
                         (failed["id"], self.body["user_input"], "dismissed"))

    def test_saved_reply_replays_after_restart_and_tab_switch(self):
        model = self.patch(self.chat, "getResponsePacked", return_value=self.pack)
        first = events(self.client.post("/", json=self.body))[-1]
        self.assertEqual(first["phase"], "reply")
        alternate = self.memory.create_conversation("Other")
        self.memory.set_active_conversation(alternate)
        with patch.object(self.jobs, "_jobs", {}):
            replay = self.client.post("/", json=self.body).get_json()
            self.assertEqual(self.status(self.body["request_id"])["state"], "done")
        for field in ("conversation_id", "user_id", "assistant_id", "response", "japanese"):
            self.assertEqual(replay[field], first[field])
        model.assert_called_once()
        rows = self.client.post("/getMemory", json={"conversation_id": self.conv}).json["messages"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["client"], "phone")
        self.assertEqual(rows[0]["request_id"], self.body["request_id"])
        self.assertEqual(self.memory.load_memory_raw(alternate), [])

    def test_same_and_different_ids_are_busy_and_greetings_defer(self):
        started, release = threading.Event(), threading.Event()

        def generate(*args, **kwargs):
            started.set()
            if not release.wait(5):
                raise AssertionError("test did not release the model")
            return self.pack

        model = self.patch(self.chat, "getResponsePacked", side_effect=generate)
        self.memory.save_ceremony_state("done")
        self.patch(self.api.chatgpt_llm, "background_allowed", return_value=True)
        self.patch(self.api, "model_ready", return_value={"ready": True})
        response = self.client.post("/", json=self.body, buffered=False)
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(self.status(self.body["request_id"])["busy"])
            for body in (self.body, {**self.body, "request_id": str(uuid4())}):
                conflict = self.client.post("/", json=body)
                self.assertEqual(conflict.status_code, 409)
                self.assertEqual(conflict.json["code"], "reply_busy")
            self.assertEqual(self.client.post("/regenerate", json=self.body).status_code, 409)
            greeting = self.client.post("/greet", json=self.body).get_json()
            self.assertEqual((greeting["ready"], greeting["busy"]), (False, True))
            reaction = self.client.post("/attachments/react", json={**self.body, "attachment_ids": [2]})
            self.assertTrue(reaction.get_json()["busy"])
            self.assertEqual(len(self.memory.load_memory_raw(self.conv)), 1)
            self.mirror.assert_not_called()
        finally:
            release.set()
            self.assertEqual(events(response)[-1]["phase"], "reply")
            response.close()
        self.assertFalse(self.status()["busy"])
        model.assert_called_once()
        self.assertEqual([call.args[1:] for call in self.mirror.call_args_list],
                         [("user", "Hello"), ("assistant", "こんにちは。")])

    def test_failed_or_timed_out_turn_releases_gate_without_mirroring(self):
        model = self.patch(self.chat, "getResponsePacked", side_effect=RuntimeError("offline"))
        self.assertEqual(events(self.client.post("/", json=self.body))[-1]["phase"], "error")
        self.assertFalse(self.status()["busy"])
        self.assertEqual(self.memory.load_memory_raw(self.conv), [])
        with patch.object(self.jobs, "REPLY_DEADLINE_S", new=-1):
            self.assertEqual(events(self.client.post("/", json=self.body))[-1]["phase"], "error")
        self.assertFalse(self.status()["busy"])
        self.assertEqual(self.memory.load_memory_raw(self.conv), [])
        model.assert_called_once()
        self.mirror.assert_not_called()

    def test_voice_first_admission_lasts_through_translation(self):
        self.patch(self.memory, "load_web_access", return_value=False)
        self.patch(self.chat, "getResponsePackedVoiceFirst", return_value=self.pack)
        self.patch(self.chat, "_translation_llm", return_value=object())
        self.patch(self.chat.voice_gate, "on_processor", return_value=False)
        started, release = threading.Event(), threading.Event()

        def translate(*args):
            started.set()
            if not release.wait(5):
                raise AssertionError("test did not release the translator")
            return "Hi."

        self.patch(self.chat, "_translate_reply_en", side_effect=translate)
        response = self.client.post("/", json=self.body, buffered=False)
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(self.status(self.body["request_id"])["busy"])
            self.assertEqual(self.client.post("/", json=self.body).status_code, 409)
            self.assertEqual(len(self.memory.load_memory_raw(self.conv)), 2)
            self.assertEqual(self.mirror.call_count, 2)
        finally:
            release.set()
            self.assertEqual(events(response)[-1]["phase"], "text")
            response.close()
        self.assertEqual(self.status(self.body["request_id"])["state"], "done")

    def test_old_job_cannot_release_its_successor(self):
        old = self.jobs.claim(self.conv)
        self.jobs.finish(old)
        new = self.jobs.claim(self.conv)
        self.addCleanup(self.jobs.finish, new)
        self.jobs.finish(old)
        self.assertIs(self.jobs.current(self.conv), new)

    def test_interrupted_id_is_not_run_again(self):
        self.memory.append_message("user", "Hello", self.conv, request_id=self.body["request_id"])
        model = self.patch(self.chat, "getResponsePacked", return_value=self.pack)
        self.assertEqual(self.status(self.body["request_id"])["state"], "interrupted")
        response = self.client.post("/", json=self.body)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["code"], "reply_interrupted")
        model.assert_not_called()

    def ask_again_url(self, message_id):
        return f"/conversations/{self.conv}/messages/{message_id}/ask-again"

    def test_ask_again_reuses_the_saved_row_and_its_latest_text(self):
        user_id = self.memory.append_message("user", "Original", self.conv, client="phone",
                                             request_id=self.body["request_id"])
        self.memory.update_message_content(user_id, "Edited question")
        self.memory.append_message("assistant", "Hang on.", self.conv, aside=True)
        self.memory.append_greeting_if_quiet(self.conv, "Hello", "こんにちは", user_id)
        model = self.patch(self.chat, "getResponsePacked", return_value=self.pack)

        reply = events(self.client.post(self.ask_again_url(user_id), json={}))[-1]
        self.assertEqual(reply["phase"], "reply")
        self.assertEqual(reply["user_id"], user_id)
        self.assertEqual(reply["conversation_id"], self.conv)
        model.assert_called_once()
        self.assertEqual(model.call_args.args[0][-1]["content"], "Edited question")
        history = self.memory.load_memory_raw(self.conv)
        self.assertEqual([row["id"] for row in history if row["role"] == "user"], [user_id])
        self.assertEqual(history[0]["client"], "phone")
        self.assertEqual(self.status(self.body["request_id"])["assistant_id"], reply["assistant_id"])
        self.assertEqual([call.args[1:] for call in self.mirror.call_args_list],
                         [("user", "Edited question"), ("assistant", "こんにちは。")])

    def test_touch_rows_do_not_claim_request_ids_or_block_ask_again(self):
        request_id = self.body["request_id"]
        user_id = self.memory.append_message("user", "Original", self.conv, client="phone",
                                             request_id=request_id)
        event_id, touch_id = self.memory.append_touch_reaction(
            self.conv, "head", "Tapped her head", "Oh!", "あっ。", after_user_id=user_id,
        )
        conn = self.memory._connect_db()
        try:
            conn.execute("UPDATE messages SET request_id = ? WHERE id = ?", (request_id, event_id))
            conn.execute("UPDATE messages SET reply_to = ? WHERE id = ?", (user_id, touch_id))
            conn.commit()
        finally:
            conn.close()

        self.assertEqual(self.memory.load_request_turn(self.conv, request_id), (user_id, None))
        self.assertIsNone(self.memory.load_unanswered_content(self.conv, event_id))
        # Touch bubbles are visible: the event row shows between the two.
        question, event, reaction = self.memory.load_memory_raw(self.conv)
        self.assertEqual((question["id"], question["client"], question["request_id"]),
                         (user_id, "phone", request_id))
        self.assertNotIn("is_touch", question)
        self.assertEqual((event["id"], event["is_touch"]), (event_id, True))
        self.assertEqual(reaction["id"], touch_id)
        self.assertTrue(reaction["is_touch"])

        model = self.patch(self.chat, "getResponsePacked", return_value=self.pack)
        reply = events(self.client.post(self.ask_again_url(user_id), json={}))[-1]
        self.assertEqual((reply["phase"], reply["user_id"]), ("reply", user_id))
        self.assertEqual(self.status(request_id)["assistant_id"], reply["assistant_id"])
        self.assertEqual(self.memory.get_message_before([reply["assistant_id"]], self.conv)["id"],
                         user_id)
        model.assert_called_once()

    def test_two_ask_again_requests_start_one_model_call(self):
        user_id = self.memory.append_message("user", "Legacy question", self.conv)
        started, release = threading.Event(), threading.Event()

        def generate(*args, **kwargs):
            started.set()
            if not release.wait(5):
                raise AssertionError("test did not release the model")
            return self.pack

        model = self.patch(self.chat, "getResponsePacked", side_effect=generate)
        response = self.client.post(self.ask_again_url(user_id), buffered=False)
        try:
            self.assertTrue(started.wait(2))
            conflict = self.client.post(self.ask_again_url(user_id))
            self.assertEqual(conflict.status_code, 409)
            self.assertEqual(conflict.json["code"], "reply_busy")
        finally:
            release.set()
            self.assertEqual(events(response)[-1]["user_id"], user_id)
            response.close()
        model.assert_called_once()
        self.assertEqual([row["role"] for row in self.memory.load_memory_raw(self.conv)],
                         ["user", "assistant"])

    def test_ask_again_refuses_answered_or_older_users(self):
        answered = self.memory.append_message("user", "Answered", self.conv)
        self.memory.append_message("assistant", "Reply", self.conv)  # legacy reply without a link
        model = self.patch(self.chat, "getResponsePacked", return_value=self.pack)
        conflict = self.client.post(self.ask_again_url(answered))
        self.assertEqual((conflict.status_code, conflict.json["code"]), (409, "reply_unavailable"))

        older = self.memory.append_message("user", "Older unanswered question", self.conv)
        self.memory.append_message("user", "Latest question", self.conv)
        self.assertEqual(self.client.post(self.ask_again_url(older)).status_code, 409)
        model.assert_not_called()

    def test_ask_again_voice_first_failure_keeps_original_user(self):
        user_id = self.memory.append_message("user", "Still saved", self.conv)
        self.patch(self.memory, "load_web_access", return_value=False)
        model = self.patch(self.chat, "getResponsePackedVoiceFirst", side_effect=RuntimeError("offline"))
        response = self.client.post(self.ask_again_url(user_id))
        self.assertEqual(response.status_code, 502)
        self.assertFalse(self.status()["busy"])
        self.assertEqual([row["id"] for row in self.memory.load_memory_raw(self.conv)], [user_id])
        self.mirror.assert_not_called()
        model.assert_called_once()

    def test_labels_live_only_in_response_wire_messages(self):
        from transcript_vector_index import _embedding_text, source_rows

        raw = [("Hello", "desktop"), ("こんにちは", "phone"), ("你好", "glasses")]
        tracks = [self.memory.append_message("user", value, self.conv, client=device)
                  for value, device in raw]
        self.memory.append_message("user", "Plain", self.conv, client="guess")
        history = self.memory.build_prompt_messages(conversation_id=self.conv)
        self.assertEqual([m["content"] for m in history], [v for v, _ in raw] + ["Plain"])
        self.assertTrue(all("(from:" not in value for value in history.summary.texts.values()))
        conn = self.memory._connect_db()
        try:
            embeds = {row["id"]: _embedding_text(row) for row in source_rows(conn, tracks)}
        finally:
            conn.close()
        self.assertEqual(embeds, dict(zip(tracks, (v for v, _ in raw))))
        packed = self.chat._ordered_prompt(
            self.chat._PACK_RULES, self.chat.NO_WEB_BLOCK, [], history,
            conversation_id=self.conv, label_clients=True)
        wire = self.chat.context_window.provider_messages(packed)
        self.assertEqual([m["content"] for m in wire if m["role"] == "user"],
                         [f"(from: {device})\n{value}" for value, device in raw] + ["Plain"])
        self.assertTrue(all("(from:" not in line for line in self.chat._voice_first_context_lines(history)))
        self.assertNotIn("client", self.memory.load_memory_raw(self.conv)[-1])
        devices = self.api.client_context
        self.assertIsNone(devices.valid_device(["phone"]))
        self.assertIsNone(devices.request_device("(from: fake)", {"Sec-CH-UA-Mobile": "?1"}))
        self.assertEqual(devices.request_device(None, {"Sec-CH-UA-Mobile": "?1"}), "phone")


class GreetingDeviceTests(GreetingTests):
    def test_tag_is_on_the_greeting_event_and_survives_regeneration(self):
        initial = _FakeLLM()
        _, row_id, _ = self.greet(initial, mode="poke", client="glasses", conversation_id=self.tab_a)
        self.assertEqual(self.memory.load_greeting_row(row_id)["client"], "glasses")
        self.assertTrue(initial.messages[-1]["content"].startswith("(from: glasses)\n"))
        regenerated = _FakeLLM(eng="Another hello.", jps="またね。")
        _, version_id, _ = self.regen(row_id, regenerated)
        self.assertEqual(self.memory.load_greeting_row(version_id)["client"], "glasses")
        self.assertTrue(regenerated.messages[-1]["content"].startswith("(from: glasses)\n"))
