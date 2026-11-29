# -*- coding: utf-8 -*-
"""Moved Linux/Mac Pythons keep working over HTTPS (v3.3.1 WSL test, 2026-11-29).

The installer moves conda Pythons into runtime/envs. Their built-in certificate path still points at
the old folder, so urllib's HTTPS failed (update check, weather, web search). runtime_paths gives
them the folder's own ssl/cert.pem (or certifi) through SSL_CERT_FILE; the launcher and the backend
set it at start, and the installers' move check makes sure one of the two exists.
"""
import os
import re
import tempfile
import unittest
from pathlib import Path

import runtime_paths

ROOT = Path(__file__).resolve().parents[2]


class CertificateFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.prefix = Path(self.tmp.name) / "runtime" / "envs" / "amadeus"
        (self.prefix / "ssl").mkdir(parents=True)
        self.own = self.prefix / "ssl" / "cert.pem"
        self.own.write_text("certs", encoding="utf-8")
        self.gone = str(Path(self.tmp.name) / "miniforge3" / "envs" / "amadeus" / "ssl" / "cert.pem")

    def tearDown(self):
        self.tmp.cleanup()

    def pick(self, environ=None, **kwargs):
        options = {"platform": "linux", "prefix": str(self.prefix), "default_cafile": self.gone}
        options.update(kwargs)
        return runtime_paths.certificate_file({} if environ is None else environ, **options)

    def test_moved_python_gets_its_own_certificate_list(self):
        self.assertEqual(self.pick(), str(self.own))
        self.assertEqual(self.pick(platform="darwin"), str(self.own))

    def test_nothing_changes_when_the_built_in_path_works(self):
        self.assertIsNone(self.pick(default_cafile=str(self.own)))

    def test_windows_is_left_alone(self):
        self.assertIsNone(self.pick(platform="win32"))

    def test_a_working_user_setting_wins(self):
        self.assertIsNone(self.pick({"SSL_CERT_FILE": str(self.own)}))

    def test_a_broken_user_setting_is_replaced(self):
        self.assertEqual(self.pick({"SSL_CERT_FILE": self.gone}), str(self.own))

    def test_certifi_is_the_fallback(self):
        self.own.unlink()
        try:
            import certifi
        except ImportError:
            self.assertIsNone(self.pick())
        else:
            self.assertEqual(self.pick(), certifi.where())

    def test_fix_sets_the_variable_for_child_processes(self):
        environ = {}
        original = runtime_paths.certificate_file
        runtime_paths.certificate_file = lambda env: str(self.own)
        try:
            self.assertEqual(runtime_paths.fix_certificates(environ), str(self.own))
        finally:
            runtime_paths.certificate_file = original
        self.assertEqual(environ, {"SSL_CERT_FILE": str(self.own)})


class WiringTests(unittest.TestCase):
    def test_launcher_fixes_certificates_before_the_update_check(self):
        text = (ROOT / "scripts" / "launcher.py").read_text(encoding="utf-8")
        main = text[text.index("def main()"):]
        self.assertLess(main.index("fix_certificates()"), main.index("check_at_start("))

    def test_backend_fixes_certificates_at_start(self):
        text = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
        self.assertLess(text.index("runtime_paths.fix_certificates()"), text.index("from api import application"))

    def test_installers_check_certificates_after_a_move(self):
        for name in ("install_linux.sh", "install_macos.sh"):
            text = (ROOT / "scripts" / name).read_text(encoding="utf-8")
            block = re.search(r"validate_part\(\) \{.*?;;", text, re.S).group(0)
            self.assertIn('python_has_certificates "$prefix/bin/python"', block, name)
            self.assertIn('os.path.join(sys.prefix, "ssl", "cert.pem")', text, name)


if __name__ == "__main__":
    unittest.main()
