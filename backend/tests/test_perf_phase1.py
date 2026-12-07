# -*- coding: utf-8 -*-
"""Phase 1 performance & 429-reduction unit tests:
  1.1 Non-blocking background attachment description warming (meaning + sidecar)
  1.2 Single-call cloud replies by default (cloud vs local vs voice_early vs ja)
  1.3 Stop 8x 429 double-retry storms (chat.py & llm.py)
  1.4 Idle cloud summary & trust_feelings backoff + sidecar quiet window
"""
import importlib.util
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import api  # noqa: E402
import chat  # noqa: E402
import chatgpt_llm  # noqa: E402
import cloud_retry  # noqa: E402
import display_lang  # noqa: E402
import llm  # noqa: E402
import meaning  # noqa: E402
import memory as store  # noqa: E402
import summary_policy  # noqa: E402


class MeaningNonBlockingWarmTests(unittest.TestCase):
    def setUp(self):
        meaning.reset()
        meaning._ready = True
        meaning._examples.clear()

    def tearDown(self):
        meaning.reset()

    def test_fits_nonblocking_returns_none_on_partial_cache_and_warms_in_chunks(self):
        done = threading.Event()
        calls = []

        def fake_embed(texts, timeout, *, with_fingerprint=False, background=False):
            calls.append((list(texts), background))
            if len(calls) >= 2:
                done.set()
            return [[1.0, 0.0] for _ in texts]

        with patch.object(meaning, "_vec", return_value=[1.0, 0.0]), \
             patch.object(meaning, "_embed", side_effect=fake_embed), \
             patch.object(meaning, "DESC_WARM_CHUNK", 3):
            # Pre-seed 1 description, leave 5 missing -> MUST return None (no partial-set scoring!)
            meaning._store_descs([("d0", [1.0, 0.0])], meaning._desc_gen)
            descs = [f"d{i}" for i in range(6)]
            self.assertIsNone(meaning.fits("my photo", descs, block=False))
            self.assertTrue(done.wait(timeout=3.0))
            deadline = time.monotonic() + 2.0
            while any(d not in meaning._desc_cache for d in descs) and time.monotonic() < deadline:
                time.sleep(0.02)
            # Background chunks used background=True and size <= 3
            self.assertTrue(all(bg for _, bg in calls))
            self.assertTrue(all(len(batch) <= 3 for batch, _ in calls))
            # Now all descriptions are cached -> scores immediately with zero new embed calls
            before = len(calls)
            scores = meaning.fits("my photo", descs, block=False)
            self.assertEqual(len(calls), before)
            self.assertEqual(scores, [1.0] * 6)

    def test_fit_nonblocking_queues_warm_and_uses_unified_cache_cap(self):
        done = threading.Event()

        def fake_embed(texts, timeout, *, with_fingerprint=False, background=False):
            done.set()
            return [[0.5, 0.5] for _ in texts]

        with patch.object(meaning, "_vec", return_value=[1.0, 0.0]), \
             patch.object(meaning, "_embed", side_effect=fake_embed):
            self.assertIsNone(meaning.fit("check cat", "orange cat photo", block=False))
            self.assertTrue(done.wait(timeout=3.0))
            deadline = time.monotonic() + 2.0
            while "orange cat photo" not in meaning._desc_cache and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertAlmostEqual(meaning.fit("check cat", "orange cat photo", block=False), 0.5)

        # Unified cap stays at DESC_KEEP (400), never shrunk to 200 by fit()
        meaning._store_descs([(f"k{i}", [1.0, 0.0]) for i in range(250)], meaning._desc_gen)
        with patch.object(meaning, "_vec", return_value=[1.0, 0.0]), \
             patch.object(meaning, "_embed", return_value=[[1.0, 0.0]]):
            meaning.fit("q", "extra-item", block=True)
        self.assertGreaterEqual(len(meaning._desc_cache), 250)


class SingleCallCloudRoutingTests(unittest.TestCase):
    def _post(self, *, is_local: bool, voice_early: bool = False, lang: str = "en", live: bool = False):
        packed = Mock(return_value=(
            chat.AmadeusPack(assistant_reply_JPS="こんにちは。", assistant_reply_ENG="Hello."),
            1, 2, 1,
        ))
        vf_turn = SimpleNamespace(
            pack=chat.AmadeusPack(assistant_reply_JPS="こんにちは。", assistant_reply_ENG=""),
            user_id=1, assistant_id=2, conv_id=1, job=None,
            wait_en=lambda timeout=120.0: "Hello.",
        )
        vf = Mock(return_value=vf_turn)
        seen_web_on = []

        def track_packed(*args, **kwargs):
            seen_web_on.append(getattr(chat._turn, "web_on", None))
            return packed(*args, **kwargs)

        body = {"user_input": "hello"}
        if voice_early:
            body["voice_early"] = True
        if live:
            body["live_reply"] = True

        with patch.object(api, "has_api_key", return_value=True), \
             patch.object(chat.store, "load_web_access", return_value=False), \
             patch.object(api.summary_policy, "is_main_local_provider", return_value=is_local), \
             patch.object(api.display_lang, "get", return_value=lang), \
             patch.object(api.memory, "load_active_conversation", return_value=1), \
             patch.object(api.memory, "load_request_turn", return_value=(None, None)), \
             patch.object(api.memory, "load_message_sources", return_value=[]), \
             patch.object(api.memory, "load_message_doc_reads", return_value=""), \
             patch.object(api, "getOutputPacked", side_effect=track_packed), \
             patch.object(api.chat, "getOutputPackedVoiceFirst", side_effect=vf):
            resp = api.application.test_client().post("/", json=body)
            _ = resp.get_data(as_text=True)
        return resp, packed, vf, seen_web_on

    def test_cloud_default_uses_single_call_packed_for_en_and_zh(self):
        for lang in ("en", "zh"):
            resp, packed, vf, seen = self._post(is_local=False, voice_early=False, lang=lang, live=True)
            self.assertEqual(resp.status_code, 200)
            packed.assert_called_once()
            vf.assert_not_called()
            self.assertEqual(seen, [False])

    def test_cloud_voice_early_keeps_voice_first(self):
        resp, packed, vf, _ = self._post(is_local=False, voice_early=True, lang="en")
        self.assertEqual(resp.status_code, 200)
        packed.assert_not_called()
        vf.assert_called_once()

    def test_cloud_japanese_display_keeps_single_ja_only_path(self):
        resp, packed, vf, _ = self._post(is_local=False, voice_early=False, lang="ja")
        self.assertEqual(resp.status_code, 200)
        packed.assert_not_called()
        vf.assert_called_once()

    def test_local_provider_keeps_voice_first(self):
        resp, packed, vf, _ = self._post(is_local=True, voice_early=False, lang="en")
        self.assertEqual(resp.status_code, 200)
        packed.assert_not_called()
        vf.assert_called_once()


class TerminalRateLimitNoDoubleRetryTests(unittest.TestCase):
    def _retried_429(self):
        err = RuntimeError("Error code: 429 - RESOURCE_EXHAUSTED")
        err.status_code = 429
        err.amadeus_retried = True
        return err

    def test_voice_first_stops_immediately_on_retried_429(self):
        fake_llm = SimpleNamespace(openai_api_base="https://aiplatform.googleapis.com/v1", model_name="m")
        with patch.object(chat, "_reply_llm", return_value=fake_llm), \
             patch.object(chat, "_is_local", return_value=False), \
             patch.object(chat, "_conversation_reply_prompt", return_value=[{"role": "user", "content": "hi"}]), \
             patch.object(chat, "_structured", side_effect=self._retried_429()), \
             patch.object(chat, "reset_llm") as mock_reset, \
             patch.object(chat, "_invoke_forced") as mock_forced:
            with self.assertRaises(RuntimeError):
                chat.getResponsePackedVoiceFirst([{"role": "user", "content": "hi"}])
            mock_reset.assert_not_called()
            mock_forced.assert_not_called()

    def test_packed_stops_immediately_on_daily_quota_429(self):
        fake_llm = SimpleNamespace(openai_api_base="https://generativelanguage.googleapis.com/v1beta/openai",
                                   model_name="m")
        daily = RuntimeError("429 daily quota exceeded")
        daily.status_code = 429
        with patch.object(chat, "_reply_llm", return_value=fake_llm), \
             patch.object(chat, "_is_local", return_value=False), \
             patch.object(chat.store, "load_web_access", return_value=False), \
             patch.object(chat.store, "load_character_book_messages", return_value=[]), \
             patch.object(chat, "_reply_recall", return_value=None), \
             patch.object(chat, "_reply_memory_block", return_value=None), \
             patch.object(chat.attachments, "picture_index_message", return_value=None), \
             patch.object(chat, "_ordered_prompt", return_value=[{"role": "user", "content": "hi"}]), \
             patch.object(chat.attachments, "with_pictures", side_effect=lambda m, *a, **k: m), \
             patch.object(chat, "_structured", side_effect=daily), \
             patch.object(chat, "reset_llm") as mock_reset, \
             patch.object(chat, "_invoke_forced") as mock_forced:
            with self.assertRaises(RuntimeError):
                chat.getResponsePacked([{"role": "user", "content": "hi"}])
            mock_reset.assert_not_called()
            mock_forced.assert_not_called()

    def test_retry_without_effort_preserves_terminal_429(self):
        client = llm._ThoughtFreeChatOpenAI(
            model="m", api_key="k", base_url="https://api.example/v1",
            extra_body={"reasoning_effort": "low"}, max_retries=0,
        )
        first_400 = RuntimeError("bad request")
        first_400.status_code = 400
        retried_429 = self._retried_429()
        with patch.object(client, "_timed_generate", side_effect=retried_429):
            with self.assertRaises(RuntimeError) as ctx:
                client._retry_without_effort(first_400, [], None, None, {}, share_client=False)
            self.assertIs(ctx.exception, retried_429)


class IdleBackgroundSchedulingTests(unittest.TestCase):
    def test_summary_policy_cloud_defaults(self):
        self.assertEqual(summary_policy.IDLE_DEBOUNCE_CLOUD_S, 45.0)
        self.assertEqual(summary_policy.max_chunks_per_burst(False), 2)
        self.assertEqual(summary_policy.max_chunks_per_burst(True), 2)

    def test_trust_rescore_skips_when_cloud_recently_busy(self):
        prev_busy = cloud_retry.last_busy_at
        try:
            cloud_retry.note_busy()
            with patch.object(chat.chatgpt_llm, "background_allowed", return_value=True), \
                 patch.object(chat.voice_gate, "wait_quiet"), \
                 patch.object(chat.summary_policy, "is_local_provider", return_value=False), \
                 patch.object(chat, "get_llm") as mock_llm:
                chat.run_trust_rescore()
                mock_llm.assert_not_called()
        finally:
            cloud_retry.last_busy_at = prev_busy

    def test_sidecar_quiet_window_and_background_admission(self):
        # Load EmbeddingAdmission directly to verify background admission yields to foreground
        spec = importlib.util.spec_from_file_location(
            "transcript_embed_jobs_test", ROOT / "memory_sidecar" / "transcript_embed_jobs.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        adm = mod.EmbeddingAdmission()
        self.assertTrue(adm.try_background())
        adm.release()
        with adm.foreground():
            self.assertFalse(adm.try_background())


if __name__ == "__main__":
    unittest.main()
