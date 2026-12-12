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
                patch.object(judge.meaning, "response_line_similarities", return_value=([(0.7, 0.7)], None)):
            self.assertEqual(judge.asks_about_self("Your system?", vector).value, "vital")
            self.assertEqual(judge.capability_request("Can you look it up?", vector).value, "web")
            self.assertTrue(judge.is_sensitive("I had a difficult day.", vector=vector).value)
            mention = judge.reply_mentions(["Your Gallery opened."], "開いたよ。", "It opened.")
            self.assertTrue(mention.value)
        family.assert_called_once_with("Your system?", vector=vector)
        sensitive.assert_called_once_with(vector)
        self.assertEqual([call.args[:2] for call in broken.call_args_list],
                         [("asks_about_self", "choice"), ("capability_request", "choice"),
                          ("is_sensitive", "bool"), ("reply_mentions", "bool")])

    def test_unknown_or_invalid_engine_answer_falls_back_but_a_judgement_is_authoritative(self):
        custom = Mock(side_effect=[None, "self", judge.Judgement(False, 0.9, "engine")])
        with patch.object(judge, "ENGINE", "custom"), patch.dict(judge._ENGINES, custom=custom), \
                patch.object(judge.meaning, "awareness_kind", return_value="self"), \
                patch.object(judge.moment_recall, "sensitive_vector") as sensitive:
            self.assertEqual(judge.asks_about_self("What can you do?", [1.0]).value, "self")
            self.assertEqual(judge.asks_about_self("What can you do?", [1.0]).source, "meaning")
            answer = judge.is_sensitive("A calm day.", vector=[1.0])
            self.assertEqual((answer.value, answer.confidence, answer.source), (False, 0.9, "engine"))
            sensitive.assert_not_called()


class ResultShapeTests(unittest.TestCase):
    def test_engine_gets_question_kind_state_and_options(self):
        seen = []

        def engine(question_id, kind, state, options):
            seen.append((question_id, kind, state, options))
            return judge.Judgement(options[-1] if kind == "choice" else True, 0.8, "engine")

        with patch.object(judge, "ENGINE", "engine"), patch.dict(judge._ENGINES, engine=engine):
            self.assertEqual(judge.asks_about_self("Who made you?").value, "none")
            self.assertEqual(judge.capability_request("Read it aloud.").value, "none")
            self.assertTrue(judge.reply_mentions(["A note."], "言ったよ。", "I said it.").value)
        self.assertEqual(seen[0], ("asks_about_self", "choice", "Who made you?", ("self", "vital", "none")))
        self.assertEqual(seen[1][3], (*judge.meaning.CAPABILITY_REQUESTS, "none"))
        self.assertEqual(seen[2], ("reply_mentions", "bool",
                                   {"note": ("A note.",), "reply": ("言ったよ。", "I said it.")}, ()))

    def test_meaning_baseline_returns_value_confidence_and_source(self):
        with patch.object(judge.meaning, "awareness_kind", return_value="self"), \
                patch.object(judge.meaning, "awareness_scores", return_value=(0.81, 0.5, 0.4)):
            answer = judge.asks_about_self("What can you do?", [1.0])
        self.assertEqual((answer.value, answer.confidence, answer.source), ("self", 0.81, "meaning"))
        with patch.object(judge.meaning, "awareness_kind", return_value=None), \
                patch.object(judge.meaning, "awareness_scores", return_value=(0.3, 0.2, 0.7)):
            answer = judge.asks_about_self("Nice weather.", [1.0])
        self.assertEqual((answer.value, answer.confidence), ("none", 0.7))
        with patch.object(judge.meaning, "capability_request", return_value="web"), \
                patch.object(judge.meaning, "capability_match", return_value=("web", 1.3)):
            self.assertEqual(judge.capability_request("Search it.", [1.0]).confidence, 1.0)

    def test_cannot_judge_returns_none_and_value_of_reads_it(self):
        with patch.object(judge.meaning, "cached_vector", return_value=None):
            self.assertIsNone(judge.asks_about_self("What can you do?"))
            self.assertIsNone(judge.capability_request("Read it aloud."))
            self.assertIsNone(judge.is_sensitive("A sad day."))
        self.assertIsNone(judge.value_of(None))
        self.assertEqual(judge.value_of(judge.Judgement("self", 0.5)), "self")


class MentionTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(judge.meaning, "available", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def test_takes_maximum_of_line_means_with_one_embedding_request(self):
        jp, translation = "写真を見返せるよ。", "You can revisit your photos."
        first_note = "The gallery changed in 3.5.0. You can revisit photos."
        second_note = "Search was added."
        # Requests of at most JUDGE_CHUNK texts (the sidecar's small background lane).
        with patch.object(judge.meaning, "request_vectors", side_effect=[
                ([[1, 0], [0, 1], [-1, 0], [1, 1]], None), ([[0, 1]], None)]) as embed:
            self.assertEqual([answer.value for answer in judge.reply_mentions_many(
                [first_note, second_note], jp, translation)], [True, False])
        self.assertEqual([call.args[0] for call in embed.call_args_list], [
            [jp, translation, "The gallery changed in 3.5.0.", "You can revisit photos."], [second_note]])
        for call in embed.call_args_list:
            self.assertTrue(0 < call.kwargs["timeout"] <= judge.JUDGE_WAIT_S)
            self.assertTrue(call.kwargs["background"])

    def test_multitopic_sentences_score_each_note_in_either_language(self):
        jp = "雨だね。声を消せるよ！また明日。"
        tr = "It's raining. You can mute me! See you tomorrow."
        bar = judge.SAID_MIN_PIECE
        scores = [(0.50, 0.50, 0.1, bar, 0.1, 0.1, 0.1, 0.1),
                  (0.54, 0.56, 0.1, 0.1, 0.1, 0.1, bar, 0.1),
                  (0.20, 0.20, 0.1, bar - 0.01, 0.1, 0.1, bar - 0.01, 0.1)]
        with patch.object(judge.meaning, "response_line_similarities", return_value=(scores, None)) as score:
            answers = judge.reply_mentions_many(["Mute.", "Voice controls.", "Gallery."], jp, tr)
        self.assertEqual([answer.value for answer in answers], [True, True, False])
        score.assert_called_once()
        self.assertEqual(score.call_args.args[0], [jp, tr, "雨だね。", "声を消せるよ！", "また明日。",
                                                  "It's raining.", "You can mute me!", "See you tomorrow."])

    def test_piece_budget_per_language_and_duplicate_display(self):
        with patch.object(judge, "MAX_PIECES_PER_LINE", 2):
            self.assertEqual(list(judge._reply_pieces(["下雨了！？下雨了！？晚安。再见。", "3.5.0 works. Hi! Bye."])),
                             ["下雨了！？", "晚安。", "3.5.0 works.", "Hi!"])
        jp = "雨だね。声が戻った。"
        with patch.object(judge.meaning, "response_line_similarities",
                          return_value=([(0.1, 0.1, judge.SAID_MIN_PIECE)], None)) as score:
            self.assertTrue(judge.reply_mentions("Voice restored.", jp, jp).value)
        self.assertEqual(score.call_args.args[0], [jp, "雨だね。", "声が戻った。"])

    def test_whole_reply_mean_excludes_sentence_scores(self):
        with patch.object(judge.meaning, "response_line_similarities",
                          return_value=([(0.54, 0.64, 0.1, 0.1)], None)):
            self.assertTrue(judge.reply_mentions("Search.", "検索。", "Search. Hi.").value)

    def test_uses_one_reply_line_when_the_other_is_missing(self):
        for jp, translation in (("写真を見返せるよ。", ""), (" ", "You can revisit photos.")):
            with self.subTest(jp=jp, translation=translation), \
                    patch.object(judge.meaning, "request_vectors", return_value=(
                        [[1, 0], [1, 0]], None)) as embed:
                self.assertTrue(judge.reply_mentions(["You can revisit photos."], jp, translation).value)
                # The same text is embedded once.
                self.assertEqual(embed.call_args.args[0],
                                 list(dict.fromkeys([jp.strip() or translation, "You can revisit photos."])))

    def test_single_language_reply_uses_its_own_threshold(self):
        # Japanese display: the translation line is the same text -> one line,
        # scored against SAID_MIN_SINGLE (measured Japanese-only), not SAID_MIN.
        jp = "写真を見返せるよ。"
        between = (judge.SAID_MIN_SINGLE + judge.SAID_MIN) / 2
        with patch.object(judge.meaning, "response_line_similarities", return_value=([(between,)], None)) as score:
            self.assertTrue(judge.reply_mentions(["You can revisit photos."], jp, jp).value)
        self.assertEqual(score.call_args.args[0], [jp])
        with patch.object(judge.meaning, "response_line_similarities", return_value=([(between,)], None)):
            self.assertTrue(judge.reply_mentions(["You can revisit photos."], jp, "").value)
        with patch.object(judge.meaning, "response_line_similarities", return_value=([(between, between)], None)):
            self.assertFalse(judge.reply_mentions(["You can revisit photos."], jp, "It opened.").value)
        below = judge.SAID_MIN_TRANSLATION_ONLY - 0.01
        with patch.object(judge.meaning, "response_line_similarities", return_value=([(below,)], None)):
            self.assertFalse(judge.reply_mentions(["You can revisit photos."], "", "Photos.").value)

    def test_japanese_line_alone_can_count_when_both_lines_exist(self):
        # Fix round 9 (run 5): pair mean below SAID_MIN, Japanese line alone at
        # or above SAID_MIN_JA_IN_PAIR -> said. Judged per note line.
        bar, least = judge.SAID_MIN_JA_IN_PAIR, judge.SAID_MIN
        note = ["You gained a background processor."]
        cases = (((bar, 0.40), True),            # Japanese alone reaches its bar
                 ((bar - 0.01, 0.40), False),    # neither bar
                 ((0.50, least * 2 - 0.50), True),  # the pair mean still counts
                 ((0.40, 0.90), True))           # the translation lifts the mean
        for matches, said in cases:
            with self.subTest(matches=matches), patch.object(
                    judge.meaning, "response_line_similarities", return_value=([matches], None)):
                self.assertIs(judge.reply_mentions(note, "新しい処理装置よ。", "A new processor.").value, said)
        # One reply line only: no second bar, only its own threshold.
        with patch.object(judge.meaning, "response_line_similarities",
                          return_value=([(judge.SAID_MIN_SINGLE - 0.01,)], None)):
            self.assertFalse(judge.reply_mentions(note, "新しい処理装置よ。", "").value)
        # The bar sits between the single-line and pair thresholds (measured).
        self.assertTrue(judge.SAID_MIN_SINGLE < bar < judge.SAID_MIN + 0.01)

    def test_japanese_bar_is_per_note_line_and_pairs_with_the_same_line(self):
        bar = judge.SAID_MIN_JA_IN_PAIR
        with patch.object(judge.meaning, "response_line_similarities", return_value=(
                [(0.3, 0.3), (bar, 0.1)], None)):
            answer = judge.reply_mentions("Line one. Line two.", "二行目の話。", "About line two.")
        self.assertTrue(answer.value)
        self.assertAlmostEqual(answer.confidence, bar)

    def test_unanswered_baseline_reports_why(self):
        for reason in ("off", "down", "invalid"):
            with self.subTest(reason=reason), \
                    patch.object(judge.meaning, "response_line_similarities", return_value=(None, reason)):
                verdicts = judge.reply_mentions_many(["A note."], "言ったよ。", "I said it.")
                self.assertEqual((list(verdicts), verdicts.reason), ([None], reason))
        with patch.object(judge.meaning, "response_line_similarities", return_value=([(0.9, 0.9)], None)):
            self.assertIsNone(judge.reply_mentions_many(["A note."], "言ったよ。", "I said it.").reason)

    def test_missing_reply_or_unavailable_embedder_returns_unknown(self):
        with patch.object(judge.meaning, "request_vectors", return_value=(None, "off")) as embed:
            self.assertIsNone(judge.reply_mentions(["A note."], "", " "))
            embed.assert_not_called()
            self.assertIsNone(judge.reply_mentions(["A note."], "何かあったよ。", "Something happened."))

    def test_japanese_sentence_boundaries_are_independent_note_lines(self):
        with patch.object(judge.meaning, "response_line_similarities", return_value=(
                [(0.2, 0.2), (0.58, 0.58), (0.3, 0.3)], None)) as score:
            self.assertTrue(judge.reply_mentions("声が戻った。新機能だよ！\n検索できます。", "新機能だね。", "A feature.").value)
        score.assert_called_once()
        self.assertEqual(score.call_args.args, (["新機能だね。", "A feature."],
                                                ["声が戻った。", "新機能だよ！", "検索できます。"]))
        self.assertTrue(0 < score.call_args.kwargs["timeout"] <= judge.JUDGE_WAIT_S)

    def _busy_then(self, busy_times, final):
        answers = [(None, "busy")] * busy_times + [final]
        sleeps = []
        clock = [0.0]

        def sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds

        score = Mock(side_effect=answers)
        with patch.object(judge.meaning, "response_line_similarities", score), \
                patch.object(judge.time, "sleep", side_effect=sleep), \
                patch.object(judge.time, "monotonic", side_effect=lambda: clock[0]):
            result = judge.reply_mentions(["Your Gallery opened."], "開いたよ。", "It opened.")
        return result, score, sleeps

    def test_busy_embedder_is_retried_with_growing_pauses_inside_the_budget(self):
        result, score, sleeps = self._busy_then(4, ([(0.7, 0.7)], None))
        self.assertTrue(result.value)
        self.assertEqual(score.call_count, 5)
        pauses = judge.JUDGE_BUSY_PAUSE_S
        self.assertEqual(sleeps, [pauses[0], pauses[1], pauses[2], pauses[2]])
        timeouts = [call.kwargs["timeout"] for call in score.call_args_list]
        self.assertEqual(timeouts[0], judge.JUDGE_WAIT_S)
        self.assertEqual(timeouts, sorted(timeouts, reverse=True))  # one shared budget

    def test_always_busy_gives_up_unknown_before_the_budget_runs_out(self):
        result, score, sleeps = self._busy_then(100, ([(0.7, 0.7)], None))
        self.assertIsNone(result)
        self.assertLessEqual(sum(sleeps), judge.JUDGE_WAIT_S)
        self.assertLess(score.call_count, 100)

    def test_off_or_down_is_not_retried(self):
        for reason in ("off", "down", "timeout"):
            with self.subTest(reason=reason):
                result, score, sleeps = self._busy_then(0, (None, reason))
                self.assertIsNone(result)
                self.assertEqual((score.call_count, sleeps), (1, []))
        result, score, sleeps = self._busy_then(1, (None, "down"))
        self.assertIsNone(result)
        self.assertEqual((score.call_count, sleeps), (2, [judge.JUDGE_BUSY_PAUSE_S[0]]))
