# -*- coding: utf-8 -*-
"""Offline checks for the CharacterMemory bridge (Phase 1, 2026-09-30).

Guards the hard guarantees of cm_bridge + the chat.py splice:

1. service DOWN (unreachable sidecar)  -> fetch_memory_block() is None and
   the prompt getResponsePacked assembles is byte-identical to the
   no-memory baseline (the leading system text joins to the same string);
2. service up but EMPTY (nothing learned) -> the same byte-identical result;
3. non-empty context -> exactly ONE labeled section, token-capped, folded
   into the single leading system message (the Qwen single-system-message
   rule is preserved by _merge_leading_system_messages);
4. save_turn is fire-and-forget and silent: it never raises when the
   service is down, and it posts exactly the /save contract payload;
5. the greeting path is scope-guarded: since the 2026-10-05 greeting
   rework it may READ the recall block (fetch_memory_block, mirroring the
   reply path - sidecar down/empty degrades to None) but must never WRITE
   to the sidecar (save_turn stays out of generate_greeting: greeting
   lines are synthetic and mirroring them would pollute extraction).

All LLM calls are stubbed; the sidecar is a local HTTP stub (stdlib
http.server) or a dead port. No network, no live data, no new deps.
"""
import contextlib
import json
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import attachments
import builtin_llm
import cm_bridge
import chat
import memory as store
import stats
import ja_voice

_PERSONALITY = {"role": "system", "content": "PERSONALITY"}
_INTERNAL = {"role": "system", "content": "TIMING"}
_VOICE = {"role": "system", "content": "VOICE"}
_CLOSENESS = {"role": "system", "content": "CLOSENESS"}
_HISTORY = [{"role": "user", "content": "where do I live?"}]


class _FakeStructured:
    def __init__(self, sink):
        self._sink = sink

    def invoke(self, messages):
        self._sink["messages"] = messages
        return chat.AmadeusPack(assistant_reply_JPS="こんにちは",
                                assistant_reply_ENG="Hello.")


class _FakeLLM:
    def __init__(self, sink):
        self._sink = sink

    def with_structured_output(self, schema, method=None):
        return _FakeStructured(self._sink)


class _StubHandler(BaseHTTPRequestHandler):
    """Serves a canned /context payload and records /save bodies."""
    context_payload = {"context_text": ""}
    posts = []

    def do_GET(self):
        body = json.dumps(self.context_payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        _StubHandler.posts.append((self.path, self.rfile.read(n).decode("utf-8")))
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _start_stub_server(payload) -> HTTPServer:
    _StubHandler.context_payload = payload
    _StubHandler.posts = []
    server = HTTPServer(("127.0.0.1", 0), _StubHandler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    return server


class BridgeServiceDownTests(unittest.TestCase):
    """The sidecar is unreachable: everything must degrade silently."""

    def setUp(self):
        self._old_url = cm_bridge.CM_SIDECAR_URL
        # Port 0 on loopback: no server can be there and Windows refuses at
        # once (a free port like 1 takes ~2 s to be refused on Windows).
        cm_bridge.CM_SIDECAR_URL = "http://127.0.0.1:0"

    def tearDown(self):
        cm_bridge.CM_SIDECAR_URL = self._old_url

    def test_fetch_down_returns_none(self):
        self.assertIsNone(cm_bridge.fetch_memory_block(1))

    def test_fetch_none_chat_id_returns_none(self):
        self.assertIsNone(cm_bridge.fetch_memory_block(None))

    def test_save_silent_when_down(self):
        # Must return immediately and never raise (fire-and-forget).
        cm_bridge.save_turn(1, "user", "hello")
        cm_bridge.save_turn(1, "assistant", "hi")
        # empty content / unknown role: no work at all, still no raise
        cm_bridge.save_turn(1, "user", "   ")
        cm_bridge.save_turn(1, "system", "nope")
        time.sleep(0.3)  # let any spawned worker hit the dead port quietly


def _expected_messages(memory_block=None):
    """The exact baseline getResponsePacked assembles when the memory
    service contributes nothing - the byte-identical reference."""
    return chat._merge_leading_system_messages(
        [_PERSONALITY]
        + [_VOICE]
        + [{"role": "system", "content": chat.self_awareness.SELF_CARD}]
        + [chat._PACK_RULES]
        + [chat.NO_WEB_BLOCK]
        + [{"role": "system", "content": chat.cross_tab.RECALL_INSTRUCTION}]
        + [_CLOSENESS]
        + []
        + ([memory_block] if memory_block else [])
        + [_INTERNAL]
        + _HISTORY
    )


def _system_text(messages):
    """The full prompt string the model would see (what 'byte-identical'
    means here)."""
    return "\n\n".join(m["content"] for m in messages if m.get("role") == "system")


class BridgeReplyPromptTests(unittest.TestCase):
    """Drive the REAL getResponsePacked with a stubbed LLM and store."""

    def setUp(self):
        # An option-A install has data/local_llm.json in "builtin" mode, and the
        # health check (check_amadeus.bat) runs these tests there: these are
        # about the custom-model setup, so her built-in model stays out.
        # Both copies (earlier tests may load builtin_llm afresh; the app's
        # late imports then find the new one).
        for mod in {id(m): m for m in (builtin_llm, sys.modules.get("builtin_llm")) if m}.values():
            p = mock.patch.object(mod, "load_config", return_value=None)
            p.start()
            self.addCleanup(p.stop)

    def _run_reply(self, memory_block):
        sink = {}
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(chat, "get_llm",
                                                 lambda *a, **k: _FakeLLM(sink)))
            stack.enter_context(mock.patch.object(store, "load_web_access",
                                                 lambda: False))
            stack.enter_context(mock.patch.object(store, "load_deep_thinking",
                                                 lambda: False))
            stack.enter_context(mock.patch.object(
                store, "load_character_book_messages", lambda _last: []))
            stack.enter_context(mock.patch.object(
                store, "load_default_personality_messages",
                lambda: list([_PERSONALITY])))
            stack.enter_context(mock.patch.object(
                store, "load_active_conversation", lambda: 1))
            stack.enter_context(mock.patch.object(
                ja_voice, "build_voice_rules", lambda: dict(_VOICE)))
            stack.enter_context(mock.patch.object(
                ja_voice, "build_closeness_context", lambda _stat: dict(_CLOSENESS)))
            stack.enter_context(mock.patch.object(stats, "load_stat",
                                                 lambda _name: 3))
            stack.enter_context(mock.patch.object(chat, "_finalize",
                                                 lambda p, llm: p))
            stack.enter_context(mock.patch.object(
                chat, "_web_off_honesty_net", lambda p: p))
            stack.enter_context(mock.patch.object(
                cm_bridge, "fetch_memory_block",
                lambda _cid: memory_block))
            # A made-up chat: no pictures from whatever the data folder holds.
            stack.enter_context(mock.patch.object(
                attachments, "with_pictures", lambda msgs, *a, **k: msgs))
            stack.enter_context(mock.patch.object(
                attachments, "picture_index_message", lambda *a, **k: None))
            chat.getResponsePacked(list(_HISTORY), internal_context=dict(_INTERNAL))
        return sink["messages"]

    def test_service_down_prompt_byte_identical(self):
        got = self._run_reply(None)
        want = _expected_messages(None)
        self.assertEqual(got, want)
        self.assertEqual(_system_text(got), _system_text(want))

    def test_splices_exactly_one_labeled_section(self):
        block = {"role": "system", "content": "LONG-TERM MEMORY (...): USER_FACTS\n- x"}
        got = self._run_reply(block)
        # single leading system message (Qwen rule), label + payload inside
        self.assertEqual([m for m in got if m.get("role") == "system"], [got[0]])
        self.assertEqual(got[0]["content"].count("LONG-TERM MEMORY"), 1)
        self.assertIn("USER_FACTS\n- x", got[0]["content"])
        # everything after the merged system line is untouched
        self.assertEqual(got[1:], _expected_messages(None)[1:])

    def test_merge_keeps_single_system_message(self):
        merged = chat._merge_leading_system_messages(
            [_PERSONALITY, _INTERNAL, _VOICE, {"role": "user", "content": "u"}])
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["role"], "system")
        self.assertEqual(merged[0]["content"],
                         "\n\n".join(p["content"] for p in
                                     (_PERSONALITY, _INTERNAL, _VOICE)))


class BridgeContextShapeTests(unittest.TestCase):
    """fetch_memory_block against a local HTTP stub of the sidecar."""

    def setUp(self):
        self._old_url = cm_bridge.CM_SIDECAR_URL
        self.server = None

    def tearDown(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        cm_bridge.CM_SIDECAR_URL = self._old_url

    def _point_at(self, server):
        port = server.server_address[1]
        cm_bridge.CM_SIDECAR_URL = f"http://127.0.0.1:{port}"

    def test_empty_context_returns_none(self):
        self.server = _start_stub_server({"context_text": ""})
        self._point_at(self.server)
        self.assertIsNone(cm_bridge.fetch_memory_block(1))

    def test_wraps_labeled_section(self):
        self.server = _start_stub_server(
            {"context_text": "USER_FACTS\n- the user lives in Lisbon"})
        self._point_at(self.server)
        block = cm_bridge.fetch_memory_block(1)
        self.assertEqual(block["role"], "system")
        self.assertTrue(block["content"].startswith(cm_bridge._SECTION_LABEL))
        self.assertIn("the user lives in Lisbon", block["content"])

    def test_token_cap(self):
        long_text = "\n".join(f"episode line {i}" for i in range(300))
        self.server = _start_stub_server({"context_text": long_text})
        self._point_at(self.server)
        block = cm_bridge.fetch_memory_block(1)
        content = block["content"]
        self.assertLessEqual(len(content),
                             len(cm_bridge._SECTION_LABEL)
                             + cm_bridge.CM_MAX_CHARS
                             + len(cm_bridge._TRUNCATED_NOTE))
        self.assertTrue(content.endswith(cm_bridge._TRUNCATED_NOTE))


class BridgeSaveContractTests(unittest.TestCase):
    """save_turn posts exactly the /save contract the sidecar accepts."""

    def setUp(self):
        self._old_url = cm_bridge.CM_SIDECAR_URL
        self.server = _start_stub_server({"context_text": ""})
        port = self.server.server_address[1]
        cm_bridge.CM_SIDECAR_URL = f"http://127.0.0.1:{port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        cm_bridge.CM_SIDECAR_URL = self._old_url

    def test_posts_save_payload(self):
        cm_bridge.save_turn(7, "user", "hello there")
        deadline = time.monotonic() + 3
        while not _StubHandler.posts and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(len(_StubHandler.posts), 1)
        path, body = _StubHandler.posts[0]
        self.assertEqual(path, "/save")
        self.assertEqual(json.loads(body),
                         {"chat_id": "7", "role": "user",
                          "content": "hello there"})

    def test_ignores_empty_and_bad_role(self):
        cm_bridge.save_turn(7, "user", "   ")
        cm_bridge.save_turn(7, "system", "nope")
        time.sleep(0.3)
        self.assertEqual(_StubHandler.posts, [])


class GreetingScopeGuardTests(unittest.TestCase):
    """Since the 2026-10-05 greeting rework, greetings READ the recall
    block (mirroring the reply path) but must never WRITE to the sidecar:
    a greeting line is synthetic (no user turn behind it), and mirroring it
    into the memory store would let it be recalled in other conversations -
    extraction pollution. The write side (save_turn) stays out of
    generate_greeting entirely."""

    def test_generate_greeting_reads_but_never_writes(self):
        import inspect
        source = inspect.getsource(chat.generate_greeting)
        # Reading is allowed (and expected: the same block her replies get).
        self.assertIn("fetch_memory_block", source)
        # Writing is the extraction-pollution guard: never in the greeting
        # path.
        self.assertNotIn("save_turn", source)

    def test_reply_builders_share_the_read_only_memory_lookup(self):
        import inspect
        self.assertIn("fetch_memory_block",
                      inspect.getsource(chat._reply_memory_block))
        self.assertIn("_reply_memory_block", inspect.getsource(chat.getResponsePacked))
        self.assertIn("_reply_memory_block", inspect.getsource(chat._conversation_reply_prompt))
        self.assertIn("_reply_memory_block", inspect.getsource(chat._touch_pack))   # generate_touch_pack's body
        self.assertNotIn("fetch_memory_block",
                         inspect.getsource(chat.getOutputPacked))


class _PostContextStubHandler(BaseHTTPRequestHandler):
    """HTTP stub supporting POST /context (new sidecar) and GET /context (old)."""
    post_status = 200
    post_payload = {"context_text": ""}
    get_payload = {"context_text": ""}
    requests_log = []

    def do_GET(self):
        _PostContextStubHandler.requests_log.append(("GET", self.path, None))
        body = json.dumps(self.get_payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n).decode("utf-8")
        _PostContextStubHandler.requests_log.append(("POST", self.path, json.loads(raw) if raw else {}))
        if self.post_status != 200:
            self.send_response(self.post_status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = json.dumps(self.post_payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Round1BridgeTests(unittest.TestCase):
    """Round 1 bridge checks: POST /context, GET fallback, profile first, metadata, save provenance."""

    def setUp(self):
        self._old_url = cm_bridge.CM_SIDECAR_URL
        self.server = None

    def tearDown(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        cm_bridge.CM_SIDECAR_URL = self._old_url

    def _start(self, *, post_status=200, post_payload=None, get_payload=None):
        _PostContextStubHandler.post_status = post_status
        _PostContextStubHandler.post_payload = post_payload if post_payload is not None else {"context_text": ""}
        _PostContextStubHandler.get_payload = get_payload if get_payload is not None else {"context_text": ""}
        _PostContextStubHandler.requests_log = []
        self.server = HTTPServer(("127.0.0.1", 0), _PostContextStubHandler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        cm_bridge.CM_SIDECAR_URL = f"http://127.0.0.1:{self.server.server_address[1]}"

    def test_section_label_reflects_earlier_same_tab_memories(self):
        self.assertNotIn("NOT in this section", cm_bridge._SECTION_LABEL)
        self.assertIn("earlier parts of this conversation", cm_bridge._SECTION_LABEL)

    def test_post_context_sends_query_time_and_visible_ids_and_captures_meta(self):
        self._start(post_payload={
            "context_text": "## Summary of this user\nBirthday is Oct 9.\n\n## What you remember\n- Birthday is Oct 9.",
            "sections": {
                "user_facts": "## What you remember\n- Birthday is Oct 9.",
                "user_summary": "## Summary of this user\nBirthday is Oct 9.",
            },
            "context_order": ["user_facts", "user_summary"],
            "meta": {"status": "ok", "sections": {"user_summary": [{"id": 1, "score": 1.0}],
                                                   "user_facts": [{"id": 159, "score": 0.84}]}},
            "embedding_fingerprint": "fp-qwen3",
            "query_vector": [0.6, 0.8],
            "query_embedded_text": "when is my birthday?",
        })
        meta = {}
        block = cm_bridge.fetch_memory_block(
            16, query="when is my birthday?", verbatim_since=1700000000.0,
            visible_message_ids=(101, 102), meta_out=meta,
        )
        self.assertIsNotNone(block)
        method, path, body = _PostContextStubHandler.requests_log[0]
        self.assertEqual((method, path), ("POST", "/context"))
        self.assertEqual(body["chat_id"], "16")
        self.assertEqual(body["active_chat_id"], "16")
        self.assertEqual(body["query"], "when is my birthday?")
        self.assertEqual(body["verbatim_since"], 1700000000.0)
        self.assertEqual(body["visible_message_ids"], [101, 102])
        self.assertEqual(meta["status"], "ok")
        self.assertEqual(meta["embedding_fingerprint"], "fp-qwen3")
        self.assertEqual(meta["query_vector"], [0.6, 0.8])
        # Profile is rendered FIRST even if the server listed user_facts before user_summary.
        content = block["content"]
        self.assertLess(content.index("Summary of this user"), content.index("What you remember"))

    def test_profile_first_with_reserved_room_survives_tight_cap(self):
        summary = "## Summary of this user\nBirthday is October 9. Lives in Kyoto."
        huge_facts = "## What you remember\n" + "\n".join(f"- fact line {i} " + ("x" * 60) for i in range(60))
        self._start(post_payload={
            "context_text": huge_facts + "\n\n" + summary,
            "sections": {"user_facts": huge_facts, "user_summary": summary},
            "context_order": ["user_facts", "user_summary"],
        })
        block = cm_bridge.fetch_memory_block(16, query="birthday", max_chars=500)
        self.assertIsNotNone(block)
        content = block["content"]
        self.assertIn("Birthday is October 9. Lives in Kyoto.", content)
        self.assertLess(content.index("Summary of this user"), content.index("What you remember"))
        self.assertTrue(content.endswith(cm_bridge._TRUNCATED_NOTE))

    def test_post_context_falls_back_to_legacy_get_on_405(self):
        self._start(post_status=405, get_payload={"context_text": "## Summary\nLegacy profile"})
        block = cm_bridge.fetch_memory_block(16, query="hello", verbatim_since=1700000000.0)
        self.assertIsNotNone(block)
        self.assertIn("Legacy profile", block["content"])
        methods = [m for m, _, _ in _PostContextStubHandler.requests_log]
        self.assertEqual(methods, ["POST", "GET"])

    def test_save_turn_passes_occurred_at_and_backend_message_id(self):
        self._start(post_payload={"ok": True})
        cm_bridge.save_turn(7, "user", "My birthday is Oct 9", occurred_at=1700001234.5, message_id=42)
        deadline = time.monotonic() + 3
        while not _PostContextStubHandler.requests_log and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(len(_PostContextStubHandler.requests_log), 1)
        method, path, body = _PostContextStubHandler.requests_log[0]
        self.assertEqual((method, path), ("POST", "/save"))
        self.assertEqual(body, {
            "chat_id": "7",
            "role": "user",
            "content": "My birthday is Oct 9",
            "occurred_at": 1700001234.5,
            "backend_message_id": 42,
        })


if __name__ == "__main__":
    unittest.main()
