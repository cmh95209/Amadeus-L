# -*- coding: utf-8 -*-
"""The page's language files (frontend/src/lang/<code>.json), multi-language
2026-11-19: every offered language has a file, every translation keeps the
English line's {slots}, and the message parts the page builds errors from
are complete. A missing line is only REPORTED (it shows in English - never
an error), so a new feature tested in EN/ZH/JA never fails here."""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import display_lang  # noqa: E402

LANG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "frontend", "src", "lang")
SLOT = re.compile(r"\{\w+\}")


def load(code):
    with open(os.path.join(LANG_DIR, f"{code}.json"), encoding="utf-8") as f:
        return json.load(f)


class LangFileTests(unittest.TestCase):
    def setUp(self):
        self.en = load("en")

    def test_every_language_has_a_file(self):
        for code in display_lang.LANGUAGES:
            self.assertTrue(os.path.exists(os.path.join(LANG_DIR, f"{code}.json")), code)

    def test_slots_kept(self):
        bad = []
        for code in display_lang.LANGUAGES:
            if code == "en":
                continue
            data = load(code)
            for section in ("page", "her"):
                for en, tr in (data.get(section) or {}).items():
                    if set(SLOT.findall(tr)) - set(SLOT.findall(en)):
                        bad.append(f"{code}/{section}: {en!r} -> {tr!r}")
            for key, tr in (data.get("codes") or {}).items():
                need = set(SLOT.findall(self.en["codes"].get(key, "")))
                if not need <= set(SLOT.findall(tr)):
                    bad.append(f"{code}/codes/{key}: {tr!r}")
        self.assertEqual(bad, [])

    def test_message_parts_complete(self):
        for code in display_lang.LANGUAGES:
            if code == "en":
                continue
            missing = set(self.en["codes"]) - set(load(code).get("codes") or {})
            self.assertEqual(missing, set(), code)

    def test_touch_labels_and_bubbles_are_translated(self):
        keys = (
            "Touch her lips",
            "You touched her lips gently",
            "You held your hand over her chest for {1} s",
            "You gently brushed your finger across her lips for {1} s",
            "You stroked her head for {1} s",
            "You caressed her neck for {1} s",
            "You rubbed her belly for {1} s",
            "Touch her left cheek",
            "Touch her right cheek",
            "Touch her left breast",
            "Touch her right breast",
            "Touch the left side of her waist",
            "Touch the right side of her waist",
            "Poke her left shoulder",
            "Poke her right shoulder",
            "You brushed your hand against her left breast",
            "You brushed your hand against her right breast",
            "You poked her left cheek",
            "You poked her right cheek",
            "You touched the left side of her waist",
            "You touched the right side of her waist",
            "You touched her left breast for {1} s",
            "You touched her right breast for {1} s",
            "You caressed her left cheek for {1} s",
            "You caressed her right cheek for {1} s",
            "You held her left arm for {1} s",
            "You held her right arm for {1} s",
            "You massaged her left shoulder for {1} s",
            "You massaged her right shoulder for {1} s",
            "You held the left side of her waist for {1} s",
            "You held the right side of her waist for {1} s",
        )
        for code in display_lang.LANGUAGES:
            page = load(code)["page"]
            for key in keys:
                with self.subTest(code=code, key=key):
                    value = page[key]
                    self.assertTrue(value.strip())
                    self.assertEqual(SLOT.findall(value), SLOT.findall(key))
                    if code != "en":
                        self.assertNotEqual(value, key)

    def test_report_missing_lines(self):
        # Information only: lines added since the last fill show in English.
        for code in display_lang.LANGUAGES:
            if code == "en":
                continue
            data = load(code)
            missing = len(set(self.en["page"]) - set(data.get("page") or {}))
            if missing:
                print(f"[lang] {code}: {missing} page line(s) still English "
                      "(scripts/lang_fill.py fills them)")


if __name__ == "__main__":
    unittest.main()
