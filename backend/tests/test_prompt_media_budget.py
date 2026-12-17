"""Cross-check attachment previews, prompt accounting and Watch Memory in isolation."""
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from test_youtube import _sample_info
from test_video_prompt import VideoStore
from test_documents import DocStore

import attachments
import chat
import context_window as window
import helper_budget
import llm
import memory as store
import video
import youtube


class BudgetChecks(unittest.TestCase):
    def test_cloud_local_and_builtin_use_resolved_input(self):
        for cloud, total, allowance in [(True, 65536, 4096), (False, 8192, 4096), (False, 16384, 1536)]:
            limits = window.ModelLimits(total)
            client = SimpleNamespace(openai_api_base="https://example.invalid", max_tokens=allowance)
            default = 65536 if cloud else 16384
            with patch.object(chat, "_reply_llm", return_value=client), \
                    patch.object(llm, "context_budget_info", return_value=(None, default, limits)), \
                    patch.object(window, "encoding_for", return_value=None):
                self.assertEqual(store.effective_context_budget(),
                                 window.input_ceiling(limits, default, allowance) - window.REQUEST_FRAMING)

    def test_turn_only_mixed_with_desk_and_required_document(self):
        out = [{"role": "system", "_window_owner": True}, {"role": "user", "content": "now"}]
        blocks = [attachments._DeskBlock("desk"), "current", attachments._TurnOnlyBlock("temporary")]
        doc = attachments._insert_documents(out, {1: blocks})[1]
        self.assertTrue(doc["_window_has_desk"])
        self.assertNotIn("_window_turn_only", doc)
        self.assertEqual(doc["_window_turn_only_content"], "temporary")
        self.assertEqual(doc["_window_required_content"], "current\n\ntemporary")

    def test_watch_stills_are_paired_and_the_transcript_fits(self):
        for text in ("text", "日本語", "中文", "Bahasa", "தமிழ்", "हिन्दी"):
            parts = [{"type": "text", "text": "instructions"}]
            for i in range(8):
                parts.extend([{"type": "text", "text": f"[{i}]"}, window.RenderedVideoFrame(str(i))])
            parts.append({"type": "text", "text": text * 5000})
            budget = helper_budget.Budget(1600)
            messages = youtube.watch_messages(parts, budget)
            self.assertTrue(budget.fits(messages))
            sent = messages[0]["content"]
            frames = [i for i, p in enumerate(sent) if p["type"] == "image_url"]
            self.assertTrue(0 < len(frames) < 8)
            for i in frames:
                self.assertEqual(sent[i - 1]["text"], "[" + sent[i]["image_url"]["url"] + "]")
            self.assertIn(text, sent[-1]["text"])

    def test_openrouter_memory_native_only_when_it_fits(self):
        for cap, expected in [(16000, True), (1700, False)]:
            seen = []
            client = SimpleNamespace(invoke=lambda messages: seen.extend(messages) or
                                     SimpleNamespace(content="あ" * 6000))
            with patch.object(youtube.helper_llm, "background_allowed", return_value=True):
                out = youtube.write_watch_memory(client, _sample_info(duration=60),
                                                 capability="openrouter_native", ceiling=cap)
            self.assertEqual(any(p["type"] == "video_url" for p in seen[0]["content"]), expected)
            self.assertLessEqual(window.message_cost(seen[0]), cap)
            self.assertLessEqual(window.count_text(out), youtube.watch_memory_budget(60, cap))


class DocumentAdmission(DocStore):
    def test_multilingual_attachment_preserves_later_document(self):
        with patch.object(store, "effective_context_budget", return_value=4500), \
                patch.object(attachments, "prompt_encoding", return_value=None):
            docs = [self.doc("中文文章" * 3500), self.doc("日本語" * 800)]
            ids = [d["id"] for d in docs]
            self.assertTrue(attachments.fits(ids, 1)[0])
            rows = attachments.claim(ids, self.user_msg("documents"), 1)
            costs = [window.count_text(attachments.read_part(row)) for row in rows]
            self.assertLessEqual(sum(costs), 3000)
            self.assertGreater(costs[1], 0)


class VideoAdmission(VideoStore):
    def test_compare_first_turn_desk_and_recall_to_wire_without_loading_media(self):
        row = self.vid(duration=90.0, frames=16, cloud=True)
        with patch.object(attachments, "can_see_pictures", return_value=True), \
                patch.object(attachments, "can_watch_videos", return_value=True), \
                patch.object(video, "_is_google_active", return_value=True):
            actual = window.message_cost({"role": "user", "content": video.video_block(row, video.WATCH)})
            with patch.object(video, "_file_url", side_effect=AssertionError("read during preflight")):
                self.assertEqual(attachments._cost(row, fresh=True), actual)
                row["notes"] = store.NOTES_DONE
                with patch.object(video, "load_watch_notes", return_value={"memory": "notes"}):
                    self.assertLess(attachments._cost(row, fresh=False), actual)
                    self.assertEqual(attachments._cost(row, fresh=True), actual)

    def test_lightweight_choice_survives_worker_queue_and_changed_preference(self):
        class Immediate:
            def __init__(self, target, **kwargs):
                self.target = target

            def start(self):
                self.target()

        client = SimpleNamespace(openai_api_base="https://generativelanguage.googleapis.com/v1beta/openai",
                                 model_name="gemini-2.5-flash")
        for original, current in [(True, "auto"), (False, "lightweight")]:
            with patch.object(chat, "_helper_llm", return_value=client), \
                    patch.object(chat.threading, "Thread", Immediate), \
                    patch.object(chat.helper_llm, "background_allowed", return_value=True), \
                    patch.object(youtube, "load_mode", return_value=current), \
                    patch.object(attachments, "can_see_pictures", return_value=True), \
                    patch.object(youtube, "write_watch_memory", return_value="") as write:
                chat._begin_turn_sources(1)
                chat._queue_youtube_watch_memory(1, _sample_info(with_sb=False), lightweight=original)
                self.assertEqual(chat._flush_youtube_watch_memory(), 1)
                self.assertEqual(write.call_args.kwargs["capability"], "lightweight_vision")
                chat.take_turn_sources()
