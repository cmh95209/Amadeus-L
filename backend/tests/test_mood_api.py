"""Settings -> Personality & mood: /mood and /concerns (2026-10-30)."""
import os
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ceremony import _FreshAppTests  # noqa: E402 - shared harness


class MoodApiTests(_FreshAppTests):
    def test_calm_and_empty(self):
        data = self.client.get("/mood").get_json()
        self.assertEqual((data["feelings"], data["concerns"]), ([], []))
        self.assertEqual(data["levels"], dict(mood=0, irritation=0, worry=0, playfulness=0))

    def test_levels_use_the_same_clamped_and_decayed_snapshot(self):
        Path("data").mkdir(exist_ok=True)
        path = Path("data/feelings.txt")
        path.write_text("mood = -200\nirritation = 80\nworry = 110\nplayfulness = -6\n"
                        "irritation_reason = a private reason\n", encoding="utf-8")
        past = time.time() - 2 * 3600
        os.utime(path, (past, past))
        data = self.client.get("/mood").get_json()
        levels = data["levels"]
        self.assertEqual(set(levels), {"mood", "irritation", "worry", "playfulness"})
        self.assertTrue(all(type(value) in (int, float) for value in levels.values()))
        self.assertAlmostEqual(levels["mood"], -50, places=1)
        self.assertAlmostEqual(levels["irritation"], 40, places=1)
        self.assertAlmostEqual(levels["worry"], 100 * 0.5 ** (2 / 12), places=1)
        self.assertEqual(levels["playfulness"], 0)
        self.assertIn("Quite irritated (a private reason)", data["feelings"])

    def test_feelings_worded_for_the_user(self):
        Path("data").mkdir(exist_ok=True)
        Path("data/feelings.txt").write_text(
            "irritation = 40\nirritation_reason = your last 2 greetings got no reply\n",
            encoding="utf-8")
        data = self.client.get("/mood").get_json()
        self.assertEqual(data["feelings"],
                         ["Quite irritated (her last 2 greetings got no reply)"])

    def test_concerns_listed_and_deleted(self):
        Path("data").mkdir(exist_ok=True)
        Path("data/concerns.txt").write_text(
            "[open]\n- exam | added 2026-10-29 | due 2026-11-02\n- cold\n", encoding="utf-8")
        data = self.client.get("/mood").get_json()
        self.assertEqual([c["text"] for c in data["concerns"]], ["exam", "cold"])
        self.assertEqual(data["concerns"][0]["due"], "2026-11-02")
        self.assertEqual(self.client.delete("/concerns/0").status_code, 200)
        data = self.client.get("/mood").get_json()
        self.assertEqual([c["text"] for c in data["concerns"]], ["cold"])
        self.assertEqual(self.client.delete("/concerns/5").status_code, 404)


if __name__ == "__main__":
    unittest.main()
