# -*- coding: utf-8 -*-
"""meaning.py "asks" checks (multi-language, 2026-11-19): search / time /
link / again requests in any language. Fake embedder: one axis per group
(the real numbers: scripts/measure_asks.py against the running sidecar)."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chat  # noqa: E402
import meaning  # noqa: E402

AXES = ["search", "time", "link", "again", "chat", "other"]
MEANS = {
    "帮我查一下新塞尔达的发售日": "search", "tolong cari tarikh keluar zelda baru": "search",
    "ตอนนี้กี่โมงแล้ว": "time", "hantar link tu": "link", "попробуй ещё раз": "again",
    "penatnya hari ni": "chat",
}


def _axis(name):
    v = [0.0] * len(AXES)
    v[AXES.index(name)] = 1.0
    return v


def fake_embed(texts):
    out = []
    for t in texts:
        if t in MEANS:
            out.append(_axis(MEANS[t]))
        elif t in meaning.SEARCH_ASK:
            out.append(_axis("search"))
        elif t in meaning.TIME_ASK:
            out.append(_axis("time"))
        elif t in meaning.LINK_ASK:
            out.append(_axis("link"))
        elif t in meaning.AGAIN_ASK:
            out.append(_axis("again"))
        elif t in meaning.CHAT or t in meaning.NOT_ASK:
            out.append(_axis("chat"))
        else:
            out.append(_axis("other"))
    return out


class AsksTests(unittest.TestCase):
    def setUp(self):
        meaning.use_embedder(fake_embed)

    def tearDown(self):
        meaning.reset()

    def test_each_ask_in_another_language(self):
        self.assertTrue(meaning.asks_to_search("帮我查一下新塞尔达的发售日"))
        self.assertTrue(meaning.asks_to_search("tolong cari tarikh keluar zelda baru"))
        self.assertTrue(meaning.asks_time("ตอนนี้กี่โมงแล้ว"))
        self.assertTrue(meaning.asks_for_link("hantar link tu"))
        self.assertTrue(meaning.asks_again("попробуй ещё раз"))

    def test_ordinary_chat_is_no_ask(self):
        for fn in (meaning.asks_to_search, meaning.asks_time,
                   meaning.asks_for_link, meaning.asks_again):
            self.assertFalse(fn("penatnya hari ni"))

    def test_unknown_when_sidecar_off(self):
        meaning.reset()
        self.assertIsNone(meaning.asks_to_search("帮我查一下新塞尔达的发售日"))

    def test_search_request_reaches_the_triage_call(self):
        msgs = [{"role": "user", "content": "帮我查一下新塞尔达的发售日"}]
        self.assertTrue(chat._web_triage_candidate("帮我查一下新塞尔达的发售日", msgs))
        msgs = [{"role": "user", "content": "penatnya hari ni"}]
        self.assertFalse(chat._web_triage_candidate("penatnya hari ni", msgs))


class SelfAwarenessFamilyTests(unittest.TestCase):
    def setUp(self):
        examples = dict.fromkeys(meaning._all_examples(), [0.0, 0.0, 0.0])
        examples[meaning.SELF_AWARENESS_ASK[0]] = [1.0, 0.0, 0.0]
        examples[meaning.VITAL_SIGNS_ASK[0]] = [0.0, 1.0, 0.0]
        examples[meaning.NOT_SELF_AWARENESS[1]] = [0.0, 0.0, 1.0]
        for attribute, value in (("_examples", examples), ("_ready", True), ("ENABLED", True)):
            p = patch.object(meaning, attribute, value)
            p.start()
            self.addCleanup(p.stop)

    def test_close_self_and_vital_scores_choose_the_nearer_kind(self):
        self_question = [0.72, 0.70, 0.20]
        health_question = [0.70, 0.72, 0.20]
        self.assertEqual(meaning.awareness_kind("自分の機能は？", vector=self_question), "self")
        self.assertTrue(meaning.is_self_awareness_ask("自分の機能は？", vector=self_question))
        self.assertFalse(meaning.is_vital_signs_ask("自分の機能は？", vector=self_question))
        self.assertEqual(meaning.awareness_kind("系统还好吗？", vector=health_question), "vital")
        self.assertFalse(meaning.is_self_awareness_ask("系统还好吗？", vector=health_question))
        self.assertTrue(meaning.is_vital_signs_ask("系统还好吗？", vector=health_question))

    def test_chat_and_minimum_confidence_still_reject_asks(self):
        emotional = [0.71, 0.72, 0.75]
        below_minimum = [0.47, 0.46, 0.0]
        self.assertIsNone(meaning.awareness_kind("Are you upset?", vector=emotional))
        self.assertIsNone(meaning.awareness_kind("A vague ask", vector=below_minimum))
        with patch.object(meaning, "ENABLED", False):
            self.assertIsNone(meaning.awareness_kind("Are you upset?", vector=emotional))
            self.assertIsNone(meaning.is_self_awareness_ask("What can you do?", vector=[1.0, 0.0, 0.0]))

    def test_no_borderline_health_band(self):
        # Live 2026-12-12: a planning message in this band fired a System-check
        # card while voice was down. Below the full margin is never a health ask.
        health_borderline = [0.73, 0.74, 0.67]
        self.assertIsNone(meaning.awareness_kind("Is your voice working?", vector=health_borderline))
        self.assertFalse(meaning.is_vital_signs_ask("Is your voice working?", vector=health_borderline))
        self.assertFalse(hasattr(meaning, "VITAL_BORDERLINE_MARGIN"))

    def test_health_asks_need_the_stricter_vital_minimum(self):
        # Fix round 7: a weak health match (live "can you see my screen?" 0.611)
        # is no System check; a close one still is.
        weak = [0.0, meaning.VITAL_MIN - 0.01, 0.0]
        close = [0.0, meaning.VITAL_MIN + 0.01, 0.0]
        self.assertGreater(meaning.VITAL_MIN, meaning.SELF_AWARENESS_MIN)
        self.assertIsNone(meaning.awareness_kind("Is your voice working?", vector=weak))
        self.assertEqual(meaning.awareness_kind("Is your voice working?", vector=close), "vital")
        # The self kind keeps its own minimum.
        self.assertEqual(meaning.awareness_kind("What can you do?",
                                                vector=[meaning.SELF_AWARENESS_MIN + 0.01, 0.0, 0.0]), "self")

    def test_screen_questions_are_a_capability_not_a_self_question(self):
        screen = meaning.CAPABILITY_REQUESTS["screen"][0]
        self.assertNotIn(screen, meaning.SELF_AWARENESS_ASK)
        examples = dict(meaning._examples)
        examples[screen] = [0.6, 0.6, 0.6]  # unit-ish direction of its own
        vector = [0.6, 0.6, 0.6]
        with patch.object(meaning, "_examples", examples):
            self.assertEqual(meaning.capability_request("can you see my screen?", vector=vector), "screen")


if __name__ == "__main__":
    unittest.main()
