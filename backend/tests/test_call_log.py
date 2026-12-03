"""Unit tests for Part A per-call LLM logging (backend + sidecar) and cloud caption wait."""
from __future__ import annotations

import ast
import contextlib
import io
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Optional
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
SIDECAR_DIR = BACKEND_DIR.parent / "memory_sidecar"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import attachments
import call_log
import llm
import timing


def _extract_sidecar_fns(names, **scope):
    source = (SIDECAR_DIR / "cm_sidecar.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(SIDECAR_DIR / "cm_sidecar.py"))
    want = set(names)
    body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in want]
    mod = ast.Module(body=body, type_ignores=[])
    ns = dict(scope)
    exec(compile(mod, str(SIDECAR_DIR / "cm_sidecar.py"), "exec"), ns)
    return ns


class CallLogUnitTests(unittest.TestCase):
    def test_tag_context_and_safe_formatting(self):
        self.assertEqual(call_log.current_job(), "other")
        with call_log.tag("trust_feelings"):
            self.assertEqual(call_log.current_job(), "trust_feelings")
            with call_log.tag("UNKNOWN_SECRET_TEXT"):
                self.assertEqual(call_log.current_job(), "other")
            self.assertEqual(call_log.current_job(), "trust_feelings")
        self.assertEqual(call_log.current_job(), "other")

    def test_provider_name_never_leaks_keys_or_paths(self):
        self.assertEqual(
            call_log.provider_name("https://aiplatform.googleapis.com/v1/projects/secret-proj?key=AIzaSecret"),
            "vertex",
        )
        self.assertEqual(call_log.provider_name("https://openrouter.ai/api/v1"), "openrouter")
        self.assertEqual(call_log.provider_name("http://127.0.0.1:8091/v1", builtin=True), "builtin")
        self.assertEqual(call_log.provider_name("", chatgpt=True), "chatgpt")
        with patch("context_window.local_server_properties", return_value={"build_info": "ninfer 2026-12-03"}):
            self.assertEqual(call_log.provider_name("http://127.0.0.1:8081/v1", model="gemma4"), "ninfer")

    def test_emit_handles_local_cloud_missing_and_resent(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            line_local = call_log.emit(
                job="reply",
                provider="ninfer",
                report={"kind": "local", "new": 367, "reused": 5773, "wrote": 20},
                thinking="off",
                elapsed_s=1.25,
                resent=False,
            )
            line_cloud = call_log.emit(
                job="translation",
                provider="vertex",
                report={"kind": "cloud", "prompt": 11200, "cached": 9100, "wrote": 50},
                thinking="low",
                elapsed_s=14.3,
                resent=True,
            )
            line_err = call_log.emit(
                job="summary",
                provider="vertex",
                report=None,
                thinking="off",
                elapsed_s=12.0,
                resent=True,
                error_kind="TimeoutError",
            )
        self.assertIn("job=reply provider=ninfer in=6140 reused=5773 out=20 think=off time=1.25s resent=0", line_local)
        self.assertIn("job=translation provider=vertex in=11200 reused=9100 out=50 think=low time=14.30s resent=1", line_cloud)
        self.assertIn("job=summary provider=vertex in=- reused=- out=- think=off time=12.00s resent=1 err=TimeoutError", line_err)

    def test_llm_generate_body_emits_resent_flag_and_job_tag(self):
        import resend_policy
        resend_policy.reset_state()
        client = llm._ThoughtFreeChatOpenAI(
            openai_api_base="https://aiplatform.googleapis.com/v1/projects/p/endpoints/openapi",
            openai_api_key="fake-key",
            model_name="google/gemini-4-argon",
        )
        emitted = []
        attempt_n = [0]

        def slow_then_fast(messages, stop, run_manager, committed=None, share_client=False, **kwargs):
            attempt_n[0] += 1
            n = attempt_n[0]
            if n == 1:
                time.sleep(0.25)
            timing.note_server_report({
                "usage": {
                    "prompt_tokens": 500,
                    "completion_tokens": 30,
                    "prompt_tokens_details": {"cached_tokens": 200},
                }
            })
            return SimpleNamespace(generations=[])

        with patch.object(llm._ThoughtFreeChatOpenAI, "_generate_once", side_effect=slow_then_fast), \
             patch.object(call_log, "emit", side_effect=lambda **kw: emitted.append(kw)):
            with call_log.tag("trust_feelings"):
                client._generate_body([], patience=0.05, stop=None, run_manager=None)

        self.assertEqual(len(emitted), 1)
        rec = emitted[0]
        self.assertEqual(rec["job"], "trust_feelings")
        self.assertEqual(rec["provider"], "vertex")
        self.assertTrue(rec["resent"])
        self.assertEqual(rec["report"]["prompt"], 500)
        self.assertEqual(rec["report"]["cached"], 200)
        self.assertEqual(rec["report"]["wrote"], 30)

    def test_sidecar_usage_counts_and_log_line(self):
        logged = []
        scope = _extract_sidecar_fns(
            ("_is_local_host", "_sidecar_provider_name", "_sidecar_usage_counts", "_log_sidecar_call"),
            Optional=Optional,
            log=logged.append,
        )
        self.assertEqual(
            scope["_sidecar_provider_name"]("http://127.0.0.1:8081/v1", "custom", "thinking_budget"),
            "ninfer",
        )
        self.assertEqual(
            scope["_sidecar_provider_name"]("https://aiplatform.googleapis.com/v1", "custom", ""),
            "vertex",
        )
        self.assertEqual(
            scope["_sidecar_usage_counts"]({
                "usage": {
                    "prompt_tokens": 900,
                    "completion_tokens": 120,
                    "prompt_tokens_details": {"cached_tokens": 400},
                }
            }),
            (900, 400, 120),
        )
        self.assertEqual(
            scope["_sidecar_usage_counts"]({"timings": {"prompt_n": 100, "cache_n": 800, "predicted_n": 95}}),
            (900, 800, 95),
        )
        scope["_log_sidecar_call"](
            job="sidecar_extract", provider="ninfer",
            in_tok=900, reused_tok=800, out_tok=95,
            thinking="off", elapsed_s=1.5,
        )
        self.assertEqual(len(logged), 1)
        self.assertIn("LLM call: job=sidecar_extract provider=ninfer in=900 reused=800 out=95 think=off time=1.50s resent=0", logged[0])

    def test_cloud_caption_wait_exceeds_local_wait(self):
        self.assertGreater(attachments.PRE_REPLY_CAPTION_WAIT_CLOUD_S, attachments.PRE_REPLY_CAPTION_WAIT_S)
        self.assertGreaterEqual(attachments.PRE_REPLY_CAPTION_WAIT_CLOUD_S, 10.0)


if __name__ == "__main__":
    unittest.main()
