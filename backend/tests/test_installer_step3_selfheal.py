"""Exercise STEP 3's dirty-checkout repair with disposable repositories."""

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_installer_state import state


@unittest.skipUnless(shutil.which("git"), "needs Git")
class Step3SelfHealTests(unittest.TestCase):
    LEFTOVER = "start macos.command"
    SECOND = "start_linux.sh"
    LFS = "voice.bin"
    PERSONAL = "backend/llm_server.txt"
    OLD = b"#!/bin/sh\necho old\n"
    NEW = b"#!/bin/sh\necho new\n"

    @classmethod
    def setUpClass(cls):
        # Build the two revisions only once. Tests change files, branches,
        # and even Git settings, so each needs a private copy including .git.
        temporary = tempfile.TemporaryDirectory(prefix="amadeus-step3-template-")
        cls.addClassCleanup(temporary.cleanup)
        cls.git = shutil.which("git")
        seed = cls()
        seed.project = Path(temporary.name)
        seed.create_history()
        cls.template = seed.project
        cls.head, cls.target = seed.head, seed.target

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="amadeus-step3-")
        self.addCleanup(temporary.cleanup)
        self.install = Path(temporary.name).resolve()
        self.project = shutil.copytree(self.template, self.install / "Amadeus-Project")
        self.addCleanup(setattr, state, "TOOL_PATH", list(state.TOOL_PATH))

    def create_history(self):
        self.run_git("init", "-q")
        for key, value in (
            ("user.name", "test"), ("user.email", "t@example.invalid"),
            ("core.autocrlf", "false"), ("commit.gpgsign", "false"),
            ("filter.lfs.process", ""), ("filter.lfs.clean", ""),
            ("filter.lfs.smudge", ""), ("filter.lfs.required", "false"),
        ):
            self.run_git("config", key, value)
        self.put(".gitattributes", b'"start macos.command" text eol=lf\nvoice.bin filter=lfs\n')
        self.put(self.LEFTOVER, self.OLD)
        self.put(self.SECOND, self.OLD)
        self.put(self.LFS, self.OLD)
        self.put(self.PERSONAL, b"shipped setting\n")
        self.run_git("add", ".")
        self.run_git("commit", "-qm", "installed")
        self.head = self.run_git("rev-parse", "HEAD")
        self.put(self.LEFTOVER, self.NEW)
        self.put(self.LFS, self.NEW)
        self.run_git("commit", "-qm", "update", "--", self.LEFTOVER, self.LFS)
        self.target = self.run_git("rev-parse", "HEAD")
        self.run_git("checkout", "-q", "--detach", self.head)

    def run_git(self, *args):
        result = subprocess.run([self.git, "-C", str(self.project), *args], check=True, capture_output=True, timeout=180)
        return result.stdout.decode("utf-8").strip()

    def put(self, name, contents):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)

    def check(self):
        return state.check_dirty(self.git, self.project, self.head, self.target)

    def begin(self):
        state.begin(self.install, os.getpid(), self.git, self.target, repair=True)

    def assert_blocked(self, *names):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaisesRegex(state.RepairBlocked, "unsaved local changes"):
            self.check()
        listing, hint = output.getvalue().split("Back up the listed files", 1)
        self.assertEqual(listing.splitlines()[1:], [f"  {name!r}" for name in names])
        self.assertIn("restore --source=HEAD --staged --worktree --", hint)
        self.assertIn(r'"$HOME\.amadeus-tools\git\cmd\git.exe"' if os.name == "nt" else
                      '"$HOME/.amadeus-tools/git/bin/git"', hint)

    def test_target_leftover_is_restored_before_fast_forward(self):
        # Git's text filter maps the partially updated CRLF bytes to the target blob.
        leftover = self.NEW.replace(b"\n", b"\r\n")
        self.put(self.LEFTOVER, leftover)
        self.put("untracked.txt", b"keep this\n")
        self.assertEqual(list(self.check()), [self.LEFTOVER])
        log = io.StringIO()
        with redirect_stdout(log):
            self.begin()
        self.assertIn(f"Restored {self.LEFTOVER!r}", log.getvalue())
        self.assertEqual((self.project / self.LEFTOVER).read_bytes(), self.OLD)
        self.assertEqual((self.install / state.JOURNAL / "checkout-repair" / self.LEFTOVER).read_bytes(), leftover)
        self.assertEqual(self.check(), {})
        self.run_git("merge", "-q", "--ff-only", self.target)
        self.assertEqual((self.project / self.LEFTOVER).read_bytes(), self.NEW)
        self.assertEqual((self.project / "untracked.txt").read_bytes(), b"keep this\n")

    def test_crlf_only_is_restored_and_rollback_preserves_exact_bytes(self):
        original = self.OLD.replace(b"\n", b"\r\n")
        self.put(self.SECOND, original)
        self.assertEqual(list(self.check()), [self.SECOND])
        self.begin()
        self.assertEqual((self.project / self.SECOND).read_bytes(), self.OLD)
        self.assertTrue(state.recover(self.install, os.getpid()))
        self.assertEqual((self.project / self.SECOND).read_bytes(), original)

    @unittest.skipIf(os.name == "nt", "Git only tracks the executable bit on Unix")
    def test_exec_bit_only_is_restored_and_rollback_preserves_mode(self):
        self.run_git("config", "core.filemode", "true")
        path = self.project / self.SECOND
        path.chmod(0o755)
        self.assertEqual(list(self.check()), [self.SECOND])
        self.begin()
        self.assertFalse(path.stat().st_mode & stat.S_IXUSR)
        self.assertEqual(stat.S_IMODE((self.install / state.JOURNAL / "checkout-repair" / self.SECOND).stat().st_mode),
                         0o755)
        self.assertTrue(state.recover(self.install, os.getpid()))
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o755)

    def test_real_edit_is_named_and_blocks(self):
        self.put(self.SECOND, b"my own edit\n")
        self.assert_blocked(self.SECOND)

    def test_mixed_edits_name_only_the_real_edit_and_restore_nothing(self):
        self.put(self.LEFTOVER, self.NEW)
        self.put(self.SECOND, b"my own edit\n")
        self.assert_blocked(self.SECOND)
        with redirect_stdout(io.StringIO()), self.assertRaises(state.RepairBlocked):
            self.begin()
        self.assertFalse(state.recover(self.install, os.getpid()))
        self.assertEqual((self.project / self.LEFTOVER).read_bytes(), self.NEW)
        self.assertEqual((self.project / self.SECOND).read_bytes(), b"my own edit\n")

    def test_staged_target_bytes_are_unsafe(self):
        self.put(self.LEFTOVER, self.NEW)
        self.run_git("add", "--", self.LEFTOVER)
        self.assert_blocked(self.LEFTOVER)

    def test_lfs_path_is_unsafe_even_with_target_bytes(self):
        self.put(self.LFS, self.NEW)
        self.assert_blocked(self.LFS)

    def test_personal_file_is_still_allowed(self):
        self.put(self.PERSONAL, b"my own setting\n")
        self.put(self.LEFTOVER, self.NEW)
        self.assertEqual(list(self.check()), [self.LEFTOVER])
        self.begin()
        self.assertEqual((self.project / self.PERSONAL).read_bytes(), b"my own setting\n")
        self.assertEqual(self.check(), {})

    def test_file_changed_after_backup_leaves_every_file_as_it_is(self):
        self.put(self.LEFTOVER, self.NEW)
        self.put(self.SECOND, self.OLD.replace(b"\n", b"\r\n"))
        save = state.save

        def edit_after_backup(folder, journal):
            save(folder, journal)
            if journal["phase"] == "active":
                self.put(self.SECOND, b"a new edit made during the repair\n")

        with patch.object(state, "save", edit_after_backup), redirect_stdout(io.StringIO()) as log:
            with self.assertRaises(state.RepairBlocked):
                self.begin()
        self.assertIn(self.SECOND, log.getvalue())
        self.assertFalse(state.recover(self.install, os.getpid()))
        self.assertEqual((self.project / self.LEFTOVER).read_bytes(), self.NEW)
        self.assertEqual((self.project / self.SECOND).read_bytes(), b"a new edit made during the repair\n")

    def test_changed_bytes_are_rejected_even_if_still_safe(self):
        self.put(self.LEFTOVER, self.NEW)
        replacement = self.NEW.replace(b"\n", b"\r\n")
        save = state.save

        def edit_after_backup(folder, journal):
            save(folder, journal)
            if journal["phase"] == "active":
                self.put(self.LEFTOVER, replacement)

        with patch.object(state, "save", edit_after_backup):
            with self.assertRaisesRegex(state.RepairBlocked, "Files changed during repair"):
                self.begin()
        self.assertFalse(state.recover(self.install, os.getpid()))
        self.assertEqual((self.project / self.LEFTOVER).read_bytes(), replacement)
