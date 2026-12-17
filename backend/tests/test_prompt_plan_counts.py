"""Prompt planning on long chats (exact counts for what is sent, steady summary)
and learned token estimates for connections without a counter. No model calls."""

import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import context_window as window
import timing
import token_calibration

JA_REPLY = "それは面白い考えね。でも、実験で確かめないと結論は出せないわ。" * 3
EN_USER = "Tell me more about the experiment from yesterday, please."


class _CoveredSummary:
    """A saved summary that covers every exchange up to `covers`."""

    def __init__(self, covers, text):
        self.covers = covers
        self.text = text
        self.visible = True
        self.caps = []

    def batch_cutoff(self, targets, cutoff, headroom_cutoff):
        covered = sum(1 for t in targets if t <= self.covers)
        return max(cutoff, covered)

    def select(self, omitted, cap, encoding, budget, **planned):
        # Like memory._clip_summary when the text fits: one count, then a cut
        # that depends only on the cap.
        self.caps.append(cap)
        window.count_text(self.text, encoding)
        return "SUMMARY:\n" + self.text[:cap] if cap > 0 else ""


class _LaggingSummary(_CoveredSummary):
    """memory._SummarySnapshot while the summary worker lags (busy chat):
    the saved summary is far behind, so the headroom cutoff is used."""

    def batch_cutoff(self, targets, cutoff, headroom_cutoff):
        covered = sum(1 for t in targets if t <= self.covers)
        return covered if cutoff <= covered else headroom_cutoff


def _long_chat(exchanges, note_chars=3000, summary=None):
    owner = window.HistoryDraft(1, [], summary or _CoveredSummary(exchanges - 40, "要約の文。" * 400))
    messages = [{"role": "system", "content": "You are Amadeus. " * 200, "_window_owner": owner}]
    for n in range(1, exchanges + 1):
        messages.append({"role": "user", "content": f"{EN_USER} ({n})", "_window_exchange": n,
                         "_window_ids": (2 * n,), "_window_steady_content": f"{EN_USER} ({n})"})
        messages.append({"role": "assistant", "content": f"{JA_REPLY}{n}", "_window_exchange": n,
                         "_window_ids": (2 * n + 1,)})
    messages.append({"role": "user", "content": "今日はどう？", "_window_ids": (10 ** 6,)})
    messages.append({"role": "system", "content": "RIGHT NOW:\n" + "状況メモ。" * (note_chars // 5)})
    return owner, messages


class _FakeTokenizer:
    """llama-server /tokenize stand-in: about 1.5 characters per token, and each
    call takes 2 ms on a fake clock (the live test measured ~1.5 ms; the 1 s budget
    runs out after ~500 calls)."""

    def __init__(self):
        self.clock = 1000.0
        self.texts = []

    def monotonic(self):
        return self.clock

    def post(self, url, json, timeout, allow_redirects):
        self.clock += 0.002
        self.texts.append(json["content"])
        response = Mock()
        response.json.return_value = {"tokens": [0] * math.ceil(len(json["content"]) / 1.5)}
        return response


class LongChatPlanTests(unittest.TestCase):
    def setUp(self):
        counts = patch.object(window, "_token_counts", window.OrderedDict())
        counts.start()
        self.addCleanup(counts.stop)
        self.tokenizer = _FakeTokenizer()
        for target, name in ((window.time, "monotonic"), (window.requests, "post")):
            p = patch.object(target, name, getattr(self.tokenizer, name))
            p.start()
            self.addCleanup(p.stop)

    def _plan(self, messages, owner, ceiling=13469):
        # One tokenizer (and one 1 s budget) per reply, as in chat._invoke_prompt.
        self.encoding = window._LocalTokenizer("http://127.0.0.1:8091", ("gemma", "file", 1))
        return window.plan_history(messages, owner, ceiling, encoding=self.encoding, builtin=True)

    def test_long_chat_counts_only_what_can_be_sent_and_keeps_recent_lines(self):
        owner, messages = _long_chat(1400)
        history = self._plan(messages, owner)
        # The always-sent parts are counted exactly (first, on a fresh budget).
        self.assertIn(messages[0]["content"], self.tokenizer.texts)
        self.assertIn(messages[-1]["content"], self.tokenizer.texts)
        # Only the newest lines are counted, not the whole chat, within the budget.
        self.assertLess(len(self.tokenizer.texts), 250)
        self.assertFalse(self.encoding.failed)
        self.assertGreater(self.encoding.deadline - self.tokenizer.clock, 0.4)
        # Recent chat lines are sent again (not only the summary).
        kept = [m for m in history.messages if m["role"] in ("user", "assistant")]
        self.assertGreater(len(kept), 6)
        self.assertIn(2 * 1400 + 1, history.verbatim_message_ids)
        self.assertTrue(history.messages[0]["content"].count("SUMMARY:") == 1)
        # The next reply only counts what is new.
        posts = len(self.tokenizer.texts)
        owner, messages = _long_chat(1401)
        self._plan(messages, owner)
        self.assertLess(len(self.tokenizer.texts) - posts, 10)

    def test_old_lines_cost_nothing_and_the_plan_is_the_same_with_more_history(self):
        owner, messages = _long_chat(300)
        short = self._plan(messages, owner)
        posts = len(self.tokenizer.texts)
        owner2, longer = _long_chat(300)
        # Prepend 2,000 older exchanges the summary already covers.
        old = []
        for n in range(-2000, 0):
            old.append({"role": "user", "content": f"old {n}", "_window_exchange": n, "_window_ids": (n,)})
        longer = [longer[0], *old, *longer[1:]]
        owner2.summary.covers = 300 - 40
        again = self._plan(longer, owner2)
        self.assertEqual(again.messages, short.messages)
        self.assertEqual(len(self.tokenizer.texts), posts)  # every count came from the cache

    def _starts(self, replies=12):
        starts = []
        for k in range(replies):
            owner, messages = _long_chat(1400 + k, summary=_LaggingSummary(100, "要約の文。" * 400))
            starts.append(self._plan(messages, owner).verbatim_message_ids[0])
        return [b != a for a, b in zip(starts, starts[1:])]

    def test_oldest_kept_line_stays_put_for_several_replies(self):
        # Live run 5: the window dropped one old exchange per reply, so the
        # line right after the instructions changed and her built-in model
        # re-read ~6k tokens on half the replies.
        with patch.object(window, "HISTORY_START_STEP", 1):
            one_by_one = sum(self._starts())
        stepped = self._starts()
        self.assertGreaterEqual(one_by_one, 9)
        self.assertLessEqual(sum(stepped), 11 // window.HISTORY_START_STEP + 1)

    def test_a_step_never_drops_the_newest_lines(self):
        self.assertEqual(window._stepped_start(5, 7), 5)      # 6 would leave 1 exchange
        self.assertEqual(window._stepped_start(4, 20), 6)
        self.assertEqual(window._stepped_start(6, 20), 6)
        self.assertEqual(window._stepped_start(0, 20), 0)

    def test_summary_text_stays_the_same_when_the_note_changes(self):
        # The live test's shape: a 13.4k ceiling and a RIGHT NOW note whose size
        # changes every reply. The summary is cut at its own cap, not at
        # whatever room is left, so the first message stays identical.
        summary = _CoveredSummary(1400 - 40, "要約の文。" * 400)
        firsts = []
        for note_chars in (3000, 3300, 3600):
            owner, messages = _long_chat(1400, note_chars=note_chars, summary=summary)
            firsts.append(self._plan(messages, owner).messages[0]["content"])
        self.assertEqual(len(set(firsts)), 1)
        self.assertEqual(set(summary.caps), {min(window.SUMMARY_MAX_TOKENS, int(13469 * window.SUMMARY_SHARE))})

    def test_squeezed_summary_is_cut_in_whole_steps(self):
        summary = _CoveredSummary(1400 - 40, "要約の文。" * 400)
        for note_chars in (6000, 6030, 6060):
            owner, messages = _long_chat(1400, note_chars=note_chars, summary=summary)
            self._plan(messages, owner, ceiling=7000)
        self.assertLess(max(summary.caps), int(7000 * window.SUMMARY_SHARE))
        self.assertTrue(all(cap % window.SUMMARY_RENDER_STEP == 0 for cap in summary.caps), summary.caps)


class CalibrationTests(unittest.TestCase):
    CLOUD = SimpleNamespace(openai_api_base="https://cloud.example/v1", model_name="Some-Model")
    BASE = "https://cloud.example/v1"

    def _learn(self, times, ascii_guess, other_guess, real):
        for _ in range(times):
            token_calibration.record(self.BASE, "some-model", ascii_guess, other_guess, real)

    def test_learns_after_three_replies_and_keeps_it_across_restarts(self):
        self.assertIsNone(window.encoding_for(self.CLOUD))
        self._learn(2, 1000, 4000, 2400)    # 2400 / 5000 = 0.48
        self.assertIsNone(window.encoding_for(self.CLOUD))
        self._learn(1, 1000, 4000, 2400)
        encoding = window.encoding_for(self.CLOUD)
        self.assertAlmostEqual(encoding.ratio, 0.6)   # 0.48 * 1.15 stepped up to 0.60
        # A very different standalone input falls back to the plain count.
        self.assertEqual(window.count_text("birthday!", encoding), window.count_text("birthday!"))
        self.assertEqual(window.count_text("誕生日", encoding), window.count_text("誕生日"))
        self.assertTrue(window.learns_from_replies(encoding))
        token_calibration.forget()  # a restart reads the saved file
        self.assertAlmostEqual(window.encoding_for(self.CLOUD).ratio, 0.6)

    def test_ratio_in_use_moves_in_steps_not_on_every_reply(self):
        self._learn(3, 1000, 4000, 2400)
        self.assertAlmostEqual(token_calibration.ratio(self.BASE, "some-model"), 0.6)
        self._learn(1, 1000, 4000, 2300)    # small drift down: unchanged
        self.assertAlmostEqual(token_calibration.ratio(self.BASE, "some-model"), 0.6)
        self._learn(1, 1000, 4000, 3400)    # a rise past the step is taken at once (safe side)
        self.assertGreater(token_calibration.ratio(self.BASE, "some-model"), 0.6)
        self._learn(20, 1000, 4000, 1400)   # a real fall of two steps or more is taken
        self.assertLess(token_calibration.ratio(self.BASE, "some-model"), 0.5)

    def test_small_reports_ignored_and_outliers_clamped(self):
        self._learn(3, 1000, 4000, 100)       # too small a prompt
        self.assertIsNone(token_calibration.ratio(self.BASE, "some-model"))
        self._learn(3, 1000, 4000, 50_000)
        self.assertEqual(token_calibration.ratio(self.BASE, "some-model"), token_calibration.MAX_RATIO)
        token_calibration.forget()
        token_calibration.PATH = token_calibration.PATH + ".2"   # restored by the conftest fixture
        self._learn(3, 1000, 4000, 600)       # below the floor: clamped, never lower
        self.assertGreaterEqual(token_calibration.ratio(self.BASE, "some-model"),
                                token_calibration.MIN_RATIO)

    def test_english_learns_and_dense_or_changed_input_stays_conservative(self):
        text = "A simple sentence with ordinary words. " * 120
        wire = [{"role": "user", "content": text}]
        for _ in range(3):
            window.learn_from_reply(self.CLOUD, wire, None, 1050)
        encoding = window.encoding_for(self.CLOUD)
        self.assertLess(encoding.count(text), window.count_text(text))
        for pasted in ("1234567890" * 80, '{"a":[1,2,3]}' * 80, "aB09" * 100,
                       "日本語" * 600, "测试" * 600):
            counter = encoding.for_prompt([{"content": pasted}], None, 8000)
            self.assertGreaterEqual(counter.count(pasted), window.count_text(pasted))
        window.learn_from_reply(self.CLOUD, wire, None, 1900)
        self.assertGreaterEqual(window.encoding_for(self.CLOUD).count(text), 1900)
        window.reset_on_context_error(self.CLOUD, ValueError("rate limit"))
        self.assertIsNotNone(window.encoding_for(self.CLOUD))
        window.reset_on_context_error(self.CLOUD, ValueError("context_length_exceeded"))
        token_calibration.forget()
        self.assertIsNone(window.encoding_for(self.CLOUD))

    def test_learned_count_never_goes_below_the_real_count_it_learned_from(self):
        # Mixed prompt: English instructions + Japanese chat, as the live app sends.
        wire = [{"role": "system", "content": "Rules for the reply. " * 300},
                {"role": "user", "content": "今日は実験の話をしましょう。" * 120}]
        real = 2600
        timing._local.reports = []
        try:
            for _ in range(3):
                before = len(timing._local.reports)
                timing._local.reports.append({"kind": "cloud", "prompt": real})
                window.learn_from_reports(self.CLOUD, wire, None, before)
        finally:
            timing._local.reports = []
        encoding = window.encoding_for(self.CLOUD)
        self.assertIsNotNone(encoding)
        planned = window.REQUEST_FRAMING + sum(window.message_cost(m, encoding) for m in wire)
        self.assertGreaterEqual(planned, real)
        self.assertLess(planned, window.REQUEST_FRAMING + sum(window.message_cost(m) for m in wire))

    def test_only_single_text_cloud_calls_teach(self):
        wire = [{"role": "user", "content": "あ" * 2000}]
        timing._local.reports = []
        try:
            for _ in range(3):   # two cloud calls for one reply: skipped
                before = len(timing._local.reports)
                timing._local.reports += [{"kind": "cloud", "prompt": 1500}, {"kind": "cloud", "prompt": 1500}]
                window.learn_from_reports(self.CLOUD, wire, None, before)
        finally:
            timing._local.reports = []
        picture = [{"role": "user", "content": [{"type": "text", "text": "あ" * 2000},
                                                 {"type": "image_url", "image_url": {"url": "data:"}}]}]
        for _ in range(3):
            window.learn_from_reply(self.CLOUD, picture, None, 5000)
        self.assertIsNone(token_calibration.ratio(self.BASE, "some-model"))

    def test_exact_counters_do_not_learn(self):
        self.assertFalse(window.learns_from_replies(window._LocalTokenizer("http://x", "m")))
        self.assertFalse(window.learns_from_replies(Mock()))  # tiktoken


def test_calibration_follows_memory_home_across_launches(tmp_path, monkeypatch):
    import json
    import memory

    home = tmp_path / "app"
    data = home / "data"
    data.mkdir(parents=True)
    saved = data / "token_ratios.json"
    key = "v2|https://example.invalid|model"
    saved.write_text(json.dumps({key: {"ratio": 0.5, "samples": 4, "applied": 0.6, "mix": [0, 0, 1]},
                                "https://example.invalid|old": {"ratio": 0.3, "samples": 9, "applied": 0.4}}))
    monkeypatch.setattr(token_calibration, "PATH", None)
    monkeypatch.setattr(token_calibration, "_START_DIR", str(home))
    monkeypatch.setattr(token_calibration, "SAVE_INTERVAL", 0)
    monkeypatch.setattr(memory, "PATH_TO_MEMORY", "data/memory.db")
    monkeypatch.chdir(tmp_path)
    args = ("https://example.invalid", "model")
    assert token_calibration.ratio(args[0], "old") is None
    assert token_calibration.ratio(*args) == 0.6
    token_calibration.record(*args, 0, 2000, 1000)
    assert json.loads(saved.read_text())[key]["samples"] == 5
    assert not (tmp_path / "data").exists()

    other = tmp_path / "other"
    monkeypatch.setattr(memory, "PATH_TO_MEMORY", other / "memory.db")
    assert token_calibration.ratio(*args) is None
    token_calibration.record(*args, 0, 2000, 1400)
    assert json.loads((other / "token_ratios.json").read_text())[key]["samples"] == 1
    assert json.loads(saved.read_text())[key]["samples"] == 5
    assert not (other / "memory.db").exists()


if __name__ == "__main__":
    unittest.main()
