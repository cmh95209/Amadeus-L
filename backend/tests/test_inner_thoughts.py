# -*- coding: utf-8 -*-
"""Her passing thoughts (inner_thoughts.py, 2026-12-23).

End to end against a stand-in model server on this PC (real HTTP requests, so
the exact prompts are compared), with a temp database:
  1. the reply request is byte-identical with the switch on and off;
  2. a shared thought arrives with the text; a private one only as "locked",
     and its text is in no answer the page can get;
  3. asking: yes opens it for good, no keeps it (again after more talk), an
     unclear or failed answer is no refusal;
  4. any failure of the thought never costs the reply;
  5. thoughts never go back into her prompts, memory upkeep or learning;
  6. reading labels and answers in every shape models write them.
"""
import contextlib
import io
import json
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import api  # noqa: E402
import call_log  # noqa: E402
import chat  # noqa: E402
import cm_bridge  # noqa: E402
import context_window  # noqa: E402
import display_lang  # noqa: E402
import google_tier  # noqa: E402
import inner_thoughts as inner  # noqa: E402
import llm  # noqa: E402
import memory as store  # noqa: E402
import thoughts  # noqa: E402

JA = "おかえり。今日は早かったのね。"
THOUGHT = "あ、ちょっと嬉しいかも。顔に出てないといいけど。"
WHY = "このくらいなら知られてもいいかな。"
EN_WHY = "I don't mind you knowing this much."
EN = {JA: "Welcome back. You're early today.", THOUGHT: "Oh, I'm a little happy. Hope it doesn't show."}
YES_LINE = "……しょうがないわね、少しだけよ。"
NO_LINE = "だめ。これは内緒。"


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.bodies = {"reply": [], "thought": [], "ask": [], "translation": []}
        self.thought = THOUGHT + "\nSHARE"
        self.join_translation = False
        self.answer = "YES\n" + YES_LINE
        self.status = {}
        self.delay = {}
        self.hold_thought = None


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        body = json.loads(raw)
        last = str(body["messages"][-1]["content"])
        server = self.server
        if "has just said her last line" in last:
            job, text = "thought", server.thought
        elif "kept this thought to herself" in last:
            job, text = "ask", server.answer
        elif "Japanese line she spoke:" in last:
            job = "translation"
            source = last.rpartition("Japanese line she spoke:")[2]
            text = next((en for ja, en in EN.items() if ja in source), "Fine, just a little.")
            if WHY in source:
                text = EN_WHY if THOUGHT not in source else text + (" " if server.join_translation else "\n") + EN_WHY
        else:
            job, text = "reply", JA
        server.bodies[job].append(raw)
        if job == "thought" and server.hold_thought is not None:
            server.hold_thought.wait(10)
        time.sleep(server.delay.get(job, 0))
        status = server.status.get(job, 200)
        if status != 200:
            self.send_response(status)
            self.end_headers()
            return
        base = {"id": "x", "created": 1, "model": "fake"}
        if body.get("stream"):
            chunks = [{**base, "object": "chat.completion.chunk", "choices": [
                {"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}]},
                {**base, "object": "chat.completion.chunk", "choices": [
                    {"index": 0, "delta": {}, "finish_reason": "stop"}]}]
            out = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
            kind = "text/event-stream"
        else:
            out = json.dumps({**base, "object": "chat.completion", "choices": [
                {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
            kind = "application/json"
        data = out.encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass   # the client gave up (a timeout test)


# Other test files leave their own copies in sys.modules, and the code under
# test imports late: it must meet the modules patched here.
_OWN_MODULES = {module.__name__: module for module in (
    api, call_log, chat, chat.builtin_llm, cm_bridge, context_window, display_lang,
    google_tier, inner, inner.reply_jobs, llm, store, thoughts)}


class _Home(unittest.TestCase):
    def setUp(self):
        own = patch.dict(sys.modules, _OWN_MODULES)
        own.start()
        self.addCleanup(own.stop)
        self._dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._dir.cleanup)
        home = Path(self._dir.name)
        self.server = _Server()
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        display_lang.set_path_for_tests(str(home / "language.txt"))
        self.addCleanup(display_lang.set_path_for_tests, None)

        def get_llm(_key, _model, *args, reasoning=None, single_call_timeout=None, **kwargs):
            return llm.get_llm_for(self.url, "k", "fake", reasoning="off", builtin=False)

        for p in (patch.object(store, "PATH_TO_MEMORY", str(home / "memory.db")),
                  patch.object(store, "PATH_TO_ACTIVE_CONV", str(home / "active_conversation.txt")),
                  patch.object(store, "load_web_access", return_value=False),
                  patch.object(store, "load_context_budget", return_value=60000),
                  patch.object(chat.builtin_llm, "load_config", return_value=None),
                  patch.object(chat, "get_llm", get_llm),
                  patch.object(llm, "context_limits", lambda *a, **k: context_window.ModelLimits(65536)),
                  patch.object(chat, "_right_now_note", return_value=True),
                  patch.object(chat, "_own_server_one_task", return_value=False),
                  patch.object(chat, "maybe_schedule_trust_rescore", lambda: None),
                  patch.object(chat, "_save_memory_turn", lambda *a, **k: None),
                  patch.object(chat, "_note_reply_feelings", lambda: None),
                  patch.object(cm_bridge, "CM_SIDECAR_URL", "http://127.0.0.1:0"),
                  patch.object(api, "has_api_key", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.conv = store.load_active_conversation()
        self.client = api.application.test_client()

    def send(self, text="ただいま"):
        turn = chat.getOutputPackedVoiceFirst(text, conversation_id=self.conv)
        self.assertTrue(turn._en_event.wait(20))
        self.settle(turn.assistant_id)
        return turn

    def settle(self, message_id):
        self.assertFalse(inner.wait(message_id, 20), "the thought never ended")

    def private(self):
        self.server.thought = f"{THOUGHT}\nPRIVATE\n{WHY}"
        return self.send().assistant_id

    def entry(self, message_id):
        row = store.load_inner_thought(message_id)
        return row[0] if row else None

    def field(self, message_id):
        return api._thoughts_field(message_id).get("inner_thought")

    def ask(self, message_id):
        return self.client.post(f"/messages/{message_id}/ask_thought", json={})


class ReplyTests(_Home):
    def test_her_reply_request_is_the_same_with_the_switch_on_and_off(self):
        clock = re.compile(rb"\d{1,2}:\d{2}")
        sent = []
        for on in (True, False):
            home = Path(self._dir.name) / str(on)
            home.mkdir()
            self.server.bodies["reply"].clear()
            with patch.object(store, "PATH_TO_MEMORY", str(home / "memory.db")), \
                    patch.object(store, "PATH_TO_ACTIVE_CONV", str(home / "active_conversation.txt")):
                self.conv = store.load_active_conversation()
                inner.save(on)
                self.send("ただいま")
                self.send("疲れたよ")
            sent.append([clock.sub(b"T", b) for b in self.server.bodies["reply"]])
        self.assertEqual(len(sent[0]), 2)
        self.assertTrue(sent[0] == sent[1], "the reply request changed")
        self.assertTrue(self.server.bodies["thought"])
        self.assertNotIn(json.dumps(THOUGHT)[1:-1].encode(), b"".join(sent[0]))
        self.assertNotIn(THOUGHT.encode(), b"".join(sent[0]))

    def test_the_thought_continues_the_prompt_the_reply_was_written_from(self):
        self.send()
        reply = json.loads(self.server.bodies["reply"][0])["messages"]
        body = json.loads(self.server.bodies["thought"][0])
        self.assertEqual(body["messages"][:len(reply)], reply)
        self.assertEqual([m["role"] for m in body["messages"][len(reply):]], ["assistant", "system"])
        self.assertEqual(body["messages"][-2]["content"], JA)
        self.assertNotIn("tools", body)      # plain text on local (REFERENCE 33)
        self.assertIn("Reply with ONLY her spoken Japanese line as plain text", json.dumps(body))

    def test_a_shared_thought_is_ready_with_the_text(self):
        turn = self.send()
        self.assertEqual(turn.wait_en(0), EN[JA])
        self.assertEqual(self.field(turn.assistant_id), {"locked": False, "text": EN[THOUGHT], "ja": THOUGHT})
        row = store.load_memory_raw(self.conv)[-1]
        self.assertEqual(row["inner_thought"]["text"], EN[THOUGHT])
        self.assertEqual(len(self.server.bodies["thought"]), 1)
        self.assertEqual(len(self.server.bodies["translation"]), 2)

    def test_a_failing_helper_leaves_her_thought_to_the_main_model(self):
        asked = []

        def translate(client, jps, _lines, **options):
            asked.append((client, options))
            if client == "helper":
                raise RuntimeError("down")
            return EN[jps]
        with patch.object(chat.helper_llm, "effective_mode", return_value="provider_model"), \
             patch.object(chat, "_translation_llm", return_value="helper"), \
             patch.object(chat, "get_llm", return_value="main"), \
             patch.object(chat, "_translate_reply_en", side_effect=translate), \
             patch("builtins.print"):
            self.assertEqual(inner._display(chat, THOUGHT), EN[THOUGHT])
        # Her words stay out of the log on both tries.
        self.assertEqual(asked, [("helper", {"log_text": False}), ("main", {"log_text": False})])

    def test_japanese_readers_need_no_translation(self):
        display_lang.set("ja")
        turn = self.send()
        self.assertEqual(self.field(turn.assistant_id)["text"], THOUGHT)
        self.assertEqual(self.server.bodies["translation"], [])

    def test_off_means_no_call_and_nothing_shown(self):
        turn = self.send()
        inner.save(False)
        self.assertIsNone(self.field(turn.assistant_id))
        self.assertNotIn("inner_thought", store.load_memory_raw(self.conv)[-1])
        later = self.send("また来たよ")
        self.assertEqual(len(self.server.bodies["thought"]), 1)
        self.assertIsNone(self.entry(later.assistant_id))
        inner.save(True)
        self.assertEqual(self.field(turn.assistant_id)["ja"], THOUGHT)   # kept while off

    def test_regenerate_and_single_call_write_one_too(self):
        first = self.send().assistant_id
        _pack, new_id = chat.regenerateReply(self.conv)
        self.assertNotEqual(first, new_id)
        self.settle(new_id)
        self.assertEqual(self.entry(new_id)["ja"], THOUGHT)
        self.server.thought = "猫の声、かわいかったな。\nSHARE"
        _pack, _user, her, _conv = chat.getOutputPacked("元気？", conversation_id=self.conv)
        self.settle(her)
        self.assertEqual(self.entry(her)["ja"], "猫の声、かわいかったな。")

    def test_her_last_thoughts_are_only_in_the_thought_request(self):
        self.send()
        self.send("疲れたよ")
        second = json.loads(self.server.bodies["thought"][1])["messages"]
        self.assertIn(THOUGHT, second[-1]["content"])
        for body in self.server.bodies["reply"] + self.server.bodies["translation"][-1:]:
            self.assertNotIn(THOUGHT, json.dumps(json.loads(body), ensure_ascii=False).replace(
                "Japanese line she spoke:\\n" + THOUGHT, ""))

    def test_a_cloud_request_ends_on_a_user_message(self):
        # Gemini refuses a prompt that ends on her own line plus a system note.
        self.server.thought = "見られたら恥ずかしいな。\nPRIVATE"
        with patch.object(chat, "_is_local", return_value=False):
            turn = self.send()
            body = json.loads(self.server.bodies["thought"][0])
            self.assertEqual([m["role"] for m in body["messages"][-2:]], ["assistant", "user"])
            with patch.object(chat, "_invoke_prompt", side_effect=RuntimeError) as asked:
                with self.assertRaises(RuntimeError):
                    inner.ask(turn.assistant_id)
        roles = [m["role"] for m in asked.call_args.args[1] if m["role"] != "system"]
        self.assertEqual(roles[-1], "user")

    def test_a_failed_asking_never_quotes_the_request(self):
        self.server.thought = "見られたら恥ずかしいな。\nPRIVATE"
        turn = self.send()
        with patch.object(chat, "_invoke_prompt", side_effect=RuntimeError("bad input: 見られたら恥ずかしいな。")):
            answer = self.client.post(f"/messages/{turn.assistant_id}/ask_thought")
        self.assertEqual(answer.status_code, 502)
        self.assertNotIn("恥ずかしい", json.dumps(answer.get_json(), ensure_ascii=False))
        self.assertTrue(self.field(turn.assistant_id)["can_ask"])

    def test_an_edited_line_loses_its_thought(self):
        turn = self.send()
        inner.forget(turn.assistant_id)
        self.assertIsNone(self.entry(turn.assistant_id))
        self.assertIsNone(self.field(turn.assistant_id))
        self.assertEqual(store.recent_inner_thoughts(self.conv, turn.assistant_id + 1, 4), [])

    def test_failures_never_cost_the_reply(self):
        for name, setup in {
                "error": lambda: self.server.status.update(thought=500),
                "refused": lambda: self.server.status.update(thought=400),
                "empty": lambda: setattr(self.server, "thought", ""),
                "english": lambda: setattr(self.server, "thought", "I cannot help with that.\nSHARE"),
                "label only": lambda: setattr(self.server, "thought", "PRIVATE"),
                "an echo": lambda: setattr(self.server, "thought", JA + "\nSHARE"),
                "a loop": lambda: setattr(self.server, "thought", "嬉しいな。" * 200 + "\nSHARE")}.items():
            with self.subTest(name):
                self.server.status.clear()
                self.server.thought = THOUGHT + "\nSHARE"
                setup()
                turn = self.send()
                self.assertEqual(turn.wait_en(0), EN[JA])
                self.assertFalse(turn.en_failed)
                self.assertIsNone(self.entry(turn.assistant_id))
                self.assertIsNone(self.field(turn.assistant_id))

    def test_the_same_thought_again_is_not_kept(self):
        self.send()
        turn = self.send("疲れたよ")
        self.assertIsNone(self.entry(turn.assistant_id))
        self.assertEqual(len(self.server.bodies["thought"]), 1 + inner.ATTEMPTS)

    def test_the_built_in_model_is_not_shown_her_last_thoughts(self):
        self.send()
        self.server.thought = "猫の声、かわいかったな。\nSHARE"
        with patch.object(inner.builtin_llm, "active", return_value=True), \
                patch.object(inner, "_main_is_local", return_value=False):
            self.send("疲れたよ")
        self.assertNotIn(THOUGHT, json.loads(self.server.bodies["thought"][1])["messages"][-1]["content"])

    def test_an_unusable_answer_is_asked_for_once_more(self):
        self.server.thought = "hm"
        self.send()
        self.assertEqual(len(self.server.bodies["thought"]), inner.ATTEMPTS)

    def test_a_slow_thought_does_not_hold_her_message(self):
        self.server.delay["thought"] = 3
        with patch.object(inner, "THOUGHT_TIMEOUT_LOCAL_S", 0.4):
            started = time.monotonic()
            turn = self.send()
            took = time.monotonic() - started
        self.assertLess(took, 2.5)
        self.assertEqual(turn.wait_en(0), EN[JA])
        self.assertIsNone(self.entry(turn.assistant_id))

    def test_her_text_never_waits_and_the_page_fetches_it_later(self):
        # Release the fake answer only when the page actually asks for it.
        # A busy runner cannot let the thought beat the pending-state checks.
        gate = self.server.hold_thought = threading.Event()
        self.addCleanup(gate.set)
        wait = inner.wait

        def page_waits(message_id, seconds):
            gate.set()
            return wait(message_id, seconds)

        for own_server in (True, False):
            with self.subTest(own_server=own_server), \
                    patch.object(inner, "_main_is_local", return_value=own_server):
                self.server.thought = ("猫の声、かわいかったな。" if own_server else THOUGHT) + "\nSHARE"
                gate.clear()
                turn = chat.getOutputPackedVoiceFirst("ただいま", conversation_id=self.conv)
                self.assertTrue(turn._en_event.wait(5))
                her = turn.assistant_id
                self.assertEqual(api._thoughts_field(her), {"inner_thought_pending": True})
                self.assertTrue(store.load_memory_raw(self.conv)[-1]["inner_thought_pending"])
                with patch.object(inner, "wait", page_waits):
                    got = self.client.get(f"/messages/{her}/inner_thought").get_json()
                self.assertTrue(gate.is_set())
                self.assertFalse(got["inner_thought"]["locked"])
                self.assertNotIn("inner_thought_pending", got)
        gate.clear()
        with patch.object(inner, "PAGE_WAIT_S", 0.05):
            turn = chat.getOutputPackedVoiceFirst("疲れたよ", conversation_id=self.conv)
            self.assertTrue(turn._en_event.wait(20))
            got = self.client.get(f"/messages/{turn.assistant_id}/inner_thought").get_json()
            self.assertEqual(got, {"assistant_id": turn.assistant_id, "inner_thought_pending": True})
        gate.set()
        self.settle(turn.assistant_id)

    def test_a_hung_cloud_request_is_sent_once_more(self):
        import summary_policy
        self.server.delay = {"thought": 1.5}
        real = time.sleep

        def first_hangs(seconds):
            self.server.delay = {}
            real(seconds)
        with patch.object(chat, "_is_local", return_value=False), \
                patch.object(summary_policy, "is_main_local_provider", return_value=False), \
                patch.object(inner, "CLOUD_TRY_S", 0.5), \
                patch.object(inner, "TRANSLATION_TRY_S", 0.5), patch.object(time, "sleep", first_hangs):
            context = type("Context", (), {"last_wire": [{"role": "user", "content": "ただいま"}]})()
            her = store.append_message("assistant", EN[JA], conversation_id=self.conv, japanese=JA)
            inner.start(context, JA, her, self.conv)
            self.settle(her)
            self.assertEqual(self.entry(her)["text"], EN[THOUGHT])
            self.assertEqual(len(self.server.bodies["thought"]), 2)
            self.server.delay = {"translation": 1.5}
            self.assertEqual(inner._display(chat, THOUGHT), EN[THOUGHT])

    def late(self, status=500, waits=(0.4, 0.8), local=False):
        """A thought whose first try fails; returns her message id at once."""
        import summary_policy
        self.waiting = threading.Event()
        test = self

        class Writing(inner._Writing):
            def __init__(self):
                super().__init__()
                real = self.wake.wait

                def wait(seconds):
                    test.waiting.set()
                    return real(seconds)
                self.wake.wait = wait
        self.server.status = {"thought": status}
        for p in (patch.object(chat, "_is_local", return_value=local),
                  patch.object(summary_policy, "is_main_local_provider", return_value=False),
                  patch.object(inner, "_Writing", Writing),
                  patch.object(inner, "_trouble_at", float("-inf")),
                  patch.object(inner, "SHARED_TROUBLE_S", 0),
                  patch.object(inner, "RETRY_AFTER_S", waits)):
            p.start()
            self.addCleanup(p.stop)
        context = type("Context", (), {"last_wire": [{"role": "user", "content": "ただいま"}]})()
        her = store.append_message("assistant", EN[JA], conversation_id=self.conv, japanese=JA)
        inner.start(context, JA, her, self.conv)
        return her

    def failed_once(self, her):
        """Wait until the first try is over and the quiet wait has begun."""
        until = time.monotonic() + 15
        while time.monotonic() < until and not self.waiting.is_set():
            time.sleep(0.01)
        self.assertTrue(self.waiting.is_set())
        self.assertTrue(inner.is_pending(her))
        return len(self.server.bodies["thought"])

    def test_after_cloud_trouble_it_comes_late(self):
        her = self.late(waits=(1.5, 3))
        self.failed_once(her)
        with patch.object(inner, "wait", side_effect=AssertionError("held")):
            body = self.client.get(f"/messages/{her}/inner_thought?wait=0").get_json()
        self.assertTrue(body["inner_thought_pending"])
        self.server.status = {}
        self.settle(her)
        self.assertEqual(self.entry(her)["text"], EN[THOUGHT])

    def test_it_gives_up_after_the_last_try(self):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            her = self.late(waits=(0.05, 0.1))
            self.settle(her)
        self.assertEqual(len(self.server.bodies["thought"]), 3)
        self.assertIsNone(self.entry(her))
        self.assertRegex(said.getvalue(), rf"none for message {her} \(\w*Error\)")

    def test_late_tries_share_one_failure(self):
        """Cloud down for many lines: one request a round, not one per line."""
        calls = []

        def down(*args, later=False):
            calls.append(later)
            raise inner._TryLater from TimeoutError()
        with patch.object(inner, "_ask_model", down):
            first = self.late(waits=(0.6,))
            with patch.object(inner, "SHARED_TROUBLE_S", 30):
                context = type("Context", (), {"last_wire": [{"role": "user", "content": "ただいま"}]})()
                more = [store.append_message("assistant", EN[JA], conversation_id=self.conv, japanese=JA)
                        for _ in range(3)]
                for her in more:
                    inner.start(context, JA, her, self.conv)
                for her in (first, *more):
                    self.settle(her)
        self.assertEqual((calls.count(False), calls.count(True)), (4, 1))

    def test_the_page_waits_longer_than_the_last_try(self):
        source = (Path(__file__).resolve().parents[2] / "frontend/src/innerThought.ts").read_text(encoding="utf-8")
        minutes = int(re.search(r"GIVE_UP_MS = (\d+) \* 60_000", source).group(1))
        worst = 2 * inner.THOUGHT_TIMEOUT_CLOUD_S + inner.RETRY_AFTER_S[-1] + 4 * inner.TRANSLATION_TIMEOUT_S
        self.assertGreater(minutes * 60, worst)
        self.assertGreaterEqual(inner.RETRY_AFTER_S[-1], 3600)      # MH 2026-12-23: up to an hour
        self.assertEqual(list(inner.RETRY_AFTER_S), sorted(inner.RETRY_AFTER_S))

    def test_a_refused_key_or_a_local_server_is_not_tried_again(self):
        for status, local in ((401, False), (400, False), (500, True)):
            with self.subTest(status=status, local=local):
                her = self.late(status, waits=(30, 60), local=local)
                started = time.monotonic()
                self.settle(her)
                self.assertLess(time.monotonic() - started, 15)
                self.assertIsNone(self.entry(her))

    def test_no_later_try_for_a_line_that_changed_or_with_the_switch_off(self):
        def delete(her):
            with closing(sqlite3.connect(store.PATH_TO_MEMORY)) as db:
                db.execute("DELETE FROM messages WHERE id = ?", (her,))
                db.commit()

        def replace(her):
            with closing(sqlite3.connect(store.PATH_TO_MEMORY)) as db:
                db.execute("UPDATE messages SET active = 0 WHERE id = ?", (her,))
                db.commit()

        def local(her):
            p = patch.object(chat, "_is_local", return_value=True)
            p.start()
            self.addCleanup(p.stop)
        for name, change, waits in (("rewritten", inner.forget, (30, 60)), ("deleted", delete, (1, 2)), ("other version", replace, (1, 2)),
                                    ("switch off", lambda her: inner.save(False), (1, 2)),
                                    ("now local", local, (1, 2))):
            with self.subTest(name):
                self.server.bodies["thought"].clear()
                her = self.late(waits=waits)
                before = self.failed_once(her)
                self.server.status = {}
                change(her)
                self.settle(her)
                self.assertEqual(len(self.server.bodies["thought"]), before)
                self.assertIsNone(self.entry(her))
                inner.save(True)

    def test_what_counts_as_passing_trouble(self):
        def error(status=None, name="E"):
            exc = type(name, (Exception,), {})("x")
            if status:
                exc.status_code = status
            return exc
        for exc, want in ((TimeoutError(), True), (error(503), True), (error(429), True), (error(400), False),
                          (error(403), False), (error(name="APIConnectionError"), True), (ValueError(), False),
                          (inner.reply_jobs.Cancelled(), False),
                          (ValueError({"message": "upstream", "code": 502}), True),
                          (ValueError({"message": "bad", "code": 400}), False),
                          (inner.chatgpt_llm.ChatGPTError(inner.chatgpt_llm.LIMIT), False),
                          (inner.chatgpt_llm._passing("down"), True),
                          (type("Quota", (Exception,), {"status_code": 429})("GenerateRequestsPerDay"), False)):
            self.assertEqual(inner._passing_trouble(exc), want, repr(exc))

    def test_chatgpt_being_down_is_passing_but_its_limits_are_not(self):
        from langchain_core.messages import HumanMessage
        gpt = inner.chatgpt_llm

        def answer(status, body=None, events=()):
            lines = [part for event in events for part in (b"data: " + json.dumps(event).encode(), b"")]
            return type("R", (), {"status_code": status, "json": lambda self: body or {},
                                  "iter_lines": lambda self, *a, **k: iter(lines), "headers": {}, "encoding": "utf-8",
                                  "__enter__": lambda self: self, "__exit__": lambda self, *a: None})()

        def failed(code, kind="response.failed"):
            return answer(200, events=[{"type": kind, "response": {"error": {"code": code, "message": "m"}}}])
        limit = {"error": {"code": "subscription_sharing_usage_limit_exceeded"}}
        cases = (("down", gpt.requests.ConnectionError(), True), ("503", answer(503), True), ("ended early", answer(200), True),
                 ("server_error", failed("server_error"), True), ("400", answer(400), False), ("limit", answer(429, limit), False),
                 ("policy", failed("content_policy"), False),
                 ("incomplete", failed("server_error", "response.incomplete"), False))
        client = gpt.ChatGPTClient(model="m", plan_model="m", plan_timeout=5, single_call=True, use_responses_api=False,
                                   max_retries=0, base_url="https://api.openai.com/v1", api_key="unused")
        for name, result, want in cases:
            def post(*_a, **_k):
                if isinstance(result, Exception):
                    raise result
                return result
            with self.subTest(name), patch.object(gpt.requests, "post", post), patch.object(gpt, "_check_background"), \
                    patch.object(gpt.chatgpt_auth, "access_token", return_value="t"), \
                    patch.object(gpt, "_supported_level", return_value="low"), patch.object(gpt, "_update_pause"), \
                    patch("builtins.print"):
                with self.assertRaises(gpt.ChatGPTError) as caught:
                    client._generate([HumanMessage(content="u")])
                self.assertEqual(inner._passing_trouble(caught.exception), want)

    def test_a_late_try_that_is_running_is_not_dropped(self):
        seen, run = [], inner._Writing()

        def late(*_args):
            seen.append(run.waiting)
            return None

        def first(*_args, **_kwargs):
            raise inner._TryLater from TimeoutError("x")
        with patch.dict(inner._writing, {1: run}, clear=True), patch.object(inner, "_ask_model", first), \
                patch.object(inner, "_late_try", late), patch.object(inner, "RETRY_AFTER_S", (0.05,)), \
                patch.object(inner, "_wait_in_line", wraps=inner._wait_in_line) as lined, patch("builtins.print"):
            inner._write(chat, run, [], JA, 1, self.conv)
        self.assertEqual((seen, lined.call_count), ([False], 1))

    def test_only_the_newest_lines_keep_waiting(self):
        runs = [inner._Writing() for _ in range(inner.WAITING_KEPT + 2)]
        with patch.dict(inner._writing, dict(enumerate(runs)), clear=True):
            for run in runs:
                inner._wait_in_line(run)
        self.assertEqual([r.dropped for r in runs], [True, True] + [False] * inner.WAITING_KEPT)
        self.assertEqual([r.wake.is_set() for r in runs], [r.dropped for r in runs])

    def test_one_slot_server_translates_her_text_first(self):
        self.server.delay["translation"] = 0.5
        with patch.object(inner, "_main_is_local", return_value=True):
            turn = chat.getOutputPackedVoiceFirst("ただいま", conversation_id=self.conv)
            time.sleep(0.25)
            self.assertEqual(self.server.bodies["thought"], [])
            self.assertTrue(turn._en_event.wait(20))
            self.settle(turn.assistant_id)
        self.assertEqual(len(self.server.bodies["thought"]), 1)

    def test_the_next_message_goes_before_a_thought_on_a_one_task_server(self):
        for one_task, stage in ((True, "thought"), (True, "translation"), (False, "thought")):
            with self.subTest(one_task=one_task, stage=stage), \
                    patch.object(chat, "_own_server_one_task", return_value=one_task):
                self.server.delay = {stage: 2}
                self.server.bodies[stage].clear()
                context = type("Context", (), {"last_wire": [{"role": "user", "content": "ただいま"}]})()
                her = store.append_message("assistant", EN[JA], conversation_id=self.conv, japanese=JA)
                inner.start(context, JA, her, self.conv)
                until = time.monotonic() + 10
                while not self.server.bodies[stage] and time.monotonic() < until:
                    time.sleep(0.02)
                self.assertTrue(self.server.bodies[stage])
                started = time.monotonic()
                job = inner.reply_jobs.claim(self.conv)
                try:
                    self.settle(her)
                finally:
                    inner.reply_jobs.finish(job)
                if one_task:
                    self.assertLess(time.monotonic() - started, 1.5)
                    self.assertIsNone(self.entry(her))
                else:
                    self.assertEqual(self.entry(her)["ja"], THOUGHT)
                self.assertEqual(inner.reply_jobs._yielding, set())
        self.server.delay = {}

    def test_the_built_in_model_gives_way_to_the_next_message_too(self):
        # Its two tasks share one context: a thought still being written
        # could leave no room for the reply to a quick next message.
        self.server.delay = {"thought": 2}
        context = type("Context", (), {"last_wire": [{"role": "user", "content": "ただいま"}]})()
        her = store.append_message("assistant", EN[JA], conversation_id=self.conv, japanese=JA)
        with patch.object(inner.builtin_llm, "active", return_value=True):
            inner.start(context, JA, her, self.conv)
            until = time.monotonic() + 10
            while not self.server.bodies["thought"] and time.monotonic() < until:
                time.sleep(0.02)
            self.assertTrue(self.server.bodies["thought"])
            started = time.monotonic()
            job = inner.reply_jobs.claim(self.conv)
            try:
                self.settle(her)
            finally:
                inner.reply_jobs.finish(job)
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertIsNone(self.entry(her))
        self.assertEqual(inner.reply_jobs._yielding, set())
        self.server.delay = {}

    def test_a_reply_already_waiting_goes_before_a_new_thought(self):
        # A touch queued while her line was still being written: its prompt
        # must not share the built-in model's context with that line's thought.
        jobs = inner.reply_jobs
        context = type("Context", (), {"last_wire": [{"role": "user", "content": "ただいま"}]})()
        for waiting in (True, False):
            with self.subTest(waiting=waiting), \
                    patch.object(inner.builtin_llm, "active", return_value=True):
                self.server.bodies["thought"].clear()
                her = store.append_message("assistant", EN[JA], conversation_id=self.conv, japanese=JA)
                own = jobs.claim(self.conv)
                touch = jobs.Job(self.conv, None, None)
                if waiting:
                    jobs.cancellable(touch, None)
                try:
                    with jobs.work(own):       # her own reply never counts
                        inner.start(context, JA, her, self.conv)
                    self.settle(her)
                finally:
                    jobs.finish(touch)
                    jobs.finish(own)
                self.assertEqual(len(self.server.bodies["thought"]), 0 if waiting else 1)
                self.assertEqual(self.entry(her) is None, waiting)

    def test_thoughts_wait_for_the_translation_on_every_local_model(self):
        import summary_policy
        for local in (True, False):
            with self.subTest(local=local), \
                    patch.object(summary_policy, "is_main_local_provider", return_value=local):
                self.assertEqual(inner._main_is_local(), local)

    def test_a_message_before_the_thought_was_even_asked_for_drops_it(self):
        after = threading.Event()
        context = type("Context", (), {"last_wire": [{"role": "user", "content": "ただいま"}]})()
        her = store.append_message("assistant", EN[JA], conversation_id=self.conv, japanese=JA)
        with patch.object(chat, "_own_server_one_task", return_value=True), \
                patch.object(inner, "_main_is_local", return_value=True):
            inner.start(context, JA, her, self.conv, after=after)
            inner.reply_jobs.finish(inner.reply_jobs.claim(self.conv))
            after.set()
            self.settle(her)
        self.assertEqual(self.server.bodies["thought"], [])
        self.assertIsNone(self.entry(her))

    def test_a_thought_saved_while_the_chat_loads_is_still_announced(self):
        her = self.send().assistant_id
        store.set_inner_thought(her, None)     # as read just before it was saved
        with patch.object(inner, "pending_ids", return_value={her}):
            self.assertTrue(store.load_memory_raw(self.conv)[-1]["inner_thought_pending"])

    def test_a_line_rewritten_meanwhile_gets_no_old_thought(self):
        self.server.delay["thought"] = 0.6
        turn = chat.getOutputPackedVoiceFirst("ただいま", conversation_id=self.conv)
        self.assertTrue(turn._en_event.wait(20))
        inner.forget(turn.assistant_id)
        self.settle(turn.assistant_id)
        self.assertIsNone(self.entry(turn.assistant_id))
        self.assertEqual(self.client.get(f"/messages/{turn.assistant_id}/inner_thought").get_json(),
                         {"assistant_id": turn.assistant_id})

    def test_why_she_shares_it_comes_in_the_same_two_calls(self):
        self.server.thought = f"{THOUGHT}\nSHARE\n{WHY}"
        field = self.field(self.send().assistant_id)
        self.assertEqual((field["text"], field["reason"], field["reason_ja"]), (EN[THOUGHT], EN_WHY, WHY))
        self.assertEqual(len(self.server.bodies["thought"]), 1)
        self.assertEqual(len(self.server.bodies["translation"]), 2)   # her line, then both together

    def test_a_merged_translation_is_done_apart(self):
        self.server.join_translation = True
        self.server.thought = f"{THOUGHT}\nSHARE\n{WHY}"
        field = self.field(self.send().assistant_id)
        self.assertEqual((field["text"], field["reason"]), (EN[THOUGHT], EN_WHY))

    def test_a_bad_reason_never_costs_the_thought(self):
        for i, bad in enumerate(("……", "Because I like you.", "だからSHAREにしたの。", "あ、" * 300)):
            with self.subTest(bad[:20]):
                store.set_inner_thought(self.send().assistant_id, None)
                self.server.thought = f"{THOUGHT}\nSHARE\n{bad}"
                field = self.field(her := self.send().assistant_id)
                self.assertEqual(field, {"locked": False, "text": EN[THOUGHT], "ja": THOUGHT})
                store.set_inner_thought(her, None)


class OtherLineTests(_Home):
    """Greetings, touches and attachment reactions have one too."""

    def check(self, message_id, *, job="thought"):
        self.settle(message_id)
        self.assertEqual(self.entry(message_id)["ja"], THOUGHT)
        self.assertEqual(len(self.server.bodies["thought"]), 1)
        asked = json.loads(self.server.bodies["thought"][0])["messages"]
        said = json.loads(self.server.bodies["reply"][-1])["messages"]
        self.assertEqual(asked[:len(said)], said)     # continues the prompt of that line
        self.assertEqual(asked[len(said)]["content"], JA)

    def test_greetings_and_their_new_versions(self):
        store.append_message("user", "またね", conversation_id=self.conv)
        store.append_message("assistant", "See you.", conversation_id=self.conv, japanese="またね。")
        for mode in ("startup", "poke", "wake", "restart", "switch"):
            with self.subTest(mode), patch.object(chat, "_greeting_time_lie_check", return_value=None):
                self.server.bodies["thought"].clear()
                _pack, her, _conv = chat.generate_greeting(mode, self.conv)
                self.check(her)
                store.set_inner_thought(her, None)
        self.server.bodies["thought"].clear()
        with patch.object(chat, "_greeting_time_lie_check", return_value=None):
            _pack, again, _conv = chat.regenerate_greeting(her)
        self.check(again)

    def test_a_fixed_greeting_line_has_none(self):
        with patch.object(chat, "_greeting_time_lie_check", return_value="wrong gap"):
            _pack, her, _conv = chat.generate_greeting("startup", self.conv)
        self.settle(her)
        self.assertEqual(self.server.bodies["thought"], [])

    def test_natural_touches(self):
        store.append_message("user", "おはよう", conversation_id=self.conv)
        pack, _event = chat.generate_touch_pack(
            self.conv, lambda planned=None: (1, "(The user pats your head.)") if planned is None else None,
            time.monotonic() + 30)
        _event_id, her = store.append_touch_reaction(
            self.conv, "head", "(The user pats your head.)", pack.assistant_reply_ENG, pack.assistant_reply_JPS)
        chat.start_touch_thought(her, self.conv, pack)
        self.check(her)

    def test_attachment_reactions(self):
        store.append_message("user", "見て", conversation_id=self.conv)
        ctx = store.build_prompt_messages(conversation_id=self.conv, proactive=True)
        with patch.object(chat.attachments, "note_reaction"):
            _pack, her, _conv = chat._attach_line(self.conv, ctx, "(A picture is attached: cat.png)",
                                                  chat.ATTACH_REACTION_INSTRUCTION)
        self.check(her)

    def test_off_means_none(self):
        inner.save(False)
        _pack, her, _conv = chat.generate_greeting("startup", self.conv)
        self.assertFalse(inner.is_pending(her))
        self.assertEqual(self.server.bodies["thought"], [])


class NoThoughtTests(_Home):
    def test_no_thought_behind_a_line_the_app_wrote(self):
        with patch.object(thoughts, "shown_line_fixed", return_value=True):
            turn = self.send()
        self.assertEqual(self.server.bodies["thought"], [])
        self.assertIsNone(self.entry(turn.assistant_id))

    def test_a_failed_translation_shows_her_japanese(self):
        with patch.object(inner, "_display", return_value=""):
            turn = self.send()
        self.assertEqual(self.field(turn.assistant_id)["text"], THOUGHT)


class PrivateTests(_Home):
    def test_asking_starts_like_her_last_message(self):
        starts = []
        for web in (True, False):
            with self.subTest(web=web), patch.object(store, "load_web_access", return_value=web):
                self.server.thought = f"{THOUGHT if web else '今日は少し寒いから、温かいお茶でも淹れようかしら。'}\nPRIVATE\n{WHY}"
                self.client.post("/", json={"message": "ただいま", "conversation_id": self.conv}).get_data()
                her = store.load_memory_raw(self.conv)[-1]["id"]
                self.settle(her)
                self.server.answer = "NO\n" + NO_LINE
                self.assertEqual(self.ask(her).status_code, 200)
                reply = json.loads(self.server.bodies["reply"][-1])["messages"]
                asked = json.loads(self.server.bodies["ask"][-1])["messages"]
                self.assertEqual(asked[0], reply[0])
                starts.append(reply[0])
        self.assertNotEqual(*starts)      # web access really changed the start

    def test_the_private_text_is_in_no_answer_to_the_page(self):
        self.server.delay["thought"] = 1     # her line reaches the page first
        self._private_stays_private('"inner_thought_pending": true')

    def test_nor_when_the_thought_is_ready_before_the_answer(self):
        start = inner.start

        def finished(context, line, message_id, conv, after=None):
            start(context, line, message_id, conv)
            inner.wait(message_id, 20)
        with patch.object(inner, "start", finished):
            self._private_stays_private('"inner_thought": {"locked": true')

    def _private_stays_private(self, told):
        with patch("builtins.print") as log:
            self.server.thought = f"{THOUGHT}\nPRIVATE\n{WHY}"
            events = self.client.post("/", json={"message": "ただいま", "conversation_id": self.conv,
                                                 "voice_early": True}).get_data(as_text=True)
            self.settle(store.load_memory_raw(self.conv)[-1]["id"])
        self.assertIn(told, events)
        history = self.client.post("/getMemory", json={"conversation_id": self.conv}).get_data(as_text=True)
        her = store.load_memory_raw(self.conv)[-1]["id"]
        self.assertEqual(self.field(her), {"locked": True, "refused": False, "can_ask": True})
        self.server.answer = "NO\n" + NO_LINE
        refused = self.ask(her).get_data(as_text=True)
        logged = "\n".join(str(call) for call in log.call_args_list)
        for where, text in {"events": events, "history": history, "refused": refused, "log": logged,
                            "field": json.dumps(self.field(her))}.items():
            for secret in (THOUGHT, EN[THOUGHT], THOUGHT[:8], WHY, EN_WHY, "reason\":"):
                self.assertNotIn(secret, text, where)
                self.assertNotIn(json.dumps(secret)[1:-1], text, where)
        # Not even translated before she opens it.
        self.assertNotIn(json.dumps(THOUGHT)[1:-1], str(self.server.bodies["translation"]))
        self.assertEqual(self.entry(her)["ja"], THOUGHT)

    def test_a_line_edited_while_she_decides_gets_no_old_thought(self):
        for answer in ("YES\n" + YES_LINE, "NO\n" + NO_LINE):
            with self.subTest(answer[:3]):
                her = self.private()
                self.server.answer = answer
                self.server.bodies["ask"].clear()
                self.server.delay = {"ask": 0.6}
                got = []
                asking = threading.Thread(target=lambda: got.append(self.ask(her)))
                asking.start()
                until = time.monotonic() + 10
                while not self.server.bodies["ask"] and time.monotonic() < until:
                    time.sleep(0.02)
                inner.forget(her)
                asking.join(20)
                self.server.delay = {}
                self.assertEqual(got[0].status_code, 409)
                self.assertNotIn(THOUGHT, got[0].get_data(as_text=True))
                self.assertIsNone(self.entry(her))

    def test_yes_opens_it_for_good_and_adds_nothing_to_the_chat(self):
        her = self.private()
        before = len(store.load_memory_raw(self.conv))
        shown = self.ask(her).get_json()["inner_thought"]
        self.assertEqual((shown["locked"], shown["opened"], shown["text"]), (False, True, EN[THOUGHT]))
        self.assertEqual((shown["reason"], shown["reason_ja"]), (EN_WHY, WHY))   # only now
        self.assertEqual(shown["answer_ja"], YES_LINE)
        self.assertEqual(self.field(her), shown)
        self.assertEqual(self.ask(her).get_json()["inner_thought"], shown)   # no second asking
        self.assertEqual(len(self.server.bodies["ask"]), 1)
        self.assertEqual(len(store.load_memory_raw(self.conv)), before)

    def test_no_keeps_it_until_the_talk_moved_on(self):
        her = self.private()
        self.server.answer = "NO\n「" + NO_LINE + "」"
        shown = self.ask(her).get_json()["inner_thought"]
        self.assertEqual((shown["locked"], shown["refused"], shown["can_ask"]), (True, True, False))
        self.assertEqual(shown["answer_ja"], NO_LINE)
        self.assertEqual(self.ask(her).status_code, 409)
        self.assertEqual(len(self.server.bodies["ask"]), 1)
        for i in range(inner.ASK_AGAIN_AFTER):
            store.append_message("user", f"話{i}", conversation_id=self.conv)
        self.assertTrue(self.field(her)["can_ask"])
        self.server.answer = "YES\n" + YES_LINE
        self.assertFalse(self.ask(her).get_json()["inner_thought"]["locked"])

    def test_unclear_or_failed_is_not_a_refusal(self):
        her = self.private()
        self.server.answer = "うーん、どうしようかな。"
        self.assertGreaterEqual(self.ask(her).status_code, 400)
        self.server.status["ask"] = 400
        answer = self.ask(her)
        self.assertGreaterEqual(answer.status_code, 400)
        self.assertNotIn(THOUGHT[:8], answer.get_data(as_text=True))
        self.assertEqual(self.field(her), {"locked": True, "refused": False, "can_ask": True})

    def test_a_refusal_that_quotes_the_thought_is_dropped(self):
        her = self.private()
        self.server.answer = "NO\n「" + THOUGHT + "」なんて言えないわ。"
        shown = self.ask(her).get_json()["inner_thought"]
        self.assertEqual((shown["refused"], shown["answer"], shown["answer_ja"]), (True, "", ""))

    def test_two_askings_at_once(self):
        her = self.private()
        self.server.delay["ask"] = 1
        got = []
        first = threading.Thread(target=lambda: got.append(self.ask(her).status_code))
        first.start()
        time.sleep(0.4)
        self.assertEqual(api.application.test_client().post(f"/messages/{her}/ask_thought").status_code, 409)
        first.join()
        self.assertEqual(got, [200])

    def test_nothing_to_ask_about(self):
        self.assertEqual(self.ask(9999).status_code, 404)
        user = store.append_message("user", "x", conversation_id=self.conv)
        self.assertEqual(self.ask(user).status_code, 404)
        her = self.private()
        inner.save(False)
        self.assertEqual(self.ask(her).status_code, 400)


class NeverBackTests(_Home):
    def test_prompts_memory_and_learning_never_carry_it(self):
        her = self.private()
        self.assertEqual(self.entry(her)["ja"], THOUGHT)
        for got in (store.load_memory_raw(self.conv, for_learning=True),
                    list(store.build_prompt_messages(conversation_id=self.conv)),
                    store.load_last_assistant_line(self.conv)):
            self.assertNotIn(THOUGHT, repr(got))

    def test_its_reasoning_is_never_collected(self):
        for job in ("inner_thought", "thought_ask"):
            with call_log.tag(job):
                self.assertEqual(call_log.current_job(), job)
                self.assertFalse(thoughts.is_message_call())
                self.assertFalse(thoughts.wants_native_thoughts())
                self.assertTrue(thoughts.wants_native_reply())   # Google's own API (MH 2026-12-23)
            self.assertIn(job, google_tier.REPLIES_JOBS)    # the user is waiting

    def test_switch(self):
        self.assertTrue(inner.is_on())
        self.assertEqual(self.client.post("/inner_thoughts", json={"on": False}).get_json(), {"on": False})
        self.assertEqual(self.client.get("/inner_thoughts").get_json(), {"on": False})
        self.assertEqual(self.client.post("/inner_thoughts", json={"on": 1}).status_code, 400)
        Path(inner.setting_path()).write_text("broken")
        self.assertTrue(inner.is_on())


class NativeGoogleTests(unittest.TestCase):
    """On Vertex and Gemini her thought goes through Google's own API, not the
    OpenAI-style endpoint (MH 2026-12-23)."""

    BASES = ("https://aiplatform.googleapis.com/v1/projects/p/locations/global/endpoints/openapi",
             "https://generativelanguage.googleapis.com/v1beta/openai/")

    def run_call(self, job, base, status=200):
        import gemini_cache
        gemini_cache._native_reply_refused.clear()
        self.addCleanup(gemini_cache._native_reply_refused.clear)
        posts = []

        class Reply:
            status_code, text = status, "secret words"

            def json(self):
                return {"candidates": [{"content": {"role": "model", "parts": [{"text": "x"}]},
                                        "finishReason": "STOP"}]}

        def post(url, **kwargs):
            posts.append((url, kwargs["json"]))
            return Reply()
        client = llm.get_llm_for(base, "k", "google/gemini-3.8-flash", reasoning="low")
        openai_style = []
        said = io.StringIO()
        with patch.object(gemini_cache.requests, "post", post), patch.object(gemini_cache, "should_handle", return_value=False), \
                patch.object(llm.ChatOpenAI, "_generate", side_effect=lambda *a, **k: openai_style.append(1) or (_ for _ in ()).throw(ValueError("stop"))), \
                contextlib.redirect_stdout(said), call_log.tag(job):
            try:
                client.invoke([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}])
            except ValueError:
                pass
        return posts, openai_style, said.getvalue()

    def test_thoughts_use_googles_own_api(self):
        for job in ("inner_thought", "thought_ask"):
            for base in self.BASES:
                with self.subTest(job=job, base=base):
                    posts, openai_style, _ = self.run_call(job, base)
                    self.assertEqual((len(posts), openai_style), (1, []))
                    self.assertIn(":generateContent", posts[0][0])
                    self.assertFalse(posts[0][1]["generationConfig"]["thinkingConfig"]["includeThoughts"])

    def test_a_hung_cached_try_uses_up_the_time_of_the_next_route(self):
        import gemini_cache
        given = []

        def generate(*_args, **kwargs):
            given.append(kwargs["timeout"])
            raise ValueError("stop")

        def hung(*_args, **_kwargs):
            time.sleep(0.6)
        client = llm.get_llm_for(self.BASES[0], "k", "google/gemini-3.8-flash", reasoning="low")
        for route in ("try_generate", "try_generate_native_flex"):
            given.clear()
            with self.subTest(route), patch.object(gemini_cache, "should_handle", return_value=route == "try_generate"), \
                    patch.object(gemini_cache, route, hung), \
                    patch.object(gemini_cache, "try_generate_native_reply", return_value=None), \
                    patch.object(llm.ChatOpenAI, "_generate", generate), call_log.tag("translation"), \
                    inner._time_limit(3):
                used = client if route == "try_generate" else client.model_copy(update={"_amadeus_tier": "flex"})
                object.__setattr__(used, "_amadeus_tier", "standard" if route == "try_generate" else "flex")
                try:
                    with self.assertRaises(ValueError):
                        used._timed_generate([], None, None)
                finally:
                    object.__setattr__(client, "_amadeus_tier", "standard")
            self.assertLess(given[0], 2.5)

    def test_a_refused_thought_leaves_her_replies_on_googles_route(self):
        import gemini_cache
        self.run_call("inner_thought", self.BASES[0], status=404)
        client = llm.get_llm_for(self.BASES[0], "k", "google/gemini-3.8-flash", reasoning="high")
        with call_log.tag("reply"):
            endpoint = gemini_cache._prepare_call(client, [{"role": "user", "content": "u"}])["endpoint"]
        for refused_by, want in (("inner_thought", (False, True)), ("reply", (True, True))):
            gemini_cache._native_reply_refused.clear()
            with call_log.tag(refused_by):
                gemini_cache._note_native_reply_refused(endpoint)
            seen = []
            for job in ("reply", "thought_ask"):
                with call_log.tag(job):
                    seen.append(gemini_cache._native_reply_skipped(endpoint))
            self.assertEqual(tuple(seen), want, refused_by)

    def test_no_google_route_logs_the_servers_words_around_a_thought(self):
        import gemini_cache
        refusal = type("R", (), {"status_code": 400, "text": "secret words"})()
        client = llm.get_llm_for(self.BASES[0], "k", "google/gemini-3.8-flash", reasoning="low")
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        for job, shown in (("thought_ask", False), ("reply", True)):
            with call_log.tag(job):
                prep = gemini_cache._prepare_call(client, messages, preserve_video_meta=True)
            entry = gemini_cache.CacheEntry.__new__(gemini_cache.CacheEntry)
            entry.__dict__.update(name="c", prefix_len=0, expire_at=time.monotonic() + 9999, endpoint=prep["endpoint"])
            said = io.StringIO()
            with patch.object(gemini_cache.requests, "post", return_value=refusal), \
                    patch.object(gemini_cache, "_find_matching_cache", return_value=entry), \
                    contextlib.redirect_stdout(said), call_log.tag(job):
                self.assertIsNone(gemini_cache.try_generate(client, messages))
            self.assertIn("HTTP 400", said.getvalue())
            self.assertEqual("secret" in said.getvalue(), shown)
            said = io.StringIO()
            with patch.object(gemini_cache.requests, "post", return_value=refusal), \
                    patch.object(gemini_cache.google_tier, "tier_for", return_value="flex"), \
                    contextlib.redirect_stdout(said), call_log.tag(job):
                self.assertIsNone(gemini_cache.try_generate_native_flex(client, messages))
            self.assertIn("HTTP 400", said.getvalue())
            self.assertEqual("secret" in said.getvalue(), shown)

    def test_a_used_up_day_is_seen_far_down_googles_answer(self):
        import cloud_retry
        import gemini_cache
        for quota, daily in (("GenerateRequestsPerDayPerProjectPerModel-FreeTier", True),
                             ("GenerateRequestsPerMinutePerProjectPerModel", False)):
            body = json.dumps({"error": {"code": 429, "message": "You exceeded your current quota. " + "x" * 400,
                                         "details": [{"violations": [{"quotaId": quota}]}]}})
            exc = gemini_cache.GeminiHttpError(429, body[:300], response=type("R", (), {"text": body})())
            self.assertEqual((cloud_retry.is_daily_quota(exc), inner._passing_trouble(exc)), (daily, not daily))
            # Her replies: no wait for nothing, and the right words.
            with patch.object(chat, "_invoke_prompt", side_effect=exc), patch.object(chat.time, "sleep") as slept, \
                    patch.object(chat, "_forced_tool_cache_key", return_value=None), \
                    patch.dict(chat._RATE_LIMIT_STATE, {"last_wait": -1e9}), patch("builtins.print"):
                with self.assertRaises(gemini_cache.GeminiHttpError):
                    chat._invoke_forced(object(), [])
            self.assertEqual(slept.called, not daily)
            self.assertEqual(inner.reply_errors.DAILY_QUOTA_TEXT[0] in str(inner.reply_errors.describe(exc, "Google")), daily)

    def test_a_refusal_falls_back_without_logging_the_servers_words(self):
        posts, openai_style, said = self.run_call("inner_thought", self.BASES[0], status=400)
        self.assertEqual((len(posts), openai_style), (1, [1]))
        self.assertIn("HTTP 400", said)
        self.assertNotIn("secret", said)


class CloudTests(unittest.TestCase):
    def test_on_a_cloud_the_changing_note_goes_after_her_line(self):
        note = chat._RIGHT_NOW_LABEL + "22:10"
        start = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        for more in ([], [{"role": "system", "content": "card"}]):
            wire = start + [{"role": "system", "content": note}] + more
            got = inner.thought_messages(chat, wire, JA, ("old",), note_last=True)
            self.assertEqual(got[:2], start)
            self.assertEqual([m["role"] for m in got[2:]], ["assistant", "user"])
            last = got[-1]["content"]
            self.assertTrue(last.startswith(note))
            self.assertEqual("card" in last, bool(more))
            self.assertLess(last.index(note), last.index(inner.THOUGHT_PROMPT))
            self.assertEqual(len(wire), 3 + len(more))      # the reply's own prompt is untouched
        # The next turn's thought starts with everything up to this turn's line.
        first = inner.thought_messages(chat, start + [{"role": "system", "content": note}], JA, note_last=True)
        later = start + [{"role": "assistant", "content": first[2]["content"]}, {"role": "user", "content": "u2"},
                         {"role": "system", "content": chat._RIGHT_NOW_LABEL + "22:11"}]
        self.assertEqual(inner.thought_messages(chat, later, JA, note_last=True)[:3], first[:3])

    def test_without_a_note_at_the_end_nothing_moves(self):
        wire = [{"role": "system", "content": chat._RIGHT_NOW_LABEL + "x"}, {"role": "user", "content": "u"}]
        self.assertEqual(inner.thought_messages(chat, wire, JA, note_last=True)[:2], wire)

    def test_only_a_few_starts_are_remembered(self):
        with patch.dict(inner._starts, clear=True):
            for conv in range(inner.STARTS_KEPT + 3):
                inner._remember_start(conv, False, ("r", "w"))
            inner._remember_start(99, False, None)
            self.assertEqual(list(inner._starts), list(range(3, inner.STARTS_KEPT + 3)))

    def test_reasoning_is_capped_on_cloud_only(self):
        asked = []
        for local, level, want in ((False, "high", ["low"]), (False, "off", []), (True, "high", [])):
            asked.clear()
            with patch.object(chat, "_reply_llm", return_value=object()), \
                    patch.object(chat, "_is_local", return_value=local), \
                    patch.object(chat, "_reasoning_level", return_value=level), \
                    patch.object(chat, "get_llm", lambda *a, reasoning=None, **k: asked.append(reasoning) or object()):
                inner._client(chat)
            self.assertEqual(asked, want)

    def test_tool_turns_stay_out_and_order_a_gets_a_user_message(self):
        wire = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"},
                {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {
                    "name": "web_search", "arguments": "{}"}}]},
                {"role": "tool", "content": "r", "tool_call_id": "1"}]
        with patch.object(chat, "_right_now_note", return_value=False):
            got = inner.thought_messages(chat, wire, JA)
        self.assertEqual([m["role"] for m in got], ["system", "user", "assistant", "user"])


class ParsingTests(unittest.TestCase):
    def test_thought_labels(self):
        for raw, want in {
                "嬉しい。\nSHARE": ("嬉しい。", True, ""),
                "嬉しい。\n\n**SHARE**": ("嬉しい。", True, ""),
                "嬉しい。 [SHARE]": ("嬉しい。", True, ""),
                "嬉しい。\nshared": ("嬉しい。", True, ""),
                "SHARE\n嬉しい。": ("嬉しい。", True, ""),
                "嬉しい。\nPRIVATE": ("嬉しい。", False, ""),
                "嬉しい。\nSHARE or PRIVATE": ("嬉しい。", False, ""),
                "Line 1: 嬉しい。\nLine 2: SHARE": ("嬉しい。", True, ""),
                # What the built-in model wrote around it (live test 2026-12-23):
                "うれしいな……。\n\nLine 1: 嬉しい。\nLine 2: SHARE": ("嬉しい。", True, ""),
                "うれしいな。\n\n「嬉しい。」\nPRIVATE": ("嬉しい。", False, ""),
                "嬉しい。\nSHARE\nあ、言いすぎたかな。": ("嬉しい。", True, "あ、言いすぎたかな。"),
                # With her reason (line 3):
                "嬉しい。\nSHARE\nいいかなって。": ("嬉しい。", True, "いいかなって。"),
                "Line 1: 嬉しい。\nLine 2: PRIVATE\nLine 3: 理由：照れるから。": ("嬉しい。", False, "照れるから。"),
                "嬉しい。\nPRIVATE: 照れるから。": ("嬉しい。", False, "照れるから。"),
                "SHARE\n嬉しい。\nいいかなって。": ("嬉しい。", True, "いいかなって。"),
                "嬉しい。\nSHARE\n\n「いいの。」\n\nもっと": ("嬉しい。", True, "いいの。"),
                "嬉しい。\nSHARE: でもやっぱりPRIVATE": ("嬉しい。", False, "でもやっぱり"),
                # Anything doubtful stays private:
                "寂しい。\nSHARE\nPRIVATE": ("寂しい。", False, ""),
                "寂しい。\nSHARE\n\nWait, no: PRIVATE": ("寂しい。", False, ""),
                "寂しい。\nNOT SHARE": ("寂しい。", False, ""),
                "寂しい。\nI would not SHARE this": ("寂しい。", False, ""),
                "寂しい。\nDon't share": ("寂しい。", False, ""),
                "この写真、shareしてくれたの。\nPRIVATE": ("この写真、shareしてくれたの。", False, ""),
                "この写真、shareしてくれたの。\nSHARE": ("この写真、shareしてくれたの。", True, ""),
                "嬉しい。": ("嬉しい。", False, ""),
                "「嬉しい。」\nでも内緒。\nPRIVATE": ("「嬉しい。」でも内緒。", False, ""),
                "「嬉しい。」\nSHARE": ("嬉しい。", True, ""),
                "": ("", False, "")}.items():
            with self.subTest(raw):
                self.assertEqual(inner.parse_thought(raw), want)

    def test_answers(self):
        for raw, want in {
                "YES\nいいよ。": (True, "いいよ。"),
                "**NO**\n「だめ。」": (False, "だめ。"),
                "Line 1: YES\nLine 2: いいよ。": (True, "いいよ。"),
                "No. だめよ。": (False, "だめよ。"),
                "yes": (True, ""),
                "いいえ。\nいいえ、見せられないわ。": (False, "いいえ、見せられないわ。"),
                "YES\nいいわよ。\n\n実は、嬉しかったの。": (True, "いいわよ。"),
                "YES or NO: NO\n内緒。": (None, ""),
                "YES/NO\nNO\n内緒。": (None, ""),
                "YES\nNO": (None, ""),
                "YESとは言えないわ。": (None, ""),
                "YES、いいよ。": (True, "いいよ。"),
                "Nothing much": (None, ""),
                "いいよ。": (None, ""),
                "": (None, "")}.items():
            with self.subTest(raw):
                self.assertEqual(inner.parse_answer(raw), want)

    def test_gives_away(self):
        self.assertTrue(inner.gives_away("「ちょっと嬉しいかも、顔に」なんて", THOUGHT))
        self.assertFalse(inner.gives_away(NO_LINE, THOUGHT))


if __name__ == "__main__":
    unittest.main()
