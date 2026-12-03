# -*- coding: utf-8 -*-
"""Offline checks for the launcher's quiet window and the memory setup step.

2026-10-18: the launcher window was a wall of "[Launcher]" lines and raw pip
output on first start; it now shows a few status lines, every detail goes to
logs/launcher.log, and the installer sets her memory up (by running the
launcher's own setup code). Covers:
  1. the logs live in a visible logs/ folder, not under .runtime/;
  2. say() reaches the window and the log, note() only the log;
  3. run_tool keeps a program's output out of the window (all of it in the
     log, pip's progress lines excepted), returns its exit code, and prints
     it unchanged in passthrough mode (the installer's progress bar reads it);
  4. a program that cannot start returns 127 instead of raising;
  5. pip is asked again without its progress option only when it is too old;
  6. ensure_cm_sidecar builds from the Python the installer names;
  7. --setup-memory refuses a missing Python;
  8. both installers run the launcher's setup step with their memory Python.
"""
import contextlib
import json
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[2]
_LAUNCHER = _ROOT / "scripts" / "launcher.py"


def _load_launcher():
    spec = importlib.util.spec_from_file_location("amadeus_launcher_console", _LAUNCHER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.launcher = _load_launcher()
        self.tmp = Path(tempfile.mkdtemp(prefix="amadeus_console_"))
        self.launcher.LOG_DIR = self.tmp / "logs"
        self.launcher.LAUNCHER_LOG = self.launcher.LOG_DIR / "launcher.log"
        self.launcher.open_launcher_log()

    def tearDown(self):
        if self.launcher._launcher_log is not None:
            self.launcher._launcher_log.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _log(self):
        self.launcher._launcher_log.flush()
        return self.launcher.LAUNCHER_LOG.read_text(encoding="utf-8")

    def _child(self, code):
        return [sys.executable, "-c", code]

    def test_logs_folder_is_visible(self):
        fresh = _load_launcher()
        self.assertEqual(fresh.LOG_DIR, fresh.PROJECT_ROOT / "logs")
        self.assertNotIn(".runtime", fresh.LOG_DIR.parts)
        self.assertEqual(fresh.LAUNCHER_LOG.parent, fresh.LOG_DIR)

    def test_say_and_note(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.launcher.say("  Her voice is ready")
            self.launcher.note("Conda   : C:\\somewhere")
        self.assertIn("Her voice is ready", out.getvalue())
        self.assertNotIn("Conda", out.getvalue())
        log = self._log()
        self.assertIn("Her voice is ready", log)
        self.assertIn("Conda   : C:\\somewhere", log)

    def test_begin_end_share_one_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.launcher.begin("Her voice")
            self.launcher.end("ready (3 s)")
        self.assertEqual(out.getvalue(), "  Her voice ... ready (3 s)\n")

    def test_run_tool_keeps_output_out_of_the_window(self):
        code = ("print('Collecting numpy==2.5.3'); print('Progress 5 of 10'); "
                "print('Successfully installed numpy-2.5.3'); raise SystemExit(3)")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = self.launcher.run_tool("Setting up her memory", self._child(code))
        self.assertEqual(rc, 3)
        self.assertNotIn("Successfully installed", out.getvalue())
        log = self._log()
        self.assertIn("Collecting numpy==2.5.3", log)
        self.assertIn("Successfully installed numpy-2.5.3", log)
        self.assertNotIn("| Progress 5 of 10", log)   # progress ticks are noise
        self.assertIn("exit 3", log)
        self.assertEqual(self.launcher._last_tail[-1], "Successfully installed numpy-2.5.3")

    @staticmethod
    def _screen(text):
        """What a console window shows: '\\r' goes back to the start of the
        line and later characters overwrite earlier ones."""
        shown = []
        for raw in text.split("\n"):
            cells, pos = [], 0
            for ch in raw:
                if ch == "\r":
                    pos = 0
                    continue
                if pos < len(cells):
                    cells[pos] = ch
                else:
                    cells.append(ch)
                pos += 1
            shown.append("".join(cells).rstrip())
        return [line for line in shown if line]

    def test_ready_keeps_its_label_after_a_setup_tool(self):
        # "The web page" builds the page (run_tool) between its label and
        # its time: the progress line used to wipe the label, leaving only
        # "ready (13 s)" in the window.
        code = "print('Collecting vite'); print('Progress 1 of 2')"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.launcher.begin("The web page")
            rc = self.launcher.run_tool("Preparing the web page", self._child(code))
            self.launcher.end("ready (13 s)")
            self.launcher.say("  Done")
        self.assertEqual(rc, 0)
        self.assertEqual(self._screen(out.getvalue()),
                         ["  The web page ... ready (13 s)", "  Done"])

    def test_run_tool_passthrough_prints_everything(self):
        code = "print('Collecting faiss-cpu'); print('Progress 1 of 2')"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = self.launcher.run_tool("x", self._child(code), passthrough=True)
        self.assertEqual(rc, 0)
        self.assertEqual(out.getvalue().splitlines(), ["Collecting faiss-cpu", "Progress 1 of 2"])

    def test_run_tool_missing_program(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rc = self.launcher.run_tool("x", [str(self.tmp / "no_such_program.exe")])
        self.assertEqual(rc, 127)

    def _sidecar(self):
        sc = self.tmp / "memory_sidecar"
        sc.mkdir()
        (sc / "cm_sidecar.py").write_text("", encoding="utf-8")
        (sc / "requirements.txt").write_text("", encoding="utf-8")
        self.launcher.CM_DIR = sc
        return sc

    def test_pip_retried_only_for_an_old_pip(self):
        self._sidecar()
        for tail, expected_calls in ((["ERROR: no such option: --progress-bar"], 2),
                                     (["ERROR: Could not find a version"], 1)):
            calls = []

            def fake(label, cmd, passthrough=False, extra_env=None, _tail=tail):
                calls.append(cmd)
                self.launcher._last_tail[:] = _tail
                return 1
            # Without uv (the installer puts it in the app environment, and the
            # health check runs this test there): this is about pip.
            real_find = self.launcher.importlib.util.find_spec
            no_uv = lambda name, *a: None if name == "uv" else real_find(name, *a)
            with self.subTest(tail=tail[0]), patch.object(self.launcher, "run_tool", side_effect=fake), \
                    patch.object(self.launcher.importlib.util, "find_spec", side_effect=no_uv), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(self.launcher._pip_install_sidecar())
                self.assertEqual(len(calls), expected_calls)
                self.assertIn("raw", calls[0])
                if expected_calls == 2:
                    self.assertNotIn("--progress-bar", calls[1])

    def test_sidecar_built_from_the_installers_python(self):
        sc = self._sidecar()
        given = self.tmp / "envs" / "amadeus-cm-test" / "python.exe"
        calls = []
        with patch.object(self.launcher, "_cm_base_python") as lookup, \
                patch.object(self.launcher, "run_tool",
                             side_effect=lambda label, cmd, passthrough=False, extra_env=None:
                             calls.append((cmd, passthrough)) or 0), \
                patch.object(self.launcher, "_pip_install_sidecar", return_value=True):
            self.assertTrue(self.launcher.ensure_cm_sidecar(base_python=given, passthrough=True))
            lookup.assert_not_called()
        self.assertEqual(calls[0][0][:3], [str(given), "-m", "venv"])
        self.assertTrue(calls[0][1])
        self.assertTrue((sc / ".venv_installed").exists())

    def test_setup_memory_refuses_a_missing_python(self):
        self._sidecar()
        with patch.object(self.launcher, "ensure_cm_sidecar") as ensure, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.launcher.setup_memory(str(self.tmp / "nope.exe")), 1)
            ensure.assert_not_called()
        with patch.object(self.launcher, "ensure_cm_sidecar", return_value=True) as ensure:
            self.assertEqual(self.launcher.setup_memory(None), 0)
            ensure.assert_called_once_with(base_python=None, passthrough=True, venv=None)

    def test_memory_resolver_uses_relative_then_recorded_then_legacy_layout(self):
        project = self.tmp / "Amadeus-Project"
        runtime = project / ".runtime"
        runtime.mkdir(parents=True)
        (runtime / "env_suffix.txt").write_text("-test", encoding="utf-8")
        self.launcher.RUNTIME_DIR = runtime
        legacy = self._sidecar() / "venv"
        envs = self.tmp / "runtime" / "envs"
        (envs / "amadeus-test").mkdir(parents=True)
        local = envs / "amadeus-cm-test-venv"
        self.assertEqual(self.launcher._cm_venv(), local)
        legacy.mkdir()
        self.assertEqual(self.launcher._cm_venv(), legacy)
        recorded = self.tmp / "recorded-venv"
        recorded.mkdir()
        (runtime / "cm_venv.txt").write_text(str(recorded), encoding="utf-8")
        self.assertEqual(self.launcher._cm_venv(), recorded)
        local.mkdir()
        self.assertEqual(self.launcher._cm_venv(), local)

    def test_bundled_model_paths_follow_a_moved_install_and_keep_an_external_choice(self):
        old_models = self.tmp / "old install" / "models"
        project = self.tmp / "moved install" / "Amadeus-Project"
        models = project.parent / "models"
        server = Path("llama.cpp/b11400-linux-cpu/bin/llama-server")
        model = Path("model.gguf")
        external = self.tmp / "external" / "model.gguf"
        for path in (models / server, models / model, external):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        settings = self.tmp / "test_model_config.json"
        settings.write_text(json.dumps({
            "mode": "builtin", "server_ok": True, "llama_release": "b11400",
            "server_exe": str(old_models / server), "model_file": str(old_models / model),
            "selected_file": str(external),
        }), encoding="utf-8")
        with patch.object(self.launcher, "PROJECT_ROOT", project), patch.object(self.launcher, "BUILTIN_CONFIG", settings):
            config = self.launcher.load_builtin_config()
        self.assertEqual(config["server_exe"], str(models / server))
        self.assertEqual(config["model_file"], str(models / model))
        self.assertEqual(config["selected_file"], str(external))
        self.assertEqual(self.launcher.builtin_files_ready(config), (True, ""))


class ShutdownTests(unittest.TestCase):
    """Closing the launcher window shuts everything down (2026-10-19: her
    built-in model kept running after the window's X)."""

    def setUp(self):
        self.launcher = _load_launcher()
        self.tmp = Path(tempfile.mkdtemp(prefix="amadeus_shutdown_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.launcher.LOG_DIR = self.tmp / "logs"
        self.launcher.LAUNCHER_LOG = self.launcher.LOG_DIR / "launcher.log"

    def test_window_close_runs_cleanup_once(self):
        with patch.object(self.launcher, "terminate_process_tree") as stop, \
                contextlib.redirect_stdout(io.StringIO()):
            self.launcher.processes.append(object())
            for event in (2, 5, 6):   # window closed, sign-out, shutdown
                self.assertEqual(self.launcher._on_console_event(event), 1)
            self.launcher.cleanup()   # the normal exit path afterwards
        stop.assert_called_once()     # ran exactly once

    def test_ctrl_c_is_left_to_python(self):
        with patch.object(self.launcher, "cleanup") as cleanup:
            self.assertEqual(self.launcher._on_console_event(0), 0)
            self.assertEqual(self.launcher._on_console_event(1), 0)
        cleanup.assert_not_called()

    def test_builtin_port_freed_only_in_builtin_mode(self):
        with patch.object(self.launcher, "clear_port") as clear, \
                contextlib.redirect_stdout(io.StringIO()):
            self.launcher.cleanup()
            clear.assert_not_called()          # custom mode: 8091 may be the user's own
            self.launcher._cleaned_up = False
            self.launcher._builtin_this_run = True
            self.launcher.cleanup()
            clear.assert_called_once_with("built-in model", 8091)

    @unittest.skipUnless(os.name == "nt", "Windows job objects")
    def test_started_parts_join_the_kill_on_close_job(self):
        import ctypes
        from ctypes import wintypes
        proc = self.launcher.start_process(
            "sleeper", [sys.executable, "-c", "import time; time.sleep(30)"], self.tmp)
        self.addCleanup(self.launcher.cleanup)
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.IsProcessInJob.argtypes = (wintypes.HANDLE, wintypes.HANDLE,
                                            ctypes.POINTER(wintypes.BOOL))
        inside = wintypes.BOOL()
        self.assertTrue(kernel32.IsProcessInJob(int(proc._handle), self.launcher._job_handle,
                                                ctypes.byref(inside)))
        self.assertTrue(inside.value)


class ModelEventTests(unittest.TestCase):
    """The launcher window says when her built-in model loads, unloads or
    stops (2026-10-19)."""

    def setUp(self):
        self.launcher = _load_launcher()

    def state(self, state, mode="builtin", file="gemma-4-12B-it-qat-UD-Q4_K_XL.gguf", error=""):
        return {"mode": mode, "state": state, "file": file, "error": error}

    def test_first_look(self):
        say = self.launcher.describe_model_change
        self.assertIsNone(say(None, self.state("loading")))      # start-up already said so
        self.assertIsNone(say(None, self.state("unloaded")))     # started without it / custom
        self.assertIn("loaded (gemma-4-12B", say(None, self.state("loaded")))
        self.assertIn("could not load", say(None, self.state("failed", error="out of memory\nmore")))

    def test_changes(self):
        say = self.launcher.describe_model_change
        loading, loaded = self.state("loading"), self.state("loaded")
        self.assertEqual(say(loading, loaded),
                         "  Her built-in model: loaded (gemma-4-12B-it-qat-UD-Q4_K_XL.gguf) - ready to talk.")
        self.assertIsNone(say(loaded, loaded))                   # no change, no line
        self.assertIn("unloaded - its graphics memory is free", say(loaded, self.state("unloaded")))
        self.assertIn("stopped - she now uses your own model",
                      say(loaded, self.state("unloaded", mode="custom")))
        self.assertIn("loading my-own.gguf",
                      say(self.state("unloaded"), self.state("loading", file="my-own.gguf")))
        self.assertIn("ready to talk", say(loaded, self.state("loaded", file="my-own.gguf")))   # switched
        failed = say(loading, self.state("failed", error="port 8091 is used by another program\nx"))
        self.assertEqual(failed, "  WARNING: her built-in model could not load "
                                 "(gemma-4-12B-it-qat-UD-Q4_K_XL.gguf): port 8091 is used by another program")

    def test_status_read_from_the_backend(self):
        # A full path in this computer's own style (the backend sends one).
        model = os.path.join(os.path.abspath(os.sep), "m", "a.gguf")
        body = json.dumps({"available": True, "mode": "builtin",
                           "server": {"state": "loaded", "file": model, "error": ""}})

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        import urllib.request
        with patch.object(urllib.request, "urlopen", return_value=Reply(body.encode())):
            self.assertEqual(self.launcher.builtin_model_status(),
                             {"mode": "builtin", "state": "loaded", "file": "a.gguf", "error": ""})
        with patch.object(urllib.request, "urlopen", side_effect=OSError("refused")):
            self.assertIsNone(self.launcher.builtin_model_status())
        no_model = json.dumps({"available": False}).encode()
        with patch.object(urllib.request, "urlopen", return_value=Reply(no_model)):
            self.assertIsNone(self.launcher.builtin_model_status())


class AppWindowTests(unittest.TestCase):
    """Her own app window (2026-10-18): a Chromium browser with --app and its
    own profile, so the autoplay flag applies even with Chrome already open."""

    def setUp(self):
        self.launcher = _load_launcher()
        self.tmp = Path(tempfile.mkdtemp(prefix="amadeus_appwin_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.launcher.APP_PROFILE_DIR = self.tmp / "app-window"
        self.launcher.open_launcher_log = lambda: None

    def test_flags(self):
        args = self.launcher.app_window_args("http://127.0.0.1:5173/")
        self.assertIn("--app=http://127.0.0.1:5173/", args)
        self.assertIn(f"--user-data-dir={self.tmp / 'app-window'}", args)
        self.assertIn("--autoplay-policy=no-user-gesture-required", args)
        self.assertTrue((self.tmp / "app-window").is_dir())
        self.assertIn(".runtime", _load_launcher().APP_PROFILE_DIR.parts)

    @unittest.skipUnless(os.name == "nt", "Windows browser lookup")
    def test_windows_picks_chromium_then_edge(self):
        chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
        firefox = r"C:\Program Files\Mozilla Firefox\firefox.exe"
        for default, edge_found, expected in ((chrome, edge, chrome), (firefox, edge, edge),
                                              (firefox, None, None), (None, edge, edge)):
            with self.subTest(default=default, edge=edge_found), \
                    patch.object(self.launcher, "_windows_default_browser_exe", return_value=default), \
                    patch.object(self.launcher, "_windows_edge_exe", return_value=edge_found), \
                    patch.object(self.launcher.subprocess, "Popen") as popen:
                opened = self.launcher._open_browser_windows("http://127.0.0.1:5173/")
                self.assertEqual(opened, expected is not None)
                if expected:
                    cmd = popen.call_args[0][0]
                    self.assertEqual(cmd[0], expected)
                    self.assertIn("--app=http://127.0.0.1:5173/", cmd)
                else:
                    popen.assert_not_called()   # -> plain webbrowser.open()


class InstallerMemoryStepTests(unittest.TestCase):
    def test_windows_installer_runs_the_launchers_setup(self):
        text = (_ROOT / "scripts" / "install_windows.ps1").read_text(encoding="utf-8")
        step5 = text[text.index('Step 5 "'):text.index('Step 6 "')]
        self.assertIn('"--setup-memory"', step5)
        self.assertIn('"--cm-python", $cmPy', step5)
        self.assertIn("$cmPy = Env-Python $EnvCm", step5)
        self.assertIn('"scripts\\launcher.py"', step5)

    def test_mac_installer_runs_the_launchers_setup(self):
        def assert_memory_setup(name):
            text = (_ROOT / "scripts" / name).read_text(encoding="utf-8")
            step5 = text[text.index('step 5 "'):text.index('step 6 "')]
            setup = text[text.index("\nsetup_memory() {"):].split("\n}", 1)[0]
            self.assertIn('cm_py="$(env_python amadeus-cm)"', step5, name)
            self.assertIn("if setup_memory; then", step5, name)
            self.assertIn('"$PROJ/scripts/launcher.py" --setup-memory --cm-python "$cm_py"', setup, name)

        assert_memory_setup("install_macos.sh")
        assert_memory_setup("install_linux.sh")

    def test_start_scripts_point_to_the_visible_logs(self):
        for name in ("start_windows.bat", "start_macos.command"):
            with self.subTest(script=name):
                text = (_ROOT / name).read_text(encoding="utf-8")
                self.assertNotIn(".runtime\\logs", text)
                self.assertNotIn(".runtime/logs", text)
                self.assertIn("logs", text)


@unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "Windows PowerShell required")
def _remote_signed_runs_local_scripts() -> bool:
    """start_windows.bat runs the installer with -ExecutionPolicy RemoteSigned.
    Some shells (e.g. an agent's sandboxed shell) refuse even a local unsigned
    script under that policy; there the behaviour can't be exercised."""
    with tempfile.TemporaryDirectory(dir=_ROOT, prefix="ps-probe-") as folder:
        probe = Path(folder) / "probe.ps1"
        probe.write_text("exit 7\n", encoding="ascii")
        result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "RemoteSigned",
                                 "-File", str(probe)], capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=60)
        return result.returncode == 7


class WindowsStartUpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.name != "nt":
            raise unittest.SkipTest("start_windows.bat runs on Windows only")
        if not _remote_signed_runs_local_scripts():
            raise unittest.SkipTest("this shell blocks local scripts under RemoteSigned")

    def assert_update_arguments(self, record, branch="main", source="", trailing=""):
        code = (_ROOT / "start_windows.bat").read_text(encoding="utf-8")
        block = code.split("\n:update\n", 1)[1].split("\n:resume_after_update\n", 1)[0]
        self.assertIn('\n(\n    if exist "%PENDING_UPDATE_ARGS%" (\n', block)
        self.assertIn("    goto :resume_after_update\n)", block)
        with tempfile.TemporaryDirectory(dir=_ROOT, prefix="update-args-test-") as folder:
            root = Path(folder)
            pending = root / "pending_update.txt"
            pending_args = root / "pending_update_args.txt"
            installer = root / "stub.ps1"
            pending.write_text("v3.3.2", encoding="ascii")
            if record is not None:
                pending_args.write_bytes(record.encode("utf-8"))
            installer.write_text(r'''
param([string]$InstallDir, [string]$Branch, [string]$Source, [switch]$FromLauncher)
[IO.File]::WriteAllLines($env:TEST_CAPTURE, [string[]]@($InstallDir, $Branch, $Source, $FromLauncher.IsPresent))
exit 0
''', encoding="ascii")
            batch = root / "update.bat"
            batch.write_text("@echo off\nsetlocal EnableExtensions DisableDelayedExpansion\n" + block
                             + "\n:resume_after_update\nif defined UPDATE_FAILED exit /b 1\nexit /b 0\n",
                             encoding="ascii")
            capture = root / "arguments.txt"
            env = dict(os.environ, INSTALL_DIR=str(root) + trailing, PENDING_UPDATE=str(pending),
                       PENDING_UPDATE_ARGS=str(pending_args), UPDATE_INSTALLER=str(installer),
                       TEST_CAPTURE=str(capture))
            result = subprocess.run(["cmd.exe", "/d", "/c", str(batch)], capture_output=True, env=env,
                                    stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            self.assertEqual(capture.read_text(encoding="utf-8").splitlines(),
                             [str(root) + trailing, branch, source, "True"])
            self.assertFalse(pending.exists())
            self.assertFalse(pending_args.exists())
            self.assertFalse(installer.exists())

    def test_default_and_overridden_installer_arguments(self):
        self.assert_update_arguments(None)
        self.assert_update_arguments("release/test\t", branch="release/test")
        source = r"C:\local checkout (test)"
        self.assert_update_arguments(f"release/test\t{source}", branch="release/test", source=source)

    def test_a_drive_root_install_folder_keeps_its_quotes(self):
        # Amadeus-Project directly on a drive: INSTALL_DIR is "D:\" and must not end a quoted argument early.
        self.assert_update_arguments(None, trailing="\\")
        code = (_ROOT / "start_windows.bat").read_text(encoding="utf-8")
        self.assertIn(r'recover "%INSTALL_DIR%\."', code)
        self.assertNotIn('-InstallDir "%INSTALL_DIR%"', code)

    def test_unsafe_handoff_falls_back_to_main(self):
        self.assert_update_arguments('release/test\tC:\\local"source')
        self.assert_update_arguments("release/test\tC:\\local&source")
        self.assert_update_arguments("release/test\tC:\\local|source")
        self.assert_update_arguments("release/test\tC:\\local%source")
        self.assert_update_arguments("release/test\tC:\\local!source")
        self.assert_update_arguments("release/test\tC:\\local^source")
        self.assert_update_arguments("release/test\tC:\\local<source")
        self.assert_update_arguments("release/test\tC:\\local>source")
        self.assert_update_arguments("release/test\tC:\\local\r\nsource")
        self.assert_update_arguments("invalid&branch\tC:\\local source")


class LogRotationTests(unittest.TestCase):
    """Round 1 (D): keep backend/cm-sidecar/launcher *.prev.log; append when locked."""

    def setUp(self):
        self.launcher = _load_launcher()
        self.tmp = Path(tempfile.mkdtemp(prefix="amadeus_logrot_"))
        self.launcher.LOG_DIR = self.tmp / "logs"
        self.launcher.LAUNCHER_LOG = self.launcher.LOG_DIR / "launcher.log"

    def tearDown(self):
        if self.launcher._launcher_log is not None:
            self.launcher._launcher_log.close()
            self.launcher._launcher_log = None
        for handle in list(self.launcher.log_handles):
            try:
                handle.close()
            except Exception:
                pass
        self.launcher.log_handles.clear()
        self.launcher._log_by_name.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rotates_backend_sidecar_and_launcher_logs_to_prev(self):
        for name in ("backend", "cm-sidecar"):
            h1 = self.launcher.open_log(name)
            h1.write(f"first {name} run\n")
            h1.flush()
            h2 = self.launcher.open_log(name)
            h2.write(f"second {name} run\n")
            h2.flush()
            self.assertEqual((self.launcher.LOG_DIR / f"{name}.prev.log").read_text(encoding="utf-8"),
                             f"first {name} run\n")
            self.assertEqual((self.launcher.LOG_DIR / f"{name}.log").read_text(encoding="utf-8"),
                             f"second {name} run\n")

        self.launcher.open_launcher_log()
        self.launcher.note("first launcher run")
        self.launcher.open_launcher_log()
        self.launcher.note("second launcher run")
        self.assertIn("first launcher run",
                      (self.launcher.LOG_DIR / "launcher.prev.log").read_text(encoding="utf-8"))
        self.assertIn("second launcher run",
                      self.launcher.LAUNCHER_LOG.read_text(encoding="utf-8"))

    def test_empty_log_does_not_overwrite_existing_prev(self):
        h1 = self.launcher.open_log("backend")
        h1.write("important earlier run\n")
        h1.flush()
        h2 = self.launcher.open_log("backend")
        # Do not write anything to h2 (0-byte log), then reopen again.
        h2.flush()
        h3 = self.launcher.open_log("backend")
        h3.write("third run\n")
        h3.flush()
        self.assertEqual((self.launcher.LOG_DIR / "backend.prev.log").read_text(encoding="utf-8"),
                         "important earlier run\n")

    def test_locked_log_falls_back_to_append_instead_of_overwriting(self):
        h1 = self.launcher.open_log("backend")
        h1.write("session one\n")
        h1.flush()
        h1.close()
        self.launcher._log_by_name.pop("backend", None)

        with patch.object(Path, "replace", side_effect=PermissionError("locked by viewer")):
            h2 = self.launcher.open_log("backend")
            h2.write("session two\n")
            h2.flush()
        combined = (self.launcher.LOG_DIR / "backend.log").read_text(encoding="utf-8")
        self.assertIn("session one\n", combined)
        self.assertIn("session two\n", combined)


if __name__ == "__main__":
    unittest.main()
