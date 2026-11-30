"""Her web triage "no" is trusted (2026-11-30): a story that only MENTIONS
searching is not forced into a search on the leftover words of the sentence.
Only a failed triage call falls back to the keyword routing."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import chat  # noqa: E402
import test_weather as W  # noqa: E402

STORY = ("Hahaha so I was asking you to help me search the weather and air quality "
         "since it was haze season 2 months ago, and you kept making up numbers!")


class TriageNoIsTrustedTests(unittest.TestCase):
    def run_turn(self, triage):
        searched = []
        msgs = [{"role": "system", "content": "p"}, {"role": "user", "content": STORY}]
        with patch.object(chat.store, "load_deep_thinking", return_value=False), \
                patch.object(chat, "_web_triage_candidate", return_value=True), \
                patch.object(chat, "_web_triage", side_effect=[triage]), \
                patch.object(chat, "_run_web_search",
                             side_effect=lambda q: searched.append(q) or "[]"):
            pack = chat._getResponsePackedWithWebSearch(
                W.FakeLLM(lambda convo: W.FakeReply(tool_calls=W.pack_call(eng="Haha!")), []),
                msgs)
        return searched, pack

    def test_triage_no_means_no_forced_search(self):
        no = {"weather": False, "place": None, "search": False, "topic": None, "check": False}
        searched, pack = self.run_turn(no)
        self.assertEqual(searched, [])
        self.assertEqual(pack.assistant_reply_ENG, "Haha!")

    def test_failed_triage_still_uses_keyword_routing(self):
        self.assertTrue(chat._deterministic_route(STORY, [{"role": "user", "content": STORY}]))
        searched, _ = self.run_turn(None)
        self.assertEqual(len(searched), 1)


if __name__ == "__main__":
    unittest.main()
