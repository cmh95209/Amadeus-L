"""Offline tests for release discovery, startup choices and installer paths."""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]

import launcher_update
import runtime_paths
import update_check

RELEASE = {
    "tag_name": "v3.3.2",
    "name": "Release title",
    "html_url": "https://example.org/releases/v3.3.2",
    "body": "What's changed",
}
NOW = datetime(2026, 11, 26, tzinfo=timezone.utc)
RELEASE_FIXTURES = Path(__file__).parent / "fixtures" / "releases"


def _load_launcher():
    spec = importlib.util.spec_from_file_location("update_test_launcher", ROOT / "scripts" / "launcher.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    return launcher


class UpdateCheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT, prefix="update-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runtime = self.root / ".runtime"
        self.runtime.mkdir()
        (self.runtime / "version.txt").write_text("v3.3.1", encoding="utf-8")
        self.updates = update_check.UpdateCheck(self.runtime)
        self.release = update_check.parse_release(RELEASE)

    def test_version_precedence(self):
        newer = update_check.is_newer
        self.assertTrue(newer("v3.10.0", "v3.9.17"))
        self.assertTrue(newer("v3.3.2", "v3.3.1"))
        self.assertTrue(newer("v3.3.2", "v3.3.2-rc.10"))
        self.assertTrue(newer("v3.3.2-rc.10", "v3.3.2-rc.2"))
        self.assertFalse(newer("v3.3.2+new", "3.3.2+old"))
        self.assertFalse(newer("v3.3.2-rc.02", "v3.3.1"))
        self.assertFalse(newer("latest", "v3.3.1"))

    def test_hotfix_letter_versions(self):
        newer = update_check.is_newer
        self.assertTrue(newer("v3.5.0a", "v3.5.0"))
        self.assertTrue(newer("v3.5.0b", "v3.5.0a"))
        self.assertTrue(newer("v3.5.1", "v3.5.0z"))
        self.assertTrue(newer("v3.6.0", "v3.5.0a"))
        self.assertTrue(newer("v3.5.0a", "v3.5.0a-rc.1"))
        self.assertTrue(newer("v3.5.0", "v3.5.0-a"))
        self.assertFalse(newer("v3.5.0", "v3.5.0a"))
        self.assertFalse(newer("v3.5.0a", "v3.5.0a"))
        for bad in ("v3.5.0A", "v3.5.0ab", "v3.5.0.a", "v3.5a.0"):
            with self.subTest(tag=bad):
                self.assertIsNone(update_check.version_key(bad))
        (self.runtime / "version.txt").write_text("v3.5.0a", encoding="utf-8")
        self.assertEqual(update_check.UpdateCheck(self.runtime).app_version(), "v3.5.0a")

    def test_release_title_and_banner_selection(self):
        image = "https://example.org/fallback.png"
        asset = "https://example.org/banner.png"
        body = f"<img>\n<img alt='Release preview' src='{image}'>\n<img src='https://example.org/another.png'>"
        data = {**RELEASE, "body": body}
        assets = [{"name": "install_linux.sh", "browser_download_url": image},
                  {"name": "Amadeus-Release-Banner.png", "browser_download_url": asset}]
        parsed = update_check.parse_release({**data, "assets": assets})
        self.assertEqual(parsed["title"], RELEASE["name"])
        self.assertEqual(parsed["banner"], asset)
        self.assertEqual(self.release["intro"], RELEASE["body"])
        self.assertNotIn("body", parsed)
        self.assertEqual(update_check.parse_release(data)["banner"], image)
        self.assertIsNone(self.release["banner"])
        self.assertIsNone(update_check.parse_release({
            **RELEASE, "body": "<img src='javascript:alert(1)'>",
        })["banner"])

    def test_fetch_is_one_anonymous_get_with_source_override(self):
        fake_url = "https://example.org/repo/releases/latest"
        opener = Mock()
        opener.open.return_value = contextlib.closing(io.BytesIO(json.dumps(RELEASE).encode()))
        with patch.dict(os.environ, {update_check.SOURCE_OVERRIDE: fake_url}), \
                patch.object(update_check, "build_opener", return_value=opener):
            self.assertEqual(update_check.fetch_latest(), self.release)
        opener.open.assert_called_once()
        args, kwargs = opener.open.call_args
        request, = args
        self.assertEqual(request.full_url, fake_url)
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(dict(request.header_items()), {"User-agent": "Amadeus-update-check"})
        self.assertEqual(kwargs, {"timeout": 3})

    def test_fetch_accepts_release_json_from_a_local_file_url(self):
        fixture = self.root / "release fixture.json"
        fixture.write_text(json.dumps(RELEASE), encoding="utf-8")
        with patch.dict(os.environ, {update_check.SOURCE_OVERRIDE: fixture.as_uri()}):
            self.assertEqual(update_check.fetch_latest(), self.release)

    def test_release_links_stay_web_only(self):
        with self.assertRaises(ValueError):
            update_check.parse_release({**RELEASE, "html_url": (self.root / "release.json").as_uri()})

    def test_dev_checkout_skips_even_with_version_and_cache(self):
        with patch.object(update_check, "fetch_latest", return_value=self.release):
            self.assertTrue(self.updates.check()["unseen"])
        metadata = self.root / "worktree-metadata"
        metadata.mkdir()
        (self.root / ".git").write_text("gitdir: worktree-metadata", encoding="utf-8")
        head = metadata / "HEAD"
        head.write_text("ref: refs/heads/feature/update-check", encoding="utf-8")
        with patch.object(update_check, "fetch_latest") as fetch:
            self.assertFalse(self.updates.check()["unseen"])
            self.assertIsNone(self.updates.status()["version"])
            self.assertEqual(self.updates.status()["app_version"], "v3.3.1")
            self.assertFalse(launcher_update.check_at_start(self.runtime, Mock()))
            fetch.assert_not_called()
        head.write_text("ref: refs/heads/main", encoding="utf-8")
        self.assertTrue(self.updates.status()["unseen"])
        (self.runtime / "version.txt").unlink()
        with patch.object(update_check, "fetch_latest") as fetch:
            self.assertIsNone(self.updates.check()["version"])
            self.assertIsNone(self.updates.status()["app_version"])
            fetch.assert_not_called()

    def test_invalid_app_version_is_hidden(self):
        (self.runtime / "version.txt").write_text("not-a-tag", encoding="utf-8")
        status = self.updates.status()
        self.assertIsNone(status["app_version"])
        self.assertIsNone(status["version"])

    def test_old_cached_body_is_returned_only_as_an_intro(self):
        legacy = self.release.copy()
        legacy.pop("intro")
        legacy["body"] = "Release introduction.\n\n**Fixes**\nDetails for the change log."
        self.updates.path.write_text(json.dumps({"release": legacy}), encoding="utf-8")
        status = self.updates.status()
        self.assertTrue(status["unseen"])
        self.assertEqual(status["release"]["intro"], "Release introduction.")
        self.assertNotIn("body", status["release"])

    def test_snooze_survives_new_releases_and_expires_in_seven_days(self):
        self.assertFalse(self.updates.snoozed(NOW))
        self.updates.snooze(NOW)
        with patch.object(update_check, "fetch_latest", return_value=self.release):
            self.assertTrue(self.updates.check()["unseen"])
        self.assertTrue(self.updates.snoozed(NOW + timedelta(days=7, seconds=-1)))
        self.assertFalse(self.updates.snoozed(NOW + timedelta(days=7)))

    def test_seen_follows_the_version_and_survives_clients(self):
        other = update_check.UpdateCheck(self.runtime)
        with patch.object(update_check, "fetch_latest", return_value=self.release):
            self.assertTrue(self.updates.check()["unseen"])
        self.assertTrue(other.mark_seen("v3.3.1")["unseen"])
        self.assertFalse(other.mark_seen("v3.3.2")["unseen"])
        self.assertFalse(self.updates.status()["unseen"])
        with patch.object(update_check, "fetch_latest", return_value={**self.release, "tag": "v3.3.3"}):
            self.assertTrue(other.check()["unseen"])
        self.assertTrue(self.updates.mark_seen("v3.3.2")["unseen"])

    def test_disabled_startup_can_still_check_manually(self):
        self.updates.set_check_at_start(False)
        say = Mock()
        with patch.object(update_check, "fetch_latest", return_value=self.release) as fetch:
            self.assertFalse(launcher_update.check_at_start(self.runtime, say))
            fetch.assert_not_called()
            say.assert_not_called()
            self.assertTrue(self.updates.check()["unseen"])
            fetch.assert_called_once()

    def test_offline_and_noninteractive_output(self):
        say = Mock()
        with patch.object(update_check, "fetch_latest", side_effect=OSError):
            self.assertFalse(launcher_update.check_at_start(self.runtime, say))
            say.assert_called_once_with("Could not check for updates.")
        say.reset_mock()
        with patch.object(update_check, "fetch_latest", return_value=self.release), \
                patch.object(launcher_update, "_console_keys", return_value=contextlib.nullcontext()):
            self.assertFalse(launcher_update.check_at_start(self.runtime, say))
        self.assertEqual([call.args[0] for call in say.call_args_list], [
            'New version available: v3.3.2 "Release title"  (you have v3.3.1)',
            "Change log: https://example.org/releases/v3.3.2",
        ])

    def test_console_choices_and_timeout(self):
        with patch.object(update_check, "fetch_latest", return_value=self.release), \
                patch.object(launcher_update, "Thread") as browser, \
                contextlib.redirect_stdout(io.StringIO()):
            keys = Mock(side_effect=["c", "\r"])
            with patch.object(launcher_update, "_console_keys", return_value=contextlib.nullcontext(keys)):
                self.assertEqual(launcher_update.check_at_start(self.runtime, Mock()), "v3.3.2")
                browser.return_value.start.assert_called_once()
            with patch.object(launcher_update, "_console_keys", return_value=contextlib.nullcontext(lambda: "r")):
                self.assertFalse(launcher_update.check_at_start(self.runtime, Mock()))
            self.assertTrue(self.updates.snoozed())
            say = Mock()
            with patch.object(self.updates.__class__, "snoozed", return_value=False), \
                    patch.object(launcher_update, "_console_keys", return_value=contextlib.nullcontext(lambda: None)), \
                    patch.object(launcher_update, "COUNTDOWN_SECONDS", 0):
                self.assertFalse(launcher_update.check_at_start(self.runtime, say))
            self.assertTrue(say.call_args.args[0].startswith("No choice made - starting Amadeus."))


class ReleaseIntroTests(unittest.TestCase):
    def test_real_release_intros(self):
        starts = {
            "v3.3.0": "### Sign in with ChatGPT, and send her emoji, GIFs and stickers!",
            "v3.2.1": "**v3.2.1 hotfix:",
            "v3.1.1": "v3.1.1 is a hotfix release,",
        }
        for tag, first in starts.items():
            with self.subTest(tag=tag):
                body = (RELEASE_FIXTURES / f"{tag}.md").read_text(encoding="utf-8")
                expected = body[body.index(first):body.index("**Full changelog:**")]
                self.assertEqual(update_check.release_intro(body), "\n".join(
                    line.rstrip() for line in expected.strip().splitlines()
                ))

    def test_stop_lines_and_supported_markdown(self):
        body = ("<img src='banner.png'>\n\n"
                "**Please install again.**\n**Help:** [![Badge](badge.png)](https://example.org)\n\n"
                "### Intro\n\nUse **bold** and [links](https://example.org/docs).\n"
                "![Screenshot](preview_(1).png)\n<br>\n\n")
        for stop in ("# Heading", "## Heading", "---", "<details open>", "**修正：**", "**Fixes**", "**Fixes**:"):
            with self.subTest(stop=stop):
                self.assertEqual(update_check.release_intro(body + stop + "\nHidden content"),
                                 "### Intro\n\nUse **bold** and [links](https://example.org/docs).")

    def test_marker_takes_precedence_over_structural_stops(self):
        body = ("# Heading before override\n<!-- app-intro -->\n"
                "**Keep this.**\n\n## Override\n\n![Screenshot](preview.png)\n\nDetails.\n"
                "<!-- /app-intro -->\nAfter override.")
        self.assertEqual(update_check.release_intro(body), "**Keep this.**\n\n## Override\n\nDetails.")

    def test_length_cap_uses_paragraphs_then_word_boundary(self):
        with patch.object(update_check, "INTRO_MAX_CHARS", 20):
            self.assertEqual(update_check.release_intro("Opening.\n\nA longer paragraph."), "Opening.")
            self.assertEqual(update_check.release_intro("Start by installing Amadeus for everyone."),
                             "Start by installing…")
            self.assertEqual(update_check.release_intro("Open the application before continuing."),
                             "Open the…")

    def test_no_intro(self):
        for body in ("", "\n  \n", "<img src='image.png'>\n![Image](image.png)", "**Fixes**\nFix details."):
            with self.subTest(body=body):
                self.assertEqual(update_check.release_intro(body), "")


class RuntimePathTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT, prefix="runtime-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runtime = self.root / "Amadeus-Project" / ".runtime"
        self.runtime.mkdir(parents=True)
        self.launcher = _load_launcher()
        self.launcher.RUNTIME_DIR = self.runtime

    def record(self, name, path):
        (self.runtime / name).write_text(str(path), encoding="utf-8")

    def test_path_reader_handles_missing_empty_stale_and_unicode(self):
        marker = self.runtime / "voice_python.txt"
        python = self.root / "音声" / "python.exe"
        self.assertIsNone(runtime_paths.read_path(marker))
        self.record(marker.name, "")
        self.assertIsNone(runtime_paths.read_path(marker))
        self.record(marker.name, python)
        self.assertIsNone(runtime_paths.read_path(marker))
        python.parent.mkdir()
        python.touch()
        self.assertEqual(runtime_paths.read_path(marker), python)
        self.assertIsNone(runtime_paths.read_path(marker, directory=True))
        self.assertEqual(self.launcher.voice_python(""), python)

    def test_tools_fall_back_independently(self):
        tools = self.root / "custom tools"
        parts = ("node", "npm.cmd") if os.name == "nt" else ("node", "bin", "npm")
        npm = tools.joinpath(*parts)
        npm.parent.mkdir(parents=True)
        npm.touch()
        self.record("tools_dir.txt", tools)
        self.assertEqual(self.launcher.find_npm(), str(npm))
        self.assertIsNone(runtime_paths.recorded_tool("ffmpeg", "bin", runtime_dir=self.runtime,
                                                     directory=True))
        npm.unlink()
        with patch.object(self.launcher.shutil, "which", return_value="legacy-npm"):
            self.assertEqual(self.launcher.find_npm(), "legacy-npm")

    def test_memory_setup_and_start_get_recorded_cache(self):
        sidecar = self.root / "fake-sidecar"
        sidecar.mkdir()
        (sidecar / "cm_sidecar.py").touch()
        (sidecar / "requirements.txt").touch()
        python = self.root / "cm-python"
        python.touch()
        cache = self.root / "hf cache"
        cache.mkdir()
        self.record("cm_python.txt", python)
        self.record("hf_home.txt", cache)
        self.launcher.CM_DIR = sidecar
        env = {"HF_HOME": str(cache)}
        with patch.object(self.launcher, "run_tool", return_value=0) as run, \
                patch.object(self.launcher.importlib.util, "find_spec", return_value=None), \
                patch.object(self.launcher.sys, "platform", "darwin"):
            self.assertEqual(self.launcher.setup_memory(None), 0)
        prepare, pip = run.call_args_list
        self.assertEqual(prepare.args[1][:3], [str(python), "-m", "venv"])
        self.assertEqual(prepare.kwargs["extra_env"], env)
        self.assertEqual(pip.kwargs["extra_env"], env)
        with patch.object(self.launcher, "start_process") as start, \
                patch.object(self.launcher.sys, "platform", "linux"):
            self.launcher.start_memory_sidecar()
        self.assertEqual(start.call_args.args[3], {
            **env, "AMADEUS_MEMORY_CONTROL": str(self.launcher.RUNTIME_DIR),
        })
        self.record("hf_home.txt", cache / "stale")
        self.assertEqual(self.launcher.memory_env(), {})

    def test_mac_memory_service_uses_one_openmp_library(self):
        venv = self.root / "cm-venv"
        threads = ("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")

        def start():
            with patch.object(self.launcher, "start_process") as process:
                self.launcher.start_memory_sidecar()
            return process.call_args.args[3]

        with patch.object(self.launcher, "_cm_venv", return_value=venv), \
                patch.object(self.launcher, "note") as note, \
                patch.dict(os.environ, {"DYLD_LIBRARY_PATH": "/existing"}):
            for other in ("win32", "linux"):
                with patch.object(self.launcher.sys, "platform", other):
                    self.assertEqual(self.launcher.mac_openmp_env(), {})
            with patch.object(self.launcher.sys, "platform", "darwin"):
                env = start()
                self.assertNotIn("DYLD_LIBRARY_PATH", env)
                self.assertEqual({env[name] for name in threads}, {"1"})
                note.assert_called_once()
                lib = venv / "lib/python3.13/site-packages/torch/lib/libomp.dylib"
                lib.parent.mkdir(parents=True)
                lib.touch()
                # Links need extra rights on Windows. Only the call matters here.
                with patch.object(Path, "symlink_to") as link:
                    first, second = start(), start()
                self.addCleanup(self.launcher._cm_omp_folder.cleanup)
                link.assert_called_once_with(lib.resolve())
        self.assertEqual(first, second)
        self.assertEqual({first[name] for name in threads}, {"4"})
        self.assertEqual(first["DYLD_LIBRARY_PATH"],
                         os.pathsep.join([self.launcher._cm_omp_folder.name, "/existing"]))

    def test_settings_handoff_cleans_up_before_exit_75(self):
        order = Mock()
        order.run.return_value = True
        with patch.object(sys, "argv", ["launcher.py"]), \
                patch.object(self.launcher, "open_launcher_log"), \
                patch.object(self.launcher, "install_close_handler"), \
                patch.object(self.launcher, "run", order.run), \
                patch.object(self.launcher, "cleanup", order.cleanup), \
                patch.object(launcher_update, "check_at_start", return_value=None):
            self.assertEqual(self.launcher.main(), 75)
        self.assertEqual([call[0] for call in order.mock_calls], ["run", "cleanup"])

    def test_download_sets_handoff_markers_and_consumes_settings_resume(self):
        args = self.runtime / "pending_update_args.txt"
        args.write_text("old-test-branch\told-source", encoding="utf-8")
        with patch.dict(os.environ), \
                patch.object(launcher_update, "urlopen", return_value=io.BytesIO(b"installer")) as download:
            os.environ.pop(launcher_update.UPDATE_SOURCE, None)
            os.environ.pop(launcher_update.UPDATE_BRANCH, None)
            self.assertTrue(launcher_update.stage_update(
                self.runtime, "v3.3.2", from_settings=True, say=Mock()))
        name = launcher_update.installer_name()
        self.assertEqual(download.call_args.args[0], f"{launcher_update.INSTALLER_BASE}/{name}")
        self.assertEqual((self.root / "downloads" / "updater" / name).read_bytes(), b"installer")
        self.assertEqual((self.runtime / "pending_update.txt").read_text().strip(), "v3.3.2")
        self.assertFalse(args.exists())
        self.assertTrue(launcher_update.take_update_resume(self.runtime))
        self.assertFalse(launcher_update.take_update_resume(self.runtime))

    def test_local_source_stages_installer_and_default_branch(self):
        source = self.root / "local checkout"
        (source / "scripts").mkdir(parents=True)
        (source / ".git").write_text("gitdir: worktree metadata", encoding="utf-8")
        name = launcher_update.installer_name()
        (source / "scripts" / name).write_bytes(b"local installer")
        with patch.dict(os.environ, {launcher_update.UPDATE_SOURCE: str(source)}), \
                patch.object(launcher_update, "urlopen") as download:
            os.environ.pop(launcher_update.UPDATE_BRANCH, None)
            self.assertTrue(launcher_update.stage_update(
                self.runtime, "v3.3.2", from_settings=False, say=Mock()))
        download.assert_not_called()
        self.assertEqual((self.root / "downloads" / "updater" / name).read_bytes(), b"local installer")
        self.assertEqual((self.runtime / "pending_update_args.txt").read_text(encoding="utf-8"),
                         f"main\t{source}")
        self.assertEqual((self.runtime / update_check.UPDATE_RESUME_NAME).read_text(), "console")

    def test_branch_without_source_keeps_the_installer_download(self):
        with patch.dict(os.environ, {launcher_update.UPDATE_BRANCH: "release/test"}), \
                patch.object(launcher_update, "urlopen", return_value=io.BytesIO(b"installer")) as download:
            os.environ.pop(launcher_update.UPDATE_SOURCE, None)
            self.assertTrue(launcher_update.stage_update(
                self.runtime, "v3.3.2", from_settings=True, say=Mock()))
        name = launcher_update.installer_name()
        self.assertEqual(download.call_args.args[0], f"{launcher_update.INSTALLER_BASE}/{name}")
        self.assertEqual((self.runtime / "pending_update_args.txt").read_text(encoding="utf-8"),
                         "release/test\t")

    def test_failed_download_leaves_no_handoff(self):
        with patch.dict(os.environ, {launcher_update.UPDATE_SOURCE: "", launcher_update.UPDATE_BRANCH: ""}), \
                patch.object(launcher_update, "urlopen", side_effect=OSError):
            self.assertFalse(launcher_update.stage_update(
                self.runtime, "v3.3.2", from_settings=False, say=Mock()))
        self.assertFalse((self.runtime / "pending_update.txt").exists())
        self.assertFalse((self.runtime / "pending_update_args.txt").exists())
        self.assertFalse((self.runtime / update_check.UPDATE_RESUME_NAME).exists())

    def test_local_paths_win_over_existing_records(self):
        local = self.root / "runtime"
        executable = "python.exe" if os.name == "nt" else "bin/python"
        voice = local / "envs" / "GPTSoVits-profile" / executable
        base = local / "envs" / "amadeus-cm-profile" / executable
        venv = local / "envs" / "amadeus-cm-profile-venv"
        cache = local / "cache" / "huggingface"
        fallback = self.root / "old"
        fallback.mkdir()
        old_python = fallback / "python"
        old_python.touch()
        self.launcher.ENV_SUFFIX_FILE = self.runtime / "env_suffix.txt"
        self.launcher.ENV_SUFFIX_FILE.write_text("-profile", encoding="utf-8")
        self.record("voice_python.txt", old_python)
        self.record("cm_python.txt", old_python)
        self.record("hf_home.txt", fallback)
        self.record("cm_venv.txt", fallback)
        for interpreter in (voice, base):
            interpreter.parent.mkdir(parents=True)
            interpreter.touch()
        venv.mkdir()
        cache.mkdir(parents=True)
        self.assertEqual(self.launcher.voice_python(""), voice)
        self.assertEqual(self.launcher._cm_base_python(), base)
        self.assertEqual(self.launcher._cm_venv(), venv)
        self.assertEqual(self.launcher.memory_env(), {"HF_HOME": str(cache)})

    def test_moved_install_rebases_the_memory_venv(self):
        envs = self.root / "runtime" / "envs"
        venv = envs / "amadeus-cm-venv"
        executable = "python.exe" if os.name == "nt" else "bin/python"
        base = envs / "amadeus-cm" / executable
        base.parent.mkdir(parents=True)
        base.touch()
        venv.mkdir()
        old_home = self.root / "old" / base.parent.relative_to(self.root)
        cfg = venv / "pyvenv.cfg"
        cfg.write_text(f"home = {old_home}\nversion = 3.13.5\n", encoding="utf-8")
        self.assertTrue(self.launcher._rebase_cm_venv(venv))
        self.assertEqual(cfg.read_text(encoding="utf-8"), f"home = {base.parent}\nversion = 3.13.5\n")

    def test_linux_installs_cpu_torch_before_requirements_in_uv_and_pip(self):
        for uv in (None, object()):
            with self.subTest(uv=uv), patch.object(self.launcher.sys, "platform", "linux"), \
                    patch.object(self.launcher.importlib.util, "find_spec", return_value=uv), \
                    patch.object(self.launcher, "run_tool", return_value=0) as run:
                self.assertTrue(self.launcher._pip_install_sidecar())
            torch, requirements = (call.args[1] for call in run.call_args_list)
            self.assertEqual(torch[-3:], ["--index-url", self.launcher.CM_CPU_INDEX, "torch==2.14.1"])
            self.assertEqual(requirements[-2], "-r")
            self.assertNotIn("--index-url", requirements)


@unittest.skipUnless(importlib.util.find_spec("flask"), "requires the app's Flask environment")
class UpdateRouteTests(unittest.TestCase):
    def test_settings_routes_share_cached_state_and_use_origin_guard(self):
        from flask import Flask
        import origin_guard
        import update_routes

        app = Flask(__name__)
        origin_guard.install(app)
        app.register_blueprint(update_routes.routes)
        client = app.test_client()
        with tempfile.TemporaryDirectory(dir=ROOT, prefix="update-route-test-") as folder:
            runtime = Path(folder) / ".runtime"
            runtime.mkdir()
            (runtime / "version.txt").write_text("v3.3.1", encoding="utf-8")
            with patch.object(update_routes, "updates", update_check.UpdateCheck(runtime)), \
                    patch.object(update_check, "fetch_latest", return_value=update_check.parse_release(RELEASE)) as fetch, \
                    patch.dict(os.environ, {"AMADEUS_LAUNCHER_DIR": str(runtime),
                                            "AMADEUS_LAUNCHER_SHUTDOWN": "1",
                                            "AMADEUS_LAUNCHER_UPDATE": "1"}):
                url = "/system/update"
                self.assertIsNone(client.get(url).json["release"])
                self.assertEqual(client.post(url + "/start").status_code, 409)
                fetch.assert_not_called()
                self.assertTrue(client.post(url + "/check").json["unseen"])
                self.assertTrue(client.get(url).json["unseen"])
                self.assertFalse(client.post(url + "/seen", json={"tag": "v3.3.2"}).json["unseen"])
                self.assertFalse(client.post(url + "/preferences", json={"check_at_start": False}).json["check_at_start"])
                self.assertEqual(client.post(url + "/start", headers={"Origin": "https://example.org"}).status_code, 403)
                self.assertFalse((runtime / update_check.REQUEST_NAME).exists())
                started = client.post(url + "/start").json
                self.assertTrue(started["ok"])
                self.assertEqual(client.get(url).json["update_session"], started["update_session"])
                self.assertTrue((runtime / update_check.REQUEST_NAME).is_file())
                fetch.assert_called_once()
