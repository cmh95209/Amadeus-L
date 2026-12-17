# -*- coding: utf-8 -*-
"""Tests for backend/gemini_cache.py (Google Vertex AI & Gemini API explicit
context caching) and its llm.py / api.py / providers.py integration."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

import cloud_retry
import gemini_cache
import llm
import memory
import providers
import reply_jobs
import requests
import timing
import vertex_priority


def _fake_response(status_code=200, json_data=None, text="", headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = requests.structures.CaseInsensitiveDict(headers or {})
    if json_data is not None:
        resp.json.return_value = json_data
        resp.text = text or json.dumps(json_data)
    else:
        resp.json.side_effect = ValueError("not json")
        resp.text = text
    return resp


def _fake_client(
    *,
    base_url="https://aiplatform.googleapis.com/v1/projects/demo-proj/locations/global/endpoints/openapi",
    model="google/gemini-3.8-flash",
    api_key="vertex-token-1",
    builtin=False,
    extra_body=None,
    payload=None,
):
    client = MagicMock()
    client.openai_api_base = base_url
    client.model_name = model
    client._amadeus_builtin = builtin
    client.request_timeout = 120.0
    client.extra_body = extra_body if extra_body is not None else {"reasoning_effort": "low"}
    key_obj = MagicMock()
    key_obj.get_secret_value.return_value = api_key
    client.openai_api_key = key_obj
    if payload is not None:
        client._get_request_payload.return_value = payload
    return client


def _long_system_text():
    # Well above MIN_PREFIX_TOKENS (4096 tokens -> >12,300 UTF-8 bytes)
    # Mix EN, JA, ZH to verify language-agnostic token estimation.
    chunk = (
        "You are Amadeus, an AI assistant built on memories. "
        "あなたはアマデウス。自然な日本語で話すこと。"
        "你是一位自然对话的助手，保持角色一致性。\n"
    )
    return chunk * 120


def _amadeus_reply_tool():
    return {
        "type": "function",
        "function": {
            "name": "AmadeusReply",
            "description": "Her spoken reply.",
            "parameters": {
                "type": "object",
                "$defs": {
                    "Mood": {"type": "string", "enum": ["neutral", "happy", "annoyed"]},
                },
                "properties": {
                    "assistant_reply_JPS": {"type": "string", "description": "Japanese line"},
                    "mood": {
                        "anyOf": [{"$ref": "#/$defs/Mood"}, {"type": "null"}],
                        "description": "Optional mood",
                    },
                },
                "required": ["assistant_reply_JPS"],
                "additionalProperties": False,
            },
        },
    }


class GeminiCacheTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        orig_mem_path = memory.PATH_TO_MEMORY
        self.addCleanup(setattr, memory, "PATH_TO_MEMORY", orig_mem_path)
        memory.PATH_TO_MEMORY = os.path.join(self._tmpdir.name, "memory.db")
        gemini_cache.clear_all(async_delete=False)
        gemini_cache.reset_unsupported_models()
        timing.start_reports()

    def tearDown(self):
        gemini_cache.clear_all(async_delete=False)
        gemini_cache.reset_unsupported_models()

    # ---------- settings persistence ----------------------------------------

    def test_settings_defaults_and_roundtrip(self):
        self.assertFalse(gemini_cache.is_on())
        self.assertEqual(gemini_cache.ttl_minutes(), 30)
        cfg = gemini_cache.load_settings()
        self.assertEqual(cfg, {"on": False, "ttl_minutes": 30, "ttl_options": [15, 30, 60]})

        saved = gemini_cache.save_settings(on=True, ttl_minutes=60)
        self.assertTrue(saved["on"])
        self.assertEqual(saved["ttl_minutes"], 60)
        self.assertTrue(gemini_cache.is_on())
        self.assertEqual(gemini_cache.ttl_minutes(), 60)

        with self.assertRaises(ValueError):
            gemini_cache.save_settings(ttl_minutes=10)
        with self.assertRaises(ValueError):
            gemini_cache.save_settings(on="yes")

    # ---------- endpoint resolution & local isolation -----------------------

    def test_parse_endpoint_vertex_gemini_and_other(self):
        v = gemini_cache.parse_endpoint(
            "https://aiplatform.googleapis.com/v1/projects/p1/locations/global/endpoints/openapi",
            "google/gemini-3.8-flash",
            "tok-abc",
        )
        self.assertIsNotNone(v)
        self.assertEqual(v.kind, "vertex")
        self.assertEqual(v.short_model, "gemini-3.8-flash")
        self.assertEqual(
            v.caches_url,
            "https://aiplatform.googleapis.com/v1beta1/projects/p1/locations/global/cachedContents",
        )
        self.assertEqual(
            v.generate_url,
            "https://aiplatform.googleapis.com/v1beta1/projects/p1/locations/global/publishers/google/models/gemini-3.8-flash:generateContent",
        )
        self.assertEqual(v.headers()["Authorization"], "Bearer tok-abc")

        vertex_priority.set_on(True)
        hdrs = v.headers(include_priority=True)
        self.assertEqual(hdrs.get("X-Vertex-AI-LLM-Shared-Request-Type"), "priority")
        self.assertNotIn("X-Vertex-AI-LLM-Shared-Request-Type", v.headers(include_priority=False))
        vertex_priority.set_on(False)

        g = gemini_cache.parse_endpoint(
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "gemini-3.8-flash",
            "AIza-test",
        )
        self.assertIsNotNone(g)
        self.assertEqual(g.kind, "gemini")
        self.assertEqual(g.caches_url, "https://generativelanguage.googleapis.com/v1beta/cachedContents")
        self.assertEqual(g.headers()["x-goog-api-key"], "AIza-test")

        self.assertIsNone(gemini_cache.parse_endpoint("http://127.0.0.1:8091/v1", "gemma-4", "x"))
        self.assertIsNone(gemini_cache.parse_endpoint("https://openrouter.ai/api/v1", "google/gemini-3.8-flash", "x"))

    def test_builtin_local_client_never_enters_gemini_cache(self):
        gemini_cache.save_settings(on=True)
        local_client = _fake_client(
            base_url="http://127.0.0.1:8091/v1",
            model="gemma-4-12b",
            builtin=True,
        )
        self.assertFalse(gemini_cache.should_handle(local_client))
        # Even if a test forced a Vertex URL onto a builtin-flagged client, builtin wins.
        fake_builtin = _fake_client(builtin=True)
        self.assertFalse(gemini_cache.should_handle(fake_builtin))

    def test_vertex_models_list_includes_gemini_4(self):
        self.assertEqual(providers.VERTEX_MODELS[0], "gemini-3.8-flash")
        self.assertIn("gemini-4-hydrogen", providers.VERTEX_MODELS)
        self.assertIn("gemini-4-argon", providers.VERTEX_MODELS)

    # ---------- OpenAI -> native Gemini conversion --------------------------

    def test_convert_messages_multimodal_tools_and_schema(self):
        payload = {
            "messages": [
                {"role": "system", "content": "System prompt"},
                {"role": "user", "content": [
                    {"type": "text", "text": "Look at this"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
                ]},
                {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "tc1", "type": "function", "function": {
                        "name": "web_search", "arguments": '{"query": "東京 天気"}'
                    }},
                ]},
                {"role": "tool", "tool_call_id": "tc1", "content": "晴れ 20C"},
                {"role": "user", "content": "Thanks!"},
                {"role": "user", "content": "[RIGHT NOW] 14:00"},
            ],
            "tools": [_amadeus_reply_tool()],
            "tool_choice": {"type": "function", "function": {"name": "AmadeusReply"}},
        }
        sys_inst, contents = gemini_cache._convert_messages(payload["messages"])
        self.assertEqual(sys_inst, {"parts": [{"text": "System prompt"}]})
        merged = gemini_cache._merge_consecutive_roles(contents)
        # user(img) -> model(fc) -> user(fr + Thanks! + RIGHT NOW merged)
        self.assertEqual([c["role"] for c in merged], ["user", "model", "user"])
        self.assertEqual(merged[0]["parts"][1]["inlineData"]["mimeType"], "image/png")
        self.assertEqual(merged[1]["parts"][0]["functionCall"]["name"], "web_search")
        self.assertEqual(merged[2]["parts"][0]["functionResponse"]["name"], "web_search")

        tools, tool_cfg = gemini_cache._convert_tools(payload)
        self.assertEqual(tool_cfg, {
            "functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": ["AmadeusReply"]}
        })
        params = tools[0]["functionDeclarations"][0]["parameters"]
        self.assertEqual(params["type"], "OBJECT")
        self.assertNotIn("additionalProperties", params)
        self.assertNotIn("$defs", params)
        self.assertEqual(params["properties"]["mood"]["type"], "STRING")
        self.assertTrue(params["properties"]["mood"]["nullable"])
        self.assertEqual(params["properties"]["mood"]["enum"], ["neutral", "happy", "annoyed"])

        # External http image URL safely bails out (returns None -> fallback)
        bad = gemini_cache._convert_messages([
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}]}
        ])
        self.assertIsNone(bad)

    # ---------- full cache warm + hit + timing + TTL refresh + rollover -----

    def test_warm_hit_timing_and_ttl_refresh(self):
        gemini_cache.save_settings(on=True, ttl_minutes=30)
        sys_text = _long_system_text()
        turn1_payload = {
            "messages": [
                {"role": "system", "content": sys_text},
                {"role": "user", "content": "Hello Amadeus"},
                {"role": "user", "content": "[RIGHT NOW] 12:00"},
            ],
            "tools": [_amadeus_reply_tool()],
            "tool_choice": {"type": "function", "function": {"name": "AmadeusReply"}},
            "max_tokens": 4096,
            "reasoning_effort": "low",
        }
        client = _fake_client(payload=turn1_payload)

        created_event = threading.Event()
        post_calls = []

        def fake_post(url, headers=None, json=None, timeout=None):
            post_calls.append((url, headers, json))
            if url.endswith("/cachedContents"):
                created_event.set()
                return _fake_response(200, {
                    "name": "projects/demo-proj/locations/global/cachedContents/c-123",
                    "usageMetadata": {"totalTokenCount": 5200},
                })
            if url.endswith(":generateContent"):
                return _fake_response(200, {
                    "candidates": [{
                        "content": {
                            "role": "model",
                            "parts": [
                                {"thought": True, "text": "internal thought"},
                                {"functionCall": {
                                    "name": "AmadeusReply",
                                    "args": {"assistant_reply_JPS": "やあ、どうかしたの？"},
                                }},
                            ],
                        },
                        "finishReason": "STOP",
                    }],
                    "usageMetadata": {
                        "promptTokenCount": 5350,
                        "cachedContentTokenCount": 5200,
                        "candidatesTokenCount": 42,
                        "thoughtsTokenCount": 80,
                        "trafficType": "ON_DEMAND_PRIORITY",
                    },
                })
            raise AssertionError(f"Unexpected POST url: {url}")

        import call_log
        with patch.object(gemini_cache.requests, "post", side_effect=fake_post), \
             call_log.tag("reply"):
            # Turn 1: no cache yet -> try_generate returns None; maybe_warm creates cache
            self.assertIsNone(gemini_cache.try_generate(client, []))
            self.assertTrue(gemini_cache.maybe_warm(client, []))
            self.assertTrue(created_event.wait(timeout=3.0))
            # Wait briefly for worker thread to store entry
            deadline = time.time() + 2.0
            while not gemini_cache._caches and time.time() < deadline:
                time.sleep(0.01)
            self.assertIn("projects/demo-proj/locations/global/cachedContents/c-123", gemini_cache._caches)

            # Turn 2: same system + tool shape, plus turn 1 history + new user turn
            turn2_payload = {
                "messages": [
                    {"role": "system", "content": sys_text},
                    {"role": "user", "content": "Hello Amadeus"},
                    {"role": "assistant", "content": "やあ、どうかしたの？"},
                    {"role": "user", "content": "你好，今天过得怎么样？"},
                    {"role": "user", "content": "[RIGHT NOW] 12:01"},
                ],
                "tools": [_amadeus_reply_tool()],
                "tool_choice": {"type": "function", "function": {"name": "AmadeusReply"}},
                "max_tokens": 4096,
                "reasoning_effort": "low",
            }
            # Simulate a 45-min Vertex token refresh: new token on client!
            client2 = _fake_client(api_key="vertex-token-2", payload=turn2_payload)
            result = gemini_cache.try_generate(client2, [])
            self.assertIsNotNone(result)
            msg = result.generations[0].message
            self.assertEqual(msg.tool_calls[0]["name"], "AmadeusReply")
            self.assertEqual(msg.tool_calls[0]["args"]["assistant_reply_JPS"], "やあ、どうかしたの？")
            self.assertEqual(msg.additional_kwargs.get("reasoning"), "internal thought")

            # Verify native generateContent payload had cachedContent and NO systemInstruction/tools
            gen_url, gen_hdrs, gen_body = post_calls[-1]
            self.assertTrue(gen_url.endswith(":generateContent"))
            self.assertEqual(gen_hdrs["Authorization"], "Bearer vertex-token-2")
            self.assertEqual(gen_body["cachedContent"], "projects/demo-proj/locations/global/cachedContents/c-123")
            self.assertNotIn("systemInstruction", gen_body)
            self.assertNotIn("tools", gen_body)
            self.assertNotIn("toolConfig", gen_body)
            self.assertEqual(gen_body["generationConfig"]["thinkingConfig"]["thinkingLevel"], "LOW")

            # Verify timing report logged cached_tokens = 5200
            reports = timing.take_reports()
            self.assertEqual(len(reports), 1)
            self.assertEqual(reports[0]["prompt"], 5350)
            self.assertEqual(reports[0]["cached"], 5200)
            self.assertEqual(reports[0]["thinking"], 80)

        # Near-expiry TTL refresh triggers PATCH without recreating cache
        patch_event = threading.Event()
        patch_calls = []

        def fake_patch(url, headers=None, params=None, json=None, timeout=None):
            patch_calls.append((url, params, json))
            patch_event.set()
            return _fake_response(200, {"name": "projects/demo-proj/locations/global/cachedContents/c-123"})

        entry = gemini_cache._caches["projects/demo-proj/locations/global/cachedContents/c-123"]
        entry.expire_at = time.monotonic() + 120.0  # < REFRESH_WINDOW_S (600 s)
        with patch.object(gemini_cache.requests, "post", side_effect=fake_post), \
             patch.object(gemini_cache.requests, "patch", side_effect=fake_patch):
            with call_log.tag("touch_reaction"), patch.object(
                    gemini_cache, "_schedule_refresh_ttl") as refresh:
                self.assertIsNotNone(gemini_cache.try_generate(client2, []))
                refresh.assert_not_called()
            with call_log.tag("reply"):
                self.assertIsNotNone(gemini_cache.try_generate(client2, []))
            self.assertTrue(patch_event.wait(timeout=3.0))
            self.assertEqual(patch_calls[0][1], {"updateMask": "ttl"})
            self.assertEqual(patch_calls[0][2], {"ttl": "1800s"})

    # ---------- failure & fallback handling ---------------------------------

    def test_unsupported_model_remembered_for_gemini_4(self):
        gemini_cache.save_settings(on=True)
        payload = {
            "messages": [
                {"role": "system", "content": _long_system_text()},
                {"role": "user", "content": "Hi"},
            ],
        }
        client = _fake_client(model="google/gemini-4-hydrogen", payload=payload)
        done = threading.Event()

        def fake_post(url, **kwargs):
            done.set()
            return _fake_response(400, text="Explicit caching is not supported for this model.")

        import call_log
        with patch.object(gemini_cache.requests, "post", side_effect=fake_post) as mock_post, \
             call_log.tag("reply"):
            self.assertTrue(gemini_cache.maybe_warm(client, []))
            self.assertTrue(done.wait(timeout=3.0))
            deadline = time.time() + 2.0
            while ("vertex", "gemini-4-hydrogen") not in gemini_cache._unsupported_models and time.time() < deadline:
                time.sleep(0.01)
            self.assertIn(("vertex", "gemini-4-hydrogen"), gemini_cache._unsupported_models)
            # Second call skips immediately without another HTTP POST
            self.assertFalse(gemini_cache.maybe_warm(client, []))
            self.assertEqual(mock_post.call_count, 1)

    def test_404_evicts_and_falls_back_429_is_retryable(self):
        gemini_cache.save_settings(on=True)
        payload = {
            "messages": [
                {"role": "system", "content": _long_system_text()},
                {"role": "user", "content": "Hi"},
            ],
        }
        client = _fake_client(payload=payload)
        ep = gemini_cache.parse_endpoint(client.openai_api_base, client.model_name, "tok")
        sys_inst, contents = gemini_cache._convert_messages(payload["messages"])
        scope = gemini_cache._scope_key(ep, sys_inst, None, None)
        cache_name = "projects/demo-proj/locations/global/cachedContents/c-999"
        gemini_cache._caches[cache_name] = gemini_cache.CacheEntry(
            name=cache_name,
            endpoint=ep,
            scope_key=scope,
            prefix_len=0,
            prefix_hashes=(),
            token_count=5000,
            expire_at=time.monotonic() + 1800,
            ttl_seconds=1800,
            created_at=time.monotonic(),
            last_used_at=time.monotonic(),
        )

        # 429 raises GeminiHttpError recognized as retryable by cloud_retry
        with patch.object(
            gemini_cache.requests, "post",
            return_value=_fake_response(429, text="Resource exhausted", headers={"Retry-After": "3"}),
        ):
            with self.assertRaises(gemini_cache.GeminiHttpError) as ctx:
                gemini_cache.try_generate(client, [])
            self.assertTrue(cloud_retry.is_retryable(ctx.exception))
            self.assertEqual(cloud_retry.retry_after(ctx.exception), 3.0)

        # 404 evicts the stale cache entry and returns None (silent fallback)
        with patch.object(
            gemini_cache.requests, "post",
            return_value=_fake_response(404, text="CachedContent not found"),
        ):
            self.assertIsNone(gemini_cache.try_generate(client, []))
            self.assertNotIn(cache_name, gemini_cache._caches)

    def test_toggle_off_deletes_active_caches(self):
        gemini_cache.save_settings(on=True)
        ep = gemini_cache.parse_endpoint(
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "gemini-3.8-flash",
            "key-1",
        )
        gemini_cache._caches["cachedContents/abc"] = gemini_cache.CacheEntry(
            name="cachedContents/abc",
            endpoint=ep,
            scope_key="s",
            prefix_len=0,
            prefix_hashes=(),
            token_count=5000,
            expire_at=time.monotonic() + 1800,
            ttl_seconds=1800,
            created_at=time.monotonic(),
            last_used_at=time.monotonic(),
        )
        deleted = threading.Event()
        deleted_urls = []

        def fake_delete(url, **kwargs):
            deleted_urls.append(url)
            deleted.set()
            return _fake_response(200)

        with patch.object(gemini_cache.requests, "delete", side_effect=fake_delete):
            gemini_cache.save_settings(on=False)
            self.assertTrue(deleted.wait(timeout=3.0))
        self.assertEqual(
            deleted_urls,
            ["https://generativelanguage.googleapis.com/v1beta/cachedContents/abc"],
        )
        self.assertEqual(gemini_cache._caches, {})

    def test_cancelled_reply_job_raises_before_request(self):
        gemini_cache.save_settings(on=True)
        payload = {
            "messages": [
                {"role": "system", "content": _long_system_text()},
                {"role": "user", "content": "Hello"},
            ],
        }
        client = _fake_client(payload=payload)
        ep = gemini_cache.parse_endpoint(client.openai_api_base, client.model_name, "tok")
        sys_inst, _ = gemini_cache._convert_messages(payload["messages"])
        scope = gemini_cache._scope_key(ep, sys_inst, None, None)
        gemini_cache._caches["projects/demo-proj/locations/global/cachedContents/c-can"] = gemini_cache.CacheEntry(
            name="projects/demo-proj/locations/global/cachedContents/c-can",
            endpoint=ep,
            scope_key=scope,
            prefix_len=0,
            prefix_hashes=(),
            token_count=5000,
            expire_at=time.monotonic() + 1800,
            ttl_seconds=1800,
            created_at=time.monotonic(),
            last_used_at=time.monotonic(),
        )
        with patch.object(reply_jobs, "check_cancelled", side_effect=reply_jobs.Cancelled()):
            with self.assertRaises(reply_jobs.Cancelled):
                gemini_cache.try_generate(client, [])

    def test_short_prompt_skips_caching(self):
        import call_log
        gemini_cache.save_settings(on=True)
        payload = {
            "messages": [
                {"role": "system", "content": "Translate to English."},
                {"role": "user", "content": "こんにちは"},
            ],
        }
        client = _fake_client(payload=payload)
        with call_log.tag("reply"):
            self.assertFalse(gemini_cache.maybe_warm(client, []))

    def test_background_and_oneoff_jobs_never_warm_cache(self):
        import call_log
        gemini_cache.save_settings(on=True)
        payload = {
            "messages": [
                {"role": "system", "content": "System " + ("x" * 20000)},
                {"role": "user", "content": "hello"},
            ],
        }
        client = _fake_client(payload=payload)
        with patch.object(gemini_cache.requests, "post") as mock_post:
            for job in ("greeting", "touch_reaction", "summary", "trust_feelings", "attach_reaction", "caption", "doc_summary", "other"):
                with call_log.tag(job):
                    self.assertFalse(gemini_cache.maybe_warm(client, []), msg=f"job={job} should not warm")
            mock_post.assert_not_called()

    def test_api_routes_get_and_post_gemini_cache(self):
        import api
        app_client = api.application.test_client()
        r0 = app_client.get("/llm/gemini/cache")
        self.assertEqual(r0.status_code, 200)
        self.assertEqual(r0.get_json(), {"on": False, "ttl_minutes": 30, "ttl_options": [15, 30, 60]})

        r1 = app_client.post("/llm/gemini/cache", json={"on": True, "ttl_minutes": 60})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.get_json(), {"on": True, "ttl_minutes": 60, "ttl_options": [15, 30, 60]})

        r_bad = app_client.post("/llm/gemini/cache", json={"ttl_minutes": 99})
        self.assertEqual(r_bad.status_code, 400)

        r_empty = app_client.post("/llm/gemini/cache", json={})
        self.assertEqual(r_empty.status_code, 400)


if __name__ == "__main__":
    unittest.main()
