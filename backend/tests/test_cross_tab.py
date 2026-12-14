# -*- coding: utf-8 -*-
"""Cross-tab memory (cross_tab.py, 2026-11-12).

- the two switches (defaults on, saved, bad input refused);
- the catch-up: other tabs only, newest first, summary + last lines for the
  newest, one line for older ones, filled to a token budget, dates (not
  "2 hours ago") so the text stays the same all day;
- the search: language-agnostic terms (words / 2-letter pieces), stop words
  found from the history itself, whole-word matching, all tabs, the
  exchange around a hit;
- the built-in model's history gives room back; learn-on-leave asks the
  memory service with the minimum.
A temp SQLite store backs the REAL memory functions; no network.
"""
import contextlib
import math
import sqlite3
import sys
import tempfile
import unittest
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import memory as store
import cross_tab
import context_window as window
from self_awareness import SELF_CARD
import transcript_vector_index as vectors


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._patches = [
            patch.object(store, "PATH_TO_MEMORY", str(Path(self._tmp.name) / "memory.db")),
            patch.object(store, "DATA_DIR", self._tmp.name),
            # create_conversation() writes the active-chat pointer; its path was
            # fixed at import (data\...), so parallel test runs raced on it.
            patch.object(store, "PATH_TO_ACTIVE_CONV",
                         str(Path(self._tmp.name) / "active_conversation.txt")),
            patch.object(cross_tab, "_brain", lambda: "cloud"),
        ]
        for p in self._patches:
            p.start()
        self.current = self._tab("Current chat", [("user", "hello"), ("assistant", "hi", "やあ")],
                                 day="2026-11-12 09:00")
        self._active = patch.object(store, "load_active_conversation", return_value=self.current)
        self._active.start()

    def tearDown(self):
        self._active.stop()
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def _tab(self, title, lines, day="2026-11-10 20:00", summary=""):
        conn = sqlite3.connect(store.PATH_TO_MEMORY)
        conn.close()
        conv = store.create_conversation(title)
        for line in lines:
            role, text = line[0], line[1]
            store.append_message(role, text, conversation_id=conv,
                                 japanese=line[2] if len(line) > 2 else None)
        conn = sqlite3.connect(store.PATH_TO_MEMORY)
        conn.execute("UPDATE messages SET created_at = ? WHERE conversation_id = ?", (day, conv))
        if summary:
            conn.execute("UPDATE conversations SET rolling_summary = ? WHERE id = ?", (summary, conv))
        conn.commit()
        conn.close()
        return conv


class SettingsTests(_Base):
    def test_defaults_are_on(self):
        self.assertEqual(cross_tab.load_settings(), {"catch_up": True, "search": True})

    def test_save_one_switch(self):
        cross_tab.save_settings({"search": False})
        self.assertEqual(cross_tab.load_settings(), {"catch_up": True, "search": False})
        self.assertFalse(cross_tab.search_on())

    def test_bad_input_refused(self):
        with self.assertRaises(ValueError):
            cross_tab.save_settings({"search": "no"})
        with self.assertRaises(ValueError):
            cross_tab.save_settings({"other": True})

    def test_broken_file_means_defaults(self):
        Path(self._tmp.name, cross_tab.SETTINGS_FILE).write_text("{oops", encoding="utf-8")
        self.assertEqual(cross_tab.load_settings(), cross_tab.DEFAULTS)


class CatchUpTests(_Base):
    def _three(self):
        self._tab("Cooking", [("user", "I made curry"), ("assistant", "Measure the spices.", "スパイスを量って。")],
                  day="2026-11-11 19:00", summary="The user is learning to cook curry.")
        self._tab("Work", [("user", "Big meeting tomorrow"), ("assistant", "Prepare notes.", "メモを用意して。")],
                  day="2026-11-09 08:00", summary="A long meeting is coming up.")
        self._tab("Old trip", [("user", "Kyoto was lovely")], day="2026-10-01 12:00",
                  summary="A trip to Kyoto in autumn.")

    def test_other_tabs_newest_first_without_the_current_one(self):
        self._three()
        text = cross_tab.catch_up_block()["content"]
        self.assertTrue(text.startswith(cross_tab.CATCH_UP_LABEL))
        self.assertNotIn("Current chat", text)
        self.assertLess(text.index('"Cooking"'), text.index('"Work"'))
        self.assertLess(text.index('"Work"'), text.index('"Old trip"'))
        self.assertIn("learning to cook curry", text)
        self.assertIn('User: "I made curry"', text)
        self.assertIn('You: "スパイスを量って。"', text)       # her spoken line
        self.assertIn("Wed 11 Nov 2026", text)                  # a date, not "x hours ago"

    def test_older_tabs_get_one_line(self):
        with patch.object(cross_tab, "FULL_TABS", 1):
            self._three()
            text = cross_tab.catch_up_block()["content"]
        work = [l for l in text.splitlines() if '"Work"' in l][0]
        self.assertNotIn("Last:", work)
        self.assertIn("meeting is coming up", work)

    def test_budget_limits_the_tabs(self):
        self._three()
        budget = store.estimate_tokens(cross_tab.CATCH_UP_LABEL) + 45
        small = cross_tab.catch_up_block(budget=budget)
        self.assertIsNotNone(small)
        self.assertNotIn("Old trip", small["content"])
        self.assertLessEqual(store.estimate_tokens(small["content"]), budget)

    def test_off_or_nothing_else(self):
        self.assertIsNone(cross_tab.catch_up_block())          # only the current tab
        self._three()
        cross_tab.save_settings({"catch_up": False})
        self.assertIsNone(cross_tab.catch_up_block())

    def test_same_text_on_every_call(self):
        self._three()
        self.assertEqual(cross_tab.catch_up_block(), cross_tab.catch_up_block())


class TermTests(unittest.TestCase):
    def test_words_for_spaced_scripts(self):
        self.assertEqual(cross_tab.query_terms("The Curry recipe, again!"),
                         ["the", "curry", "recipe", "again"])
        self.assertEqual(cross_tab.query_terms("Привет мир"), ["привет", "мир"])
        self.assertEqual(cross_tab.query_terms("café a"), ["café"])  # single letters dropped

    def test_pieces_for_unspaced_scripts(self):
        self.assertEqual(cross_tab.query_terms("咖喱食谱"), ["咖喱", "喱食", "食谱"])
        self.assertEqual(cross_tab.query_terms("カレーを作った"), ["カレ", "レー", "ーを", "を作", "作っ", "った"])
        self.assertEqual(cross_tab.query_terms("ทดสอบ"), ["ทด", "ดส", "สอ", "อบ"])

    def test_mixed_run_split_at_the_script_change(self):
        self.assertEqual(cross_tab.query_terms("東京tower"), ["東京", "tower"])

    def test_full_width_and_case_folded(self):
        self.assertEqual(cross_tab.query_terms("ＣＵＲＲＹ"), ["curry"])


class SearchTests(_Base):
    def _history(self):
        lines = []
        for i in range(30):
            lines += [("user", f"small talk number {i} about the weather"),
                      ("assistant", f"reply {i} about the weather", "天気の話ね")]
        self._tab("Chit-chat", lines, day="2026-11-01 10:00")
        self.cooking = self._tab("Cooking", [
            ("user", "My green curry recipe needs more lemongrass"),
            ("assistant", "Then add lemongrass early.", "レモングラスは早めに入れて。"),
            ("user", "我学会了做咖喱"), ("assistant", "很好", "いいわね"),
        ], day="2026-11-05 19:00")
        self.visible_id = self._add("user", "green curry recipe lemongrass")

    def _add(self, role, text, **kwargs):
        return store.append_message(role, text, conversation_id=self.current, **kwargs)

    def test_finds_the_topic_in_another_tab_with_its_reply(self):
        self._history()
        found = cross_tab.search("what about that green curry recipe?",
                                 verbatim_message_ids=(self.visible_id,))
        self.assertTrue(found)
        top = found[0]
        self.assertEqual(top["conversation_id"], self.cooking)
        self.assertIn("lemongrass", top["user"])
        self.assertEqual(top["her"], "レモングラスは早めに入れて。")

    def test_chinese_query_finds_chinese(self):
        self._history()
        found = cross_tab.search("你还记得我学会做咖喱的事吗")
        self.assertTrue(found)
        self.assertEqual(found[0]["user"], "我学会了做咖喱")
        # One plain word alone is not a topic - in Chinese as in English.
        self.assertEqual(cross_tab.search("咖喱"), [])

    def test_common_words_alone_find_nothing(self):
        self._history()
        self.assertEqual(cross_tab.search("about the weather"), [])

    def test_word_forms_and_whole_short_words(self):
        self._history()
        # Longer words find their other forms (recipes -> recipe) ...
        self.assertTrue(cross_tab.search("recipes with lemongrasses"))
        # ... short ones only themselves ("gre" is not "green").
        m = cross_tab._matcher("gre")
        self.assertFalse(m("green curry"))
        self.assertTrue(cross_tab._matcher("cat")("a cat sat"))
        self.assertFalse(cross_tab._matcher("cat")("category"))

    def test_one_ordinary_word_is_not_a_topic_but_a_name_is(self):
        self._history()
        store.append_message("user", "I bought Zettacare today", conversation_id=self.cooking)
        self.assertEqual(cross_tab.search("tell me about lemongrass"), [])   # one plain word
        self.assertTrue(cross_tab.search("did I mention Zettacare?"))         # one rare name

    def test_name_terms(self):
        self.assertEqual(cross_tab.name_terms("Hello. I took Gaviscon and an RTX5090 today"),
                         {"gaviscon", "rtx5090"})

    def test_block_and_switch(self):
        self._history()
        block = cross_tab.search_block("that green curry recipe", verbatim_message_ids=(self.visible_id,))
        self.assertTrue(block["content"].startswith(cross_tab.SEARCH_LABEL))
        self.assertIn('In "Cooking" (another chat, Thu 5 Nov 2026,', block["content"])
        # A small budget still gets the best match, cut shorter.
        long_her = "レモングラス" * 60
        store.append_message("user", "green curry recipe with lemongrass again", conversation_id=self.cooking)
        store.append_message("assistant", "Long answer.", conversation_id=self.cooking, japanese=long_her)
        small = cross_tab.search_block("that green curry recipe", budget=150)
        self.assertIsNotNone(small)
        self.assertLessEqual(store.estimate_tokens(small["content"]), 150)
        cross_tab.save_settings({"search": False})
        self.assertIsNone(cross_tab.search_block("that green curry recipe"))
        self.assertIsNone(cross_tab.search_block(""))

    def test_exchange_is_paired_before_masking_and_regenerate_excludes_answers(self):
        older = self._add("user", "I visited the harbour.")
        first = self._add("assistant", "It sounds beautiful.")
        question = self._add("user", "We bought a violet telescope.")
        discarded = self._add("assistant", "The violet telescope was on sale.")
        query = "What about the violet telescope?"
        hits = cross_tab.search(query, verbatim_message_ids=(first, question))
        self.assertEqual([(hit["id"], hit["user"]) for hit in hits], [(discarded, "")])
        self.assertNotEqual(hits[0]["id"], older)
        self.assertEqual(cross_tab.search(query, verbatim_message_ids=(first, question),
                                          excluded_ids=(discarded,)), [])

    def test_greetings_and_asides_are_not_searchable(self):
        self._add("assistant", "violet telescope greeting", is_greeting=True)
        self._add("assistant", "violet telescope aside", aside=True)
        self.assertEqual(cross_tab.search("violet telescope"), [])

    def test_dedupes_normalized_quotes_from_prompt_and_between_excerpts(self):
        self._tab("A", [("user", "Violet telescope arrived this morning.")])
        self._tab("B", [("user", "ＶＩＯＬＥＴ telescope arrived this morning!")])
        self._tab("C", [("user", "Violet telescope shipped by courier.")])
        self._tab("D", [("user", "Violet telescope needs a new mount.")])
        reply = cross_tab.prepare_search("violet telescope", self.current)
        block = reply.block(direct=True, prompt_messages=[
            {"role": "user", "content": [{"type": "text", "text": "Violet telescope shipped by courier."}]},
            {"role": "system", "content": 'Previous recall. User: "Violet telescope needs a new mount."'},
        ])
        self.assertEqual(block["content"].count("\n- "), 1)
        self.assertIn("arrived this morning", block["content"])
        self.assertNotIn("courier", block["content"])
        self.assertNotIn("mount", block["content"])

    def test_reply_rechecks_active_state_and_text_before_rendering(self):
        edited = self._add("user", "Violet telescope in the garden.")
        deleted = self._add("user", "Violet telescope in the kitchen.")
        old = self._add("assistant", "Violet telescope in the wardrobe.")
        new = self._add("assistant", "Put it somewhere safe.")
        store.activate_version(old)
        reply = cross_tab.prepare_search("violet telescope", self.current)
        self.assertTrue(reply._rank(())[0])
        store.update_message_content(edited, "We never bought one.")
        store.delete_message(deleted)
        store.activate_version(new)
        self.assertIsNone(reply.block(direct=True))

    def test_shared_budget_counts_both_tabs_and_returns_only_one_scene(self):
        self._add("user", "Violet telescope needs a stand.")
        self._tab("A", [("user", "Violet telescope by the window.")])
        self._tab("B", [("user", "Violet telescope in the garden.")])
        self._tab("C", [("user", "Violet telescope with a cover.")])
        self._tab("D", [("user", "Violet telescope delivered today.")])
        text = cross_tab.search_block("violet telescope", budget=300)["content"]
        self.assertEqual(text.count("\n- "), 1)
        self.assertLessEqual(store.estimate_tokens(text), 300)
        same_tab_only = cross_tab.search_block("violet telescope stand")["content"]
        self.assertIn("earlier in this chat", same_tab_only)


class SemanticSearchTests(_Base):
    def test_same_tab_cross_language_recall_with_a_masked_probe(self):
        birthday = "私の誕生日は4月23日です。"
        question = "你还记得我的生日是哪一天吗？请简短说。"
        reply_text = "わかった。"
        filler = "Workshop papers go behind the cardboard divider."
        tab = self._tab("Birthday", [("user", birthday), ("assistant", reply_text), ("user", filler)])
        probe = store.append_message("user", question, conversation_id=tab)

        def at_cosine(cosine):
            return [cosine, math.sqrt(1 - cosine**2)]

        # The birthday score is from the live JA → ZH miss. The lower scores
        # model unrelated rows, and the identical probe is already visible.
        embeddings = {birthday: at_cosine(0.502808), reply_text: at_cosine(0.35),
                      filler: at_cosine(0.40), question: [1.0, 0.0]}

        def fake_embed(texts, _timeout, *, with_fingerprint=False):
            return "deterministic-multilingual", [embeddings[text] for text in texts]

        with contextlib.closing(sqlite3.connect(":memory:")) as conn, \
                patch.object(vectors.meaning, "_embed", side_effect=fake_embed):
            cache = vectors._Cache(conn)
            worker = vectors._Worker(store.PATH_TO_MEMORY, ":memory:", lambda: True)
            rows = [r for r in cross_tab._candidates() if r["conversation_id"] == tab]
            fingerprint, batch = vectors._normalized(fake_embed([r["content"] for r in rows], 1), len(rows))
            cache.configure(fingerprint)
            cache.save((r["id"], vectors.content_hash(r), vector) for r, vector in zip(rows, batch))

            def submit(text, excluded, _transcript):
                job = vectors._Query(text, excluded)
                worker._answer(cache, job)
                return vectors._SemanticSearch(worker, job)

            with patch.object(vectors, "begin_query", return_value=None):
                self.assertIsNone(cross_tab.search_block(question, tab, verbatim_message_ids=(probe,)))
            with patch.object(vectors, "begin_query", side_effect=submit):
                block = cross_tab.search_block(question, tab, verbatim_message_ids=(probe,))
                self.assertIn("earlier in this chat", block["content"])
                self.assertIn(f'User: "[matched] {birthday} [/matched]"\nYou: "{reply_text}"', block["content"])
                self.assertNotIn(filler, block["content"])
                self.assertNotIn(question, block["content"])

    def test_paraphrases_and_en_ja_zh_use_the_real_cosine_threshold(self):
        original = "My birthday is November 14."
        saved = self._tab("Birthday", [("user", original)])
        distractor = self._tab("Work", [("user", "My workplace is in a historic tower.")])
        queries = {
            "When do I celebrate turning a year older?": [0.90, 0.30, 0.10],
            "私が生まれたのは何月何日？": [0.88, 0.30, 0.15],
            "我是哪一天出生的？": [0.86, 0.35, 0.10],
        }
        embeddings = {original: [1.0, 0.0, 0.0],
                      "My workplace is in a historic tower.": [0.67, -0.74, 0.0],
                      **queries}

        def fake_embed(texts, _timeout, *, with_fingerprint=False):
            self.assertTrue(with_fingerprint)
            return "deterministic-multilingual", [embeddings[text] for text in texts]

        with contextlib.closing(sqlite3.connect(":memory:")) as conn, \
                patch.object(vectors.meaning, "_embed", side_effect=fake_embed) as embed:
            cache = vectors._Cache(conn)
            worker = vectors._Worker(store.PATH_TO_MEMORY, ":memory:", lambda: True)
            rows = [r for r in cross_tab._candidates() if r["conversation_id"] in (saved, distractor)]
            fingerprint, batch = vectors._normalized(
                fake_embed([r["content"] for r in rows], 1, with_fingerprint=True), len(rows))
            cache.configure(fingerprint)
            cache.save((r["id"], vectors.content_hash(r), vector) for r, vector in zip(rows, batch))
            self.assertEqual(len(cache.entries), 2)

            def submit(text, excluded, _transcript):
                job = vectors._Query(text, excluded)
                worker._answer(cache, job)
                return vectors._SemanticSearch(worker, job)

            with patch.object(vectors, "begin_query", return_value=None):
                for query in queries:
                    self.assertIsNone(cross_tab.search_block(query))
            with patch.object(vectors, "begin_query", side_effect=submit):
                for query in queries:
                    with self.subTest(query=query):
                        reply = cross_tab.prepare_search(query, self.current)
                        block = reply.block(direct=True)["content"]
                        self.assertIn(original, block)
                        self.assertNotIn("historic tower", block)
                        self.assertEqual(reply.block(direct=True)["content"], block)
                self.assertEqual(embed.call_count, len(queries))

    def test_keyword_fallback_on_outage_timeout_and_invalid_vector(self):
        self._tab("Observatory", [("user", "I bought a violet telescope.")])
        row = next(r for r in cross_tab._candidates() if r["title"] == "Observatory")
        worker = vectors._Worker(store.PATH_TO_MEMORY, ":memory:", lambda: True)
        with contextlib.closing(sqlite3.connect(":memory:")) as conn:
            cache = vectors._Cache(conn)
            cache.save([(row["id"], vectors.content_hash(row), array("f", [1, 0]))])

            for result in (None, ("fingerprint", [[float("nan"), 0]]), "timeout"):
                with self.subTest(result=result):
                    def submit(text, excluded, _transcript):
                        job = vectors._Query(text, excluded)
                        if result == "timeout":
                            job.deadline = 0.0  # A queued request missed the deadline.
                        else:
                            worker._answer(cache, job)
                        return vectors._SemanticSearch(worker, job)

                    with patch.object(vectors, "begin_query", side_effect=submit), \
                            patch.object(vectors.meaning, "_embed", return_value=result):
                        block = cross_tab.search_block("where is the violet telescope")
                    self.assertIn("I bought a violet telescope.", block["content"])


class MomentPolicyTests(_Base):
    def setUp(self):
        super().setUp()
        self.scores = {}
        self.intent = [1, 0]
        self.private = set()
        self.callbacks = cross_tab.moment.Cadence()
        for target, name, replacement in (
            (vectors, "begin_query", self._semantic),
            (vectors, "scene_vectors", self._indexed),
            (vectors.meaning, "example_scores", self._classify),
            (cross_tab.moment, "cadence", self.callbacks),
        ):
            patcher = patch.object(target, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _semantic(self, _text, _excluded, _transcript, **_kwargs):
        def hits(excluded):
            return {r["id"]: (vectors.content_hash(r), self.scores[r["id"]])
                    for r in cross_tab._candidates() if r["id"] in self.scores and r["id"] not in excluded}

        return SimpleNamespace(embedded=("fixture", self.intent), hits=hits)

    def _indexed(self, _transcript, rows, _fingerprint):
        return {r["id"]: ([0, 0, 1] if r["id"] in self.private else [0, 1, 0]) for r in rows}

    def _classify(self, vector, examples, _negative):
        if vector is None:
            return None
        if examples is vectors.meaning.RECALL_ASK:
            return (0.70, 0.25) if vector == [0, 1] else (0.24, 0.65)
        return (0.65, 0.21) if vector == [0, 0, 1] else (0.1, 0.6)

    def _user(self, text, tab=None, **kwargs):
        return store.append_message("user", text, conversation_id=tab or self.current, **kwargs)

    def _block(self, query, mid, tab=None):
        return cross_tab.prepare_search(query, tab or self.current, answering_id=mid).block(
            verbatim_message_ids=(mid,), prompt_messages=[{"role": "user", "content": query}])

    def test_direct_cross_language_fallback_requires_intent_and_a_clear_lead(self):
        birthday = "My birthday is April 23. We celebrate on the observatory roof."
        anchor = self._user(birthday)
        rival = self._user("The lantern was on the workshop shelf.")
        question = "私の誕生日は何月何日だったか覚えてる？天文台の屋上で青いランタンとレモンケーキの話をしたときに言ったよ。"
        asked = self._user(question)
        self.scores = {anchor: 0.48147429159436395, rival: 0.29800287006880216}

        self.assertIsNone(self._block(question, asked))
        self.intent = [0, 1]
        block = self._block(question, asked)
        self.assertIsNotNone(block)
        self.assertIn("earlier in this chat", block["content"])
        self.assertIn(f"[matched] {birthday} [/matched]", block["content"])
        self.assertIn(cross_tab.moment.HEDGE, block["content"])

        self.scores[rival] = 0.41
        self.assertIsNone(self._block(question, asked))
        self.scores = {anchor: 0.479, rival: 0.29800287006880216}
        self.assertIsNone(self._block(question, asked))

    def test_spontaneous_lead_uses_distinct_scenes_and_lexical_corroboration(self):
        tab = store.create_conversation("Observatory")
        found = self._user("I bought a violet telescope yesterday.", tab)
        close = self._user("The equatorial mount worked.")
        query = "That might work again."
        turn = self._user(query)
        self.scores = {found: 0.63, close: 0.58}
        self.assertIsNone(self._block(query, turn))
        self.scores[close] = 0.54
        self.assertIn("violet telescope", self._block(query, turn)["content"])

        for _ in range(3):
            self._user("New turn", tab)
        other = store.create_conversation("Workshop")
        alternate = self._user("The maple workbench fits my workshop.", other)
        query = "That maple workbench sounds lovely."
        turn = self._user(query)
        self.scores = {alternate: 0.56, found: 0.54}
        self.assertIn("maple workbench", self._block(query, turn)["content"])

    def test_corroborated_callback_uses_measured_scores_and_keeps_cooldown(self):
        tab = store.create_conversation("Observatory")
        birthday = "私の誕生日は4月23日です。天文台の屋上で青いランタンを灯して、レモンケーキを切り分けて祝うんだ。"
        anchor = self._user(birthday, tab)
        rival = self._user("屋上に行く階段の手すりを直した。")
        query = "荷ほどきしたら青いランタンが出てきた。レモンケーキと一緒に天文台の屋上へ持っていくつもり。"
        first = self._user(query, tab)
        self.scores = {anchor: 0.5162939149161831, rival: 0.47179512080305663}

        self.private.add(anchor)
        self.assertIsNone(self._block(query, first, tab))
        self.private.remove(anchor)
        self.scores[rival] = 0.48
        self.assertIsNone(self._block(query, first, tab))
        self.scores[rival] = 0.47179512080305663
        block = self._block(query, first, tab)
        self.assertIsNotNone(block)
        self.assertIn(f"[matched] {birthday} [/matched]", block["content"])
        self.assertNotIn(cross_tab.moment.HEDGE, block["content"])

        follow_up = "青いランタンを磨いて、天文台の屋上へ上がる階段のそばにレモンケーキを置いたよ。"
        second = self._user(follow_up, tab)
        self.scores = {anchor: 0.5228755792900182, rival: 0.4800520425416377}
        with patch.object(self.callbacks, "claim_for_prompt", wraps=self.callbacks.claim_for_prompt) as claim:
            self.assertIsNone(self._block(follow_up, second, tab))
        claim.assert_called_once()

    def test_overlapping_bigrams_are_one_cue_group_for_corroborated_callbacks(self):
        tab = store.create_conversation("Observatory")
        anchor = self._user("今日はレモンケーキを焼いたよ。", tab)
        query = "レモンケーキを切り分けよう。"
        turn = self._user(query)
        self.scores = {anchor: 0.5162939149161831}
        self.assertIsNone(self._block(query, turn))

    def test_two_lexical_cues_dont_allow_a_callback_without_cosine(self):
        tab = store.create_conversation("Observatory")
        found = self._user("I bought a violet telescope yesterday.", tab)
        query = "I could use a violet telescope."
        turn = self._user(query)
        self.scores = {found: 0.54}
        self.assertIsNone(self._block(query, turn))

    def test_cooldown_shares_the_turn_across_regenerate_and_tabs_and_direct_bypasses(self):
        old = store.create_conversation("Walks")
        first = self._user("The river walk with Aiko was lovely.", old)
        other = store.create_conversation("Travel")
        second = self._user("The snow fell all night in Sapporo.", other)
        query = "That might happen again."
        one = self._user(query)
        self.scores = {first: 0.68, second: 0.48}
        self.assertIn("river walk", self._block(query, one)["content"])
        two = self._user(query, other)
        self.assertIn("river walk", self._block(query, one)["content"])
        self.scores = {second: 0.69, first: 0.48}
        self.assertIsNone(self._block(query, two, other))
        self.assertIsNone(self._block(query, one))

        explicit = "你记得我们那次旅行时发生什么了吗？"
        asked = self._user(explicit, other)
        self.intent = [0, 1]
        self.scores = {second: 0.52, first: 0.49}
        recalled = self._block(explicit, asked, other)["content"]
        self.assertIn("Sapporo", recalled)
        self.assertIn(cross_tab.moment.HEDGE, recalled)

    def test_sensitive_scene_waits_until_the_user_asks(self):
        tab = store.create_conversation("Personal")
        earlier = self._user("I was scared when I got the diagnosis.", tab)
        self.private.add(earlier)
        query = "I've been thinking again."
        turn = self._user(query)
        self.scores = {earlier: 0.67}
        self.assertIsNone(self._block(query, turn))

        explicit = "前に話した診断のことを覚えてる？"
        asked = self._user(explicit)
        self.intent = [0, 1]
        self.assertIn("diagnosis", self._block(explicit, asked)["content"])

    def test_latest_user_wording_wins_when_the_same_fact_changed(self):
        first = store.create_conversation("Before")
        old = self._user("The violet telescope is in the shed.", first)
        second = store.create_conversation("After")
        recent = self._user("The violet telescope has moved to the porch.", second)
        query = "Where did I say I left the violet telescope?"
        asked = self._user(query)
        self.intent = [0, 1]
        self.scores = {old: 0.70, recent: 0.57}
        block = self._block(query, asked)["content"]
        self.assertIn("porch", block)
        self.assertNotIn("shed", block)

    def test_old_reply_cannot_recall_future_rows_from_another_tab(self):
        query = "Where did I put the telescope?"
        asked = self._user(query)
        other = store.create_conversation("Future")
        future = self._user("The telescope is in a future spot.", other)
        self.intent = [0, 1]
        self.scores = {future: 0.85}
        self.assertIsNone(self._block(query, asked))

    def test_losing_an_adjacent_row_stops_at_that_privacy_boundary(self):
        tab = store.create_conversation("Observatory")
        outer = self._user("We closed the dome for rain.", tab)
        hidden = self._user("We checked on a private issue at home.", tab)
        anchor = self._user("The violet telescope is custom-made.", tab)
        query = "What did I say about the violet telescope?"
        asked = self._user(query)
        self.intent = [0, 1]
        self.scores = {anchor: 0.65, outer: 0.3}
        reply = cross_tab.prepare_search(query, self.current, answering_id=asked)
        self.assertTrue(reply._rank((asked,))[0])
        store.set_message_active(hidden, False)
        block = reply.block(verbatim_message_ids=(asked,))["content"]
        self.assertIn("custom-made", block)
        self.assertNotIn("private issue", block)
        self.assertNotIn("closed the dome", block)

    def test_verified_direct_intent_keeps_keyword_only_fallback(self):
        tab = store.create_conversation("Observatory")
        self._user("I bought a violet telescope.", tab)
        query = "What did I tell you about my violet telescope?"
        asked = self._user(query)
        with patch.object(vectors, "begin_query", return_value=None), \
                patch.object(vectors.meaning, "cached_vector", return_value=[0, 1]):
            block = self._block(query, asked)["content"]
        self.assertIn("violet telescope", block)
        self.assertIn(cross_tab.moment.HEDGE, block)


class PromptRecallTests(_Base):
    def _chat(self):
        # Other test files drop chat/memory from sys.modules and import fresh copies (test_sampling,
        # test_personality, test_ceremony). When one ran earlier in this worker, `import chat` returned a
        # chat bound to THAT memory, not this file's store: the patches missed and the messages sat in another
        # database (GitHub CI, Linux, 2026-12-02). Import chat against this file's own modules instead.
        loaded = sys.modules.get("chat")
        if (loaded is not None and getattr(loaded, "store", None) is store
                and getattr(loaded, "cross_tab", None) is cross_tab
                and getattr(loaded, "context_window", None) is window):
            return loaded
        with patch.object(store, "load_api_key", return_value=""), \
                patch.object(store, "load_llm_model", return_value="test"), \
                patch.dict(sys.modules, {"memory": store, "cross_tab": cross_tab, "context_window": window}):
            sys.modules.pop("chat", None)
            import chat
        return chat

    def _build(self, chat, context, query, *, right_now=True, memory_block=None):
        recall = chat._reply_recall(context, query, self.current)
        with contextlib.ExitStack() as stack:
            catch_up = stack.enter_context(patch.object(
                cross_tab, "catch_up_block", return_value={"role": "system", "content": "CATCH-UP"}))
            for target, name, value in (
                (store, "load_default_personality_messages", [{"role": "system", "content": "PERSONALITY"}]),
                (chat.ja_voice, "build_voice_rules", {"role": "system", "content": "VOICE"}),
                (chat.ja_voice, "build_closeness_context", {"role": "system", "content": "CLOSENESS"}),
                (chat.stats, "load_stat", 50),
                (chat.feelings, "feelings_line", ""),
                (chat.concerns, "prompt_line", ""),
            ):
                stack.enter_context(patch.object(target, name, return_value=value))
            messages = chat._ordered_prompt(
                {"role": "system", "content": "RULES"}, {"role": "system", "content": "WEB"},
                chat._optional_context(memory_block) + chat._optional_context(recall)
                + [{"role": "system", "content": "TIMING"}],
                context, right_now=right_now, conversation_id=self.current,
            )
            catch_up.assert_called_once_with(self.current)
        return messages

    def test_folded_birthday_uses_exact_ids_and_keeps_prompt_start_byte_identical(self):
        chat = self._chat()

        birthday = store.append_message("user", "My birthday celebration is on November 14.",
                                        conversation_id=self.current)
        store.append_message("assistant", "I'll remember that.", conversation_id=self.current)
        store.append_message("user", "A new subject. " * 1000, conversation_id=self.current)
        query = "When is my birthday celebration?"
        current = store.append_message("user", query, conversation_id=self.current)
        draft = store.build_prompt_messages(conversation_id=self.current, answering_id=current)
        draft.summary = None  # Keep the test independent of the summary worker.

        no_hit = window.HistoryDraft(self.current, draft, None)
        with patch.object(cross_tab, "search_on", return_value=False):
            messages = self._build(chat, no_hit, query)
        baseline = window.plan_history(messages, no_hit, 6000)
        messages = self._build(chat, draft, query)
        with patch.object(cross_tab.moment, "direct_question", return_value=True):
            recalled = window.plan_history(messages, draft, 6000, builtin=True)
            cloud = window.plan_history(messages, draft, 6000)
        self.assertEqual(recalled.verbatim_message_ids, (current,))
        self.assertEqual(recalled.verbatim_message_ids, baseline.verbatim_message_ids)
        self.assertEqual(recalled.messages[0]["content"].encode(), baseline.messages[0]["content"].encode())
        self.assertEqual(recalled.messages[:-1], baseline.messages[:-1])
        self.assertEqual(cloud.messages[:-1], baseline.messages[:-1])
        self.assertIn("earlier in this chat", recalled.messages[-1]["content"])
        self.assertIn("November 14", recalled.messages[-1]["content"])
        self.assertNotIn(query, recalled.messages[-1]["content"])
        self.assertFalse(any(key.startswith("_window_") for m in recalled.messages for key in m))

        visible = window.plan_history(messages, draft, 12_000)
        self.assertIn(birthday, visible.verbatim_message_ids)
        self.assertNotIn(cross_tab.SEARCH_LABEL, visible.messages[-1]["content"])

        with patch.object(cross_tab.moment, "direct_question", return_value=True):
            local = window.plan_history(self._build(chat, draft, query, right_now=False), draft, 6000)
        self.assertTrue(local.messages[0]["content"].startswith(f"PERSONALITY\n\nVOICE\n\n{SELF_CARD}\n\nRULES"))
        self.assertLess(local.messages[0]["content"].index("CLOSENESS"),
                        local.messages[0]["content"].index("November 14"))
        self.assertTrue(local.messages[0]["content"].endswith("TIMING"))

    def test_regenerate_sends_all_discarded_versions_as_separate_exclusions(self):
        chat = self._chat()
        query = "Where did I put the violet telescope?"
        question = store.append_message("user", query, conversation_id=self.current)
        first = store.append_message("assistant", "The violet telescope is on the porch.",
                                     conversation_id=self.current)
        second = store.append_message("assistant", "The violet telescope is in the shed.",
                                      conversation_id=self.current)
        store.activate_version(second)

        def answer(draft, internal_context=None):
            self.assertEqual(draft.recall_excluded_ids, {first, second})
            self.assertEqual(draft[-1]["_window_ids"], (question,))
            chat._reply_recall(draft, query, self.current)
            self.assertTrue({first, second}.issubset(draft.reply_recall.excluded))
            return chat.AmadeusPack(assistant_reply_JPS="どこかな。", assistant_reply_ENG="I wonder where.")

        with patch.object(store, "load_internal_context", return_value={}), \
                patch.object(chat, "getResponsePacked", side_effect=answer):
            chat.regenerateReply()

    def test_greetings_have_no_scene_slot(self):
        chat = self._chat()
        draft = store.build_prompt_messages(conversation_id=self.current, proactive=True)
        with patch.object(cross_tab, "prepare_search") as prepare:
            self.assertIsNone(chat._reply_recall(draft, "A greeting request.", self.current))
            prepare.assert_not_called()


class BudgetAndLearnTests(_Base):
    def test_reserve_only_on_the_built_in_model(self):
        self.assertEqual(cross_tab.reserve_tokens(), 0)
        with patch.object(cross_tab, "_brain", lambda: "builtin"):
            self.assertEqual(cross_tab.reserve_tokens(), cross_tab.CATCH_UP_BUDGETS["builtin"])
            cross_tab.save_settings({"catch_up": False})
            self.assertEqual(cross_tab.reserve_tokens(), 0)

    def test_learn_on_leave(self):
        import cm_bridge
        with patch.object(cm_bridge, "learn_now") as learn:
            cross_tab.on_tab_left(3, 3)
            learn.assert_not_called()
            cross_tab.on_tab_left(3, 5)
            learn.assert_called_once_with(3, min_new=cross_tab.LEARN_ON_LEAVE_MIN)
            cross_tab.on_tab_left(None, 5)
            self.assertEqual(learn.call_count, 1)


class LongMessageTermCapAndDiagTests(_Base):
    """Items E, F, D: 40-rarest term cap + scene terms, vector handoff + timeout, privacy-safe diag."""

    def _filler_history(self, filler_words):
        lines = []
        phrase = " ".join(filler_words)
        for i in range(25):
            lines += [("user", f"{phrase} filler{i}"), ("assistant", f"{phrase} ok{i}")]
        self._tab("Chit-chat", lines, day="2026-11-01 10:00")

    def test_en_long_message_drops_common_words_before_40_term_cap_and_reuses_in_scenes(self):
        common = [f"commonword{i:02d}" for i in range(45)]
        self._filler_history(common)
        self._tab("Birthday", [
            ("user", "My cobalt telescope birthday lantern is in November"),
            ("assistant", "Noted.", "覚えたよ。"),
        ], day="2026-11-05 19:00")
        # Rare topic words sit AFTER 45 common words (past the old 40-term prefix slice!).
        query = " ".join(common) + " cobalt telescope birthday lantern"
        hits = cross_tab.search(query)
        self.assertTrue(hits)
        self.assertIn("cobalt telescope", hits[0]["user"])
        # Scene rendering also uses the kept rarest terms (not raw first-40 query_terms).
        reply = cross_tab.prepare_search(query, self.current, answering_id=99999)
        block = reply.block((), (), direct=True)
        self.assertIsNotNone(block)
        self.assertIn("cobalt telescope", block["content"])
        self.assertEqual(reply.last_diag["outcome"], "hit")
        self.assertLessEqual(reply.last_diag["terms_kept"], cross_tab.SEARCH_MAX_TERMS)
        self.assertGreater(reply.last_diag["terms_scanned"], cross_tab.SEARCH_MAX_TERMS)

    def test_ja_and_zh_long_messages_find_rare_bigrams_past_position_40(self):
        ja_common = "今日は天気がとても良くて散歩しながらコーヒーを飲んで映画を見て音楽を聴いてゆっくり過ごしたよ"
        zh_common = "今天天气真的特别好我们散步喝咖啡看电影听音乐聊了很多日常琐事还去超市买菜做饭觉得非常开心愉快"
        lines = []
        for i in range(25):
            lines += [("user", f"{ja_common} {zh_common} {i}"),
                      ("assistant", f"{ja_common} {zh_common} {i}")]
        self._tab("Daily", lines, day="2026-11-01 10:00")
        self._tab("Special", [
            ("user", "誕生日の紫陽花マグカップは十月九日だよ"),
            ("assistant", "覚えておくよ", "覚えておくよ"),
            ("user", "生日的琥珀灯笼挂在阳台"),
            ("assistant", "记住了", "覚えてる"),
        ], day="2026-11-05 12:00")
        ja_hits = cross_tab.search(ja_common + " 誕生日の紫陽花マグカップ")
        self.assertTrue(ja_hits)
        self.assertIn("紫陽花", ja_hits[0]["user"])
        zh_hits = cross_tab.search(zh_common + " 生日的琥珀灯笼")
        self.assertTrue(zh_hits)
        self.assertIn("琥珀灯笼", zh_hits[0]["user"])

    def test_vector_handoff_seeds_search_without_second_embed_and_reports_timeout(self):
        import meaning
        import recall_diag

        self._tab("MemoryTab", [("user", "Secret sapphire birthday cake"), ("assistant", "Nice.")],
                  day="2026-11-05 10:00")
        reply = cross_tab.prepare_search("When is my birthday?", self.current, answering_id=99999)
        self.assertTrue(reply.seed_vector("fp-1", [0.6, 0.8], query_text="When is my birthday?"))
        self.assertTrue(reply.vector_reused)
        self.assertIsNotNone(reply.seeded_embedded)
        # Mismatched query text is rejected safely.
        self.assertFalse(reply.seed_vector("fp-1", [0.6, 0.8], query_text="totally different text"))

        # Verify begin_query receives the seeded embedded vector (no second /embed call).
        captured = {}

        def fake_begin(text, excluded, transcript, *, prefetch=False, embedded=None):
            captured["embedded"] = embedded
            return SimpleNamespace(hits=lambda _m: {}, embedded=embedded, status="timeout")

        with patch.object(vectors, "begin_query", side_effect=fake_begin):
            self.assertIsNone(reply.block((), (), direct=False))
        self.assertEqual(captured["embedded"], reply.seeded_embedded)
        self.assertEqual(reply.last_diag["outcome"], "timeout")
        self.assertTrue(reply.last_diag["vector_reused"])

        # Privacy check: recall_diag line must NEVER contain user or chat text.
        diag = recall_diag.ReplyRecallDiag(
            conversation_id=self.current,
            sidecar={"status": "ok", "chars": 420, "elapsed_ms": 180,
                     "sections": {"user_summary": [{"id": 1, "score": 1.0}],
                                  "user_facts": [{"id": 159, "score": 0.84}]},
                     "vector_handed_off": True},
            search=reply.last_diag,
        )
        line = recall_diag.emit(diag)
        self.assertIsNotNone(line)
        self.assertIn("sidecar=ok", line)
        self.assertIn("facts=[159:0.84]", line)
        self.assertIn("search=timeout", line)
        self.assertNotIn("birthday", line.lower())
        self.assertNotIn("sapphire", line.lower())
        # Emits ONCE per reply (retries do not print a second line).
        self.assertIsNone(recall_diag.emit(diag))

        # Verify meaning._http_embed no longer halves the wait budget.
        posted = {}

        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def read(self):
                return b'{"ok": true, "vectors": [[1.0, 0.0]], "embedding_fingerprint": "fp-1"}'

        def fake_urlopen(req, timeout=None):
            posted["body"] = json.loads(req.data.decode("utf-8"))
            posted["timeout"] = timeout
            return _Resp()

        import json
        with patch.object(meaning.urllib.request, "urlopen", side_effect=fake_urlopen):
            meaning._http_embed(["hello"], 1.2, with_fingerprint=True)
        self.assertAlmostEqual(posted["body"]["wait_seconds"], 1.2 - meaning.EMBED_WAIT_MARGIN)


if __name__ == "__main__":
    unittest.main()
