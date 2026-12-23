"""Phase 2 performance & flexibility tests:
- Google Service Tiers (Standard / Flex / Priority) for Replies & Background
- Resend policy Flex suppression & tier-keyed adaptive latency
- LLM / Gemini cache per-job tier headers/body & HTTP 400 tier-rejection fallback
- Hybrid Helper Model (same / provider_model / builtin / custom_server)
- Helper-aware ChatGPT background consent, summary_policy, memory_plan_bridge, sidecar mirror
- Flask API routes: /llm/google/tier, /llm/helper, /llm/helper/test
"""

from __future__ import annotations

import ast
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BACKEND = Path(__file__).resolve().parent.parent
SIDECAR_PATH = BACKEND.parent / "memory_sidecar" / "cm_sidecar.py"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import api
import builtin_llm
import builtin_server
import call_log
import chatgpt_llm
import gemini_cache
import google_tier
import helper_llm
import llm
import memory_plan_bridge
import resend_policy
import summary_policy
import vertex_priority


def _load_sidecar_funcs(*names: str, extra_ns: dict | None = None) -> dict:
    """AST-extract pure helper functions and constants from cm_sidecar.py
    (the sidecar runs in its own venv with fastapi, not the backend env)."""
    src = SIDECAR_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(SIDECAR_PATH))
    ns: dict = {
        "os": os,
        "json": json,
        "Path": Path,
        "KEY_FILE": "",
        "LLM_MODE_FILE": "__missing__",
        "_SIDECAR_TIER_FILE": "google_tier.json",
        "_SIDECAR_PRIORITY_HEADERS": google_tier.vertex_headers_for_tier(
            "https://aiplatform.googleapis.com/v1", "priority"
        ),
        "_SIDECAR_FLEX_HEADERS": google_tier.vertex_headers_for_tier(
            "https://aiplatform.googleapis.com/v1", "flex"
        ),
        "_sidecar_priority_on": lambda: False,
        "_read_app_llm": lambda: ("https://aiplatform.googleapis.com/v1", "google/gemini-4-hydrogen", "k"),
        "LearningUnavailable": RuntimeError,
    }
    if extra_ns:
        ns.update(extra_ns)
    wanted = set(names)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            mod = ast.Module(body=[node], type_ignores=[])
            exec(compile(mod, str(SIDECAR_PATH), "exec"), ns)
    return ns


class GoogleTierTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._tier_path = os.path.join(self._tmp.name, "google_tier.json")
        self._legacy_path = os.path.join(self._tmp.name, "vertex_priority.txt")
        self._p1 = mock.patch.object(google_tier, "setting_path", return_value=self._tier_path)
        self._p2 = mock.patch.object(vertex_priority, "setting_path", return_value=self._legacy_path)
        self._p1.start()
        self._p2.start()
        google_tier.clear_rejections()

    def tearDown(self):
        google_tier.clear_rejections()
        self._p1.stop()
        self._p2.stop()
        self._tmp.cleanup()

    def test_defaults_and_legacy_vertex_priority_migration(self):
        # Fresh default: standard for replies, flex (50% off) for background
        self.assertEqual(google_tier.load()["replies"], "standard")
        self.assertEqual(google_tier.load()["background"], "flex")

        # Legacy vertex_priority.txt = "on" upgrades replies to priority and keeps background flex
        Path(self._legacy_path).write_text("on\n", encoding="utf-8")
        loaded = google_tier.load()
        self.assertEqual(loaded["replies"], "priority")
        self.assertEqual(loaded["background"], "flex")

        # Saving replies=flex, background=flex syncs legacy flag back to off
        saved = google_tier.save(replies="flex", background="flex")
        self.assertEqual(saved["replies"], "flex")
        self.assertEqual(saved["background"], "flex")
        self.assertFalse(vertex_priority.is_on())

        # Flipping legacy vertex_priority.set_on(True) updates google_tier.json too
        vertex_priority.set_on(True)
        self.assertEqual(google_tier.load()["replies"], "priority")
        self.assertEqual(google_tier.load()["background"], "priority")

    def test_job_classification_and_wire_formats(self):
        google_tier.save(replies="priority", background="flex")
        vertex_url = "https://aiplatform.googleapis.com/v1beta1/projects/p/locations/global/endpoints/openapi"
        gemini_url = "https://generativelanguage.googleapis.com/v1beta/openai"

        # Foreground helpers use the replies tier.
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "reply"), "priority")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "web_triage"), "priority")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "web_reader"), "priority")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "name_reading"), "priority")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "edit_rewrite"), "priority")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "caption_now"), "priority")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "caption"), "flex")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "voice_backfill"), "flex")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "summary"), "flex")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "trust_feelings"), "flex")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-3.8-flash", "sidecar_extract"), "flex")

        # Vertex headers
        self.assertEqual(
            google_tier.vertex_headers_for_tier(vertex_url, "flex"),
            {
                "X-Vertex-AI-LLM-Request-Type": "shared",
                "X-Vertex-AI-LLM-Shared-Request-Type": "flex",
            },
        )
        self.assertEqual(
            google_tier.vertex_headers_for_tier(vertex_url, "priority"),
            {
                "X-Vertex-AI-LLM-Request-Type": "shared",
                "X-Vertex-AI-LLM-Shared-Request-Type": "priority",
            },
        )
        self.assertEqual(google_tier.vertex_headers_for_tier(vertex_url, "standard"), {})
        # Non-Vertex host gets no Vertex headers
        self.assertEqual(google_tier.vertex_headers_for_tier(gemini_url, "flex"), {})

        # Gemini API OpenAI-compat & native REST
        self.assertEqual(google_tier.gemini_extra_body_for_tier(gemini_url, "flex"), {"service_tier": "flex"})
        self.assertEqual(google_tier.gemini_extra_body_for_tier(gemini_url, "priority"), {"service_tier": "priority"})
        self.assertEqual(google_tier.gemini_extra_body_for_tier(gemini_url, "standard"), {})
        self.assertEqual(google_tier.native_service_tier(gemini_url, "gemini-3.8-flash", "summary"), "FLEX")
        self.assertEqual(google_tier.native_service_tier(gemini_url, "gemini-3.8-flash", "reply"), "PRIORITY")
        self.assertIsNone(google_tier.native_service_tier(vertex_url, "google/gemini-3.8-flash", "summary"))

    def test_tier_rejection_detection_and_session_fallback(self):
        vertex_url = "https://aiplatform.googleapis.com/v1beta1/projects/p/locations/global/endpoints/openapi"
        self.assertTrue(google_tier.is_tier_rejection(400, "service_tier 'flex' is not supported for this model"))
        self.assertTrue(google_tier.is_tier_rejection(400, "Invalid argument: X-Vertex-AI-LLM-Shared-Request-Type flex unsupported"))
        self.assertFalse(google_tier.is_tier_rejection(400, "invalid top_k parameter"))
        self.assertFalse(google_tier.is_tier_rejection(429, "service_tier flex busy"))

        google_tier.save(replies="flex", background="flex")
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-x", "reply"), "flex")
        google_tier.note_rejected(vertex_url, "google/gemini-x", "flex")
        # Rejected (provider, model, tier) silently falls back to standard for this session
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-x", "reply"), "standard")
        # Different model is unaffected
        self.assertEqual(google_tier.tier_for(vertex_url, "google/gemini-other", "reply"), "flex")
        # Session rejections are exposed in load() for the Settings UI
        self.assertEqual(
            google_tier.load()["rejected"],
            [{"provider": "vertex", "model": "gemini-x", "tier": "flex"}],
        )

    def test_single_call_touch_client_uses_prompt_cache_native_flex_and_429_retry(self):
        from langchain_core.messages import AIMessage
        from langchain_core.outputs import ChatGeneration, ChatResult

        fake_result = ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])
        vertex_url = "https://aiplatform.googleapis.com/v1beta1/projects/p/locations/global/endpoints/openapi"
        client = llm._SingleCallChatOpenAI(
            model="google/gemini-3.8-flash",
            api_key="tok",
            base_url=vertex_url,
            max_retries=0,
        )
        client._amadeus_tier = "flex"
        client._amadeus_reasoning = "low"
        client._amadeus_builtin = False

        # 1. Explicit prompt cache hit is reused directly without calling ChatOpenAI._generate
        with mock.patch.object(gemini_cache, "should_handle", return_value=True), \
             mock.patch.object(gemini_cache, "try_generate", return_value=fake_result) as tg, \
             mock.patch.object(llm.ChatOpenAI, "_generate") as raw_gen:
            out = client._generate([])
        self.assertIs(out, fake_result)
        tg.assert_called_once()
        raw_gen.assert_not_called()

        # 2. Without cache hit, Vertex Flex routes via native generateContent + retries transient 429
        attempts = {"n": 0}

        def flaky_flex(*args, **kwargs):
            attempts["n"] += 1
            if attempts["n"] == 1:
                err = RuntimeError("429 Resource exhausted")
                err.status_code = 429
                raise err
            return fake_result

        with mock.patch.object(gemini_cache, "should_handle", return_value=False), \
             mock.patch.object(gemini_cache, "try_generate_native_flex", side_effect=flaky_flex), \
             mock.patch("cloud_retry.last_busy_at", 0.0), \
             mock.patch("cloud_retry.time.sleep"), \
             mock.patch.object(llm.ChatOpenAI, "_generate") as raw_gen:
            out2 = client._generate([])
        self.assertIs(out2, fake_result)
        self.assertEqual(attempts["n"], 2)
        raw_gen.assert_not_called()

    def test_resend_policy_disables_hedge_on_flex_and_separates_tier_latencies(self):
        resend_policy._latencies.clear()
        self.assertEqual(
            resend_policy.patience_for(
                job="reply",
                prompt_chars=5000,
                effort="low",
                provider="vertex",
                model="google/gemini-3.8-flash",
                tier="flex",
            ),
            0.0,
        )
        # Standard still returns a positive patience wait
        std_wait = resend_policy.patience_for(
            job="reply",
            prompt_chars=5000,
            effort="low",
            provider="vertex",
            model="google/gemini-3.8-flash",
            tier="standard",
        )
        self.assertGreater(std_wait, 0.0)

        # Recording latency under flex does not pollute standard
        for _ in range(5):
            resend_policy.record_success("vertex", "google/gemini-3.8-flash", "reply", 25.0, tier="flex")
        for _ in range(5):
            resend_policy.record_success("vertex", "google/gemini-3.8-flash", "reply", 2.0, tier="standard")
        self.assertIn(("vertex", "google/gemini-3.8-flash", "reply", "flex"), resend_policy._latencies)
        self.assertIn(("vertex", "google/gemini-3.8-flash", "reply", "standard"), resend_policy._latencies)
        self.assertLess(
            resend_policy.adaptive_floor("vertex", "google/gemini-3.8-flash", "reply", tier="standard"),
            10.0,
        )

    def test_gemini_cache_tier_rejection_retries_standard_without_evicting_cache(self):
        google_tier.save(replies="flex", background="flex")
        calls = []

        class _Resp:
            def __init__(self, status_code, body):
                self.status_code = status_code
                self._body = body
                self.text = json.dumps(body)

            def json(self):
                return self._body

        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append({"headers": dict(headers or {}), "json": dict(json or {}), "timeout": timeout})
            if len(calls) == 1:
                return _Resp(400, {"error": {"message": "serviceTier FLEX is not supported for this model"}})
            return _Resp(200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

        endpoint = gemini_cache.parse_endpoint(
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "gemini-3.8-flash",
            "fake-key",
        )
        entry = gemini_cache.CacheEntry(
            name="cachedContents/abc",
            scope_key="scope-1",
            prefix_hashes=("h0",),
            prefix_len=1,
            created_at=0.0,
            last_used_at=0.0,
            expire_at=9e12,
            ttl_seconds=1800,
            token_count=4000,
            endpoint=endpoint,
        )
        prep = {
            "endpoint": endpoint,
            "payload": {},
            "system_instruction": None,
            "merged_contents": [
                {"role": "user", "parts": [{"text": "prefix"}]},
                {"role": "user", "parts": [{"text": "suffix"}]},
            ],
            "content_hashes": ("h0", "h1"),
            "tools": None,
            "tool_config": None,
            "scope": "scope-1",
        }

        with mock.patch.object(gemini_cache, "_prepare_call", return_value=prep), \
             mock.patch.object(gemini_cache, "_find_matching_cache", return_value=entry), \
             mock.patch.object(gemini_cache.requests, "post", side_effect=fake_post), \
             mock.patch.object(gemini_cache, "_evict_entry") as evict:
            with call_log.tag("reply"):
                out = gemini_cache.try_generate(mock.MagicMock(), [])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["json"].get("serviceTier"), "FLEX")
        self.assertEqual(calls[0]["timeout"], google_tier.FLEX_TIMEOUT_S)
        self.assertNotIn("serviceTier", calls[1]["json"])
        # Cache was NOT evicted on a tier rejection!
        evict.assert_not_called()
        self.assertIsNotNone(out)

    def test_vertex_native_flex_routes_through_generate_content(self):
        google_tier.save(replies="flex", background="flex")
        calls = []

        class _Resp:
            def __init__(self, status_code, body):
                self.status_code = status_code
                self._body = body
                self.text = json.dumps(body)

            def json(self):
                return self._body

        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append({"url": url, "headers": dict(headers or {}), "json": dict(json or {}), "timeout": timeout})
            return _Resp(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": "flex ok"}]}}],
                    "usageMetadata": {
                        "promptTokenCount": 10,
                        "candidatesTokenCount": 2,
                        "trafficType": "ON_DEMAND_FLEX",
                    },
                },
            )

        endpoint = gemini_cache.parse_endpoint(
            "https://aiplatform.googleapis.com/v1beta1/projects/p/locations/global/endpoints/openapi",
            "google/gemini-3.8-flash",
            "tok",
        )
        prep = {
            "endpoint": endpoint,
            "payload": {},
            "system_instruction": {"parts": [{"text": "sys"}]},
            "merged_contents": [{"role": "user", "parts": [{"text": "hi"}]}],
            "content_hashes": ("h0",),
            "tools": None,
            "tool_config": None,
            "scope": "scope-1",
        }
        with mock.patch.object(gemini_cache, "_prepare_call", return_value=prep), \
             mock.patch.object(gemini_cache.requests, "post", side_effect=fake_post), \
             mock.patch.object(gemini_cache, "should_handle", return_value=False):
            with call_log.tag("summary"):
                out = gemini_cache.try_generate_native_flex(mock.MagicMock(), [])
        self.assertIsNotNone(out)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0]["url"].endswith(":generateContent"))
        self.assertEqual(calls[0]["headers"].get("X-Vertex-AI-LLM-Shared-Request-Type"), "flex")
        self.assertEqual(calls[0]["timeout"], google_tier.FLEX_TIMEOUT_S)


class HelperLlmTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._helper_path = os.path.join(self._tmp.name, "helper_llm.json")
        self._p_path = mock.patch.object(helper_llm, "setting_path", return_value=self._helper_path)
        self._p_path.start()

    def tearDown(self):
        self._p_path.stop()
        self._tmp.cleanup()

    def test_load_public_masks_api_key_and_hidden_in_builtin_mode(self):
        with mock.patch("builtin_llm.active", return_value=False), \
             mock.patch.object(helper_llm, "builtin_available", return_value=True), \
             mock.patch("builtin_server.load"), \
             mock.patch("builtin_server.unload"), \
             mock.patch("llm.reset_llm"):
            saved = helper_llm.save(
                mode="custom_server",
                server_url="http://127.0.0.1:8080/v1",
                model="gemma-4",
                api_key="sk-super-secret",
            )
        self.assertNotIn("api_key", saved)
        self.assertTrue(saved["has_key"])
        self.assertTrue(saved["active_for_main"])

        # While main brain is Built-in, effective_mode is forced to "same"
        with mock.patch("builtin_llm.active", return_value=True):
            self.assertEqual(helper_llm.effective_mode(), "same")
            self.assertFalse(helper_llm.uses_builtin())
            self.assertFalse(helper_llm.load_public()["active_for_main"])

        # Changing Helper server URL without passing a new key clears the old key
        with mock.patch("builtin_llm.active", return_value=False), \
             mock.patch("builtin_server.load"), \
             mock.patch("builtin_server.unload"), \
             mock.patch("llm.reset_llm"):
            switched = helper_llm.save(
                mode="custom_server",
                server_url="http://127.0.0.1:9090/v1",
                model="other-model",
            )
            self.assertFalse(switched["has_key"])
            self.assertEqual(helper_llm.load_raw()["api_key"], "")

    def test_builtin_helper_starts_and_unloads_server_and_blocks_background_if_not_ready(self):
        with mock.patch("builtin_llm.active", return_value=False), \
             mock.patch.object(helper_llm, "builtin_available", return_value=True), \
             mock.patch("builtin_server.load") as load_mock, \
             mock.patch("builtin_server.unload") as unload_mock, \
             mock.patch("llm.reset_llm"):
            helper_llm.save(mode="builtin")
            load_mock.assert_called_once_with(allow_helper=True)

            # When builtin server isn't loaded yet:
            # - background job raises HelperUnavailable (never bills cloud main!)
            # - interactive job falls back cleanly to main
            with mock.patch.object(helper_llm, "_builtin_ready", return_value=False):
                with self.assertRaises(helper_llm.HelperUnavailable):
                    helper_llm.client_for_job("summary", api_key="key", main_model="main-model")
                with mock.patch("llm.get_llm", return_value="MAIN_CLIENT") as get_main:
                    c = helper_llm.client_for_job("web_triage", api_key="key", main_model="main-model")
                    self.assertEqual(c, "MAIN_CLIENT")
                    get_main.assert_called_once()

            # When builtin server IS ready but lacks vision, caption falls back to main
            with mock.patch.object(helper_llm, "_builtin_ready", return_value=True), \
                 mock.patch.object(helper_llm, "_builtin_has_vision", return_value=False), \
                 mock.patch("llm.get_llm", return_value="MAIN_VISION"):
                self.assertEqual(
                    helper_llm.client_for_job(
                        "caption", api_key="key", main_model="main-model", need_vision=True
                    ),
                    "MAIN_VISION",
                )

            # Switching back to "same" unloads the Built-in server
            helper_llm.save(mode="same")
            unload_mock.assert_called_once()

    def test_chatgpt_main_with_local_helper_allows_background_even_when_chatgpt_bg_off(self):
        with mock.patch("builtin_llm.active", return_value=False), \
             mock.patch("chatgpt_llm.active", return_value=True), \
             mock.patch("chatgpt_llm.background_allowed", return_value=False), \
             mock.patch.object(helper_llm, "builtin_available", return_value=True), \
             mock.patch("builtin_server.load"), \
             mock.patch("builtin_server.unload"), \
             mock.patch("llm.reset_llm"):
            # Same as main -> uses ChatGPT -> blocked by ChatGPT background consent
            helper_llm.save(mode="same")
            self.assertTrue(helper_llm.uses_chatgpt())
            self.assertFalse(helper_llm.background_allowed())

            # Built-in local helper -> does NOT use ChatGPT -> background allowed!
            helper_llm.save(mode="builtin")
            self.assertFalse(helper_llm.uses_chatgpt())
            self.assertTrue(helper_llm.background_allowed())
            # summary_policy treats background summaries as local, while main replies stay cloud!
            with mock.patch("builtin_llm.server_url", return_value="http://127.0.0.1:8091/v1"), \
                 mock.patch("builtin_llm.model_name", return_value="gemma.gguf"):
                self.assertTrue(summary_policy.is_local_provider())
                self.assertFalse(summary_policy.is_main_local_provider())

    def test_memory_plan_bridge_routes_to_app_for_local_helper_and_uses_chatgpt_helper_model(self):
        with mock.patch("builtin_llm.active", return_value=False), \
             mock.patch("chatgpt_llm.active", return_value=True), \
             mock.patch.object(helper_llm, "builtin_available", return_value=True), \
             mock.patch("builtin_server.load"), \
             mock.patch("builtin_server.unload"), \
             mock.patch("llm.reset_llm"):
            helper_llm.save(mode="builtin")
            with mock.patch.object(memory_plan_bridge, "_secret", b"test-secret"):
                with api.application.test_client() as client:
                    resp = client.get(
                        memory_plan_bridge.PATH,
                        headers={memory_plan_bridge.SECRET_HEADER: "test-secret"},
                    )
                    self.assertEqual(resp.status_code, 200)
                    self.assertEqual(resp.get_json().get("route"), "app")

            helper_llm.save(mode="provider_model", model="gpt-5.4-mini")
            self.assertEqual(helper_llm.chatgpt_memory_model(), "gpt-5.4-mini")

    def test_sidecar_mirrors_helper_llm_and_google_tier(self):
        tier_file = os.path.join(self._tmp.name, "google_tier.json")
        Path(tier_file).write_text(json.dumps({"replies": "standard", "background": "flex"}), encoding="utf-8")
        Path(self._helper_path).write_text(
            json.dumps({
                "mode": "custom_server",
                "model": "qwen-helper",
                "server_url": "http://127.0.0.1:8080/v1",
                "api_key": "",
            }),
            encoding="utf-8",
        )
        ns = _load_sidecar_funcs(
            "_connection_id",
            "_choice_for_connection",
            "_read_helper_llm",
            "_sidecar_background_tier",
            "_sidecar_tier_headers",
            "_sidecar_tier_body",
            "_learning_mode",
            "_learning_provider",
            extra_ns={
                "KEY_FILE": os.path.join(self._tmp.name, "api_key.txt"),
                "SERVER_FILE": os.path.join(self._tmp.name, "llm_server.txt"),
                "LLM_MODE_FILE": os.path.join(self._tmp.name, "local_llm.json"),
            },
        )
        vertex_url = "https://aiplatform.googleapis.com/v1beta1/projects/p/locations/global/endpoints/openapi"
        gemini_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        self.assertEqual(ns["_sidecar_background_tier"](), "flex")
        self.assertEqual(
            ns["_sidecar_tier_headers"](vertex_url),
            google_tier.vertex_headers_for_tier(vertex_url, "flex"),
        )
        self.assertEqual(ns["_sidecar_tier_body"](gemini_url), {"service_tier": "flex"})
        mode, _cfg = ns["_learning_mode"]()
        self.assertEqual(mode, "custom")
        server, model, key = ns["_learning_provider"]()
        self.assertEqual(server, "http://127.0.0.1:8080/v1")
        self.assertEqual(model, "qwen-helper")
        self.assertEqual(key, "")

    def test_sidecar_vertex_native_flex_uses_stdlib_imports(self):
        import io
        import re
        import urllib.request
        from urllib.error import HTTPError

        # Verify cm_sidecar.py actually imports `re` and `urllib.request` at top level
        src = SIDECAR_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(SIDECAR_PATH))
        imported = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
        self.assertIn("re", imported)
        self.assertIn("urllib.request", imported)

        seen_req = []

        class _FakeResp:
            status = 200

            def __init__(self, payload):
                self._raw = json.dumps(payload).encode("utf-8")

            def read(self):
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=None):
            seen_req.append((req.full_url, dict(req.header_items()), timeout))
            return _FakeResp({
                "candidates": [{"content": {"parts": [{"text": "{\"ok\":true}"}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 5},
            })

        rejected_set = set()
        ns = _load_sidecar_funcs(
            "_sidecar_vertex_native_flex_url",
            "_sidecar_call_vertex_native_flex",
            "_sidecar_note_tier_rejected",
            extra_ns={
                "re": re,
                "urllib": urllib,
                "HTTPError": HTTPError,
                "Optional": object,
                "_SIDECAR_FLEX_HEADERS": google_tier.vertex_headers_for_tier(
                    "https://aiplatform.googleapis.com/v1", "flex"
                ),
                "_SIDECAR_TIER_REJECT_HINTS": ("flex", "service_tier"),
                "_SIDECAR_REJECTED_TIERS": rejected_set,
            },
        )
        vertex_url = "https://aiplatform.googleapis.com/v1beta1/projects/my-proj/locations/global/endpoints/openapi"
        with mock.patch.object(urllib.request, "urlopen", side_effect=fake_urlopen):
            res = ns["_sidecar_call_vertex_native_flex"](
                vertex_url, "tok", "google/gemini-3.8-flash",
                [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
                temperature=0.0, max_tokens=200, level="off",
            )
        self.assertIsNotNone(res)
        text, report = res
        self.assertEqual(text, '{"ok":true}')
        self.assertEqual(report["usage"]["prompt_tokens"], 20)
        self.assertTrue(seen_req[0][0].endswith("/models/gemini-3.8-flash:generateContent"))
        self.assertEqual(seen_req[0][2], 600.0)

        # HTTP 400 tier rejection marks model rejected and returns None for clean fallback
        err_400 = HTTPError(
            seen_req[0][0], 400, "Bad Request", {}, io.BytesIO(b"Flex is not supported for this model")
        )
        with mock.patch.object(urllib.request, "urlopen", side_effect=err_400):
            res2 = ns["_sidecar_call_vertex_native_flex"](
                vertex_url, "tok", "google/gemini-4-hydrogen",
                [{"role": "user", "content": "hi"}],
                temperature=0.0, max_tokens=200, level="off",
            )
        self.assertIsNone(res2)
        self.assertIn((vertex_url.lower(), "google/gemini-4-hydrogen", "flex"), rejected_set)

    def test_api_routes_google_tier_and_helper(self):
        tier_path = os.path.join(self._tmp.name, "google_tier.json")
        legacy_path = os.path.join(self._tmp.name, "vertex_priority.txt")
        with mock.patch.object(google_tier, "setting_path", return_value=tier_path), \
             mock.patch.object(vertex_priority, "setting_path", return_value=legacy_path), \
             mock.patch("builtin_llm.active", return_value=False), \
             mock.patch.object(helper_llm, "builtin_available", return_value=False), \
             mock.patch("llm.reset_llm"):
            with api.application.test_client() as client:
                r1 = client.get("/llm/google/tier")
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r1.get_json()["replies"], "standard")

                r2 = client.post("/llm/google/tier", json={"replies": "flex", "background": "priority"})
                self.assertEqual(r2.status_code, 200)
                self.assertEqual(r2.get_json()["replies"], "flex")
                self.assertEqual(r2.get_json()["background"], "priority")

                r3 = client.post("/llm/google/tier", json={"replies": "bogus"})
                self.assertEqual(r3.status_code, 400)

                r4 = client.get("/llm/helper")
                self.assertEqual(r4.status_code, 200)
                self.assertEqual(r4.get_json()["mode"], "same")

                r5 = client.post("/llm/helper", json={"mode": "provider_model", "model": "gemini-3.8-flash"})
                self.assertEqual(r5.status_code, 200)
                self.assertEqual(r5.get_json()["mode"], "provider_model")
                self.assertEqual(r5.get_json()["model"], "gemini-3.8-flash")

                with mock.patch("llm.test_server", return_value={"reachable": True, "models": ["m1"], "error": None}):
                    r6 = client.post("/llm/helper/test", json={"server_url": "http://127.0.0.1:8080/v1"})
                    self.assertEqual(r6.status_code, 200)
                    self.assertTrue(r6.get_json()["ok"])
                    self.assertEqual(r6.get_json()["models"], ["m1"])


if __name__ == "__main__":
    unittest.main()
