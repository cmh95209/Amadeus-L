"""app_python.txt is saved in the Windows console code page; her start-up repair and the cleanup must read it so.

A user name with accents or Japanese letters (e.g. C:\\Users\\Müller on code page 850, C:\\Users\\太郎 on 932) used
to make runtime_repair.py fail with a decoding error, and start_windows.bat then never started her.
"""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


repair = load("amadeus_runtime_repair_encoding", "runtime_repair.py")
cleanup = load("amadeus_installer_cleanup_encoding", "installer_cleanup.py")

CASES = (("cp850", "Müller"), ("cp932", "太郎"), ("cp866", "Иван"))


@unittest.skipUnless(os.name == "nt", "Windows-only record format")
class ConsoleCodePageRecordTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def make_install(self, user, encoding):
        install = self.root / user / "Amadeus"
        project = install / "Amadeus-Project"
        python = install / "runtime" / "envs" / "amadeus" / "python.exe"
        python.parent.mkdir(parents=True)
        python.write_bytes(b"")
        (project / ".runtime").mkdir(parents=True)
        (project / ".runtime" / "app_python.txt").write_bytes(str(python).encode(encoding))
        return install, project, python

    def test_launch_repair_reads_a_console_code_page_record(self):
        for encoding, user in CASES:
            with self.subTest(encoding=encoding), patch.object(repair, "console_encoding", return_value=encoding):
                install, project, _ = self.make_install(user, encoding)
                self.assertEqual(repair.previous_root(project, install), install)
                self.assertFalse(repair.repair_install(project))      # nothing moved: no error, no repair
                self.assertEqual((project / ".runtime" / "install_root.txt").read_bytes(),
                                 os.fsencode(install) + b"\n")

    def test_moved_folder_rewrites_app_python_in_the_console_code_page(self):
        for encoding, user in CASES:
            with self.subTest(encoding=encoding), patch.object(repair, "console_encoding", return_value=encoding):
                install, project, python = self.make_install(user, encoding)
                moved = self.root / user / "Moved"
                install.rename(moved)
                project = moved / "Amadeus-Project"
                self.assertTrue(repair.repair_install(project))
                record = (project / ".runtime" / "app_python.txt").read_bytes()
                self.assertEqual(record.decode(encoding).strip(),
                                 str(moved / python.relative_to(install)))

    def test_an_older_utf8_record_is_still_read(self):
        with patch.object(repair, "console_encoding", return_value="cp850"):
            install, project, python = self.make_install("Müller", "utf-8")
            self.assertEqual(repair.previous_root(project, install), install)

    def test_main_returns_success_for_a_non_ascii_user(self):
        with patch.object(repair, "console_encoding", return_value="cp850"):
            _, project, _ = self.make_install("Müller", "cp850")
            with patch.object(sys, "argv", ["runtime_repair.py", "launch", str(project)]):
                self.assertEqual(repair.main(), 0)

    def test_cleanup_reads_the_same_record(self):
        for encoding, user in CASES:
            with self.subTest(encoding=encoding), patch.object(cleanup, "console_encoding", return_value=encoding):
                _, project, python = self.make_install(user, encoding)
                self.assertEqual(cleanup.runtime_record_path(project / ".runtime" / "app_python.txt"), python)

    def test_console_encoding_names_a_real_codec(self):
        "".encode(repair.console_encoding())
        "".encode(cleanup.console_encoding())


if __name__ == "__main__":
    unittest.main()
