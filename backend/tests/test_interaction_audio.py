"""The fixed reaction table keeps each recording paired with both wordings."""

from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from chat_interactions import INTERACTION_RESPONSES  # noqa: E402


class InteractionAudioTests(unittest.TestCase):
    def test_variants_remain_paired(self):
        self.assertEqual({key: len(rows) for key, rows in INTERACTION_RESPONSES.items()},
                         {1: 10, 2: 11, 4: 8, 5: 8, 6: 8})
        paths = set()
        for variants in INTERACTION_RESPONSES.values():
            for variant in variants:
                with self.subTest(audio=variant["audio_url"]):
                    self.assertTrue(variant["text"].strip())
                    self.assertTrue(variant["japanese"].strip())
                    path = BACKEND / variant["audio_url"]
                    self.assertTrue(path.is_file())
                    self.assertNotIn(path, paths)
                    paths.add(path)
