# -*- coding: utf-8 -*-
"""Tests for Phase 1 YouTube Watching & Unified Video Watch Memory."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image

import api
import attachments
import call_log
import chat
import chatgpt_llm
import context_window
import gemini_cache
import llm as llm_mod
import meaning
import memory as store
import video
import weblinks
import youtube
from test_attachments import TempStore, images, picture, prompt
from test_video_prompt import VideoStore


SAMPLE_VID = "dQw4w9WgXcQ"
SAMPLE_URL = f"https://www.youtube.com/watch?v={SAMPLE_VID}"


def _make_sprite_sheet(cols=4, rows=2, w=160, h=90) -> bytes:
    img = Image.new("RGB", (cols * w, rows * h), (20, 40, 80))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


def _sample_info(duration=210.0, with_transcript=True, with_sb=True) -> dict:
    transcript = [
        {"start": 0.0, "end": 4.0, "text": "Welcome everyone to this breakdown."},
        {"start": 45.0, "end": 52.0, "text": "ここがギターソロの最高潮です！"},
        {"start": 120.0, "end": 128.0, "text": "这里讲到了时间机器的核心原理。"},
        {"start": 165.0, "end": 172.0, "text": "Ini bahagian paling kelakar dalam video ini!"},
    ] if with_transcript else []
    spec = (
        "https://i.ytimg.com/sb/dQw4w9WgXcQ/storyboard3_L$L/$N.jpg"
        "|48#27#100#10#10#0#default#abc"
        "|160#90#8#4#2#25000#M$M#xyz123"
    ) if with_sb else ""
    return {
        "video_id": SAMPLE_VID,
        "canonical_url": SAMPLE_URL,
        "title": "Sample Companion Clip",
        "channel": "Future Gadget Lab",
        "duration": duration,
        "publish_date": "2026-11-20",
        "description": "0:00 Intro\n0:45 Guitar solo\n2:00 Core physics\n2:45 Funny ending",
        "is_live": False,
        "is_private": False,
        "is_unlisted": False,
        "chapters": [
            {"start": 0.0, "title": "Intro"},
            {"start": 45.0, "title": "Guitar solo"},
            {"start": 120.0, "title": "Core physics"},
            {"start": 165.0, "title": "Funny ending"},
        ],
        "transcript": transcript,
        "transcript_lang": "en",
        "transcript_manual": True,
        "storyboard_spec": spec,
        "source": "direct",
    }


class TestYouTubeUrlParsing(unittest.TestCase):
    def test_all_valid_url_forms_and_timestamps(self):
        cases = [
            (f"https://www.youtube.com/watch?v={SAMPLE_VID}", None, False, False),
            (f"https://m.youtube.com/watch?v={SAMPLE_VID}&t=125", 125.0, False, False),
            (f"https://music.youtube.com/watch?v={SAMPLE_VID}&t=2m5s", 125.0, False, False),
            (f"https://youtu.be/{SAMPLE_VID}?t=1h2m3s", 3723.0, False, False),
            (f"https://www.youtube.com/shorts/{SAMPLE_VID}", None, True, False),
            (f"https://www.youtube.com/live/{SAMPLE_VID}?start=45", 45.0, False, True),
            (f"https://www.youtube.com/embed/{SAMPLE_VID}#t=90s", 90.0, False, False),
        ]
        for url, exp_t, exp_short, exp_live in cases:
            parsed = youtube.parse_youtube_url(url)
            self.assertIsNotNone(parsed, url)
            self.assertEqual(parsed["video_id"], SAMPLE_VID)
            self.assertEqual(parsed["canonical_url"], SAMPLE_URL)
            self.assertEqual(parsed["start_s"], exp_t, url)
            self.assertEqual(parsed["is_short"], exp_short, url)
            self.assertEqual(parsed["is_live"], exp_live, url)

    def test_rejects_malformed_ids_and_non_video_pages(self):
        bad = [
            "https://www.youtube.com/@SomeChannel",
            "https://www.youtube.com/results?search_query=amadeus",
            "https://www.youtube.com/playlist?list=PL1234567890",
            "https://www.youtube.com/watch?v=short",
            "https://www.youtube.com/watch?v=toolong123456",
            "https://www.youtube.com/watch?v=--exec=evil",
            "https://youtu.be/../../etc/passwd",
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "javascript:alert(1)",
        ]
        for url in bad:
            self.assertIsNone(youtube.parse_youtube_url(url), url)


class TestWebVideoModeSettings(TempStore):
    def test_settings_persistence_and_routes(self):
        self.assertEqual(youtube.load_mode(), "auto")
        self.assertEqual(youtube.save_mode("lightweight"), "lightweight")
        self.assertEqual(youtube.load_mode(), "lightweight")
        with self.assertRaises(ValueError):
            youtube.save_mode("invalid")

        client = api.application.test_client()
        r = client.get("/webVideoMode")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["mode"], "lightweight")

        r2 = client.post("/settings/web-video-mode", json={"mode": "download"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.get_json()["mode"], "download")
        self.assertEqual(youtube.load_mode(), "download")

        r3 = client.post("/webVideoMode", json={"mode": "bogus"})
        self.assertEqual(r3.status_code, 400)


class TestExtractionAndSelection(unittest.TestCase):
    def tearDown(self):
        meaning.reset()

    def test_caption_parsing_and_asr_dedup_multilingual(self):
        json3 = json.dumps({
            "events": [
                {"tStartMs": 0, "dDurationMs": 2000, "segs": [{"utf8": "Hello world"}]},
                {"tStartMs": 1200, "dDurationMs": 2000, "segs": [{"utf8": "Hello world today"}]},
                {"tStartMs": 3000, "dDurationMs": 2000, "segs": [{"utf8": "today we build Amadeus"}]},
                {"tStartMs": 10000, "dDurationMs": 2000, "segs": [{"utf8": "これはテストです"}]},
                {"tStartMs": 14000, "dDurationMs": 2000, "segs": [{"utf8": "这是中文测试"}]},
                {"tStartMs": 18000, "dDurationMs": 2000, "segs": [{"utf8": "Ini ujian Bahasa Melayu"}]},
            ]
        })
        segs = youtube.parse_json3_captions(json3)
        joined = " | ".join(s["text"] for s in segs)
        self.assertIn("Hello world today", joined)
        self.assertIn("we build Amadeus", joined)
        self.assertNotIn("today today", joined)
        self.assertIn("これはテストです", joined)
        self.assertIn("这是中文测试", joined)
        self.assertIn("Ini ujian Bahasa Melayu", joined)

        xml_raw = '<transcript><text start="1.5" dur="2.0">First &amp; line</text><text start="5.0" dur="2.0">Second line</text></transcript>'
        xsegs = youtube.parse_xml_captions(xml_raw)
        self.assertEqual(len(xsegs), 2)
        self.assertEqual(xsegs[0]["text"], "First & line")

    def test_description_chapters_and_storyboard_slicing(self):
        info = _sample_info()
        chapters = youtube.parse_description_chapters(info["description"], info["duration"])
        self.assertEqual(len(chapters), 4)
        self.assertEqual(chapters[1], {"start": 45.0, "title": "Guitar solo"})

        sheet = _make_sprite_sheet(cols=4, rows=2, w=160, h=90)
        stills = youtube.slice_storyboard_stills(
            info["storyboard_spec"],
            info["duration"],
            max_stills=4,
            fetcher=lambda url: sheet,
        )
        self.assertEqual(len(stills), 4)
        self.assertTrue(all(s["data_url"].startswith("data:image/jpeg;base64,") for s in stills))

    def test_embedder_ranked_chunk_selection_and_soft_fail(self):
        # Build a long transcript across EN / JA / ZH / Malay chapters
        info = _sample_info(duration=600.0)
        long_segs = []
        for idx, (st, text) in enumerate([
            (0.0, "Intro greeting and welcome " * 20),
            (60.0, "ギターソロが最高に盛り上がるシーン " * 20),
            (180.0, "量子力学と時間機械の物理学の解説 " * 20),
            (300.0, "关于拉面汤底和配料的详细做法 " * 20),
            (420.0, "Bahagian lawak tentang kucing melompat ke atas meja " * 20),
        ]):
            long_segs.append({"start": st, "end": st + 30.0, "text": text.strip()})

        # 1) With fake embedder favoring the Malay cat chunk for a Malay query
        def fake_embed(texts):
            out = []
            for t in texts:
                if "kucing" in t.lower() or "cat" in t.lower():
                    out.append([1.0, 0.0, 0.0])
                elif "拉面" in t:
                    out.append([0.0, 1.0, 0.0])
                else:
                    out.append([0.0, 0.0, 1.0])
            return out

        meaning.use_embedder(fake_embed)
        selected, trimmed = youtube.select_transcript_slices(
            long_segs, "apa jadi dengan kucing?", max_chars=900
        )
        self.assertTrue(trimmed)
        self.assertIn("kucing melompat", selected)

        # 2) Soft-fail when sidecar is off (keyword overlap fallback in ZH)
        meaning.reset()
        selected_zh, trimmed_zh = youtube.select_transcript_slices(
            long_segs, "拉面汤底", max_chars=900
        )
        self.assertTrue(trimmed_zh)
        self.assertIn("拉面汤底", selected_zh)


class TestGeminiNativeVideo(unittest.TestCase):
    def test_convert_content_parts_youtube_and_inline_video(self):
        yt_rv = context_window.RenderedVideo(
            SAMPLE_URL, 120.0,
            tokens_per_second=110,
            video_metadata={"fps": 0.5, "startOffset": "10s", "endOffset": "130s"},
            media_resolution="low",
        )
        parts = gemini_cache._convert_content_parts([
            {"type": "text", "text": "watch this"},
            yt_rv,
        ])
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[1]["fileData"], {"mimeType": "video/mp4", "fileUri": SAMPLE_URL})
        self.assertEqual(parts[1]["videoMetadata"], {"fps": 0.5, "startOffset": "10s", "endOffset": "130s"})
        self.assertEqual(parts[1]["mediaResolution"], {"level": "MEDIA_RESOLUTION_LOW"})

        inline_rv = context_window.RenderedVideo("data:video/mp4;base64,QUJD", 30.0)
        iparts = gemini_cache._convert_content_parts([inline_rv])
        self.assertEqual(iparts[0]["inlineData"], {"mimeType": "video/mp4", "data": "QUJD"})

        # Arbitrary external non-YouTube video URL is refused cleanly
        self.assertIsNone(gemini_cache._convert_content_parts([
            {"type": "video_url", "video_url": {"url": "https://evil.example/a.mp4"}}
        ]))

    def test_try_generate_native_video_and_400_fallback(self):
        client = llm_mod._ThoughtFreeChatOpenAI(
            model="gemini-3.8-flash",
            openai_api_key="test-key",
            openai_api_base="https://generativelanguage.googleapis.com/v1beta/openai",
        )
        rv = context_window.RenderedVideo(
            SAMPLE_URL, 60.0,
            tokens_per_second=110,
            video_metadata={"fps": 1.0},
            media_resolution="low",
        )
        msgs = [{"role": "user", "content": [{"type": "text", "text": "react"}, rv]}]

        posted = []

        def fake_post(url, headers=None, json=None, timeout=None):
            posted.append((url, json))
            if len(posted) == 1:
                return SimpleNamespace(status_code=400, text="videoMetadata not supported on this model")
            return SimpleNamespace(
                status_code=200,
                text="{}",
                json=lambda: {
                    "candidates": [{"content": {"parts": [{"text": "Great song!"}]}}],
                    "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 12},
                },
            )

        with patch.object(gemini_cache.requests, "post", side_effect=fake_post), \
             patch.object(gemini_cache, "is_on", return_value=False):
            res = gemini_cache.try_generate_native_video(client, msgs)

        self.assertIsNotNone(res)
        self.assertEqual(res.generations[0].message.content, "Great song!")
        self.assertEqual(len(posted), 2)
        # First attempt sent videoMetadata + mediaResolution; second stripped them
        first_vpart = posted[0][1]["contents"][0]["parts"][1]
        second_vpart = posted[1][1]["contents"][0]["parts"][1]
        self.assertIn("videoMetadata", first_vpart)
        self.assertIn("mediaResolution", first_vpart)
        self.assertNotIn("videoMetadata", second_vpart)
        self.assertNotIn("mediaResolution", second_vpart)
        self.assertEqual(second_vpart["fileData"]["fileUri"], SAMPLE_URL)

        # OpenAI-compat _get_request_payload strips Gemini-only keys (for OpenRouter safety)
        or_payload = client._get_request_payload(msgs)
        self.assertEqual(
            or_payload["messages"][0]["content"][1],
            {"type": "video_url", "video_url": {"url": SAMPLE_URL}},
        )

    def test_maybe_warm_skips_video_and_watch_memory_jobs(self):
        client = llm_mod._ThoughtFreeChatOpenAI(
            model="gemini-3.8-flash",
            openai_api_key="test-key",
            openai_api_base="https://generativelanguage.googleapis.com/v1beta/openai",
        )
        rv = context_window.RenderedVideo(SAMPLE_URL, 60.0)
        with call_log.tag("reply"):
            self.assertFalse(gemini_cache.maybe_warm(client, [{"role": "user", "content": [rv]}]))
        with call_log.tag("video_watch_memory"):
            self.assertFalse(gemini_cache.maybe_warm(client, [{"role": "user", "content": "notes"}]))

    def test_can_watch_videos_enabled_for_vertex_and_gemini(self):
        attachments.reset_capabilities()
        self.assertTrue(attachments._probe_video(
            "https://aiplatform.googleapis.com/v1beta1/projects/p/locations/global/endpoints/openapi",
            "google/gemini-3.8-flash",
        ))
        self.assertTrue(attachments._probe_video(
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "gemini-3.8-flash",
        ))


class TestProviderPathsAndWatchMemory(TempStore):
    def test_payloads_across_providers_and_modes(self):
        short_info = _sample_info(duration=180.0)
        long_info = _sample_info(duration=1800.0)
        stills = [{"t": 10.0, "data_url": "data:image/jpeg;base64,AA=="}]

        # 1) Vertex/Gemini short clip -> native_direct
        p_short = youtube.build_turn_payload(short_info, capability="gemini_native", model="gemini-3.8-flash")
        self.assertEqual(p_short["watch_mode"], "native_direct")
        self.assertTrue(p_short["uses_native_video"])
        vpart = next(p for p in p_short["parts"] if p.get("type") == "video_url")
        self.assertEqual(vpart["video_metadata"]["fps"], 0.5)
        self.assertEqual(vpart["media_resolution"], "low")

        # 2) Vertex/Gemini long clip with ?t=900 -> native_slice
        p_slice = youtube.build_turn_payload(long_info, start_s=900.0, capability="gemini_native", model="gemini-3.8-flash")
        self.assertEqual(p_slice["watch_mode"], "native_slice")
        vpart_s = next(p for p in p_slice["parts"] if p.get("type") == "video_url")
        self.assertEqual(vpart_s["video_metadata"]["startOffset"], "885s")
        self.assertEqual(vpart_s["video_metadata"]["endOffset"], "1065s")

        # 3) Vertex/Gemini long clip without ?t= -> native_agentic on Gemini 3.8+
        p_ag = youtube.build_turn_payload(long_info, capability="gemini_native", model="gemini-3.8-flash")
        self.assertEqual(p_ag["watch_mode"], "native_agentic")
        vpart_a = next(p for p in p_ag["parts"] if p.get("type") == "video_url")
        self.assertEqual(vpart_a.processing_mode, "agentic")
        self.assertLessEqual(vpart_a.context_tokens, context_window.AGENTIC_MAX_ESTIMATE_TOKENS)

        # 4) OpenRouter Gemini -> openrouter_native
        p_or = youtube.build_turn_payload(short_info, capability="openrouter_native", model="google/gemini-2.5-flash")
        self.assertEqual(p_or["watch_mode"], "openrouter_native")
        self.assertTrue(p_or["uses_native_video"])

        # 5) ChatGPT / Built-in local lightweight -> stills + transcript, compatible with chatgpt_llm._response_input
        p_cg = youtube.build_turn_payload(short_info, capability="lightweight_vision", local=False, stills=stills)
        self.assertEqual(p_cg["watch_mode"], "lightweight_vision")
        self.assertFalse(p_cg["uses_native_video"])
        self.assertIn(youtube.YOUTUBE_STILLS_RULE, "\n".join(p["text"] for p in p_cg["parts"] if p.get("type") == "text"))
        # M2: required_text (text-only fallback) must NOT contain PREVIEW STILLS or YOUTUBE_STILLS_RULE!
        self.assertNotIn("PREVIEW STILLS", p_cg["required_text"])
        self.assertNotIn(youtube.YOUTUBE_STILLS_RULE, p_cg["required_text"])
        self.assertIn(youtube.YOUTUBE_TEXT_RULE, p_cg["required_text"])
        cg_converted = list(chatgpt_llm._response_input([{"role": "user", "content": p_cg["parts"]}]))
        self.assertTrue(any(p["type"] == "input_image" for p in cg_converted[0]["content"]))
        self.assertTrue(any(p["type"] == "input_text" for p in cg_converted[0]["content"]))

    def test_watch_memory_budget_and_chatgpt_background_gate(self):
        # Cloud greedy scaling vs local safe ceiling cap
        cloud_b = youtube.watch_memory_budget(1800, ceiling=100_000, local=False)
        local_b = youtube.watch_memory_budget(1800, ceiling=8192, local=True)
        self.assertGreaterEqual(cloud_b, 4000)
        self.assertLessEqual(cloud_b, youtube.WATCH_MEMORY_MAX_TOKENS_CLOUD)
        self.assertLessEqual(local_b, int(8192 * youtube.WATCH_MEMORY_LOCAL_CEILING_SHARE))

        # Respects chatgpt_llm.background_allowed() == False
        fake_llm = MagicMock()
        with patch.object(chatgpt_llm, "active", return_value=True), \
             patch.object(chatgpt_llm, "background_allowed", return_value=False):
            out = youtube.write_watch_memory(fake_llm, _sample_info())
        self.assertEqual(out, "")
        fake_llm.invoke.assert_not_called()


class TestYtDlpDownloadMode(TempStore):
    def test_download_seeds_captions_and_guards_limits(self):
        # Long video without ?t= is refused cleanly
        long_info = _sample_info(duration=900.0)
        with patch.object(video, "tools_ready", return_value=True):
            with self.assertRaises(youtube.YouTubeError) as ctx:
                youtube.download_to_attachment(SAMPLE_VID, 1, info=long_info)
            self.assertEqual(ctx.exception.code, "too_long")

        # Short video downloads into video.attach_downloaded_video with pre-seeded captions
        short_info = _sample_info(duration=120.0)
        created_opts = {}

        class FakeYDL:
            def __init__(self, opts):
                created_opts.update(opts)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def download(self, urls):
                self.urls = urls
                out_path = created_opts["outtmpl"].replace("%(ext)s", "mp4")
                Path(out_path).write_bytes(b"fake-mp4-bytes")

        fake_mod = SimpleNamespace(YoutubeDL=FakeYDL)
        with patch.dict(sys.modules, {"yt_dlp": fake_mod}), \
             patch.object(video, "tools_ready", return_value=True), \
             patch.object(video, "_tool", return_value="C:/ffmpeg/bin/ffmpeg.exe"), \
             patch.object(video, "probe", return_value={"duration": 120.0, "width": 1280, "height": 720, "has_audio": True, "codec": "h264"}), \
             patch.object(video, "_card_picture", side_effect=lambda src, dur, base: (
                 Path(store.attachments_dir(), base + "card.jpg").write_bytes(picture()),
                 Path(store.attachments_dir(), base + "thumb.jpg").write_bytes(picture()),
             )), \
             patch.object(video, "start") as start_mock:
            row = youtube.download_to_attachment(SAMPLE_VID, 1, info=short_info)

        start_mock.assert_called_once()
        meta = video.load_meta(row)
        self.assertEqual(meta["speech"]["state"], "done")
        self.assertEqual(meta["speech"]["source"], "youtube_captions")
        self.assertEqual(len(meta["speech"]["segments"]), 4)
        self.assertEqual(meta["source_url"], SAMPLE_URL)
        # Temp dir cleaned up
        self.assertFalse(os.path.exists(os.path.dirname(created_opts["outtmpl"])))


class TestUploadedVideoWatchMemory(VideoStore):
    def test_turn2_desk_swaps_16_stills_for_watch_memory(self):
        v = self.vid(name="concert.mp4", duration=180.0, frames=16)
        video._save_watch_notes(v, {
            "total": 1,
            "memory": "Warm live acoustic vibe. [0:45] Crowd cheers during the chorus.",
            "stretches": [{"from": 0.0, "to": 180.0, "note": "Warm live acoustic vibe."}],
        })
        attachments._set_notes_state(v["id"], store.NOTES_DONE)
        v = attachments.get(v["id"])

        # Turn 1 (fresh=True): full stills present
        fresh_parts = video.video_block(v, video.FRAMES, fresh=True)
        self.assertGreater(sum(1 for p in fresh_parts if p.get("type") == "image_url"), 0)

        # Turn 2 desk (fresh=False): 0 stills, no raw speech, ONLY rich Watch Memory!
        desk_parts = video.video_block(v, video.FRAMES, fresh=False)
        self.assertEqual(sum(1 for p in desk_parts if p.get("type") == "image_url"), 0)
        joined = "\n".join(p["text"] for p in desk_parts if p.get("type") == "text")
        self.assertIn("Warm live acoustic vibe", joined)
        self.assertNotIn("WHAT IS SAID IN IT", joined)

    def test_native_single_pass_watch_notes_on_google_client(self):
        v = self.vid(name="concert.mp4", duration=120.0, frames=16, cloud=True)
        google_client = llm_mod._ThoughtFreeChatOpenAI(
            model="gemini-3.8-flash",
            openai_api_key="k",
            openai_api_base="https://generativelanguage.googleapis.com/v1beta/openai",
        )
        calls = []

        def fake_invoke(messages):
            calls.append((call_log.current_job(), messages))
            return SimpleNamespace(content="Rich single-pass memory with music tone and [0:30] climax.")

        with patch.object(llm_mod._ThoughtFreeChatOpenAI, "invoke", side_effect=fake_invoke):
            ok = video.write_watch_notes(google_client, v, see=True)

        self.assertTrue(ok)
        # 1 pass for Watch Memory + 1 caption (>60s) — NOT 4 stretch calls!
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "video_watch_memory")
        self.assertTrue(any(p.get("type") == "video_url" for p in calls[0][1][0]["content"]))
        notes = video.load_watch_notes(v)
        self.assertIn("Rich single-pass memory", notes["memory"])


class TestPromptCalculationRegressions(unittest.TestCase):
    def test_rendered_video_accurate_costing(self):
        # 4-minute Gemini low-res at 0.5 fps -> ~13,200 tokens (NOT 84,000!)
        rv = context_window.RenderedVideo(
            SAMPLE_URL, 240.0,
            tokens_per_second=context_window.GEMINI_LOW_RES_TOKENS_PER_SECOND * 0.5,
            video_metadata={"fps": 0.5},
            media_resolution="low",
        )
        self.assertEqual(rv["type"], "video_url")
        self.assertEqual(rv.context_tokens, 13200)

        # 1-hour Agentic video bounded by AGENTIC_MAX_ESTIMATE_TOKENS
        rv_ag = context_window.RenderedVideo(SAMPLE_URL, 3600.0, processing_mode="agentic")
        self.assertEqual(rv_ag.context_tokens, context_window.AGENTIC_MAX_ESTIMATE_TOKENS)

    def test_multimodal_shorten_results_drops_stills_then_trims_text(self):
        owner = context_window.HistoryDraft(1, [], None)
        stills = [context_window.RenderedVideoFrame("data:image/jpeg;base64,AA==") for _ in range(10)]
        msgs = [
            {"role": "system", "content": "persona", "_window_owner": owner},
            {"role": "user", "content": "watch this", "_window_incoming": True},
            {
                "role": "user",
                "_window_result": True,
                "_window_turn_only": True,
                "content": [{"type": "text", "text": "Transcript line. " * 400}] + stills,
            },
        ]
        # Ceiling too tight for 10 stills (3840 tok) + long transcript (~3400 tok), fits shortened text
        planned = context_window.plan_history(msgs, owner, ceiling=2000, builtin=True)
        result_msg = planned.messages[-1]
        # Stills were dropped and text was truncated cleanly without PromptTooLarge!
        if isinstance(result_msg["content"], list):
            self.assertFalse(any(p.get("type") == "image_url" for p in result_msg["content"]))
        else:
            self.assertIn(context_window.RESULT_TRUNCATED.strip(), result_msg["content"])

    def test_turn_only_video_does_not_trigger_premature_summary_folding(self):
        folded = []

        class FakeSummary:
            visible = False

            def batch_cutoff(self, targets, required, headroom):
                folded.append((required, headroom))
                return required

            def select(self, targets, render_cap, encoding, steady_verbatim, **kw):
                return ""

        owner = context_window.HistoryDraft(1, [], FakeSummary())
        # 5 recent short exchanges + one heavy Turn-1 YouTube result tagged _window_turn_only=True
        msgs = [{"role": "system", "content": "persona", "_window_owner": owner}]
        for ex in range(1, 6):
            msgs.append({"role": "user", "content": f"hello {ex} " * 20, "_window_exchange": ex, "_window_ids": (ex * 2 - 1,)})
            msgs.append({"role": "assistant", "content": f"reply {ex} " * 20, "_window_exchange": ex, "_window_ids": (ex * 2,)})
        msgs.append({"role": "user", "content": "watch https://youtu.be/dQw4w9WgXcQ", "_window_incoming": True})
        msgs.append({
            "role": "user",
            "_window_result": True,
            "_window_turn_only": True,
            "content": [{"type": "text", "text": "notes " * 400}] + [
                context_window.RenderedVideoFrame("data:image/jpeg;base64,AA==") for _ in range(6)
            ],
        })

        context_window.plan_history(msgs, owner, ceiling=8192, builtin=True)
        # Because Turn-1 YouTube is _window_turn_only, normal_room compensates for it -> zero folding!
        self.assertEqual(folded, [])


class TestChatYouTubeFlow(TempStore):
    def test_read_user_links_and_reread_watch_memory_and_closer_look(self):
        info = _sample_info(duration=210.0)
        store.append_message("user", f"check out {SAMPLE_URL}", conversation_id=1)
        chat._begin_turn_sources(1)
        chat._turn.question = f"check out {SAMPLE_URL}"

        sheet = _make_sprite_sheet()
        with patch.object(weblinks, "fetch_link", return_value={
            "status": "ok", "via": "youtube", "url": SAMPLE_URL, "final_url": SAMPLE_URL,
            "title": info["title"], "published": info["publish_date"], "text": "tr",
            "youtube": info, "start_s": None,
        }), patch.object(chat, "web_reading_plan", return_value=("quick", 0, None, True)), \
             patch.object(chat, "_youtube_capability", return_value=("lightweight_vision", "gemma")), \
             patch.object(youtube, "slice_storyboard_stills", return_value=[{"t": 10.0, "data_url": "data:image/jpeg;base64,AA=="}]), \
             patch.object(chat, "_schedule_youtube_watch_memory", return_value=True) as sched:
            out = chat._read_user_links(chat._turn.question)
        sources = chat.take_turn_sources()

        self.assertIsInstance(out, chat._RichLinkResult)
        # H4: Watch Memory is QUEUED on _turn during _read_user_links, NOT spawned mid-turn!
        sched.assert_not_called()
        self.assertEqual(len(chat._turn.pending_watch_memory), 1)
        # Flushing after Turn 1 commits launches the scheduled job!
        with patch.object(chat, "_schedule_youtube_watch_memory", return_value=True) as sched_flush:
            self.assertEqual(chat._flush_youtube_watch_memory(), 1)
        sched_flush.assert_called_once()
        self.assertEqual(sources[0]["kind"], "youtube")
        self.assertEqual(sources[0]["channel"], "Future Gadget Lab")
        ui_sources = store.sources_for_ui(sources)
        self.assertEqual(ui_sources[0]["kind"], "youtube")
        self.assertEqual(ui_sources[0]["duration"], 210)

        # Simulate background Watch Memory saved onto the lookup
        lid = sources[0]["lookup_id"]
        lk = store.load_lookup(lid)
        pages = [dict(p) for p in lk["pages"]]
        pages[0]["watch_memory"] = "Super fun energetic video! [0:45] Awesome guitar solo."
        store.update_lookup_pages(lid, pages)

        # Follow-up 1: general question -> returns Watch Memory (plain str, 0 video tokens!)
        chat._begin_turn_sources(1)
        chat._turn.question = "did you like the overall vibe?"
        with patch.object(chat, "web_reading_plan", return_value=("quick", 0, None, True)):
            r1 = chat._reread_lookup(lid)
        chat.take_turn_sources()
        self.assertIsInstance(r1, str)
        self.assertNotIsInstance(r1, chat._RichLinkResult)
        self.assertIn("Awesome guitar solo", r1)

        # Follow-up 2: timestamp question -> 30-second closer look!
        chat._begin_turn_sources(1)
        chat._turn.question = "what happened at 2:00?"
        with patch.object(chat, "web_reading_plan", return_value=("quick", 0, None, True)), \
             patch.object(chat, "_youtube_capability", return_value=("gemini_native", "gemini-3.8-flash")):
            r2 = chat._reread_lookup(lid)
        chat.take_turn_sources()
        self.assertIsInstance(r2, chat._RichLinkResult)
        vparts = [p for p in r2.parts if isinstance(p, dict) and p.get("type") == "video_url"]
        self.assertEqual(len(vparts), 1)
        self.assertEqual(vparts[0]["video_metadata"]["startOffset"], "105s")
        self.assertEqual(vparts[0]["video_metadata"]["endOffset"], "135s")

    def test_builtin_local_youtube_turn_keeps_plain_ja_path(self):
        # REFERENCE.md §33: built-in local server gets multimodal YouTube result
        # on the plain Japanese path (no forced AmadeusPack tool_choice).
        info = _sample_info(duration=120.0)
        rich = chat._RichLinkResult(
            "YouTube summary text",
            [{"type": "text", "text": "YouTube summary text"},
             context_window.RenderedVideoFrame("data:image/jpeg;base64,AA==")],
            "YouTube summary text",
            turn_only=True,
        )
        seen_tools = []
        seen_convo = []

        class FakeLocalLLM:
            _amadeus_builtin = True
            model_name = "gemma"
            openai_api_base = "http://127.0.0.1:8091/v1"

            def bind_tools(self, tools, **kw):
                seen_tools.append((tools, kw))
                return self

            def invoke(self, msgs, **kw):
                seen_convo.append(msgs)
                return SimpleNamespace(content="すごく面白い動画だったわね！", tool_calls=[])

        msgs = [{"role": "system", "content": "persona"},
                {"role": "user", "content": f"watch {SAMPLE_URL}"}]
        chat._begin_turn_sources(1)
        with patch.object(chat, "_is_local", return_value=True), \
             patch.object(chat, "_read_user_links", return_value=rich), \
             patch.object(chat, "_translate_reply_en", return_value="That was a really fun video!"), \
             patch.object(chat, "_plain_web_pack", side_effect=lambda client, convo, initial_reply=None: (
                 seen_convo.append(convo) or chat.AmadeusPack(
                     assistant_reply_JPS="すごく面白い動画だったわね！",
                     assistant_reply_ENG="That was a really fun video!",
                 )
             )):
            pack = chat._getResponsePackedWithWebSearch(FakeLocalLLM(), msgs)
        chat.take_turn_sources()
        self.assertEqual(pack.assistant_reply_JPS, "すごく面白い動画だったわね！")
        # Never forced tool_choice="required" on local!
        self.assertFalse(any(kw.get("tool_choice") == "required" for _, kw in seen_tools))
        # Result message in convo carries _window_result + _window_turn_only + _window_required_content
        yt_msg = next(m for m in seen_convo[-1] if m.get("_window_result"))
        self.assertTrue(yt_msg.get("_window_turn_only"))
        self.assertIn("_window_required_content", yt_msg)
        self.assertIsInstance(yt_msg["content"], list)


class TestReviewRegressions(VideoStore):
    def test_h1_agentic_gemini_vs_vertex_and_400_downgrade_to_low_fps(self):
        rv = context_window.RenderedVideo(
            SAMPLE_URL, 1800.0,
            media_resolution="low",
            processing_mode="agentic",
        )
        # Gemini API emits mediaProcessing="AGENTIC"
        gem_parts = gemini_cache._convert_content_parts([rv], endpoint_kind="gemini")
        self.assertEqual(gem_parts[0]["mediaProcessing"], "AGENTIC")
        self.assertNotIn("videoMetadata", gem_parts[0])
        # Vertex AI falls back to static low-FPS (0.25) instead of mediaProcessing
        vtx_parts = gemini_cache._convert_content_parts([rv], endpoint_kind="vertex")
        self.assertNotIn("mediaProcessing", vtx_parts[0])
        self.assertEqual(vtx_parts[0]["videoMetadata"]["fps"], 0.25)

        # 400 retry on Gemini API downgrades mediaProcessing -> fps=0.25 BEFORE stripping all metadata
        client = llm_mod._ThoughtFreeChatOpenAI(
            model="gemini-3.8-flash",
            openai_api_key="test-key",
            openai_api_base="https://generativelanguage.googleapis.com/v1beta/openai",
        )
        posted = []

        def fake_post(url, headers=None, json=None, timeout=None):
            posted.append(json)
            if len(posted) == 1:
                return SimpleNamespace(status_code=400, text="mediaProcessing not supported")
            return SimpleNamespace(
                status_code=200,
                text="{}",
                json=lambda: {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]},
            )

        with patch.object(gemini_cache.requests, "post", side_effect=fake_post):
            res = gemini_cache.try_generate_native_video(client, [{"role": "user", "content": [rv]}])
        self.assertIsNotNone(res)
        self.assertEqual(len(posted), 2)
        self.assertEqual(posted[0]["contents"][0]["parts"][0]["mediaProcessing"], "AGENTIC")
        second_part = posted[1]["contents"][0]["parts"][0]
        self.assertNotIn("mediaProcessing", second_part)
        self.assertEqual(second_part["videoMetadata"]["fps"], 0.25)

        # Vertex build_turn_payload uses native_low_fps (not native_agentic) for long videos
        p_vtx = youtube.build_turn_payload(
            _sample_info(duration=1800.0),
            capability="gemini_native",
            model="gemini-3.8-flash",
            endpoint_kind="vertex",
        )
        self.assertEqual(p_vtx["watch_mode"], "native_low_fps")
        vpart = next(p for p in p_vtx["parts"] if p.get("type") == "video_url")
        self.assertEqual(vpart["video_metadata"]["fps"], 0.25)

    def test_h2_download_binds_to_message_and_detached_when_no_message(self):
        mid = self.user_msg("download this")
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
            tf.write(b"fake-video")
            tmp_mp4 = tf.name
        try:
            with patch.object(video, "tools_ready", return_value=True), \
                 patch.object(video, "probe", return_value={"duration": 60.0, "width": 1280, "height": 720, "has_audio": True, "codec": "h264"}), \
                 patch.object(video, "_card_picture", side_effect=lambda src, dur, base: (
                     Path(store.attachments_dir(), base + "card.jpg").write_bytes(picture()),
                     Path(store.attachments_dir(), base + "thumb.jpg").write_bytes(picture()),
                 )), \
                 patch.object(video, "start"):
                bound = video.attach_downloaded_video(tmp_mp4, "yt.mp4", 1, message_id=mid)
                detached = video.attach_downloaded_video(tmp_mp4, "yt2.mp4", 1, message_id=None)
            self.assertEqual(bound["message_id"], mid)
            self.assertEqual(bound["on_desk"], 1)
            self.assertEqual(bound["chat_no"], 1)
            self.assertIsNone(detached["message_id"])
            self.assertEqual(detached["detached"], 1)
        finally:
            os.remove(tmp_mp4)

    def test_h3_safe_redirects_blocks_private_and_off_host_hops_before_following(self):
        handler = youtube._SafeYouTubeRedirects(allow_hosts=("youtube.com",))
        req = youtube.urllib.request.Request("https://www.youtube.com/watch?v=" + SAMPLE_VID)
        with self.assertRaises(youtube.YouTubeError) as ctx1:
            handler.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1:5050/secret")
        self.assertEqual(ctx1.exception.code, "unsafe")
        with self.assertRaises(youtube.YouTubeError) as ctx2:
            handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/steal")
        self.assertEqual(ctx2.exception.code, "unsafe")
        ok_req = handler.redirect_request(req, None, 302, "Found", {}, "https://m.youtube.com/watch?v=" + SAMPLE_VID)
        self.assertEqual(ok_req.full_url, "https://m.youtube.com/watch?v=" + SAMPLE_VID)

    def test_h4_worker_derives_capability_from_helper_llm(self):
        # Main brain is Vertex, but helper LLM is a local llama-server: worker MUST use
        # lightweight_vision + local budget and slice storyboard stills for the local helper!
        info = _sample_info(duration=180.0)
        lid = store.save_lookup(1, 1, "link: " + SAMPLE_URL, "youtube", "native_direct", [], [{"url": SAMPLE_URL, "youtube": info}])
        local_helper = SimpleNamespace(
            _amadeus_builtin=True,
            openai_api_base="http://127.0.0.1:8091/v1",
            model_name="gemma",
        )
        captured = {}

        def fake_write(llm, inf, **kw):
            captured.update(kw)
            return "Local helper watch memory."

        # Run _worker synchronously by patching Thread.start to call target immediately
        class SyncThread:
            def __init__(self, target, **kw):
                self._target = target

            def start(self):
                self._target()

        with patch.object(chat, "_helper_llm", return_value=local_helper), \
             patch.object(chat, "_is_local", return_value=True), \
             patch.object(chat.voice_gate, "wait_quiet") as wait_quiet, \
             patch.object(youtube, "slice_storyboard_stills", return_value=[{"t": 5.0, "data_url": "data:image/jpeg;base64,AA=="}]) as sb, \
             patch.object(youtube, "write_watch_memory", side_effect=fake_write), \
             patch.object(chat.threading, "Thread", SyncThread):
            chat._schedule_youtube_watch_memory(lid, info, stills=None, slice_range=None, start_s=None)

        wait_quiet.assert_called_once()
        self.assertTrue(captured["local"])
        self.assertEqual(captured["capability"], "lightweight_vision")
        sb.assert_called_once()
        updated = store.load_lookup(lid)
        self.assertEqual(updated["pages"][0]["watch_memory"], "Local helper watch memory.")

    def test_h5_download_clip_failure_and_exception_wrapping(self):
        # Long video with ?t= where download_range_func fails MUST raise YouTubeError("clip_failed")
        long_info = _sample_info(duration=900.0)
        fake_yt_dlp = SimpleNamespace(YoutubeDL=MagicMock())
        with patch.dict(sys.modules, {"yt_dlp": fake_yt_dlp, "yt_dlp.utils": SimpleNamespace()}), \
             patch.object(video, "tools_ready", return_value=True), \
             patch.object(video, "_tool", return_value="C:/ffmpeg/bin/ffmpeg.exe"):
            with self.assertRaises(youtube.YouTubeError) as ctx:
                youtube.download_to_attachment(SAMPLE_VID, 1, start_s=300.0, info=long_info)
            self.assertEqual(ctx.exception.code, "clip_failed")

        # yt-dlp download error converts to YouTubeError("download_failed"), never crashes caller
        class BoomYDL:
            def __init__(self, opts):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def download(self, urls):
                raise RuntimeError("HTTP 403 Forbidden")

        with patch.dict(sys.modules, {"yt_dlp": SimpleNamespace(YoutubeDL=BoomYDL)}), \
             patch.object(video, "tools_ready", return_value=True), \
             patch.object(video, "_tool", return_value="C:/ffmpeg/bin/ffmpeg.exe"):
            with self.assertRaises(youtube.YouTubeError) as ctx2:
                youtube.download_to_attachment(SAMPLE_VID, 1, info=_sample_info(duration=120.0))
            self.assertEqual(ctx2.exception.code, "download_failed")

    def test_h6_unlisted_age_gated_and_dvr_live_never_use_native_filedata(self):
        # DVR livestream with non-zero lengthSeconds + isLive=True
        player_live = {
            "playabilityStatus": {"status": "OK"},
            "videoDetails": {"title": "Live Stream", "author": "Ch", "lengthSeconds": "3600", "isLive": True},
        }
        info_live = youtube._parse_player_response(SAMPLE_VID, player_live, None, 5.0)
        self.assertTrue(info_live["is_live"])
        self.assertFalse(youtube.is_native_playable(info_live))

        # Unlisted video falls back from gemini_native -> lightweight_vision
        unlisted = {**_sample_info(duration=120.0), "is_unlisted": True, "playable_public": False}
        p = youtube.build_turn_payload(unlisted, capability="gemini_native", stills=[{"t": 5.0, "data_url": "data:image/jpeg;base64,AA=="}])
        self.assertFalse(p["uses_native_video"])
        self.assertEqual(p["watch_mode"], "lightweight_vision")

        # LOGIN_REQUIRED with no transcript/description raises YouTubeError("login") even if title exists
        player_age = {
            "playabilityStatus": {"status": "LOGIN_REQUIRED", "reason": "Sign in to confirm your age"},
            "videoDetails": {"title": "Restricted", "author": "Ch", "lengthSeconds": "120"},
        }
        with self.assertRaises(youtube.YouTubeError) as ctx:
            youtube._parse_player_response(SAMPLE_VID, player_age, None, 5.0)
        self.assertEqual(ctx.exception.code, "login")

    def test_m1_try_generate_no_rollover_on_video_and_preserves_cache_on_video_400(self):
        client = llm_mod._ThoughtFreeChatOpenAI(
            model="gemini-3.8-flash",
            openai_api_key="k",
            openai_api_base="https://generativelanguage.googleapis.com/v1beta/openai",
        )
        rv = context_window.RenderedVideo(SAMPLE_URL, 60.0)
        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hey"},
            {"role": "user", "content": [{"type": "text", "text": "watch"}, rv]},
        ]
        prep = gemini_cache._prepare_call(client, msgs, ignore_unsupported=True, preserve_video_meta=True)
        entry = gemini_cache.CacheEntry(
            name="cachedContents/keep-me",
            endpoint=prep["endpoint"],
            scope_key=prep["scope"],
            prefix_len=2,
            prefix_hashes=prep["content_hashes"][:2],
            token_count=5000,
            expire_at=gemini_cache.time.monotonic() + 1800,
            ttl_seconds=1800,
            created_at=gemini_cache.time.monotonic(),
            last_used_at=gemini_cache.time.monotonic(),
        )
        with gemini_cache._lock:
            gemini_cache._caches[entry.name] = entry
        try:
            with patch.object(gemini_cache.requests, "post", return_value=SimpleNamespace(status_code=400, text="video fetch error")), \
                 patch.object(gemini_cache, "_schedule_create_cache") as rollover:
                res = gemini_cache.try_generate(client, msgs)
            self.assertIsNone(res)
            rollover.assert_not_called()
            # Healthy cache was NOT evicted on a video-specific 400!
            with gemini_cache._lock:
                self.assertIn(entry.name, gemini_cache._caches)
        finally:
            with gemini_cache._lock:
                gemini_cache._caches.pop(entry.name, None)

    def test_m2_context_window_drops_optional_before_downgrading_youtube_result(self):
        owner = context_window.HistoryDraft(1, [], None)
        stills = [context_window.RenderedVideoFrame("data:image/jpeg;base64,AA==") for _ in range(2)]
        msgs = [
            {"role": "system", "content": "persona", "_window_owner": owner},
            # Heavy optional desk doc (should be dropped FIRST!)
            {"role": "user", "content": "desk doc " * 600, "_window_optional": True},
            {"role": "user", "content": "watch", "_window_incoming": True},
            {
                "role": "user",
                "_window_result": True,
                "_window_turn_only": True,
                "_window_required_content": "text-only fallback",
                "content": [{"type": "text", "text": "YouTube notes"}] + stills,
            },
        ]
        # Ceiling fits YouTube stills (~800 tok) once the optional desk doc (~3000 tok) is dropped!
        planned = context_window.plan_history(msgs, owner, ceiling=1500, builtin=True)
        # Optional desk doc dropped, YouTube stills PRESERVED!
        self.assertFalse(any("desk doc" in str(m.get("content")) for m in planned.messages))
        self.assertTrue(any(
            isinstance(m.get("content"), list) and any(p.get("type") == "image_url" for p in m["content"])
            for m in planned.messages
        ))

    def test_m3_watch_memory_respects_slice_range_and_low_fps(self):
        long_info = _sample_info(duration=1800.0)
        seen = []

        class CapLLM:
            def invoke(self, msgs):
                seen.append(msgs)
                return SimpleNamespace(content="Slice memory.")

        youtube.write_watch_memory(
            CapLLM(), long_info, capability="gemini_native",
            slice_range=(885.0, 1065.0), model="gemini-3.8-flash",
        )
        vpart = next(p for p in seen[0][0]["content"] if isinstance(p, dict) and p.get("type") == "video_url")
        self.assertEqual(vpart["video_metadata"]["startOffset"], "885s")
        self.assertEqual(vpart["video_metadata"]["endOffset"], "1065s")

        # A non-agentic 30-minute video costs 99K, beyond the 65K automatic cap.
        seen.clear()
        youtube.write_watch_memory(
            CapLLM(), long_info, capability="gemini_native",
            model="gemini-2.5-flash", endpoint_kind="vertex",
        )
        self.assertFalse(any(p.get("type") == "video_url" for p in seen[0][0]["content"]))
        # A shorter non-agentic video can still use the low frame rate.
        seen.clear()
        youtube.write_watch_memory(
            CapLLM(), _sample_info(duration=900), capability="gemini_native",
            model="gemini-2.5-flash", endpoint_kind="vertex",
        )
        vpart2 = next(p for p in seen[0][0]["content"] if isinstance(p, dict) and p.get("type") == "video_url")
        self.assertEqual(vpart2["video_metadata"]["fps"], 0.25)

    def test_m4_moment_times_supports_h_mm_ss(self):
        self.assertEqual(video.moment_times("what happened at 1:15:30?", 5400), [4530.0])
        self.assertEqual(video.moment_times("check 0:02:10 and 1:00:05", 5400), [130.0, 3605.0])

    def test_m5_native_watch_notes_falls_back_to_stretches_on_error(self):
        v = self.vid(name="concert.mp4", duration=40.0, frames=16, cloud=True)
        google_client = llm_mod._ThoughtFreeChatOpenAI(
            model="gemini-3.8-flash",
            openai_api_key="k",
            openai_api_base="https://generativelanguage.googleapis.com/v1beta/openai",
        )
        calls = []

        def flaky_invoke(messages):
            calls.append(messages)
            if len(calls) == 1:
                raise RuntimeError("transient native video 400")
            return SimpleNamespace(content="Stretch fallback note.")

        with patch.object(llm_mod._ThoughtFreeChatOpenAI, "invoke", side_effect=flaky_invoke):
            ok = video.write_watch_notes(google_client, v, see=True)
        self.assertTrue(ok)
        self.assertEqual(len(calls), 3)  # 1 failed native + 2 stretches for 40s video
        self.assertEqual(attachments.get(v["id"])["notes"], store.NOTES_DONE)

    def test_m6_get_request_payload_does_not_mutate_caller_content(self):
        client = llm_mod._ThoughtFreeChatOpenAI(
            model="google/gemini-2.5-flash",
            openai_api_key="k",
            openai_api_base="https://openrouter.ai/api/v1",
        )
        part = {
            "type": "video_url",
            "video_url": {"url": SAMPLE_URL},
            "video_metadata": {"fps": 0.5},
            "media_resolution": "low",
        }
        orig_list = [{"type": "text", "text": "hi"}, part]
        payload = client._get_request_payload([{"role": "user", "content": orig_list}])
        # Wire payload stripped Gemini keys, while caller's original list/part is UNTOUCHED!
        self.assertNotIn("video_metadata", payload["messages"][0]["content"][1])
        self.assertEqual(orig_list[1]["video_metadata"], {"fps": 0.5})
        self.assertEqual(orig_list[1]["media_resolution"], "low")

    def test_l2_lookup_index_includes_youtube_title(self):
        info = _sample_info()
        store.save_lookup(1, 1, "link: " + SAMPLE_URL, "youtube", "native_direct", [], [{"url": SAMPLE_URL, "title": "Sample Companion Clip", "youtube": info}])
        chat._begin_turn_sources(1)
        idx = chat._lookup_index_message("tell me about that video")
        chat.take_turn_sources()
        self.assertIn('YouTube: "Sample Companion Clip"', idx["content"])


if __name__ == "__main__":
    unittest.main()
