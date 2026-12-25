"""Exercise STEP 3's dirty-checkout repair with disposable repositories."""

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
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
    ADDED = "backend/new module.py"
    ADDED_DATA = "backend/data/new.txt"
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
            ("alias.lfs", "!true"),   # stands in on a PC without Git LFS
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
        self.put(self.ADDED, self.NEW)
        self.put(self.ADDED_DATA, self.NEW)
        self.run_git("add", "--", self.ADDED, self.ADDED_DATA)
        self.run_git("commit", "-qm", "update", "--", self.LEFTOVER, self.LFS, self.ADDED, self.ADDED_DATA)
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

    def repair(self):
        with redirect_stdout(io.StringIO()) as log:
            self.begin()
        self.assertEqual(self.check(), {})
        return log.getvalue()

    def merge(self):
        self.run_git("merge", "-q", "--ff-only", self.target)

    def recover(self):
        with redirect_stdout(io.StringIO()):
            return state.recover(self.install, os.getpid())

    def status(self):
        # No strip(): the first column can be a space.
        return subprocess.run([self.git, "-C", str(self.project), "status", "--porcelain"], check=True,
                              capture_output=True).stdout.decode("utf-8")

    def saved(self):
        """The user's versions, as {name: bytes}. At most one folder per update."""
        root = self.install / state.SET_ASIDE
        folders = list(root.iterdir()) if root.exists() else []
        self.assertLessEqual(len(folders), 1)
        return {path.relative_to(folder).as_posix(): path.read_bytes()
                for folder in folders for path in folder.rglob("*") if path.is_file()}

    def assert_blocked(self, *names):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaisesRegex(state.RepairBlocked, "unsaved local changes"):
            self.check()
        listing, hint = output.getvalue().split("Back up the listed files", 1)
        self.assertEqual(listing.splitlines()[1:], [f"  {name!r}" for name in names])
        self.assertIn("restore --source=HEAD --staged --worktree --", hint)
        self.assertIn(self.git, hint)   # the Git that ran the check, not a folder that may be gone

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

    def test_edit_is_saved_aside_and_the_update_applies(self):
        self.put(self.LEFTOVER, b"my own edit\n")
        self.put(self.SECOND, b"another edit\n")
        log = self.repair()
        self.assertIn(repr(self.LEFTOVER), log)
        self.assertIn(str(self.install / state.SET_ASIDE), log)
        self.merge()
        self.assertEqual((self.project / self.LEFTOVER).read_bytes(), self.NEW)
        self.assertEqual((self.project / self.SECOND).read_bytes(), self.OLD)
        state.commit(self.install)
        self.assertEqual(self.saved(), {self.LEFTOVER: b"my own edit\n", self.SECOND: b"another edit\n"})

    def test_failed_update_returns_every_kind_of_change(self):
        self.put(self.LEFTOVER, b"my own edit\n")
        self.put(self.LFS, b"my own voice\n")
        self.run_git("add", "--", self.LFS)
        (self.project / self.SECOND).unlink()
        self.put(self.ADDED, b"my own module\n")
        self.put("staged.py", b"my new file\n")
        self.run_git("add", "--", "staged.py")
        self.put(self.PERSONAL, b"my own setting\n")
        before = self.status()
        for merged in (False, True):
            with self.subTest(merged=merged):
                self.repair()
                self.assertEqual(set(self.saved()), {self.LEFTOVER, self.LFS, self.ADDED, "staged.py"})
                if merged:
                    self.run_git("checkout", "-q", "--", self.PERSONAL)
                    self.merge()
                self.assertTrue(self.recover())
                self.assertEqual(self.run_git("rev-parse", "HEAD"), self.head)
                self.assertEqual(self.status(), before)
                self.assertEqual((self.project / self.LEFTOVER).read_bytes(), b"my own edit\n")
                self.assertEqual((self.project / self.LFS).read_bytes(), b"my own voice\n")
                self.assertEqual((self.project / self.ADDED).read_bytes(), b"my own module\n")
                self.assertEqual((self.project / "staged.py").read_bytes(), b"my new file\n")
                self.assertEqual((self.project / self.PERSONAL).read_bytes(), b"my own setting\n")
                self.assertFalse((self.project / self.SECOND).exists())
                self.assertFalse((self.install / state.SET_ASIDE).exists())

    def test_missing_file_is_put_back_and_nothing_is_saved_aside(self):
        (self.project / self.SECOND).unlink()
        log = self.repair()
        self.assertIn("missing", log)
        self.assertEqual((self.project / self.SECOND).read_bytes(), self.OLD)
        self.assertEqual(self.saved(), {})

    def test_file_removed_again_at_once_does_not_stop_the_update(self):
        (self.project / self.SECOND).unlink()
        restore = state.restore_originals

        def antivirus(*args):
            restore(*args)
            (self.project / self.SECOND).unlink()

        with patch.object(state, "restore_originals", antivirus), redirect_stdout(io.StringIO()) as log:
            self.begin()
        self.assertIn("antivirus", log.getvalue())
        self.merge()

    def test_staged_edits_are_saved_aside(self):
        self.put(self.SECOND, b"staged edit\n")
        self.run_git("add", "--", self.SECOND)
        self.put(self.SECOND, b"newer edit\n")
        self.put("mine.py", b"my new file\n")
        self.run_git("add", "--", "mine.py")
        self.run_git("rm", "-q", "--cached", "--", self.LFS)
        self.repair()
        self.merge()
        self.assertEqual(self.saved(), {self.SECOND: b"newer edit\n", self.SECOND + ".staged": b"staged edit\n", "mine.py": b"my new file\n", self.LFS: self.OLD})

    def test_file_in_the_way_of_a_new_one_is_saved_aside(self):
        self.put(self.ADDED, b"my own module\n")
        self.repair()
        self.merge()
        self.assertEqual((self.project / self.ADDED).read_bytes(), self.NEW)
        self.assertEqual(self.saved(), {self.ADDED: b"my own module\n"})

    def test_leftover_new_file_is_not_called_an_edit(self):
        self.put(self.ADDED, self.NEW)
        self.repair()
        self.merge()
        self.assertEqual(self.saved(), {})

    def assert_in_the_way(self, name):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaisesRegex(state.RepairBlocked, "Move or rename"):
            self.check()
        self.assertIn(repr(name), output.getvalue())
        self.assertNotIn("restore --source", output.getvalue())   # that command would delete the user's file

    def test_user_data_is_never_moved_aside(self):
        self.put(self.ADDED_DATA, b"my data\n")
        self.assert_in_the_way(self.ADDED_DATA)

    def test_folder_in_the_way_blocks(self):
        self.put(self.ADDED + "/notes.txt", b"mine\n")
        self.assert_in_the_way(self.ADDED)

    def test_file_with_the_name_of_a_folder_blocks(self):
        shutil.rmtree(self.project / "backend")
        self.put("backend", b"my notes\n")
        self.assert_in_the_way("backend")
        self.assertEqual((self.project / "backend").read_bytes(), b"my notes\n")

    def test_linked_folder_blocks(self):
        outside = self.install / "outside"
        (self.project / "backend").rename(outside)
        (outside / "llm_server.txt").unlink()
        self.link_folder(self.project / "backend", outside)
        for broken in (False, True):
            with self.subTest(broken=broken):
                self.assert_in_the_way("backend")
                self.assertEqual(list(outside.iterdir()), [])
            if not broken:
                outside.rename(self.install / "unplugged")
                (self.install / "unplugged").joinpath("x").touch()
                outside = self.install / "empty"
                outside.mkdir()

    def link_folder(self, path, target):
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(path), str(target)], check=True, capture_output=True)
        else:
            path.symlink_to(target, target_is_directory=True)
        self.addCleanup(lambda: os.rmdir(path) if os.name == "nt" else path.unlink())

    def read_only(self, name):
        path = self.project / name
        path.chmod(stat.S_IREAD)
        self.addCleanup(lambda: path.exists() and path.chmod(stat.S_IREAD | stat.S_IWRITE))

    def leftovers(self):
        return [path.name for path in (self.install / "runtime").iterdir()]

    def test_read_only_files_update_and_roll_back(self):
        for finish in ("recover", "commit"):
            with self.subTest(finish=finish):
                self.put(self.ADDED, b"my module\n")
                self.put(self.SECOND, b"my edit\n")
                self.read_only(self.ADDED)
                self.read_only(self.SECOND)
                self.repair()
                if finish == "commit":
                    self.merge()
                    state.commit(self.install)
                    self.assertEqual(len(self.saved()), 2)
                else:
                    self.assertTrue(self.recover())
                    self.assertEqual(self.saved(), {})
                    for name, contents in ((self.ADDED, b"my module\n"), (self.SECOND, b"my edit\n")):
                        path = self.project / name
                        self.assertEqual(path.read_bytes(), contents)
                        self.assertFalse(path.stat().st_mode & stat.S_IWUSR)
                        path.chmod(stat.S_IREAD | stat.S_IWRITE)
                self.assertEqual(self.leftovers(), [])

    def test_undo_works_when_a_file_could_not_be_removed(self):
        self.put(self.ADDED, b"my module\n")
        self.read_only(self.ADDED)
        with patch.object(state, "remove_file", side_effect=PermissionError("in use")):
            with self.assertRaises(PermissionError):
                self.begin()
        self.assertTrue(self.recover())
        self.assertEqual((self.project / self.ADDED).read_bytes(), b"my module\n")

    def test_old_read_only_leftover_does_not_stop_the_next_update(self):
        leftover = self.install / (state.JOURNAL.as_posix() + ".finished") / "checkout-repair/start_linux.sh"
        leftover.parent.mkdir(parents=True)
        leftover.write_bytes(b"old\n")
        leftover.chmod(stat.S_IREAD)
        self.repair()
        self.merge()
        state.commit(self.install)
        self.assertEqual(self.leftovers(), [])

    def test_undo_interrupted_at_every_file_can_be_finished_later(self):
        changes = {self.LEFTOVER: b"one\n", self.SECOND: b"two\n", self.ADDED: b"three\n"}
        for name, contents in changes.items():
            self.put(name, contents)
        self.repair()
        self.merge()
        put_back = state.put_back
        for stop in range(len(changes)):
            calls = []

            def interrupted(*args):
                if len(calls) == stop:
                    raise OSError("power cut")
                calls.append(args)
                put_back(*args)

            with patch.object(state, "put_back", interrupted), self.assertRaises(OSError):
                self.recover()
            self.assertEqual(len(self.saved()), 3)   # the copies stay until every file is back
        self.assertTrue(self.recover())
        for name, contents in changes.items():
            self.assertEqual((self.project / name).read_bytes(), contents)
        self.assertEqual(self.saved(), {})

    def new_target(self, change):
        """Another update, made from the installed version by `change`."""
        self.run_git("checkout", "-q", "-b", "next")
        change()
        self.run_git("commit", "-qm", "next")
        target = self.run_git("rev-parse", "HEAD")
        self.run_git("checkout", "-q", "--detach", self.head)
        self.target = target

    def test_clean_install_when_a_folder_becomes_a_file_or_a_file_a_folder(self):
        def change():
            self.run_git("rm", "-rq", "backend", self.SECOND)
            self.put("backend", b"a file now\n")
            self.put(self.SECOND + "/part.sh", b"a folder now\n")
            self.run_git("add", "backend", self.SECOND)

        self.new_target(change)
        self.put(".git/info/exclude", b"__pycache__/\n")
        self.put("backend/__pycache__/x.pyc", b"cache")
        self.assertEqual(self.check(), {})
        self.assertEqual(self.repair(), "")
        self.merge()

    def test_clean_install_when_only_capitals_change(self):
        self.new_target(lambda: self.run_git("mv", self.SECOND, self.SECOND.upper()))
        self.assertEqual(self.check(), {})
        self.repair()
        self.merge()
        self.assertEqual(self.saved(), {})

    def test_voice_file_needs_git_lfs(self):
        (self.project / self.LFS).unlink()
        real = state.repair_git

        def without_lfs(executable, project, *options, **more):
            if options[0] == "lfs":
                raise ValueError("no git-lfs")
            return real(executable, project, *options, **more)

        with patch.object(state, "repair_git", without_lfs), self.assertRaisesRegex(state.RepairBlocked, "Git LFS"):
            self.begin()
        self.assertFalse((self.project / self.LFS).exists())

    def test_staged_file_that_was_deleted_is_saved_and_stays_deleted_after_an_undo(self):
        self.put("mine.py", b"staged only\n")
        self.run_git("add", "--", "mine.py")
        (self.project / "mine.py").unlink()
        before = self.status()
        self.assertNotIn("missing", self.repair())
        self.assertEqual(self.saved(), {"mine.py.staged": b"staged only\n"})
        self.assertTrue(self.recover())
        self.assertEqual(self.status(), before)

    def test_restore_command_never_names_a_file_the_installed_version_lacks(self):
        self.put("mine.py", b"mine\n")
        self.run_git("add", "-N", "--", "mine.py")
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(state.RepairBlocked):
            self.check()
        self.assertIn("mine.py", output.getvalue())
        self.assertNotIn("restore --source", output.getvalue())

    def test_a_failed_copy_leaves_no_folder_behind(self):
        self.put(self.SECOND, b"my edit\n")
        write = state.write_copy

        def disk_full(path, *args):
            if state.SET_ASIDE.name in path.parts:
                raise OSError("disk full")
            write(path, *args)

        with patch.object(state, "write_copy", disk_full), self.assertRaises(OSError):
            self.begin()
        self.recover()
        self.assertFalse((self.install / state.SET_ASIDE).exists())
        self.assertEqual((self.project / self.SECOND).read_bytes(), b"my edit\n")

    def test_folder_name_the_console_cannot_show(self):
        self.put(self.SECOND, b"my edit\n")
        install = self.install.rename(self.install.with_name(self.install.name + "-\u79c1"))
        self.addCleanup(shutil.rmtree, install, ignore_errors=True)
        (install / "runtime").mkdir()
        script = Path(state.__file__)
        code = ("import runpy,sys;sys.stdout.reconfigure(encoding='cp1252');sys.argv=sys.argv[1:];"
                "runpy.run_path(sys.argv[0],run_name='__main__')")
        run = subprocess.run([sys.executable, "-c", code, str(script), "begin", str(install), str(os.getpid()),
                              self.git, self.target, "repair"], capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(b"\\u79c1", run.stdout)

    def test_unfinished_merge_blocks(self):
        self.put(self.SECOND, b"my own edit\n")
        (self.project / ".git/MERGE_HEAD").write_text(self.target + "\n")
        with self.assertRaisesRegex(state.RepairBlocked, "merge or rebase"):
            self.check()

    def test_conflict_blocks_and_changes_nothing(self):
        blob = self.run_git("rev-parse", f"HEAD:{self.SECOND}")
        subprocess.run([self.git, "-C", str(self.project), "update-index", "--index-info"], check=True, capture_output=True,
                       input="".join(f"100644 {blob} {stage}\t{self.SECOND}\n" for stage in (1, 2, 3)).join(
                           (f"0 {'0' * 40}\t{self.SECOND}\n", "")).encode())
        self.put(self.LEFTOVER, b"my own edit\n")
        self.assert_blocked(self.SECOND)
        self.assertEqual((self.project / self.LEFTOVER).read_bytes(), b"my own edit\n")
        self.assertEqual(self.saved(), {})

    def test_touched_but_unchanged_file_does_not_stop_the_checkpoint(self):
        os.utime(self.project / self.SECOND, (1, 1))
        self.assertEqual(self.repair(), "")

    def test_many_edits_in_one_update(self):
        with patch.object(state, "PATHS_PER_COMMAND", 1):
            self.put(self.LEFTOVER, b"one\n")
            self.put(self.SECOND, b"two\n")
            self.repair()
        self.assertEqual(len(self.saved()), 2)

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

        with patch.object(state, "save", edit_after_backup):
            with self.assertRaisesRegex(state.RepairBlocked, self.SECOND):
                self.begin()
        self.assertFalse(state.recover(self.install, os.getpid()))
        self.assertEqual((self.project / self.LEFTOVER).read_bytes(), self.NEW)
        self.assertEqual((self.project / self.SECOND).read_bytes(), b"a new edit made during the repair\n")
        self.assertEqual(self.saved(), {})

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
