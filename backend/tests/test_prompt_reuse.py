"""prompt_reuse: on NInfer her prompt only grows at the end - every reply's
"right now" note stays where it was sent (measured 2026-12-03: 0.7 s instead
of ~6 s per call on a 23k prompt)."""
import unittest
from unittest import mock

import chat
import context_window
import prompt_reuse

LABEL = chat._RIGHT_NOW_LABEL


def sys_(text):
    return {"role": "system", "content": text}


def user(text):
    return {"role": "user", "content": text}


def her(text):
    return {"role": "assistant", "content": text}


def note(text):
    return sys_(LABEL + text)


INSTR = sys_("INSTRUCTIONS")


class ApplyTests(unittest.TestCase):
    def setUp(self):
        prompt_reuse.forget()

    def send(self, wire, conv=1, ceiling=10**6):
        return prompt_reuse.apply(conv, wire, ceiling=ceiling)

    def test_first_request_goes_out_unchanged(self):
        wire = [INSTR, user("hi"), note("15:00")]
        self.assertEqual(self.send(wire), wire)

    def test_next_reply_keeps_the_old_note_where_it_was(self):
        self.send([INSTR, user("hi"), note("15:00")])
        out = self.send([INSTR, user("hi"), her("hey"), user("lunch?"), note("15:05")])
        self.assertEqual(out, [INSTR, user("hi"), note("15:00"), her("hey"),
                               user("lunch?"), note("15:05")])
        # ...and the one after keeps both, byte for byte.
        out = self.send([INSTR, user("hi"), her("hey"), user("lunch?"), her("rice"),
                         user("tired"), note("15:09")])
        self.assertEqual(out, [INSTR, user("hi"), note("15:00"), her("hey"), user("lunch?"),
                               note("15:05"), her("rice"), user("tired"), note("15:09")])

    def test_later_call_of_the_same_reply_continues_it(self):
        first = self.send([INSTR, user("hi"), note("15:00")])
        out = self.send([INSTR, user("hi"), note("15:00"), her("(thinking)"), user("(no search)")])
        self.assertEqual(out[:len(first)], first)
        self.assertEqual(out[-2:], [her("(thinking)"), user("(no search)")])

    def test_same_reply_with_a_changed_note_does_not_repeat_it(self):
        self.send([INSTR, user("hi"), note("15:00")])
        self.send([INSTR, user("hi"), her("hey"), user("now?"), note("15:05")])
        out = self.send([INSTR, user("hi"), her("hey"), user("now?"), note("15:05 + retry")])
        # grown from the PREVIOUS reply's request, with only the new note once
        self.assertEqual(out, [INSTR, user("hi"), note("15:00"), her("hey"), user("now?"),
                               note("15:05 + retry")])

    def test_a_change_earlier_in_the_chat_starts_afresh(self):
        self.send([INSTR, user("hi"), note("15:00")])
        new_instr = sys_("INSTRUCTIONS + new summary")
        wire = [new_instr, user("hi"), her("hey"), user("x"), note("15:05")]
        self.assertEqual(self.send(wire), wire)
        # and the fresh one is the new anchor
        out = self.send([new_instr, user("hi"), her("hey"), user("x"), her("y"), user("z"),
                         note("15:07")])
        self.assertIn(note("15:05"), out)
        self.assertNotIn(note("15:00"), out)

    def test_regenerated_reply_starts_afresh(self):
        self.send([INSTR, user("hi"), note("15:00")])
        self.send([INSTR, user("hi"), her("hey"), user("q"), note("15:05")])
        wire = [INSTR, user("hi"), her("HELLO (edited)"), user("q"), note("15:06")]
        # the 15:00 anchor still fits (only its own history) -> grown from it
        self.assertEqual(self.send(wire), [INSTR, user("hi"), note("15:00"),
                                           her("HELLO (edited)"), user("q"), note("15:06")])

    def test_note_budget_starts_afresh(self):
        with mock.patch.object(prompt_reuse, "NOTE_BUDGET_TOKENS", 1):
            self.send([INSTR, user("hi"), note("15:00 " + "memories " * 50)])
            wire = [INSTR, user("hi"), her("hey"), user("q"), note("15:05")]
            self.assertEqual(self.send(wire), wire)

    def test_ceiling_starts_afresh(self):
        self.send([INSTR, user("hi"), note("15:00 " + "memories " * 50)])
        wire = [INSTR, user("hi"), her("hey"), user("q"), note("15:05")]
        tight = sum(
            context_window.message_cost(m) for m in wire) + context_window.REQUEST_FRAMING + 5
        self.assertEqual(self.send(wire, ceiling=tight), wire)

    def test_chats_are_separate(self):
        self.send([INSTR, user("hi"), note("15:00")], conv=1)
        wire = [INSTR, user("hi"), her("hey"), user("q"), note("15:05")]
        self.assertEqual(self.send(wire, conv=2), wire)

    def test_requests_without_a_note_are_untouched(self):
        wire = [INSTR, user("hi")]
        self.assertEqual(self.send(wire), wire)
        self.assertEqual(self.send(wire, conv=None), wire)

    def test_pictures_in_messages_compare_whole(self):
        pic = {"role": "user", "content": [{"type": "text", "text": "look"},
                                           {"type": "image_url", "image_url": {"url": "data:x"}}]}
        self.send([INSTR, pic, note("15:00")])
        out = self.send([INSTR, pic, her("cute"), user("q"), note("15:02")])
        self.assertEqual(out[2], note("15:00"))


class WhichServerTests(unittest.TestCase):
    def setUp(self):
        self.enabled = mock.patch.object(prompt_reuse, "ENABLED", True)
        self.enabled.start()
        self.addCleanup(self.enabled.stop)

    def props(self, build):
        return mock.patch.object(context_window, "local_server_properties",
                                 lambda *a, **k: {"build_info": build})

    def test_local_ninfer_needs_it(self):
        with self.props("NInfer 2026-12-03.1"):
            self.assertTrue(prompt_reuse.needs_append_only("http://127.0.0.1:8081/v1", "m"))

    def test_llama_server_and_others_do_not(self):
        with self.props("b11400-abc"):
            self.assertFalse(prompt_reuse.needs_append_only("http://127.0.0.1:8080/v1", "m"))
        with mock.patch.object(context_window, "local_server_properties", lambda *a, **k: None):
            self.assertFalse(prompt_reuse.needs_append_only("http://127.0.0.1:1234/v1", "m"))

    def test_cloud_never_asks(self):
        asked = []
        with mock.patch.object(context_window, "local_server_properties",
                               lambda *a, **k: asked.append(a) or {"build_info": "ninfer x"}):
            self.assertFalse(prompt_reuse.needs_append_only("https://openrouter.ai/api/v1", "m"))
        self.assertEqual(asked, [])

    def test_switch_off(self):
        with mock.patch.object(prompt_reuse, "ENABLED", False), self.props("ninfer x"):
            self.assertFalse(prompt_reuse.needs_append_only("http://127.0.0.1:8081/v1", "m"))


class ChatWiringTests(unittest.TestCase):
    def _llm(self, url):
        import types
        import llm
        return types.SimpleNamespace(
            builtin_llm=types.SimpleNamespace(active=lambda: False),
            _configured_server_url=lambda: url, _is_local_host=llm._is_local_host)

    def test_ninfer_uses_the_note_layout(self):
        with mock.patch.object(chat, "_llm_module", self._llm("http://127.0.0.1:8081/v1")), \
                mock.patch.object(prompt_reuse, "needs_append_only", lambda *a: True):
            self.assertTrue(chat._right_now_note())

    def test_other_local_servers_keep_order_a(self):
        with mock.patch.object(chat, "_llm_module", self._llm("http://127.0.0.1:8080/v1")), \
                mock.patch.object(prompt_reuse, "needs_append_only", lambda *a: False):
            self.assertFalse(chat._right_now_note())

    def _build(self, append_only):
        import ja_voice
        import stats
        store = chat.store   # the memory module chat really uses (xdist runs)
        with mock.patch.object(chat.cross_tab, "catch_up_block", lambda *a, **k: None), \
                mock.patch.object(store, "load_default_personality_messages",
                                  lambda: [sys_("PERSONALITY")]), \
                mock.patch.object(ja_voice, "build_voice_rules", lambda: sys_("VOICE")), \
                mock.patch.object(ja_voice, "build_closeness_context",
                                  lambda *a: sys_("CLOSE-MARK-7Q")), \
                mock.patch.object(stats, "load_stat", lambda _n: 50), \
                mock.patch.object(chat.feelings, "feelings_line", lambda **k: "MOOD"), \
                mock.patch.object(chat.concerns, "prompt_line", lambda *a, **k: ""), \
                mock.patch.object(chat, "_append_only_server", lambda: append_only):
            return chat._ordered_prompt(sys_("RULES"), sys_("WEB"), [sys_("FOUND")],
                                        [user("hi")], right_now=True)

    def test_closeness_stays_in_the_instructions_on_ninfer(self):
        msgs = self._build(True)
        self.assertIn("CLOSE-MARK-7Q", msgs[0]["content"])
        self.assertNotIn("CLOSE-MARK-7Q", msgs[-1]["content"])
        self.assertIn("MOOD", msgs[-1]["content"])
        self.assertIn("FOUND", msgs[-1]["content"])

    def test_closeness_in_the_note_elsewhere(self):
        msgs = self._build(False)
        self.assertNotIn("CLOSE-MARK-7Q", msgs[0]["content"])
        self.assertIn("CLOSE-MARK-7Q", msgs[-1]["content"])

    def test_note_label_matches_chat(self):
        self.assertTrue(LABEL.startswith(prompt_reuse.NOTE_LABEL))


if __name__ == "__main__":
    unittest.main()


class WebLoopSameToolsTests(unittest.TestCase):
    """On NInfer the web loop's final call lists the search step's tools (the
    tool list is read at the very start of the prompt)."""

    def _run(self, answers, append_only):
        from unittest.mock import patch
        from tests.test_web_search_resilience import FakeLLM, MESSAGES

        log, bound = [], []

        class Recording(FakeLLM):
            def bind_tools(self, tools, tool_choice=None):
                bound.append([t.get("function", {}).get("name") for t in tools])
                return super().bind_tools(tools, tool_choice)

        queue = list(answers)
        self.queue = queue
        llm = Recording(lambda convo: queue.pop(0), log)
        with patch.object(chat.time, "sleep"), \
                patch.object(chat.store, "load_deep_thinking", return_value=False), \
                patch.object(chat, "_recent_lookups", return_value=[]), \
                patch.object(chat, "_web_triage_candidate", return_value=False), \
                patch.object(chat, "_append_only_server", lambda: append_only):
            pack = chat._getResponsePackedWithWebSearch(llm, MESSAGES)
        return pack, bound

    def _answers(self, *final):
        from tests.test_web_search_resilience import FakeReply
        return [FakeReply(content="I know this one already, no search needed here.")] + list(final)

    def test_final_call_uses_the_same_tools_on_ninfer(self):
        from tests.test_web_search_resilience import FakeReply, pack_call
        pack, bound = self._run(self._answers(FakeReply(tool_calls=pack_call("Fine."))), True)
        self.assertEqual(pack.assistant_reply_ENG, "Fine.")
        self.assertEqual(bound[-1], bound[0])
        self.assertIn("web_search", bound[-1])

    def test_another_tool_in_the_final_step_asks_again_with_only_the_pack(self):
        from tests.test_web_search_resilience import FakeReply, pack_call
        search = [{"name": "web_search", "args": {"query": "x"}}]
        pack, bound = self._run(self._answers(FakeReply(tool_calls=search),
                                              FakeReply(tool_calls=pack_call("Fine."))), True)
        self.assertEqual(pack.assistant_reply_ENG, "Fine.")
        self.assertIn(["AmadeusPack"], bound)
        self.assertEqual(self.queue, [])   # the pack-only retry was asked

    def test_other_servers_keep_the_pack_only_final_call(self):
        from tests.test_web_search_resilience import FakeReply, pack_call
        pack, bound = self._run(self._answers(FakeReply(tool_calls=pack_call("Fine."))), False)
        self.assertEqual(bound[-1], ["AmadeusPack"])


class RetryMemoryReuseTests(unittest.TestCase):
    """Round 1 (A): retries with the same verbatim window reuse the cached
    memory block (keeping NInfer RIGHT NOW anchors identical), while a changed
    window rechecks eligibility."""

    def test_same_window_reuses_block_and_changed_window_rechecks(self):
        calls = []

        def fake_fetch(cid, *, query=None, verbatim_since=None, visible_message_ids=None,
                       max_chars=None, meta_out=None):
            calls.append((cid, query, verbatim_since, visible_message_ids))
            if meta_out is not None:
                meta_out.update({"status": "ok", "chars": 20, "elapsed_ms": 5})
            return {"role": "system", "content": f"LONG-TERM MEMORY: ids={visible_message_ids}"}

        draft = context_window.HistoryDraft(16, [], None)
        slot = chat._reply_memory_block(16, context=draft, query="when is my birthday?")
        render = slot["_window_memory"]
        with mock.patch.object(chat.cm_bridge, "fetch_memory_block", side_effect=fake_fetch):
            first = render((10, 11), 1700000100.0, [], builtin=False)
            retry = render((10, 11), 1700000100.0, [], builtin=False)
            narrowed = render((11,), 1700000200.0, [], builtin=False)
        self.assertEqual(first, retry)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][3], (10, 11))
        self.assertEqual(calls[1][3], (11,))
        self.assertNotEqual(first, narrowed)
