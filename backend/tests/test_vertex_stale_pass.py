# -*- coding: utf-8 -*-
"""Offline checks for the Vertex "stale pass" fix (tester log 2026-12-04:
background jobs got 401 for ~45 min after a start while replies worked).
Fakes only: no network, no real keys.

  1. get_llm: the key is part of the client identity (as a fingerprint, never
     the key text); a client finished after a reset (key change mid-build)
     is not kept - the exact startup race from the log.
  2. _server_url: a cloud (https, non-private) address is used as saved -
     no raw port test, no switch to a local program; local still probes.
  3. summary_policy: a Vertex 401 backs off and retries a few times before
     pausing; a plain API-key 401 still pauses at once.
  4. the pass keeper: wait_first_renewal returns at once when no keeper
     runs, and is released by the first round even when it fails.
"""
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import llm  # noqa: E402
import providers  # noqa: E402
import summary_policy  # noqa: E402

VERTEX_URL = "https://aiplatform.googleapis.com/v1/projects/p/locations/global/endpoints/openapi"
MODEL = "google/gemini-3.8-flash"


class _FakeBuild:
    """Stands in for llm._build_client; can pause one build until released."""

    def __init__(self, pause_for=None):
        self.pause_for = pause_for
        self.inside = threading.Event()
        self.release = threading.Event()

    def __call__(self, base_url, api_key, model, reasoning, builtin, reply_cap, **kw):
        client = types.SimpleNamespace(key=api_key, reasoning=reasoning)
        if api_key == self.pause_for:
            self.inside.set()
            self.release.wait(5)
        return client, []


class ClientCacheTests(unittest.TestCase):
    def setUp(self):
        llm.reset_llm()
        self.build = _FakeBuild()
        stack = [
            patch.object(llm, "_build_client", self.build),
            patch.object(llm, "_server_url", lambda: VERTEX_URL),
            patch.object(llm.builtin_llm, "active", lambda: False),
            patch.object(llm.chatgpt_llm, "active", lambda: False),
            patch.object(llm, "context_limits", lambda *a, **k: None),
            patch.object(llm.context_window, "encoding_for", lambda *a, **k: None),
            patch.object(llm.context_window, "client_options", lambda c: (c, {})),
        ]
        for p in stack:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(llm.reset_llm)

    def test_new_key_gets_new_client(self):
        old = llm.get_llm("OLD-PASS", MODEL)
        new = llm.get_llm("NEW-PASS", MODEL)
        self.assertEqual(old.key, "OLD-PASS")
        self.assertEqual(new.key, "NEW-PASS")
        self.assertIs(llm.get_llm("NEW-PASS", MODEL), new)   # still cached

    def test_identity_holds_no_key_text(self):
        llm.get_llm("SECRET-PASS-123", MODEL)
        for key in llm._LLM_CACHE:
            self.assertNotIn("SECRET-PASS-123", repr(key))
        self.assertEqual(len(llm._key_fingerprint("SECRET-PASS-123")), 16)

    def test_startup_race_keeps_no_stale_client(self):
        """summary-resume builds with the expired pass while the keeper
        renews it (setKey -> reset_llm): the background slot must then give
        the NEW pass, like the reply slot."""
        self.build.pause_for = "OLD-PASS"
        t = threading.Thread(target=llm.get_llm, args=("OLD-PASS", MODEL))
        t.start()
        self.assertTrue(self.build.inside.wait(5))
        llm.reset_llm()                      # the keeper's renewal
        self.build.release.set()
        t.join(5)
        self.assertEqual(llm._LLM_CACHE, {})  # built across a reset: not kept
        background = llm.get_llm("NEW-PASS", MODEL)
        reply = llm.get_llm("NEW-PASS", MODEL, reasoning="low")
        self.assertEqual(background.key, "NEW-PASS")
        self.assertEqual(reply.key, "NEW-PASS")


class ServerUrlTests(unittest.TestCase):
    def _url_with(self, saved):
        folder = tempfile.mkdtemp()
        path = Path(folder) / "llm_server.txt"
        path.write_text(saved, encoding="utf-8")
        probed = []

        def alive(host, port, timeout=1.5):
            probed.append((host, port))
            return False

        with patch.object(llm, "_SERVER_FILE", path), \
                patch.object(llm.builtin_llm, "active", lambda: False), \
                patch.object(llm, "_port_alive", alive):
            return llm._server_url(), probed

    def test_cloud_address_is_used_as_saved(self):
        for saved in (VERTEX_URL, "https://openrouter.ai/api/v1",
                      "https://generativelanguage.googleapis.com/v1beta/openai"):
            url, probed = self._url_with(saved)
            self.assertEqual(url, saved)
            self.assertEqual(probed, [])          # no port test at all

    def test_cloud_address_never_switches_to_a_local_program(self):
        folder = tempfile.mkdtemp()
        path = Path(folder) / "llm_server.txt"
        path.write_text(VERTEX_URL, encoding="utf-8")
        with patch.object(llm, "_SERVER_FILE", path), \
                patch.object(llm.builtin_llm, "active", lambda: False), \
                patch.object(llm, "_port_alive", lambda h, p, timeout=1.5: h == "localhost"):
            self.assertEqual(llm._server_url(), VERTEX_URL)

    def test_local_and_lan_addresses_still_probe(self):
        for saved in ("http://localhost:8080/v1", "http://192.168.1.20:8080/v1",
                      "https://192.168.1.20:8443/v1"):
            _, probed = self._url_with(saved)
            self.assertTrue(probed, saved)


class _Http401(Exception):
    status_code = 401


class SummaryPolicyTests(unittest.TestCase):
    def setUp(self):
        summary_policy.clear_pause()
        self.addCleanup(summary_policy.clear_pause)

    def test_vertex_401_backs_off_then_pauses(self):
        key = (VERTEX_URL, MODEL)
        results = [summary_policy.record_error(_Http401(), key, now=0.0)
                   for _ in range(summary_policy.VERTEX_401_TRIES_BEFORE_PAUSE)]
        for permanent, cooldown in results[:-1]:
            self.assertFalse(permanent)
            self.assertLessEqual(cooldown, summary_policy.TRANSIENT_BACKOFF_MAX_S)
        self.assertTrue(results[-1][0])          # a truly broken key still pauses

    def test_vertex_401_wait_ends_by_itself(self):
        key = (VERTEX_URL, MODEL)
        permanent, cooldown = summary_policy.record_error(_Http401(), key, now=0.0)
        self.assertFalse(permanent)
        self.assertEqual(summary_policy.retry_delay(key) is not None, True)

    def test_plain_key_401_pauses_at_once(self):
        key = ("https://openrouter.ai/api/v1", "some/model")
        permanent, _ = summary_policy.record_error(_Http401(), key, now=0.0)
        self.assertTrue(permanent)

    def test_success_resets_the_count(self):
        key = (VERTEX_URL, MODEL)
        summary_policy.record_error(_Http401(), key, now=0.0)
        summary_policy.record_success(key)
        permanent, _ = summary_policy.record_error(_Http401(), key, now=0.0)
        self.assertFalse(permanent)


class KeeperTests(unittest.TestCase):
    def setUp(self):
        self._saved = (providers._keeper_started, providers._first_round_done)
        providers._keeper_started = False
        providers._first_round_done = threading.Event()

    def tearDown(self):
        providers._keeper_started, providers._first_round_done = self._saved

    def test_no_keeper_means_no_wait(self):
        self.assertFalse(providers.wait_first_renewal(timeout=5))

    def test_first_round_releases_waiters_even_when_it_fails(self):
        calls = []
        hold = threading.Event()

        def refresh(force=False):
            calls.append(force)
            raise RuntimeError("Google unreachable")

        def sleep_then_stop(seconds):
            hold.wait()   # parks the test's keeper (a daemon) for good: it never
                          # reaches the real sign-in code after the patches end

        with patch.object(providers, "refresh_vertex_if_due", refresh), \
                patch.object(providers, "_renewal_failed", lambda: True), \
                patch.object(providers.time, "sleep", sleep_then_stop):
            providers.start_vertex_keeper()
            self.assertTrue(providers.wait_first_renewal(timeout=5))
        self.assertEqual(calls[0], True)          # the first round is forced

    def test_wait_is_capped(self):
        providers._keeper_started = True          # a keeper that never finishes
        self.assertFalse(providers.wait_first_renewal(timeout=0.05))


if __name__ == "__main__":
    unittest.main()
