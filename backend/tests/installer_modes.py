"""Saved mode checks inherited by each platform's real installer screen tests."""
import json

# TUNABLES: each platform supplies its own simulated hardware and context.
SWITCHED_CUSTOM = "In the app you switched to your own model since - that stays"
SWITCHED_BUILTIN = "In the app you switched to her built-in model since - that stays"


class SavedModeChecks:
    expected_model_file = None

    def mode_screen(self, answers, option_b=False):
        args, kwargs = self.option_b if option_b else self.option_a
        return self.screens(answers, *args, **kwargs)

    def set_app_mode(self, mode):
        # What the app's own Settings screen saves (json.dump, indent=4)
        # without the installer knowing: the user switched the mode in-app.
        s = self.settings()
        s["mode"] = mode
        self.settings_path().write_text(json.dumps(s, indent=4, ensure_ascii=False), encoding="utf-8")

    def test_kept_a_keeps_the_apps_custom_mode(self):
        # The user switched to a cloud model in Settings after the first
        # install: keeping the remembered "A" must not switch her back.
        self.mode_screen(["A", "Y"])
        self.set_app_mode("custom")
        out = self.mode_screen(["Y"])
        self.assertIn(SWITCHED_CUSTOM, out.stdout)
        s = self.settings()
        self.assertEqual(s["mode"], "custom")
        # The model files and the other settings are still updated.
        self.assertEqual(s["model"], "12B")
        self.assertEqual(s["context"], self.expected_context)
        if self.expected_model_file:
            self.assertTrue(s["model_file"].endswith(self.expected_model_file))
        self.assertFalse(s["model_ok"])

    def test_kept_a_keeps_the_apps_builtin_mode(self):
        self.mode_screen(["A", "Y"])
        self.set_app_mode("builtin")
        out = self.mode_screen(["Y"])
        self.assertNotIn("In the app you switched", out.stdout)
        self.assertEqual(self.settings()["mode"], "builtin")

    def test_fresh_a_over_the_apps_custom_mode_sets_builtin(self):
        # A fresh choice (N, then A) sets the mode from the answer, even
        # though the app is on a cloud model now.
        self.mode_screen(["A", "Y"])
        self.set_app_mode("custom")
        out = self.mode_screen(["N", "A", "Y"])
        self.assertIn(SWITCHED_CUSTOM, out.stdout)   # step 0 still says what the app uses now
        self.assertEqual(self.settings()["mode"], "builtin")

    def test_kept_b_keeps_the_apps_builtin_mode(self):
        # Option B remembered, but the user switched back to her built-in
        # model in Settings since: keeping B keeps that too.
        self.mode_screen(["B"], option_b=True)
        self.set_app_mode("builtin")
        out = self.mode_screen(["Y"], option_b=True)
        self.assertIn(SWITCHED_BUILTIN, out.stdout)
        s = self.settings()
        self.assertEqual(s["mode"], "builtin")
        self.assertEqual(s["model"], "12B")

    def test_kept_a_without_the_settings_file_writes_builtin(self):
        # No app settings file (yet): nothing to win, the answer applies.
        self.mode_screen(["A", "Y"])
        self.settings_path().unlink()
        out = self.mode_screen(["Y"])
        self.assertNotIn("In the app you switched", out.stdout)
        s = self.settings()
        self.assertEqual(s["mode"], "builtin")
        self.assertEqual(s["model"], "12B")
