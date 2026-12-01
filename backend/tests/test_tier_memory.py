# -*- coding: utf-8 -*-
"""Tier text as memory (2026-12-01, MH).

  1. Nothing tier-specific is in the always-sent text: the voice rules
     outside the 【Tier】 sections and the default personality name no tier.
  2. Her closeness note holds her CURRENT tier in full, one line for each
     tier below it (her past with them) and - only after trust dropped -
     one line for each tier she once reached above it. Never a tier she
     has not reached.
  3. The highest-trust mark only ever rises; deleting its file resets it.
  4. The trust check allows light playfulness from Warming up.
All file work happens in a temporary folder; no live data is touched.
"""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import stats
import ja_voice

TIERS = stats.tier_names("trust")
DEFAULT = ja_voice.DEFAULT_VOICE_BLOCK.strip()
_, SECTIONS = ja_voice.split_tier_sections(DEFAULT)


def _names_in(text):
    return [n for n in TIERS if re.search(r"(?<![A-Za-z])" + re.escape(n) + r"(?![A-Za-z])", text)]


def _note(trust, peak=None):
    with mock.patch.object(ja_voice, "load_voice_block", lambda: DEFAULT), \
         mock.patch.object(ja_voice, "address_rule", lambda tier: ""):
        return ja_voice.build_closeness_context(trust, peak)["content"]


def _heading(name):
    return SECTIONS[name].split("\n")[0]


class AlwaysSentTextTests(unittest.TestCase):
    def test_all_tiers_have_a_section(self):
        self.assertEqual(list(SECTIONS), TIERS)

    def test_voice_rules_name_no_tier(self):
        common, _ = ja_voice.split_tier_sections(DEFAULT)
        self.assertEqual(_names_in(common), [])

    def test_default_personality_names_no_tier(self):
        for name in ("personality.default.txt", "personality.txt"):
            with self.subTest(file=name):
                text = (ROOT / "data" / name).read_text(encoding="utf-8")
                self.assertEqual(_names_in(text), [])

    def test_summaries_are_one_line_each(self):
        for name, section in SECTIONS.items():
            with self.subTest(tier=name):
                summary = ja_voice.tier_summary(section)
                self.assertTrue(summary.startswith(_heading(name)))
                self.assertNotIn("\n", summary)
                self.assertLess(len(summary), len(section))


class ClosenessNoteTests(unittest.TestCase):
    def test_lowest_tier_sees_only_itself(self):
        note = _note(10)
        self.assertNotIn(ja_voice.PAST_LABEL, note)
        self.assertNotIn(ja_voice.ONCE_LABEL, note)
        self.assertIn(SECTIONS["Distant"], note)
        for other in TIERS[1:]:
            self.assertNotIn(_heading(other), note)

    def test_each_tier_sees_its_past_never_its_future(self):
        for trust, tier in ((25, "Cautious"), (50, "Warming up"), (82, "Close"),
                            (96, "Devoted"), (105, "Special")):
            with self.subTest(tier=tier):
                note = _note(trust)
                cur = TIERS.index(tier)
                self.assertIn(SECTIONS[tier], note)
                for lower in TIERS[:cur]:
                    self.assertIn(ja_voice.tier_summary(SECTIONS[lower]), note)
                    self.assertNotIn(SECTIONS[lower], note)  # one line, not the section
                for higher in TIERS[cur + 1:]:
                    self.assertNotIn(_heading(higher), note)
                self.assertNotIn(ja_voice.ONCE_LABEL, note)

    def test_after_a_drop_she_remembers_being_closer(self):
        note = _note(82, peak=104)  # Close now, once Special
        self.assertIn(ja_voice.ONCE_LABEL, note)
        for once in ("Trusted", "Devoted", "Special"):
            self.assertIn(ja_voice.tier_summary(SECTIONS[once]), note)
            self.assertNotIn(SECTIONS[once], note)
        self.assertIn(SECTIONS["Close"], note)
        # The current tier's full section comes last.
        self.assertTrue(note.rstrip().endswith(SECTIONS["Close"].rstrip()))

    def test_drop_inside_one_tier_adds_nothing(self):
        self.assertNotIn(ja_voice.ONCE_LABEL, _note(86, peak=93))

    def test_peak_below_trust_is_ignored(self):
        self.assertEqual(_note(90, peak=10), _note(90))

    def test_file_without_tier_sections_still_works(self):
        with mock.patch.object(ja_voice, "load_voice_block", lambda: "VOICE RULES"), \
             mock.patch.object(ja_voice, "address_rule", lambda tier: ""):
            note = ja_voice.build_closeness_context(90, 104)["content"]
        self.assertNotIn(ja_voice.PAST_LABEL, note)
        self.assertNotIn(ja_voice.ONCE_LABEL, note)


class TrustPeakTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self._patches = [
            mock.patch.object(stats, "DATA_DIR", self.dir),
            mock.patch.object(stats, "PATH_TO_STATS", os.path.join(self.dir, "stats.db")),
            mock.patch.object(stats, "_last_good", {}),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def test_peak_only_rises(self):
        self.assertEqual(stats.record_trust_peak(40), 40)
        self.assertEqual(stats.record_trust_peak(97), 97)
        self.assertEqual(stats.record_trust_peak(60), 97)
        self.assertEqual(stats.load_stat("trust_peak"), 97)

    def test_peak_is_hidden_and_resets_when_deleted(self):
        stats.record_trust_peak(99)
        self.assertNotIn("trust_peak", [s["key"] for s in stats.all_stats()])
        os.remove(os.path.join(self.dir, "trust_peak.txt"))
        stats._last_good.clear()
        self.assertEqual(stats.record_trust_peak(30), 30)


class TrustCheckPlayfulnessTests(unittest.TestCase):
    def test_warming_up_allows_light_playfulness(self):
        import chat
        import feelings
        with mock.patch.object(chat.stats, "tier_label", lambda key, v: "X"):
            cautious = chat._check_level_note(30)
            warming = chat._check_level_note(50)
            familiar = chat._check_level_note(65)
        self.assertIn("PLAYFULNESS stays 0", cautious)
        self.assertNotIn("PLAYFULNESS stays 0", warming)
        self.assertIn("light teasing", warming)
        self.assertNotIn("light teasing", familiar)
        self.assertEqual(feelings.PLAYFUL_FROM, 40)


if __name__ == "__main__":
    unittest.main()


def _sidecar_seed_functions(seed_dir, data_dir, logs):
    """cm_sidecar's _seed_index + _read_text, loaded without starting it."""
    import ast
    import shutil
    path = ROOT.parent / "memory_sidecar" / "cm_sidecar.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name in ("_seed_index", "_read_text")]
    scope = {"os": os, "shutil": shutil, "SEED_DIR": seed_dir, "DATA_DIR": data_dir,
             "LORE_VERSION_FILE": "lore_version.txt", "log": logs.append}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(path), "exec"), scope)
    return scope["_seed_index"]


class LoreVersionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.seed = os.path.join(self._tmp.name, "seed")
        self.data = os.path.join(self._tmp.name, "data")
        for sub in ("info_index", "dialogue_index"):
            os.makedirs(os.path.join(self.seed, sub))
            self.write(os.path.join(self.seed, sub, "nodes.json"), "new " + sub)
        self.logs = []
        self.seed_index = _sidecar_seed_functions(self.seed, self.data, self.logs)

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, *parts):
        with open(os.path.join(self.data, *parts), encoding="utf-8") as f:
            return f.read().strip()

    def old_install(self):
        for sub in ("info_index", "dialogue_index"):
            self.write(os.path.join(self.data, sub, "nodes.json"), "old " + sub)
        self.write(os.path.join(self.data, "memory.db"), "learned")

    def test_new_lore_replaces_only_the_lore_index_once(self):
        self.old_install()
        self.write(os.path.join(self.seed, "lore_version.txt"), "v2")
        self.seed_index()
        self.assertEqual(self.read("info_index", "nodes.json"), "new info_index")
        self.assertEqual(self.read("dialogue_index", "nodes.json"), "old dialogue_index")
        self.assertEqual(self.read("memory.db"), "learned")
        self.assertEqual(self.read("lore_version.txt"), "v2")
        # Same version again (e.g. the library rebuilt the index): left alone.
        self.write(os.path.join(self.data, "info_index", "nodes.json"), "rebuilt")
        self.seed_index()
        self.assertEqual(self.read("info_index", "nodes.json"), "rebuilt")

    def test_no_version_mark_keeps_old_behaviour(self):
        self.old_install()
        self.seed_index()
        self.assertEqual(self.read("info_index", "nodes.json"), "old info_index")
        self.assertFalse(os.path.exists(os.path.join(self.data, "lore_version.txt")))

    def test_fresh_install_is_seeded_and_marked(self):
        self.write(os.path.join(self.seed, "lore_version.txt"), "v2")
        self.seed_index()
        self.assertEqual(self.read("info_index", "nodes.json"), "new info_index")
        self.assertEqual(self.read("lore_version.txt"), "v2")

    def test_shipped_seed_has_a_version_mark(self):
        mark = ROOT.parent / "memory_sidecar" / "seed_index" / "lore_version.txt"
        self.assertTrue(mark.read_text(encoding="utf-8").strip())
