# -*- coding: utf-8 -*-
"""Settings -> Preferences -> File recall check: the /decisionModel routes
(api.py over decision_server.py). No real decision model: the setting file
lives in a temp folder, the auto rule is fixed and the background switch is
a stand-in that only records the choice."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import api  # noqa: E402
import decision_server  # noqa: E402

FIELDS = {"state", "device", "note", "choice", "recommended", "installed"}


class DecisionRouteTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.applied = []
        self._patches = [
            patch.object(decision_server, "setting_path",
                         lambda: os.path.join(self._dir.name, "decision_device.txt")),
            patch.object(decision_server, "_recommended", "processor"),
            patch.object(decision_server, "apply", self.applied.append),
            patch.object(decision_server, "installed", lambda: True),
            patch.dict(decision_server._state, {
                "state": "failed", "device": "card", "note": "couldn't start: it did not load in 180 s",
                "since": 1.0, "log": "SECRET-LOG-LINE C:\\Users\\someone\\decision.log", "port": 8092}),
        ]
        for p in self._patches:
            p.start()
        self.client = api.application.test_client()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self._dir.cleanup()

    def test_status_shape(self):
        r = self.client.get("/decisionModel")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(set(data), FIELDS)
        self.assertEqual(data["state"], "failed")
        self.assertEqual(data["device"], "card")
        self.assertEqual(data["choice"], "auto")          # nothing saved yet
        self.assertEqual(data["recommended"], "processor")
        self.assertIs(data["installed"], True)

    def test_not_installed(self):
        with patch.object(decision_server, "installed", lambda: False), \
                patch.dict(decision_server._state, {"state": "off"}):
            data = self.client.get("/decisionModel").get_json()
        self.assertEqual(data["state"], "not_installed")
        self.assertIs(data["installed"], False)

    def test_valid_choice_saved_and_applied(self):
        for choice in ("card", "processor", "off", "auto"):
            r = self.client.post("/decisionModel", json={"choice": choice})
            self.assertEqual(r.status_code, 200, choice)
            data = r.get_json()
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["choice"], choice)
            self.assertEqual(decision_server.load_choice(), choice)
            self.assertEqual(set(data) - {"status"}, FIELDS)
        self.assertEqual(self.applied, ["card", "processor", "off", "auto"])

    def test_invalid_choice_rejected(self):
        self.client.post("/decisionModel", json={"choice": "card"})
        for body in ({"choice": "gpu"}, {"choice": ""}, {"choice": None}, {"choice": ["card"]},
                     {"choice": 1}, {}, None):
            r = self.client.post("/decisionModel", json=body)
            self.assertEqual(r.status_code, 400, body)
            self.assertIn("message", r.get_json())
        self.assertEqual(decision_server.load_choice(), "card")
        self.assertEqual(self.applied, ["card"])

    def test_no_log_or_port_leaks(self):
        for r in (self.client.get("/decisionModel"),
                  self.client.post("/decisionModel", json={"choice": "processor"})):
            text = r.get_data(as_text=True)
            self.assertNotIn("SECRET-LOG-LINE", text)
            self.assertNotIn("decision.log", text)
            self.assertNotIn("8092", text)
            self.assertNotIn("log", r.get_json())
            self.assertNotIn("port", r.get_json())


if __name__ == "__main__":
    unittest.main()
