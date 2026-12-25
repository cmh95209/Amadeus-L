import threading
import time
import unittest
from unittest import mock

import api
import decision_engine
import decision_server
import meaning
import reply_feeling


def unit(index, size=64):
    return [1.0 if i == index else 0.0 for i in range(size)]


class ReplyFeelingTests(unittest.TestCase):
    """The embedder is faked: each group of examples gets its own direction."""

    def setUp(self):
        self.known = {}
        for index, group in enumerate([*reply_feeling.FEELINGS.values(), reply_feeling.PLAIN]):
            self.known.update((text, unit(index)) for text in group)
        self.names = [*reply_feeling.FEELINGS, None]
        self.calls = []
        patcher = mock.patch.object(meaning, "request_vectors", side_effect=self.embed)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.forget)
        off = mock.patch.object(decision_engine, "available", return_value=False)
        off.start()
        self.addCleanup(off.stop)
        self.forget()
        self.lines = {}

    def forget(self):
        for thread in threading.enumerate():
            if thread.name == "reply-feeling":
                thread.join(5)
        reply_feeling._vectors.clear()
        reply_feeling._made_by = None

    def embed(self, texts, *, timeout, background=False):
        self.calls.append((texts, background))
        found = [self.known.get(text) or self.lines.get(text) for text in texts]
        return (found, None) if all(found) else (None, "off")

    def warm(self):
        self.assertIsNone(reply_feeling.of("first line"))
        self.forget_threads_only()
        self.assertEqual(len(reply_feeling._vectors), len(self.known))

    def forget_threads_only(self):
        for thread in threading.enumerate():
            if thread.name == "reply-feeling":
                thread.join(5)

    def test_each_feeling_is_found_and_plain_lines_are_not(self):
        self.warm()
        for index, name in enumerate(self.names):
            self.lines[f"line {index}"] = unit(index)
            self.assertEqual(reply_feeling.of(f"line {index}"), name)

    def test_a_weak_match_is_no_feeling(self):
        self.warm()
        self.lines["weak"] = [0.4] + [0.0] * 62 + [0.9]
        self.assertIsNone(reply_feeling.of("weak"))

    def test_a_tie_is_no_feeling(self):
        self.warm()
        self.lines["tie"] = [0.7, 0.7] + [0.0] * 62
        self.assertIsNone(reply_feeling.of("tie"))

    def judged(self, picked, device="card"):
        with mock.patch.object(decision_engine, "available", return_value=True), \
                mock.patch.object(decision_server, "device", return_value=device), \
                mock.patch.object(decision_engine, "choose", return_value=picked) as choose:
            return reply_feeling.of("line"), choose.call_count

    def test_the_decision_model_answers_on_the_card(self):
        self.assertEqual(self.judged(("happy", 0.8)), ("happy", 1))
        self.assertEqual(self.judged((decision_engine.NONE_KEY, 0.2)), (None, 1))
        self.assertEqual(self.calls, [], "the embedder is not asked as well")
        self.assertEqual(set(reply_feeling.JUDGE_OPTIONS), set(reply_feeling.FEELINGS))

    def test_an_unsure_decision_model_gets_a_second_opinion(self):
        self.assertEqual(self.judged(("sad", 0.4)), ("sad", 1), "the examples are not ready yet")
        self.forget_threads_only()
        self.lines["line"] = unit(1)
        second = list(reply_feeling.FEELINGS)[1]
        self.assertEqual(self.judged(("sad", 0.4)), (second, 1))
        self.assertEqual(self.judged(("sad", 0.1)), (second, 1))
        # Good enough for the embedder alone, too close to overrule anyone.
        self.lines["line"] = [0.70, 0.67] + [0.0] * 62
        self.assertEqual(reply_feeling.of("line"), list(reply_feeling.FEELINGS)[0])
        self.assertEqual(self.judged(("sad", 0.4)), ("sad", 1))
        self.assertEqual(self.judged(("sad", 0.1)), (None, 1))

    def test_the_embedder_answers_when_the_decision_model_cannot(self):
        self.warm()
        self.lines["line"] = unit(1)
        second = list(reply_feeling.FEELINGS)[1]
        self.assertEqual(self.judged(None), (second, 1))
        self.assertEqual(self.judged(("sad", 0.9), device="processor"), (second, 0))

    def test_requests_are_single_and_in_the_background(self):
        self.warm()
        self.assertTrue(all(len(texts) == 1 and background for texts, background in self.calls))

    def test_only_the_start_of_a_long_line_is_read(self):
        self.warm()
        reply_feeling.of("a " * 5000)
        self.assertLessEqual(len(self.calls[-1][0][0]), reply_feeling.LEAD_CHARS)

    def test_no_embedder_means_no_reaction(self):
        with mock.patch.object(meaning, "request_vectors", return_value=(None, "down")):
            self.assertIsNone(reply_feeling.of("line"))
            self.forget_threads_only()
            self.assertIsNone(reply_feeling.of("line"))

    def test_a_busy_embedder_is_bounded(self):
        self.warm()
        with mock.patch.object(meaning, "request_vectors", return_value=(None, "busy")), \
                mock.patch.object(reply_feeling, "TIMEOUT", 0.3):
            started = time.monotonic()
            self.assertIsNone(reply_feeling.of("line"))
            self.assertLess(time.monotonic() - started, 2)

    def test_another_embedding_model_starts_over(self):
        self.warm()
        self.lines["line"] = unit(1)
        with mock.patch.object(meaning, "_fingerprint", "another model"):
            self.assertIsNone(reply_feeling.of("line"))
            self.assertEqual(reply_feeling._vectors, {})
            self.warm()
            self.assertEqual(reply_feeling.of("line"), list(reply_feeling.FEELINGS)[1])

    def test_a_model_change_during_the_warm_up_leaves_no_mix(self):
        real = self.embed

        def switching(texts, **kwargs):
            if len(self.calls) == 40:
                meaning._fingerprint = "another model"
            return real(texts, **kwargs)
        with mock.patch.object(meaning, "_fingerprint", "a model"), \
                mock.patch.object(meaning, "request_vectors", side_effect=switching):
            self.warm()
            self.assertEqual(len(self.calls), len(self.known) + 40)
            self.assertEqual(reply_feeling._made_by, "another model")

    def test_route(self):
        client = api.application.test_client()
        with mock.patch.object(reply_feeling, "of", return_value="happy") as of:
            self.assertEqual(client.post("/avatar/feeling", json={"text": "yay"}).get_json(),
                             {"status": "ok", "feeling": "happy"})
            of.assert_called_once_with("yay")
        for body in ({}, {"text": 3}, [], None):
            self.assertEqual(client.post("/avatar/feeling", json=body).status_code, 400)


if __name__ == "__main__":
    unittest.main()
