"""Offline tests for the self-awareness decision boundary."""
import unittest
from unittest.mock import Mock, patch

import self_judge as judge


class FallbackTests(unittest.TestCase):
    def test_raising_engine_falls_back_to_meaning_for_each_decision(self):
        broken = Mock(side_effect=RuntimeError("judge unavailable"))
        vector = [1.0, 0.0]
        with patch.object(judge, "ENGINE", "broken"), patch.dict(judge._ENGINES, broken=broken), \
                patch.object(judge.meaning, "awareness_kind", return_value="vital") as family, \
                patch.object(judge.meaning, "capability_request", return_value="web"), \
                patch.object(judge.moment_recall, "sensitive_vector", return_value=True) as sensitive, \
                patch.object(judge.meaning, "response_similarities", return_value=([0.7], None)):
            self.assertEqual(judge.asks_about_self("Your system?", vector), "vital")
            self.assertEqual(judge.capability_request("Can you look it up?", vector), "web")
            self.assertTrue(judge.is_sensitive("I had a difficult day.", vector=vector))
            self.assertTrue(judge.reply_mentions(["Your Gallery opened."], "開いたよ。", "It opened."))
        family.assert_called_once_with("Your system?", vector=vector, allow_borderline=False)
        sensitive.assert_called_once_with(vector)
        self.assertEqual([call.args[0] for call in broken.call_args_list],
                         ["asks_about_self", "capability_request", "is_sensitive", "reply_mentions"])

    def test_unknown_engine_answer_falls_back_but_false_is_authoritative(self):
        custom = Mock(side_effect=[None, False])
        with patch.object(judge, "ENGINE", "custom"), patch.dict(judge._ENGINES, custom=custom), \
                patch.object(judge.meaning, "awareness_kind", return_value="self"), \
                patch.object(judge.moment_recall, "sensitive_vector") as sensitive:
            self.assertEqual(judge.asks_about_self("What can you do?", [1.0]), "self")
            self.assertIs(judge.is_sensitive([1.0]), False)
            sensitive.assert_not_called()


class MentionTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(judge.meaning, "available", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def test_takes_maximum_of_line_means_with_one_embedding_request(self):
        jp, translation = "写真を見返せるよ。", "You can revisit your photos."
        first_note = "The gallery changed in 3.5.0. You can revisit photos."
        second_note = "Search was added."
        with patch.object(judge.meaning, "request_vectors", return_value=(
                [[1, 0], [0, 1], [-1, 0], [1, 1], [0, 1]], None)) as embed:
            self.assertEqual(judge.reply_mentions_many([first_note, second_note], jp, translation),
                             [True, False])
        embed.assert_called_once_with(
            [jp, translation, "The gallery changed in 3.5.0.", "You can revisit photos.", second_note],
            timeout=judge.AWARENESS_EMBED_WAIT_S, background=True)

    def test_uses_one_reply_line_when_the_other_is_missing(self):
        for jp, translation in (("写真を見返せるよ。", ""), (" ", "You can revisit photos.")):
            with self.subTest(jp=jp, translation=translation), \
                    patch.object(judge.meaning, "request_vectors", return_value=(
                        [[1, 0], [1, 0]], None)) as embed:
                self.assertTrue(judge.reply_mentions(["You can revisit photos."], jp, translation))
                self.assertEqual(embed.call_args.args[0], [jp.strip() or translation, "You can revisit photos."])

    def test_missing_reply_or_unavailable_embedder_returns_unknown(self):
        with patch.object(judge.meaning, "request_vectors", return_value=(None, "off")) as embed:
            self.assertIsNone(judge.reply_mentions(["A note."], "", " "))
            embed.assert_not_called()
            self.assertIsNone(judge.reply_mentions(["A note."], "何かあったよ。", "Something happened."))

    def test_japanese_sentence_boundaries_are_independent_note_lines(self):
        with patch.object(judge.meaning, "response_similarities", return_value=([0.2, 0.58, 0.3], None)) as score:
            self.assertTrue(judge.reply_mentions("声が戻った。新機能だよ！\n検索できます。", "新機能だね。", "A feature."))
        score.assert_called_once_with(["新機能だね。", "A feature."],
                                      ["声が戻った。", "新機能だよ！", "検索できます。"],
                                      timeout=judge.AWARENESS_EMBED_WAIT_S)
