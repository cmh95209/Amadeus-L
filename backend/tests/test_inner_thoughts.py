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
import json
import re
import sys
import tempfile
import threading
import time
import unittest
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
EN = {JA: "Welcome back. You're early today.", THOUGHT: "Oh, I'm a little happy. Hope it doesn't show."}
YES_LINE = "……しょうがないわね、少しだけよ。"
NO_LINE = "だめ。これは内緒。"


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.bodies = {"reply": [], "thought": [], "ask": [], "translation": []}
        self.thought = THOUGHT + "\nSHARE"
        self.answer = "YES\n" + YES_LINE
        self.status = {}
        self.delay = {}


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
        else:
            job, text = "reply", JA
        server.bodies[job].append(raw)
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


class _Home(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._dir.cleanup)
        home = Path(self._dir.name)
        self.server = _Server()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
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
        return turn

    def private(self):
        self.server.thought = THOUGHT + "\nPRIVATE"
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
        self.assertEqual(self.entry(new_id)["ja"], THOUGHT)
        self.server.thought = "猫の声、かわいかったな。\nSHARE"
        _pack, _user, her, _conv = chat.getOutputPacked("元気？", conversation_id=self.conv)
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
        store.set_inner_thought(turn.assistant_id, None)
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
                patch.object(inner, "_main_is_own_server", return_value=False):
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

    def test_beside_the_translation_the_wait_has_its_own_limit(self):
        self.server.delay["thought"] = 4
        with patch.object(inner, "_main_is_own_server", return_value=False), \
                patch.object(inner, "WAIT_AFTER_TEXT_S", 0.2), \
                patch.object(inner, "WAIT_CLOUD_S", 0.2):
            started = time.monotonic()
            turn = self.send()
            self.assertLess(time.monotonic() - started, 3.5)
            for _ in range(100):                      # late, but not lost
                if self.entry(turn.assistant_id):
                    break
                time.sleep(0.1)
        self.assertEqual(self.entry(turn.assistant_id)["ja"], THOUGHT)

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
    def test_the_private_text_is_in_no_answer_to_the_page(self):
        with patch("builtins.print") as log:
            self.server.thought = THOUGHT + "\nPRIVATE"
            events = self.client.post("/", json={"message": "ただいま", "conversation_id": self.conv,
                                                 "voice_early": True}).get_data(as_text=True)
        self.assertIn('"locked": true', events)
        history = self.client.post("/getMemory", json={"conversation_id": self.conv}).get_data(as_text=True)
        her = store.load_memory_raw(self.conv)[-1]["id"]
        self.assertEqual(self.field(her), {"locked": True, "refused": False, "can_ask": True})
        self.server.answer = "NO\n" + NO_LINE
        refused = self.ask(her).get_data(as_text=True)
        logged = "\n".join(str(call) for call in log.call_args_list)
        for where, text in {"events": events, "history": history, "refused": refused, "log": logged,
                            "field": json.dumps(self.field(her))}.items():
            for secret in (THOUGHT, EN[THOUGHT], THOUGHT[:8]):
                self.assertNotIn(secret, text, where)
                self.assertNotIn(json.dumps(secret)[1:-1], text, where)
        # Not even translated before she opens it.
        self.assertNotIn(json.dumps(THOUGHT)[1:-1], str(self.server.bodies["translation"]))
        self.assertEqual(self.entry(her)["ja"], THOUGHT)

    def test_yes_opens_it_for_good_and_adds_nothing_to_the_chat(self):
        her = self.private()
        before = len(store.load_memory_raw(self.conv))
        shown = self.ask(her).get_json()["inner_thought"]
        self.assertEqual((shown["locked"], shown["opened"], shown["text"]), (False, True, EN[THOUGHT]))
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
            self.assertIn(job, google_tier.REPLIES_JOBS)    # the user is waiting

    def test_switch(self):
        self.assertTrue(inner.is_on())
        self.assertEqual(self.client.post("/inner_thoughts", json={"on": False}).get_json(), {"on": False})
        self.assertEqual(self.client.get("/inner_thoughts").get_json(), {"on": False})
        self.assertEqual(self.client.post("/inner_thoughts", json={"on": 1}).status_code, 400)
        Path(inner.setting_path()).write_text("broken")
        self.assertTrue(inner.is_on())


class CloudTests(unittest.TestCase):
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
                "嬉しい。\nSHARE": ("嬉しい。", True),
                "嬉しい。\n\n**SHARE**": ("嬉しい。", True),
                "嬉しい。 [SHARE]": ("嬉しい。", True),
                "嬉しい。\nshared": ("嬉しい。", True),
                "SHARE\n嬉しい。": ("嬉しい。", True),
                "嬉しい。\nPRIVATE": ("嬉しい。", False),
                "嬉しい。\nSHARE or PRIVATE": ("嬉しい。", False),
                "Line 1: 嬉しい。\nLine 2: SHARE": ("嬉しい。", True),
                # What the built-in model wrote around it (live test 2026-12-23):
                "うれしいな……。\n\nLine 1: 嬉しい。\nLine 2: SHARE": ("嬉しい。", True),
                "うれしいな。\n\n「嬉しい。」\nPRIVATE": ("嬉しい。", False),
                "嬉しい。\nSHARE\nあ、言いすぎたかな。": ("嬉しい。", True),
                # Anything doubtful stays private:
                "寂しい。\nSHARE\nPRIVATE": ("寂しい。", False),
                "寂しい。\nSHARE\n\nWait, no: PRIVATE": ("寂しい。", False),
                "寂しい。\nNOT SHARE": ("寂しい。", False),
                "寂しい。\nI would not SHARE this": ("寂しい。", False),
                "寂しい。\nDon't share": ("寂しい。", False),
                "この写真、shareしてくれたの。\nPRIVATE": ("この写真、shareしてくれたの。", False),
                "この写真、shareしてくれたの。\nSHARE": ("この写真、shareしてくれたの。", True),
                "嬉しい。": ("嬉しい。", False),
                "「嬉しい。」\nでも内緒。\nPRIVATE": ("「嬉しい。」でも内緒。", False),
                "「嬉しい。」\nSHARE": ("嬉しい。", True),
                "": ("", False)}.items():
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
