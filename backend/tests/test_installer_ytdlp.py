"""yt-dlp (YouTube link watching) in the three installers (v3.6.0).

Pinned to the newest build that supports the app env's Python 3.10. The install
runs for a normal update AND when her tools were moved in (the main app pip
line is skipped then). A yt-dlp failure only logs a warning.
"""
import pathlib
import re
import shutil
import subprocess
import unittest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_SCRIPTS = _ROOT / "scripts"
PIN = "yt-dlp==2026.10.21"


def _text(name):
    return (_SCRIPTS / name).read_text(encoding="utf-8")


class WindowsYtDlp(unittest.TestCase):
    def setUp(self):
        self.src = _text("install_windows.ps1")

    def test_pinned_call_outside_move_guard(self):
        m = re.search(r'Invoke-PipInEnv \$EnvApp @\("install", "' + re.escape(PIN) + r'"\)', self.src)
        self.assertIsNotNone(m)
        guard = self.src.index("$installAppPackages = -not $moved.app")
        guard_end = self.src.index("$appReady = $moved.app", guard)
        # after the guarded block closes, before the smoke test; so it runs when moved too
        block = self.src[guard:guard_end]
        self.assertLess(block.index("if ($installAppPackages) {"), block.index(PIN))
        self.assertTrue(block.split(PIN)[0].count("{") == block.split(PIN)[0].count("}"))

    def test_failure_is_non_fatal(self):
        i = self.src.index(PIN)
        tail = self.src[i:i + 400]
        self.assertIn("WARNING: yt-dlp", tail)
        self.assertNotIn("throw", tail.split("$appReady")[0])

    def test_not_in_smoke_probe_or_module_list(self):
        probe = re.search(r"^\$AppSmokeProbe = .*$", self.src, re.M).group(0)
        mods = re.search(r"^\$AppModules = .*$", self.src, re.M).group(0)
        self.assertNotIn("yt_dlp", probe)
        self.assertNotIn("yt_dlp", mods)


class UnixYtDlp(unittest.TestCase):
    def test_pinned_call_runs_for_moved_toolbox(self):
        for name in ("install_linux.sh", "install_macos.sh"):
            with self.subTest(name):
                src = _text(name)
                self.assertEqual(src.count(PIN), 1)
                i = src.index(PIN)
                line = src[i - 60:i + 200]
                self.assertIn("pip_in_env amadeus install", line)
                self.assertIn("WARNING: yt-dlp", line)
                self.assertNotIn("die ", line.split("app_moved")[0])
                # not inside the `if [ "$app_moved" = 0 ]; then ... fi` block
                before = src[:i]
                last_if = before.rindex('if [ "$app_moved" = 0 ]; then')
                self.assertIn("\nfi\n", before[last_if:])
                self.assertNotIn("yt_dlp", src[src.index("app_smoke()"):src.index("app_smoke()") + 600])

    def test_bash_syntax(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash not available")
        for name in ("install_linux.sh", "install_macos.sh"):
            with self.subTest(name):
                r = subprocess.run([bash, "-n", str(_SCRIPTS / name)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)


class RequirementsYtDlp(unittest.TestCase):
    def test_pinned_in_requirements_in(self):
        txt = (_ROOT / "backend" / "requirements.in").read_text(encoding="utf-8")
        self.assertRegex(txt, r"(?m)^" + re.escape(PIN) + r"\b")


if __name__ == "__main__":
    unittest.main()
