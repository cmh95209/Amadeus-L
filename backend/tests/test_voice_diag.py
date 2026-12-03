# -*- coding: utf-8 -*-
"""Offline checks for browser voice diagnostics (backend/voice_diag.py and
POST /voice/diag in backend/api.py). Covers:
  1. valid events -> "[Voice] reply <id>: ..." formatting, unknown reply -> "reply ?";
  2. invalid events, bad shapes, and unknown fields (line text / UA never logged);
  3. numeric clamping (delay_ms, wake_ms, played_s, audio_s, reply_id);
  4. oversized payloads (413) and rate limiting (429);
  5. Flask /voice/diag route with application/json and text/plain bodies.
"""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import voice_diag  # noqa: E402
from test_ceremony import _FreshAppTests  # noqa: E402


class VoiceDiagUnitTests(unittest.TestCase):
    def setUp(self):
        voice_diag.reset_rate_limit()

    def test_valid_event_formatted_with_reply_id(self):
        out = io.StringIO()
        with redirect_stdout(out):
            logged, status = voice_diag.record({
                "event": "line_arrived",
                "reply_id": 3137,
                "device": "phone",
                "source": "reply",
                "state_before": "suspended",
                "state_after": "running",
                "woke": True,
                "wake_ms": 18,
            })
        self.assertTrue(logged)
        self.assertEqual(status, 204)
        line = out.getvalue().strip()
        self.assertTrue(line.startswith("[Voice] reply 3137: line_arrived"))
        self.assertIn("device=phone", line)
        self.assertIn("source=reply", line)
        self.assertIn("state=suspended->running", line)
        self.assertIn("woke=yes", line)
        self.assertIn("wake_ms=18", line)

    def test_unknown_reply_and_stripped_private_fields(self):
        out = io.StringIO()
        with redirect_stdout(out):
            logged, status = voice_diag.record({
                "event": "stopped_early",
                "device": "PC",
                "reason": "replay",
                "started": False,
                "played_s": 0.0,
                "audio_s": 12.345,
                "text": "SECRET SPOKEN LINE MUST NEVER LOG",
                "user_agent": "Mozilla/5.0 SecretPhone/1.0",
            })
        self.assertTrue(logged)
        self.assertEqual(status, 204)
        line = out.getvalue().strip()
        self.assertTrue(line.startswith("[Voice] reply ?: stopped_early"))
        self.assertIn("device=pc", line)
        self.assertIn("reason=replay", line)
        self.assertIn("started=no", line)
        self.assertIn("audio_s=12.35", line)
        self.assertNotIn("SECRET", line)
        self.assertNotIn("Mozilla", line)

    def test_invalid_events_rejected(self):
        for bad in (
            None,
            "line_arrived",
            123,
            {},
            {"event": "arbitrary_unlisted_event"},
            {"event": ""},
            {"event": 42},
        ):
            out = io.StringIO()
            with redirect_stdout(out):
                logged, status = voice_diag.record(bad)
            self.assertFalse(logged)
            self.assertEqual(status, 400)
            self.assertEqual(out.getvalue(), "")

    def test_fields_clamped_and_bad_enums_ignored(self):
        clean = voice_diag.validate_event({
            "event": "sound_started",
            "reply_id": -5,
            "device": "spaceship",
            "delay_ms": 99_999_999,
            "wake_ms": -10,
            "played_s": 99999.9,
            "audio_s": float("nan"),
            "woke": "yes",
        })
        self.assertIsNotNone(clean)
        self.assertNotIn("reply_id", clean)
        self.assertNotIn("device", clean)
        self.assertNotIn("woke", clean)
        self.assertNotIn("audio_s", clean)
        self.assertEqual(clean["delay_ms"], voice_diag.MAX_DELAY_MS)
        self.assertEqual(clean["wake_ms"], 0)
        self.assertEqual(clean["played_s"], voice_diag.MAX_DURATION_S)

    def test_parse_body_oversized_and_malformed(self):
        big = b"{" + b"a" * (voice_diag.MAX_BODY_BYTES + 10) + b"}"
        parsed, status = voice_diag.parse_body(big)
        self.assertIsNone(parsed)
        self.assertEqual(status, 413)

        for raw in (b"", b"   ", b"not json", b"[]", b"\xff\xfe"):
            parsed, status = voice_diag.parse_body(raw)
            self.assertIsNone(parsed)
            self.assertEqual(status, 400)

    def test_rate_limiter_blocks_bursts_and_recovers(self):
        now = [100.0]
        limiter = voice_diag.RateLimiter(max_events=2, window_s=5.0, clock=lambda: now[0])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(voice_diag.record({"event": "replay_tapped", "outcome": "voicing"}, limiter=limiter), (True, 204))
            self.assertEqual(voice_diag.record({"event": "replay_tapped", "outcome": "voicing"}, limiter=limiter), (True, 204))
            self.assertEqual(voice_diag.record({"event": "replay_tapped", "outcome": "voicing"}, limiter=limiter), (False, 429))
            now[0] += 5.1
            self.assertEqual(voice_diag.record({"event": "replay_tapped", "outcome": "voicing"}, limiter=limiter), (True, 204))
        self.assertEqual(len(out.getvalue().strip().splitlines()), 3)

    def test_disabled_switch_accepts_silently(self):
        out = io.StringIO()
        with patch.object(voice_diag, "ENABLED", False), redirect_stdout(out):
            logged, status = voice_diag.record({"event": "sound_started"})
        self.assertFalse(logged)
        self.assertEqual(status, 204)
        self.assertEqual(out.getvalue(), "")


class VoiceDiagRouteTests(_FreshAppTests):
    def setUp(self):
        super().setUp()
        self.api.voice_diag.reset_rate_limit()

    def test_route_accepts_json_and_text_plain(self):
        out = io.StringIO()
        with redirect_stdout(out):
            res1 = self.client.post(
                "/voice/diag",
                json={"event": "tap_to_hear_shown", "reply_id": 42, "device": "phone", "state": "suspended"},
            )
            res2 = self.client.post(
                "/voice/diag",
                data=json.dumps({"event": "tap_to_hear_tapped", "reply_id": 42, "outcome": "played"}),
                content_type="text/plain",
            )
        self.assertEqual(res1.status_code, 204)
        self.assertEqual(res2.status_code, 204)
        lines = out.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("[Voice] reply 42: tap_to_hear_shown", lines[0])
        self.assertIn("[Voice] reply 42: tap_to_hear_tapped", lines[1])

    def test_route_rejects_invalid_and_oversized_and_rate_limits(self):
        self.assertEqual(
            self.client.post("/voice/diag", json={"event": "bogus"}).status_code,
            400,
        )
        big = json.dumps({"event": "sound_started", "pad": "x" * voice_diag.MAX_BODY_BYTES})
        self.assertEqual(
            self.client.post("/voice/diag", data=big, content_type="application/json").status_code,
            413,
        )
        small_limiter = self.api.voice_diag.RateLimiter(max_events=1, window_s=60.0)
        with patch.object(self.api.voice_diag, "_limiter", small_limiter), redirect_stdout(io.StringIO()):
            self.assertEqual(
                self.client.post("/voice/diag", json={"event": "sound_started"}).status_code,
                204,
            )
            self.assertEqual(
                self.client.post("/voice/diag", json={"event": "sound_started"}).status_code,
                429,
            )


if __name__ == "__main__":
    unittest.main()
