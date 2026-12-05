"""Fake-PC coverage for the installers' final outside cleanup pass."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("amadeus_installer_cleanup", ROOT / "scripts/installer_cleanup.py")
cleanup = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = cleanup
SPEC.loader.exec_module(cleanup)


def history_birth(path, default):
    """A test folder counts as created when its conda history begins (a real one cannot be older)."""
    try:
        first = (path / "conda-meta/history").read_text(encoding="utf-8").split("\n", 1)[0]
    except OSError:
        return default
    match = re.fullmatch(r"==> (.+) <==", first.strip())
    return datetime.fromisoformat(match[1]) if match else default


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setattr(cleanup, "MACOS", False)
    home, install = tmp_path / "home", tmp_path / "Amadeus"
    home.mkdir()
    (install / "Amadeus-Project" / ".runtime").mkdir(parents=True)
    runtime = install / "runtime"
    runtime.mkdir()
    active_conda = runtime / "miniconda3" / "Scripts" / "conda.exe"
    active_conda.parent.mkdir(parents=True)
    active_conda.touch()
    for name in ("CONDA_ENVS_PATH", "CONDA_ENVS_DIRS", "CONDA_PKGS_DIRS", "CONDA_PREFIX", "CONDA_EXE", "CONDARC",
                 "ProgramData", "LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
                 "AMADEUS_SHARED_TOOLS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    event_time = datetime.now().replace(microsecond=0) + timedelta(seconds=30)
    monkeypatch.setattr(cleanup, "installation_time", lambda path: history_birth(path, event_time))
    monkeypatch.setattr(cleanup, "VENDOR_SETTLE_SECONDS", 0)
    # Fixture items are made "now": keep every kind installable by Amadeus unless a test sets the real end dates.
    monkeypatch.setattr(cleanup, "LAST_INSTALLED_BY_AMADEUS",
                        dict.fromkeys(cleanup.LAST_INSTALLED_BY_AMADEUS, "2099-01-01T00:00:00+00:00"))
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: [])
    monkeypatch.setattr(cleanup, "windows_nsis_effects",
                        lambda path, entry: [f"HKCU\\Uninstall\\{entry.key}"] if entry else [])
    monkeypatch.setattr(cleanup, "run_elevated_cleanup",
                        lambda args, _: cleanup.cleanup(SimpleNamespace(**{**vars(args), "machine_cleanup": True})) is None)
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    return SimpleNamespace(home=home, install=install, hf_home=runtime / "huggingface", active_conda=active_conda,
                           user_packages=None, machine_packages=None, menu=None, apply=True, own_ffmpeg_ready=True,
                           event_time=event_time, receipts_only=False)


def write_log(pc, *lines, owner=None):
    (pc.install / "install_log_legacy_fixture.txt").write_text(
        "\n".join((f"Install started at {pc.event_time}", f"Install folder: {owner or pc.install}", *lines)),
        encoding="utf-8")


def write_ffmpeg_log(pc, scope="user", version="7.1", command_scope=None):
    target = "this user" if scope == "user" else "all users"
    write_log(pc, f"Installing FFmpeg for {target} ... (can take a few minutes)",
              f">>> Installing FFmpeg (for {target}): winget.exe install -e --id Gyan.FFmpeg --scope {command_scope or scope}",
              f"| Found FFmpeg [Gyan.FFmpeg] Version {version}", "Installed FFmpeg.")


def test_install_log_reader_keeps_the_legacy_archive_and_reads_dated_history(pc):
    project = pc.install / "Amadeus-Project"
    legacy = pc.install / "install_log_legacy_fixture.txt"
    write_log(pc)
    history = project / "logs/install-history"
    history.mkdir(parents=True)
    dated = history / "install_log_2026-11-30_090312.txt"
    header = "Amadeus install (installer v3.3.1) started 11/30/2026 09:03:12"
    dated.write_text(header, encoding="utf-8")
    (history / "install_log_user_notes.txt").touch()
    (history / "install-history.txt").touch()
    assert set(cleanup.install_logs(pc.install, project)) == {legacy, dated}
    assert list(cleanup.install_logs(pc.install, project, archived_only=True)) == [legacy]
    assert cleanup.log_is_bound([header], pc.install, dated)


WINDOWS_RELEASE_LOG_VERSIONS = [
    ("v1.0", "v2"), ("v2.0", "v4.11"), ("v2.1", "v4.12"), ("v2.1.1", "v4.12.1"),
    ("v3.0.1", "v4.13"), ("v3.1.0", "v4.13.4"), ("v3.1.1", "v3.1.1"),
    ("v3.2.0", "v3.2.0"), ("v3.2.1", "v3.2.1"), ("v3.3.0", "v3.3.0"),
]


@pytest.mark.parametrize("release,installer", WINDOWS_RELEASE_LOG_VERSIONS,
                         ids=[release for release, _ in WINDOWS_RELEASE_LOG_VERSIONS])
def test_windows_released_installer_log_formats(pc, release, installer):
    prefix = pc.home / "miniconda3"
    old_dependencies = release.startswith(("v1.", "v2."))
    prefix_install = " ... (can take a few minutes)" if old_dependencies else " for this user ... (can take a few minutes)"
    lines = [f"Amadeus install (installer {installer}) started 11/29/2026 07:55:00",
             f"07:55:00   AMADEUS INSTALLER {installer}  (safe to re-run - it resumes where it stopped)"]
    if old_dependencies:
        lines += [f"07:55:10   Installing Git{prefix_install}", "07:55:40   Installed Git."]
    lines += [f"07:55:41   Installing Miniconda{prefix_install}", "07:56:30   Installed Miniconda.",
              f"07:56:31   Using conda: {prefix}\\Scripts\\conda.exe"]
    if installer != "v2":
        lines.append("07:56:40   Conda terms of service handled (required by newer conda before it will build environments unattended).")
    if old_dependencies:
        lines += [f"07:56:45   Installing Node.js{prefix_install}", "07:57:15   Installed Node.js."]
    else:
        lines += [f"07:56:45   Git ready: {pc.home / '.amadeus-tools' / 'git'}"]
    lines.append(f"07:57:16   Installing FFmpeg{prefix_install}")
    if not old_dependencies:
        lines += ['07:57:17  >>> Installing FFmpeg (for this user): "C:\\Windows\\winget.exe" install -e --id Gyan.FFmpeg --silent --scope user --accept-source-agreements --accept-package-agreements',
                  "      | Found FFmpeg [Gyan.FFmpeg] Version 9.1"]
    lines += ["07:57:45   Installed FFmpeg.", "07:58:00   Git + LFS ready."]
    if not old_dependencies:
        lines += ["08:00:00   Her memory's search model (about 1.2 GB) starts downloading in the background now.",
                  "08:00:00   background download 'memory' (python pid 1234): Qwen/Qwen3-Embedding-0.6B",
                  "08:08:00   Her memory's search model is in place."]
    filename = pc.install / "install_log.txt"
    filename.write_text("\n".join(lines), encoding="utf-8-sig")
    events = {event.kind: event for event in cleanup.archived_events(pc.install, pc.install / "Amadeus-Project", pc.home)}
    assert events["conda"].path == prefix
    assert events["conda"].notify_setting == (installer != "v2")
    ffmpeg = events["ffmpeg"]
    if old_dependencies:
        assert set(events) == {"win-git", "win-node", "win-lfs", "conda", "ffmpeg"}
        assert (ffmpeg.scope, ffmpeg.version, ffmpeg.product) == (None, None, None)
        assert events["win-lfs"].started == datetime(2026, 11, 29, 7, 57, 45)
    else:
        assert set(events) == {"conda", "ffmpeg", "embedder"}
        assert (ffmpeg.scope, ffmpeg.version, ffmpeg.product) == ("user", "9.1", "Gyan.FFmpeg")
        assert events["embedder"].path == cleanup.default_embedder(pc.home)
        assert events["embedder"].started == datetime(2026, 11, 29, 8)


@pytest.mark.parametrize("installer", ["v4.11", "v4.12", "v4.12.1", "v4.13"])
@pytest.mark.parametrize("used", ["default", "other-prefix", "failed"])
def test_older_windows_anaconda_download_requires_the_home_prefix(pc, installer, used):
    default = pc.home / "miniconda3"
    prefix = pc.home / "elsewhere" if used == "other-prefix" else default
    lines = [f"Amadeus install (installer {installer}) started 11/29/2026 07:55:00",
             "07:55:10  winget could not install Miniconda here - falling back to Anaconda's official download (the same program, just a different door).",
             "07:55:20  Downloading Miniconda from Anaconda (about 125 MB, can take a few minutes)..."]
    if used == "failed":
        lines.append("07:56:01  Miniconda download/install failed: download interrupted")
    lines += [f"07:57:00  Using conda: {prefix}\\Scripts\\conda.exe",
              "07:57:02  Conda terms of service handled (required by newer conda before it will build environments unattended)."]
    events = list(cleanup.legacy_events(lines, pc.install, pc.install / "install_log.txt", pc.home))
    assert len(events) == int(used == "default")
    if events:
        assert events[0].path == default
        assert events[0].started == datetime(2026, 11, 29, 7, 55, 20)
        assert events[0].notify_setting


@pytest.mark.parametrize("installer", ["v4.13.4", "v3.1.1", "v3.2.0", "v3.2.1", "v3.3.0"])
def test_windows_private_conda_status_can_follow_a_direct_install(pc, installer):
    prefix = pc.home / ".amadeus-tools" / "miniconda3"
    lines = [f"Amadeus install (installer {installer}) started 11/29/2026 07:55:00",
             "07:55:20   Downloading Miniconda from Anaconda (about 125 MB, can take a few minutes)...",
             f"07:55:40   Installing Miniconda into {prefix} ...",
             "07:57:00   Miniconda already present (Amadeus' own copy), conda 26.9.4.",
             f"07:57:01   Using conda: {prefix}\\Scripts\\conda.exe",
             f"07:57:30   FFmpeg ready: {pc.home / '.amadeus-tools' / 'ffmpeg'}"]
    events = list(cleanup.legacy_events(lines, pc.install, pc.install / "install_log.txt", pc.home))
    assert [(event.kind, event.path) for event in events] == [("conda", prefix)]
    assert events[0].started == datetime(2026, 11, 29, 7, 55, 40)


UNIX_RELEASE_LOG_VERSIONS = (
    ("macos", "v3.0", "v1.6"), ("macos", "v3.0.1", "v1.6"), ("macos", "v3.0.2", "v1.6"),
    ("macos", "v3.0.3", "v1.7"), ("macos", "v3.1.0", "v1.7"), ("macos", "v3.1.1", "v3.1.1"),
    ("macos", "v3.2.0", "v3.2.0"), ("macos", "v3.2.1", "v3.2.1"), ("macos", "v3.3.0", "v3.3.0"),
    ("linux", "v3.0.1", "v1.0"), ("linux", "v3.0.2", "v1.0"), ("linux", "v3.0.3", "v1.1"),
    ("linux", "v3.1.0", "v1.1"), ("linux", "v3.1.1", "v3.1.1"), ("linux", "v3.2.0", "v3.2.0"),
    ("linux", "v3.2.1", "v3.2.1"), ("linux", "v3.3.0", "v3.3.0"),
)


@pytest.mark.parametrize("platform,release,installer", UNIX_RELEASE_LOG_VERSIONS,
                         ids=[f"{platform}-{release}" for platform, release, _ in UNIX_RELEASE_LOG_VERSIONS])
def test_unix_released_installer_banners_and_archive_formats(pc, platform, release, installer):
    prefix = "/home/legacy/miniforge3"
    os_label = "MAC OS" if platform == "macos" else "LINUX"
    banner = f"AMADEUS INSTALLER for {os_label}  {installer}"
    assert cleanup.UNIX_LOG_BANNER.fullmatch(banner)[1] == installer
    lines = [f"\x1b[1m {banner}\x1b[0m", f"   - the app (into: {pc.install})",
             " STEP 0: How should Amadeus think?",
             " STEP 2: Making sure the basic tools are present"]
    if platform == "macos":
        lines += ["  Apple developer tools are not installed yet - asking macOS for them...",
                  "  Apple developer tools installed - continuing.",
                  "  Installing Git-LFS (needed so the voice models download as real files)...",
                  "  (trying your Homebrew first...)", "  Git-LFS ready."]
    lines += [f"  Miniforge installed at {prefix}.",
              "  (Conda was also added to your terminal's startup file - undo with 'conda init --reverse'.)"]
    if platform == "macos":
        lines += ["  Node.js not found - installing it with Homebrew...", "  Node.js ready (v24.21.0)."]
    lines += ["  FFmpeg for videos ready (from conda-forge, in your home folder).", "  Her memory is set up.",
              f"(Install log saved to: {pc.install / f'install_{platform}.log'})"]
    archive = pc.install / f"install_{platform}_legacy.mtime.123abc"
    event_kinds = {"conda", "brew-git-lfs", "brew-node", "clt"} if platform == "macos" else {"conda"}
    assert {event.kind for event in cleanup.legacy_events(lines, pc.install, archive, pc.home,
                                                         log_end=pc.event_time)} == event_kinds
    copied = [lines[0], f"   - the app (into: {pc.home / 'AnotherAmadeus'})", *lines[2:]]
    assert not list(cleanup.legacy_events(copied, pc.install, archive, pc.home, log_end=pc.event_time))
    if platform == "macos":
        fallback = lines.copy()
        fallback.insert(fallback.index("  Git-LFS ready."),
                        "  (this Mac does not offer 'unzip' yet - using the built-in bsdtar...)")
        assert {event.kind for event in cleanup.legacy_events(fallback, pc.install, archive, pc.home,
                                                             log_end=pc.event_time)} == event_kinds - {"brew-git-lfs"}
    archive.write_text("\n".join(lines[2:]), encoding="utf-8")  # Released scripts truncate the on-disk banner.
    timestamp = pc.event_time.timestamp()
    os.utime(archive, (timestamp, timestamp))
    events = {event.kind: event for event in cleanup.archived_events(pc.install, pc.install / "Amadeus-Project", pc.home)}
    assert set(events) == event_kinds
    assert events["conda"] == cleanup.Event("conda", Path(prefix), pc.event_time, product="Miniforge3",
                                            unix_undated=True, shell_init=True, notify_setting=True)


def test_windows_v330_sandbox_log_records_three_install_events(pc):
    log = pc.install / "install_log.txt"
    prefix = pc.home / "miniconda3"
    project = pc.install / "Amadeus-Project"
    log.write_text("\n".join((
        "Amadeus install (installer v3.3.0) started 11/29/2026 23:09:16",
        "23:09:32    Installing Miniconda for this user ... (can take a few minutes)",
        "23:10:18    Installed Miniconda.",
        rf"23:10:18    Using conda: {prefix}\Scripts\conda.exe",
        "23:10:30    Installing FFmpeg for this user ... (can take a few minutes)",
        "23:10:30  >>> Installing FFmpeg (for this user): winget.exe install -e --id Gyan.FFmpeg --silent --scope user",
        "      | Found FFmpeg [Gyan.FFmpeg] Version 9.1",
        "23:10:47    Installed FFmpeg.",
        "23:12:35    Her memory's search model (about 1.2 GB) starts downloading in the background now.",
        "23:12:35    background download 'memory' (python pid 1352): Qwen/Qwen3-Embedding-0.6B",
        "23:16:12    Her memory's search model is in place.",
        f"23:16:12    Install log also copied to: {project / 'logs' / 'install_log.txt'}",
    )), encoding="utf-8")
    assert list(cleanup.archived_events(pc.install, project, pc.home)) == [
        cleanup.Event("conda", prefix, datetime(2026, 11, 29, 23, 10, 18), datetime(2026, 11, 29, 23, 9, 32), "Miniconda3"),
        cleanup.Event("ffmpeg", None, datetime(2026, 11, 29, 23, 10, 47), datetime(2026, 11, 29, 23, 10, 30),
                      "Gyan.FFmpeg", "9.1", "user"),
        cleanup.Event("embedder", cleanup.default_embedder(pc.home), datetime(2026, 11, 29, 23, 16, 12),
                      datetime(2026, 11, 29, 23, 12, 35)),
    ]


@pytest.mark.parametrize("location", ["original", "project-log", "archive"])
@pytest.mark.parametrize("owner", ["none", "saved-here", "saved-elsewhere", "copied-elsewhere"])
def test_windows_v211_log_location_binds_only_without_conflicting_owner(pc, location, owner):
    project = pc.install / "Amadeus-Project"
    log = {"original": pc.install / "install_log.txt", "project-log": project / "logs" / "install_log.txt",
           "archive": pc.install / f"install_log_legacy_{'a' * 32}.txt"}[location]
    prefix = pc.home / "miniconda3"
    elsewhere = pc.home / "AnotherAmadeus"
    lines = ["Amadeus install (installer v4.12.1) started 11/29/2026 22:47:08",
             "22:47:33    Installing Miniconda ... (can take a few minutes)",
             "22:48:13    Installed Miniconda.", rf"22:48:13    Using conda: {prefix}\Scripts\conda.exe",
             "22:50:39    Installing FFmpeg ... (can take a few minutes)",
             "22:50:59    Installed FFmpeg."]
    if owner == "saved-here":
        lines.append(f"23:00:22  (Install log saved to: {pc.install / 'install_log.txt'})")
    elif owner == "saved-elsewhere":
        lines.append(f"23:00:22  (Install log saved to: {elsewhere / 'install_log.txt'})")
    elif owner == "copied-elsewhere":
        lines.append(f"23:00:22    Install log also copied to: {elsewhere / 'Amadeus-Project/logs/install_log.txt'}")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("\n".join(lines), encoding="utf-8")
    events = list(cleanup.archived_events(pc.install, project, pc.home))
    if owner in ("none", "saved-here"):
        assert [(event.kind, event.path) for event in events] == [("conda", prefix), ("ffmpeg", None)]
    else:
        assert events == []


@pytest.mark.parametrize("platform, distribution", [("LINUX", "Miniforge"), ("MAC OS", "Miniconda")])
@pytest.mark.parametrize("dated", [True, False])
def test_unix_legacy_log_wording_still_needs_timing(pc, platform, distribution, dated):
    prefix = f"/home/old-user/{distribution.lower()}3"
    log_name = "install_linux.log" if platform == "LINUX" else "install_macos.log"
    date = "2026-11-29 " if dated else ""
    lines = [f"\x1b[1m AMADEUS INSTALLER for {platform}  v3.2.0\x1b[0m",
             f"{date + '22:48:13 ' if dated else ''}\x1b[2m  {distribution} installed at {prefix}.\x1b[0m",
             "  FFmpeg for videos ready (from conda-forge, in /home/old-user/.amadeus-tools).",
             f"{date + '22:49:00 ' if dated else ''}  Her memory's search model (about 1.2 GB) starts downloading in the background now.",
             f"{date + '22:50:00 ' if dated else ''}  Her memory's search model is in place.",
             f"  (Install log saved to: {pc.install / log_name})"]
    events = list(cleanup.legacy_events(lines, pc.install, pc.install / log_name, pc.home))
    assert [(event.kind, event.path) for event in events] == (
        [("conda", Path(prefix)), ("embedder", cleanup.default_embedder(pc.home))] if dated else [])


@pytest.mark.parametrize("platform", ["linux", "macos"])
def test_undated_released_unix_log_uses_only_preserved_mtime(pc, platform):
    project = pc.install / "Amadeus-Project"
    archived = pc.install / f"install_{platform}_legacy.mtime.123abc"
    archived.write_text("  Miniforge installed at /home/person/miniforge3.\n"
                        f"  {cleanup.LEGACY_SHELL_INIT}\n"
                        f"  (Install log saved to: {pc.install / f'install_{platform}.log'})\n", encoding="utf-8")
    timestamp = pc.event_time.timestamp()
    os.utime(archived, (timestamp, timestamp))
    events = list(cleanup.archived_events(pc.install, project, pc.home))
    assert events == [cleanup.Event("conda", Path("/home/person/miniforge3"), pc.event_time,
                                    product="Miniforge3", unix_undated=True, shell_init=True, notify_setting=True)]
    archived.rename(pc.install / f"install_{platform}_legacy.123abc")
    assert not list(cleanup.archived_events(pc.install, project, pc.home))


def make_conda(pc, kind="miniconda3"):
    prefix = pc.home / kind
    meta = prefix / "conda-meta"
    meta.mkdir(parents=True)
    (meta / "history").write_text(f"==> {pc.event_time} <==\n# cmd: constructor\n+main::conda-25-1\n", encoding="utf-8")
    (meta / "conda-25-1.json").write_text(json.dumps({"files": ["bin/conda"]}), encoding="utf-8")
    (prefix / "bin").mkdir()
    (prefix / "bin/conda").touch()
    return prefix


def make_nsis(pc, prefix, include_location=True):
    version = "py314_26.9.4-1"
    info = {"name": "Miniconda3", "version": version, "type": "exe", "platform": "win-64"}
    for root in (prefix, pc.active_conda.parent.parent):
        (root / ".installer.info").write_text(json.dumps(info), encoding="utf-8")
        (root / ".nonadmin").touch()
        (root / "Uninstall-Miniconda3.exe").touch()
        (root / "_conda.exe").touch()
        (root / "condabin").mkdir()
        (root / "condabin" / "conda.bat").touch()
        (root / "pre_uninstall.bat").write_text(":: this is an empty pre uninstall .bat script\n", encoding="utf-8")
    package = prefix / "conda-meta" / "conda-25-1.json"
    package.write_text(json.dumps({"files": ["bin/conda", "condabin/conda.bat"]}), encoding="utf-8")
    executable = prefix / "Uninstall-Miniconda3.exe"
    return cleanup.Registration("conda", "user", str(prefix) if include_location else "", f"Miniconda3 {version}",
                                "", version, "", f'"{executable}"')


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("hours_before, kept", [(7, True), (6, False), (5, False), (None, False)])
def test_conda_dates_use_the_first_history_transaction_and_six_hour_window(pc, monkeypatch, capsys,
                                                                          windows, hours_before, kept):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    prefix = make_conda(pc)
    history = prefix / "conda-meta/history"
    birth = pc.event_time + timedelta(hours=1)
    if hours_before is None:
        birth = None
        history.unlink()
    else:
        first = pc.event_time - timedelta(hours=hours_before)
        # A later update transaction does not replace the date of the first.
        history.write_text(f"==> {first} <==\n==> {pc.event_time} <==\n", encoding="utf-8")
        birth = first  # the folder appeared with its first transaction
    monkeypatch.setattr(cleanup, "installation_time", lambda path: birth if path == prefix else pc.event_time)
    cleanup.cleanup(pc)
    assert prefix.is_dir() is kept
    output = capsys.readouterr().out
    if kept:
        assert f"you had it since {first}, before Amadeus first arrived ({pc.event_time})" in output
    else:
        assert "Removed: Conda" in output


@pytest.mark.parametrize("windows", [False, True])
def test_changed_conda_with_only_amadeus_environments_is_removed_after_startup(pc, monkeypatch, windows):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    prefix = make_conda(pc)
    owned = prefix / "envs/GPTSoVits"
    owned.mkdir(parents=True)
    (owned / "changed-package").touch()
    (prefix / "changed-base-package").touch()
    config = pc.home / ".condarc"
    config.write_text("channel_priority: strict\nnotify_outdated_conda: false\n", encoding="utf-8")
    pc.apply = False
    cleanup.cleanup(pc)
    assert owned.is_dir()
    pc.apply = True
    cleanup.cleanup(pc)
    assert owned.is_dir()  # the smoke-tested replacement is still missing
    runtime = pc.install / "runtime/envs/GPTSoVITS"
    python = runtime / ("python.exe" if windows else "bin/python")
    python.parent.mkdir(parents=True)
    python.touch()
    cleanup.cleanup(pc)
    assert not prefix.exists()
    assert python.is_file()
    assert config.read_text(encoding="utf-8") == "channel_priority: strict\n"


@pytest.mark.parametrize("shell", ["bash", "zsh"])
@pytest.mark.parametrize("changed", [False, True])
def test_unix_conda_removes_its_shell_block_and_preserves_custom_shell_text(pc, monkeypatch, shell, changed):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc, "miniforge3")
    rc = pc.home / f".{shell}rc"
    block = cleanup.conda_init_block(prefix, shell)
    if changed:
        block = block.replace("unset __conda_setup", "unset __conda_setup # custom")
    rc.write_text("# Local preferences\n" + block, encoding="utf-8")
    cleanup.cleanup(pc)
    assert not prefix.exists()
    assert rc.read_text(encoding="utf-8") == "# Local preferences\n" + (block if changed else "")


def test_conda_cleanup_refuses_to_cross_a_bind_mount(pc, monkeypatch, capsys):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    mounted = prefix / "pkgs" / "mounted"
    mounted.mkdir(parents=True)
    monkeypatch.setattr(cleanup, "linux_mounts", lambda: {mounted})
    cleanup.cleanup(pc)
    assert mounted.is_dir()
    assert "mount" in capsys.readouterr().out


@pytest.mark.parametrize("windows", [False, True])
def test_first_arrival_uses_oldest_checkout_discovered_from_runtime_and_registry(pc, monkeypatch, windows):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    dates = [pc.event_time - timedelta(days=days) for days in (1, 2, 3)]
    roots = [pc.install, pc.home / "older", pc.home / "oldest"]
    for root, date in zip(roots, dates):
        project = root / "Amadeus-Project"
        logs = project / ".git/logs"
        logs.mkdir(parents=True)
        (logs / "HEAD").write_text(f"old new User <email> {int(date.timestamp())} +0000\tclone: from local\n", encoding="utf-8")
        (project / "backend").mkdir()
        (project / "backend/main.py").touch()
    record = pc.install / "Amadeus-Project/.runtime/app_python.txt"
    record.write_text(str(roots[1] / "runtime/envs/amadeus/bin/python"), encoding="utf-8")
    assert cleanup.first_arrival(pc.install, pc.home) == dates[1]
    registry = pc.home / ".conda/environments.txt"
    registry.parent.mkdir()
    registry.write_text(str(roots[2] / "Amadeus-Project/my-env"), encoding="utf-8")
    assert cleanup.first_arrival(pc.install, pc.home) == dates[2]


def test_first_arrival_uses_git_metadata_fallback_and_desktop_entry(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "installation_time", lambda path: None)
    old = pc.home / "other-install/Amadeus-Project"
    (old / ".git").mkdir(parents=True)
    (old / "backend").mkdir()
    (old / "backend/main.py").touch()
    old_date = pc.event_time - timedelta(days=2)
    for name, date in (("config", pc.event_time), ("description", old_date)):
        file = old / ".git" / name
        file.touch()
        os.utime(file, (date.timestamp(), date.timestamp()))
    menu = pc.home / ".local/share/applications"
    menu.mkdir(parents=True)
    (menu / "amadeus-other.desktop").write_text(f"Path={old}\n", encoding="utf-8")
    assert cleanup.first_arrival(pc.install, pc.home) == old_date
    cleanup.remember_first_arrival(pc.install, pc.home)
    (menu / "amadeus-other.desktop").unlink()
    assert cleanup.first_arrival(pc.install, pc.home) == old_date


@pytest.mark.parametrize("windows", [False, True])
def test_legacy_conda_root_planning_uses_dates_and_includes_a_mixed_base(pc, monkeypatch, windows):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    mixed = make_conda(pc)
    predating = make_conda(pc, "miniforge3")
    (mixed / "envs/research").mkdir(parents=True)
    for prefix in (mixed, predating):
        if windows:
            (prefix / "Scripts").mkdir()
            (prefix / "Scripts/conda.exe").touch()
    old = pc.event_time - timedelta(days=1)
    (predating / "conda-meta/history").write_text(f"==> {old} <==\n", encoding="utf-8")
    assert list(cleanup.legacy_conda_roots(pc.install, pc.home)) == [mixed]


def test_removing_unix_conda_unlinks_recorded_env_without_touching_target(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    old = prefix / "envs" / "amadeus"
    old.parent.mkdir()
    target = pc.install / "runtime" / "envs" / "amadeus"
    target.mkdir(parents=True)
    (target / "python").touch()
    try:
        old.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("this Windows runner cannot create symlinks")
    (pc.install / "runtime" / "env_links.txt").write_text(f"{old}\n{target}\n", encoding="utf-8")
    cleanup.cleanup(pc)
    assert not prefix.exists()
    assert (target / "python").is_file()


@pytest.mark.skipif(os.name != "nt", reason="Windows directory junctions")
def test_windows_conda_uninstaller_runs_after_unlinking_junctions(pc, monkeypatch):
    powershell = shutil.which("powershell.exe")
    if not powershell:
        pytest.skip("PowerShell is unavailable")
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    prefix = make_conda(pc)
    executable = prefix / "Uninstall-Miniconda3.exe"
    entry = make_nsis(pc, prefix, include_location=False)
    records = [entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    target = pc.install / "runtime" / "envs" / "amadeus"
    target.mkdir(parents=True)
    (target / "python.exe").touch()
    old = prefix / "envs" / "amadeus"
    old.parent.mkdir()
    create_directory_link(old, target)
    (pc.install / "runtime" / "env_links.txt").write_text(f"{old}\n{target}\n", encoding="utf-8")

    def uninstall(staged, root, stage):
        assert root == prefix and staged.parent == stage and staged.name == executable.name
        assert cleanup.metadata(old) is None
        assert (target / "python.exe").is_file()
        shutil.rmtree(prefix)
        records.clear()
        return 0

    with patch.object(cleanup, "run_nsis", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
        call.assert_called_once()
    assert not prefix.exists()
    assert (target / "python.exe").is_file()


def create_directory_link(old, target):
    if os.name != "nt":
        old.symlink_to(target, target_is_directory=True)
        return
    powershell = shutil.which("powershell.exe")
    if not powershell:
        pytest.skip("PowerShell is unavailable")
    subprocess.run([powershell, "-NoProfile", "-Command",
                    "New-Item -ItemType Junction -Path $env:AMADEUS_TEST_LINK "
                    "-Target $env:AMADEUS_TEST_TARGET -ErrorAction Stop | Out-Null"],
                   env=dict(os.environ, AMADEUS_TEST_LINK=str(old), AMADEUS_TEST_TARGET=str(target)), check=True)


@pytest.mark.parametrize("contents", ["owned-links", "mixed", "shared", "interrupted"])
def test_old_tools_links_are_retired_even_when_the_root_has_other_files(pc, monkeypatch, capsys, contents):
    root = pc.home / ".amadeus-tools"
    root.mkdir()
    runtime = pc.install / "runtime"
    links = []
    for name in ("git", "node"):
        target = runtime / "tools" / name
        target.mkdir(parents=True)
        (target / "keep.txt").touch()
        old = root / name
        create_directory_link(old, target)
        links.extend((str(old), str(target)))
    (runtime / "env_links.txt").write_text("\n".join(links) + "\n", encoding="utf-8")
    registry = pc.home / ".conda" / "environments.txt"
    registry.parent.mkdir()
    mine = pc.home / "research" / "envs" / "mine"
    registry.write_text(f"{root / 'node'}\n{mine}\n", encoding="utf-8")
    if contents == "mixed":
        (root / "my-notes.txt").touch()
    if contents == "shared":
        (root / ".shared").touch()
    if contents == "interrupted":
        saved = cleanup.unlink_link

        def interrupt(old, target, *, allow_file=False):
            if sum(1 for _ in root.iterdir()) == 1:
                raise OSError("interrupted")
            saved(old, target, allow_file=allow_file)

        with patch.object(cleanup, "unlink_link", side_effect=interrupt):
            cleanup.cleanup(pc)
        assert not (root / "git").exists() and (root / "node").is_dir()
    cleanup.cleanup(pc)
    removed = contents in ("owned-links", "interrupted")
    assert root.exists() is not removed
    assert (runtime / "tools/git/keep.txt").is_file()
    assert (runtime / "tools/node/keep.txt").is_file()
    assert capsys.readouterr().out.count("Removed: old Amadeus tool links") == int(removed)
    assert registry.read_text(encoding="utf-8") == f"{mine}\n"


@pytest.mark.skipif(os.name == "nt", reason="native Unix tool wrappers")
@pytest.mark.parametrize("case", ["stock", "changed", "extra", "unrecorded", "interrupted"])
def test_unix_legacy_bin_wrappers_are_removed_without_following_links(pc, monkeypatch, case):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    tools = pc.home / ".amadeus-tools"
    bin_dir = tools / "bin"
    bin_dir.mkdir(parents=True)
    runtime = pc.install / "runtime"
    target = runtime / "tools/basics"
    executable = target / "bin/git-lfs"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"preserve this tool")
    executable.chmod(0o755)
    source = tools / "basics"
    source.symlink_to(target, target_is_directory=True)
    if case != "unrecorded":
        (runtime / "env_links.txt").write_text(f"{source}\n{target}\n", encoding="utf-8")
    wrapper = bin_dir / "git-lfs"
    wrapper.write_text(f'#!/bin/sh\nexec "{source}/bin/git-lfs" "$@"\n', encoding="utf-8")
    if case == "changed":
        wrapper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    if case == "extra":
        (bin_dir / "notes.txt").write_text("preserve", encoding="utf-8")
    if case == "interrupted":
        original = shutil.rmtree

        def interrupt(path, *args, **kwargs):
            if path == cleanup.quarantine(bin_dir):
                raise OSError("wrapper directory is busy")
            return original(path, *args, **kwargs)

        with patch.object(shutil, "rmtree", side_effect=interrupt):
            cleanup.cleanup(pc)
        journal = runtime / "outside_cleanup.json"
        assert json.loads(journal.read_text())[str(bin_dir)]["tree"][wrapper.name]
        assert cleanup.quarantine(bin_dir).is_dir()

    cleanup.cleanup(pc)
    assert executable.read_bytes() == b"preserve this tool"
    assert tools.exists() == (case == "unrecorded")


@pytest.mark.parametrize("contents", ["recorded", "with-empty-bin", "unrecorded", "unverified-target", "user-file"])
def test_unix_flat_legacy_git_lfs_links_retire_without_touching_the_binary(pc, monkeypatch, contents):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    tools = pc.home / ".amadeus-tools"
    tools.mkdir()
    runtime = pc.install / "runtime"
    target = runtime / "tools/git-lfs"
    if contents == "unverified-target":
        target = target.with_name("other-file")
    target.parent.mkdir()
    target.write_bytes(b"legacy Git LFS binary")
    file_symlink(tools / "git-lfs", target)
    if contents != "unrecorded":
        (runtime / "env_links.txt").write_text(f"{tools / 'git-lfs'}\n{target}\n", encoding="utf-8")
    if contents == "with-empty-bin":
        (tools / "bin").mkdir()
    if contents == "user-file":
        (tools / "notes.txt").write_text("preserve", encoding="utf-8")
    cleanup.cleanup(pc)
    assert target.read_bytes() == b"legacy Git LFS binary"
    assert tools.exists() == (contents not in {"recorded", "with-empty-bin"})


@pytest.mark.parametrize("modified", [False, True])
def test_mac_git_lfs_extraction_is_removed_without_fetching_a_publisher_archive(pc, monkeypatch, modified):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "MACOS", True)
    monkeypatch.setattr(cleanup, "MAC_BREW_ROOTS", ())
    monkeypatch.setattr(cleanup, "MAC_CLT", pc.home / "no Apple tools")
    tools = pc.home / ".amadeus-tools"
    extracted = tools / "git-lfs-3.8.0"
    extracted.mkdir(parents=True)
    (extracted / "git-lfs").write_bytes(b"old Git LFS")
    if modified:
        (extracted / "README.md").write_bytes(b"modified")
    target = pc.install / "runtime/tools/git-lfs"
    target.parent.mkdir()
    target.write_bytes(b"private Git LFS")
    with patch.object(cleanup, "urlopen", create=True, side_effect=AssertionError("network access")):
        cleanup.cleanup(pc)
    assert not tools.exists()
    assert target.read_bytes() == b"private Git LFS"


@pytest.mark.parametrize("windows", [False, True])
def test_mixed_conda_keeps_user_envs_and_removes_amadeus_envs_links_and_settings(pc, monkeypatch, capsys, windows):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    prefix = make_conda(pc)
    runtime = pc.install / "runtime"
    suffix = "-saved"
    (pc.install / "Amadeus-Project/.runtime/env_suffix.txt").write_text(suffix, encoding="utf-8")
    target = runtime / f"envs/amadeus{suffix}"
    target.mkdir(parents=True)
    user = prefix / "envs" / "my-research"
    user.mkdir(parents=True)
    old = user.with_name(target.name)
    create_directory_link(old, target)
    # tests on Windows use actual junctions even for the Unix classification case
    if os.name == "nt" and not windows:
        old.rmdir()
        pytest.skip("Unix removal requires native symlinks")
    (runtime / "env_links.txt").write_text(f"{old}\n{target}\n", encoding="utf-8")
    voice = user.with_name("GPTSoVits" + suffix)
    voice.mkdir()
    replacement = runtime / f"envs/GPTSoVITS{suffix}" / ("python.exe" if windows else "bin/python")
    replacement.parent.mkdir(parents=True)
    replacement.touch()
    registry = pc.home / ".conda/environments.txt"
    registry.parent.mkdir()
    registry.write_text(f"{old}\n{user}\n{voice}\n", encoding="utf-8")
    config = pc.home / ".condarc"
    config.write_text("notify_outdated_conda: false\nchannel_priority: strict\n", encoding="utf-8")
    url = "https://repo.anaconda.com/pkgs/main"
    tos = prefix / "conda-meta/tos" / cleanup.conda_tos_folder(url) / "1.json"
    tos.parent.mkdir(parents=True)
    tos.write_text(json.dumps({"version": 1, "text": "", "support": "", "base_url": url,
                               "tos_accepted": True, "acceptance_timestamp": pc.event_time.isoformat()}), encoding="utf-8")
    cleanup.cleanup(pc)
    assert not old.exists() and not voice.exists()
    assert user.is_dir() and target.is_dir() and replacement.is_file()
    assert registry.read_text(encoding="utf-8") == f"{user}\n"
    assert config.read_text(encoding="utf-8") == "channel_priority: strict\n"
    assert not tos.exists()
    assert "kept because your own environments my-research are inside" in capsys.readouterr().out


def test_predating_conda_retires_recorded_link_and_preserves_predating_environment(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", os.name == "nt")
    prefix = make_conda(pc)
    first = pc.event_time - timedelta(days=2)
    (prefix / "conda-meta/history").write_text(f"==> {first} <==\n", encoding="utf-8")
    retained = prefix / "envs/GPTSoVITS"
    (retained / "conda-meta").mkdir(parents=True)
    (retained / "conda-meta/history").write_text(f"==> {first} <==\n", encoding="utf-8")
    target = pc.install / "runtime/envs/amadeus"
    target.mkdir(parents=True)
    old = prefix / "envs/amadeus"
    create_directory_link(old, target)
    (pc.install / "runtime/env_links.txt").write_text(f"{old}\n{target}\n", encoding="utf-8")
    cleanup.cleanup(pc)
    assert not old.exists()
    assert prefix.is_dir() and retained.is_dir() and target.is_dir()


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("why_kept", ["predating", "user-env"])
def test_kept_conda_that_cannot_give_up_amadeus_envs_never_offers_to_delete_itself(pc, monkeypatch, capsys,
                                                                                    windows, why_kept):
    # MH 2026-12-02 dry run: a kept Conda whose Amadeus environments could not be taken out was listed as
    # "Left to remove: Conda (whole size)" with a command that deletes the whole folder.
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    prefix = make_conda(pc)
    first = pc.event_time - timedelta(days=2)
    if why_kept == "predating":
        (prefix / "conda-meta/history").write_text(f"==> {first} <==\n", encoding="utf-8")
    own = prefix / "envs/my-research"
    (own / "conda-meta").mkdir(parents=True)
    (own / "conda-meta/history").write_text(f"==> {first} <==\n", encoding="utf-8")
    amadeus = prefix / "envs/amadeus"
    (amadeus / "conda-meta").mkdir(parents=True)
    (amadeus / "conda-meta/history").write_text(f"==> {pc.event_time} <==\n", encoding="utf-8")
    # No checked replacement inside her runtime: taking the environment out must stop.
    cleanup.cleanup(pc)
    out = capsys.readouterr().out
    assert f"Left to remove: Amadeus Conda environments inside your Conda ({prefix})" in out
    assert f"Still present: {amadeus}" in out
    assert "Your own Conda and environments stay. Run the update again to finish." in out
    assert f"Left to remove: Conda (" not in out
    assert "Remove-Item" not in out and "rm -rf" not in out
    assert prefix.is_dir() and own.is_dir() and amadeus.is_dir()


@pytest.mark.parametrize("platform", ["windows", "linux", "macos"])
def test_legacy_package_caches_are_cleared_and_listed_after_startup(pc, monkeypatch, capsys, platform):
    windows = platform == "windows"
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    monkeypatch.setattr(cleanup, "MACOS", platform == "macos")
    monkeypatch.setattr(cleanup, "MAC_BREW_ROOTS", ())
    monkeypatch.setattr(cleanup, "MAC_CLT", pc.home / "no-clt")
    prefix = make_conda(pc)
    old = pc.event_time - timedelta(days=2)
    (prefix / "conda-meta/history").write_text(f"==> {old} <==\n", encoding="utf-8")
    if windows:
        local = pc.home / "AppData/Local"
        monkeypatch.setenv("LOCALAPPDATA", str(local))
        pip, npm = local / "pip/Cache", local / "npm-cache"
    else:
        base = pc.home / ("Library/Caches" if platform == "macos" else ".cache")
        pip, npm = base / "pip", pc.home / ".npm"
    private = pc.install / "runtime/cache/pip"
    monkeypatch.setenv("PIP_CACHE_DIR", str(private))
    user_env = prefix / "envs/my-work"
    for path in (pip, npm, private, user_env):
        path.mkdir(parents=True)
        (path / "important").write_text("bytes", encoding="utf-8")
    caches = (pc.home / ".conda/pkgs", prefix / "pkgs")
    for path in caches:
        (path / "cache").mkdir(parents=True)
        (path / "cache/index.json").write_text("index", encoding="utf-8")
        (path / "package.conda").write_text("package", encoding="utf-8")
        (path / "urls.txt").touch()
        (path / "unused/info").mkdir(parents=True)
        (path / "unused/info/index.json").touch()
    # The shared caches are cleared once, on the first update that finds old Amadeus items (MH 2026-12-01).
    old_part = pc.home / ".amadeus-tools/node"
    old_part.mkdir(parents=True)
    own_npm, model = pc.install / "runtime/cache/npm", pc.install / "runtime/cache/huggingface/hub" / cleanup.MODEL
    for path in (own_npm, model):
        path.mkdir(parents=True)
        (path / "file").write_text("bytes", encoding="utf-8")
    pc.apply = False
    cleanup.cleanup(pc)
    assert pip.is_dir() and npm.is_dir() and all((path / "cache").is_dir() for path in caches)
    capsys.readouterr()
    pc.apply = True
    cleanup.cleanup(pc)
    output = capsys.readouterr().out
    for label, path in [("pip cache", pip), ("npm cache", npm), *(("Conda package cache", path) for path in caches)]:
        assert f"Removed: {label} (0.00 GB, {path})" in output
    assert not pip.exists() and not npm.exists()
    assert private.is_dir() and user_env.is_dir()
    assert all({file.name for file in path.iterdir()} == {"urls.txt"} for path in caches)
    assert (pc.install / "Amadeus-Project/.runtime" / cleanup.SHARED_CACHES_DONE).is_file()
    # Her own caches go after every run; her memory model never.
    assert not own_npm.exists() and (model / "file").is_file()
    # The next update leaves the user's own (new) downloads alone, but still clears her own cache.
    for path in (pip, own_npm):
        path.mkdir(parents=True)
        (path / "important").write_text("bytes", encoding="utf-8")
    cleanup.cleanup(pc)
    assert (pip / "important").is_file() and not own_npm.exists() and (model / "file").is_file()


def test_shared_caches_stay_when_no_old_amadeus_item_is_found(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "MACOS", False)
    pip = pc.home / ".cache/pip"
    xet = pc.home / ".cache/huggingface/xet"
    for path in (pip, xet):
        path.mkdir(parents=True)
        (path / "important").write_text("bytes", encoding="utf-8")
    cleanup.cleanup(pc)
    assert (pip / "important").is_file() and (xet / "important").is_file()
    assert not (pc.install / "Amadeus-Project/.runtime" / cleanup.SHARED_CACHES_DONE).exists()
    # With an old Amadeus item, the Hugging Face download cache goes with the others.
    (pc.home / ".amadeus-tools/node").mkdir(parents=True)
    cleanup.cleanup(pc)
    assert not pip.exists() and not xet.exists()


def make_ffmpeg(pc):
    pc.user_packages = pc.home / "WinGet" / "Packages"
    path = pc.user_packages / "Gyan.FFmpeg_example"
    binaries = path / "ffmpeg-7.1-full_build" / "bin"
    binaries.mkdir(parents=True)
    (binaries / "ffmpeg.exe").touch()
    (binaries / "ffprobe.exe").touch()
    entry = cleanup.Registration("portable", "user", str(path), "FFmpeg", "Gyan.FFmpeg", "7.1",
                                 pc.event_time.strftime("%Y%m%d"), "")
    return path, entry


@pytest.mark.parametrize("case", ["no-log", "already-present", "changed-build", "old-registration", "no-date"])
def test_windows_ffmpeg_uses_current_registration_and_keeps_only_a_predating_install(pc, monkeypatch, capsys, case):
    path, entry = make_ffmpeg(pc)
    if case == "already-present":
        write_log(pc, "FFmpeg already present.")
    if case == "changed-build":
        write_ffmpeg_log(pc, version="7.0")
        (next(path.rglob("ffmpeg.exe")).parent / "custom-preset.txt").touch()
        next(path.rglob("ffprobe.exe")).unlink()
    if case == "old-registration":
        entry = replace(entry, date=(pc.event_time - timedelta(days=2)).strftime("%Y%m%d"))
    if case == "no-date":
        entry = replace(entry, date="")
        monkeypatch.setattr(cleanup, "installation_time", lambda candidate: None if candidate == path else pc.event_time)
    records = [entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "winget_command", lambda: "winget.exe")

    def uninstall(command, **kwargs):
        assert command[:11] == ["winget.exe", "uninstall", "--id", "Gyan.FFmpeg", "--exact", "--scope", "user",
                                "--version", "7.1", "--source", "winget"]
        assert "--preserve" in command
        shutil.rmtree(path)
        records.clear()

    with patch.object(subprocess, "run", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
    assert call.call_count == int(case != "old-registration")
    assert path.exists() == (case == "old-registration")
    if case == "old-registration":
        assert "before Amadeus first arrived" in capsys.readouterr().out


def test_winget_rejects_a_portable_index_that_removes_an_unrelated_path(pc, monkeypatch, capsys):
    path, entry = make_ffmpeg(pc)
    outside = pc.home / "elsewhere.exe"
    outside.touch()
    with sqlite3.connect(path / f"{entry.key}.db") as database:
        database.execute("CREATE TABLE portable(filepath TEXT, symlinktarget TEXT)")
        database.execute("INSERT INTO portable VALUES (?, NULL)", (str(outside),))
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: [entry])
    with patch.object(subprocess, "run") as call:
        cleanup.cleanup(pc)
        call.assert_not_called()
    assert path.is_dir() and outside.is_file()
    assert "unexpected removal target" in capsys.readouterr().out


def test_winget_payload_inventory_is_rechecked_before_uninstall(pc, monkeypatch, capsys):
    path, entry = make_ffmpeg(pc)
    write_ffmpeg_log(pc)
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: [entry])
    remove = cleanup.process_removal

    def change_after_proof(*args):
        next(path.rglob("ffmpeg.exe")).write_bytes(b"replacement")
        remove(*args)

    monkeypatch.setattr(cleanup, "process_removal", change_after_proof)
    with patch.object(subprocess, "run") as call:
        cleanup.cleanup(pc)
        call.assert_not_called()
    output = capsys.readouterr()
    assert path.is_dir()
    assert "Left to remove: FFmpeg" in output.out
    assert "the WinGet folder changed before uninstall" in output.out


def test_windows_orphan_without_any_install_receipt_is_removed_after_startup(pc, monkeypatch):
    path, _ = make_ffmpeg(pc)
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    pc.apply = False
    cleanup.cleanup(pc)
    assert path.exists()
    pc.apply = True
    cleanup.cleanup(pc)
    assert not path.exists()


def test_windows_admin_declined_groups_machine_items_and_asks_again(pc, monkeypatch, capsys):
    user_path, user_entry = make_ffmpeg(pc)
    pc.machine_packages = pc.home / "MachineWinGet/Packages"
    machine_path = pc.machine_packages / user_path.name
    machine_path.parent.mkdir(parents=True)
    shutil.copytree(user_path, machine_path)
    machine_entry = replace(user_entry, scope="machine", path=str(machine_path))
    machine = pc.home / "Program Files"
    monkeypatch.setenv("ProgramFiles", str(machine))
    git = machine / "Git"
    git.mkdir(parents=True)
    git_entry = cleanup.Registration("Git_is1", "machine", str(git), "Git", "Git.Git", "2.53", "",
                                     f'"{git / "unins000.exe"}"')
    pc.own_dev_tools_ready = True
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    records = [user_entry, machine_entry, git_entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    monkeypatch.setattr(cleanup, "winget_command", lambda: "winget.exe")

    def uninstall(command, **kwargs):
        assert command[6] == "user"
        shutil.rmtree(user_path)
        records.remove(user_entry)

    with patch.object(cleanup, "run_elevated_cleanup", return_value=False) as elevate, \
            patch.object(subprocess, "run", side_effect=uninstall) as unprivileged:
        cleanup.cleanup(pc)
        assert elevate.call_count == 1
        unprivileged.assert_called_once()
        output = capsys.readouterr().out
        assert f"FFmpeg (0.00 GB, {machine_path})" in output and f"Git (0.00 GB, {git})" in output
        assert "winget uninstall --id Gyan.FFmpeg --exact --scope machine --version 7.1" in output
        assert "winget uninstall --id Git.Git --exact --scope machine" in output
        assert "administrator cleanup was declined or failed" in output
        cleanup.cleanup(pc)
        assert elevate.call_count == 2
        unprivileged.assert_called_once()
    assert machine_path.is_dir() and git.is_dir() and not user_path.exists()


def test_windows_vendor_failure_keeps_the_package_and_retries_after_startup(pc, monkeypatch, capsys):
    path, entry = make_ffmpeg(pc)
    write_ffmpeg_log(pc)
    records = [entry]
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    monkeypatch.setattr(cleanup, "winget_command", lambda: "winget.exe")
    with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "winget")) as call:
        cleanup.cleanup(pc)
        assert call.call_count == 1
        pc.apply = False
        cleanup.cleanup(pc)
        assert call.call_count == 1
    assert path.is_dir()
    assert "Left to remove: FFmpeg" in capsys.readouterr().out

    def uninstall(command, **kwargs):
        shutil.rmtree(path)
        records.clear()

    pc.apply = True
    with patch.object(subprocess, "run", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
        assert call.call_count == 1
    assert "Removed: FFmpeg" in capsys.readouterr().out


@pytest.mark.parametrize("include_location", [False, True])
@pytest.mark.parametrize("scope", ["user", "machine"])
def test_windows_conda_runs_and_waits_for_the_current_vendor_uninstaller(pc, monkeypatch, include_location, scope):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    prefix = make_conda(pc)
    entry = make_nsis(pc, prefix, include_location)
    if scope == "machine":
        machine = pc.home / "ProgramData"
        machine.mkdir()
        moved = machine / prefix.name
        prefix.rename(moved)
        prefix = moved
        monkeypatch.setenv("ProgramData", str(machine))
        entry = replace(entry, scope=scope, path=str(prefix) if include_location else "",
                        uninstaller=f'"{prefix / "Uninstall-Miniconda3.exe"}"')
    exe = prefix / "Uninstall-Miniconda3.exe"
    exe.write_bytes(b"newer constructor build")
    records = [replace(entry, version="newer-build")]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)

    def uninstall(staged, root, stage):
        assert root == prefix and staged.parent == stage and staged.name == exe.name
        assert staged.read_bytes() == b"newer constructor build"
        shutil.rmtree(prefix)
        records.clear()
        return 0

    with patch.object(cleanup, "run_nsis", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
        call.assert_called_once()
    assert not prefix.exists()


@pytest.mark.parametrize("installer", ["v3.3.0", "v4.12.1"])  # v4.12.1 = the v2.1.1 release
@pytest.mark.parametrize("keep_user_settings", [False, True])
def test_windows_conda_removes_the_legacy_notify_key_and_preserves_other_settings(pc, monkeypatch, keep_user_settings, installer):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    prefix = make_conda(pc)
    records = [make_nsis(pc, prefix)]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    (prefix / ".condarc").write_text("channels:\n  - defaults\n", encoding="utf-8")
    channel_config = prefix / "condarc.d" / "anaconda-auth.yml"
    channel_config.parent.mkdir()
    channel_config.write_text('# DO NOT EDIT THIS FILE.\n# This file was generated automatically for anaconda-auth.\n'
                              'channel_settings:\n- channel: "https://repo.anaconda.cloud/*"\n  auth: "anaconda-auth"\n',
                              encoding="utf-8")
    config = pc.home / ".condarc"
    stock = b"channels:\r\n  - defaults\r\n\r\n"
    home_before = stock + b"notify_outdated_conda: false\r\n"
    if keep_user_settings:
        home_before += b"channel_priority: strict\r\n"
    config.write_bytes(home_before)
    tos = pc.home / ".conda" / "tos" / "shared.json"
    tos.parent.mkdir(parents=True)
    tos.touch()
    (pc.install / "install_log.txt").write_text(
        f"Amadeus install (installer {installer}) started {pc.event_time:%m/%d/%Y %H:%M:%S}\n"
        f"Installed Miniconda.\nUsing conda: {prefix}/Scripts/conda.exe\nConda terms of service handled (required by newer conda).\n",
        encoding="utf-8")

    def uninstall(staged, root, stage):
        shutil.rmtree(root)
        records.clear()
        return 0

    monkeypatch.setattr(cleanup, "run_nsis", uninstall)
    cleanup.cleanup(pc)
    assert not prefix.exists()
    assert config.read_bytes() == (stock + b"channel_priority: strict\r\n" if keep_user_settings else stock)
    assert tos.is_file()
    receipt = json.loads((pc.install / "Amadeus-Project/.runtime/outside_installs.json").read_text())
    assert receipt[str(prefix)]["config_files_edited"] == [str(config)]
    assert receipt[str(prefix)]["vendor_effects"] == [r"HKCU\Uninstall\conda"]


def test_windows_nsis_waits_for_durable_exit_before_reconciling_partial_removal(pc, monkeypatch, capsys):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    prefix = make_conda(pc)
    records = [make_nsis(pc, prefix)]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    journal = pc.install / "runtime/outside_cleanup.json"

    def launching(staged, root, stage):
        assert json.loads(journal.read_text())[str(prefix)]["phase"] == "removal-in-progress"
        raise ValueError("the Conda uninstaller process tree has not finished")

    with patch.object(cleanup, "run_nsis", side_effect=launching) as call, patch.object(cleanup, "restore_links") as restore:
        cleanup.cleanup(pc)
        cleanup.cleanup(pc)
        call.assert_called_once()
        restore.assert_not_called()
    previous = json.loads(journal.read_text())[str(prefix)]
    assert previous["phase"] == "removal-in-progress"
    assert f"Still present: {prefix}, Windows uninstall entry conda" in capsys.readouterr().out
    (prefix / "Uninstall-Miniconda3.exe").unlink()
    records.clear()
    (cleanup.vendor_stage(pc.install / "runtime", previous) / "complete.txt").write_text("1", encoding="ascii")
    with patch.object(cleanup, "run_nsis") as call:
        cleanup.cleanup(pc)
        call.assert_not_called()
    assert not prefix.exists()
    assert json.loads(journal.read_text()) == {}


def test_windows_nsis_wait_timeout_does_not_terminate_the_process_tree(pc, monkeypatch):
    monkeypatch.setenv("SystemRoot", str(pc.home / "Windows"))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    stage = pc.install / "runtime"
    executable = stage / "Uninstall-Miniconda3.exe"
    prefix = pc.home / "old miniconda"
    with patch.object(subprocess, "Popen") as popen:
        waiter = popen.return_value
        waiter.wait.side_effect = subprocess.TimeoutExpired("powershell", cleanup.UNINSTALL_TIMEOUT)
        with pytest.raises(ValueError, match="process tree has not finished"):
            cleanup.run_nsis(executable, prefix, stage)
        command = popen.call_args.args[0][-1]
        assert "Start-Process" in command and "-Wait -PassThru" in command and "_?=" in command
        assert popen.call_args.kwargs["env"]["AMADEUS_VENDOR_PREFIX"] == str(prefix)
        waiter.kill.assert_not_called()
        waiter.terminate.assert_not_called()


def test_vendor_reports_registration_only_residue_without_replaying_uninstall(pc, monkeypatch, capsys):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    prefix = make_conda(pc)
    records = [make_nsis(pc, prefix)]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")

    def leaves_registration(staged, root, stage):
        shutil.rmtree(root)
        return 1

    with patch.object(cleanup, "run_nsis", side_effect=leaves_registration) as call:
        cleanup.cleanup(pc)
        cleanup.cleanup(pc)
        call.assert_called_once()
    assert not prefix.exists()
    output = capsys.readouterr().out
    assert "Still present: Windows uninstall entry conda" in output
    assert "will be checked on the next run" not in output


def test_discovery_includes_legacy_continuum_prefix(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    local = pc.home / "AppData" / "Local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    assert ("conda", local / "Continuum" / "miniconda3", "user") in cleanup.candidates(pc.home, None, None)


@pytest.mark.parametrize("location", ["missing", "runtime", "contradictory"])
def test_runtime_conda_uninstall_registration_cannot_claim_old_conda(pc, monkeypatch, capsys, location):
    prefix = make_conda(pc)
    (prefix / "Uninstall-Miniconda3.exe").touch()
    runtime = pc.install / "runtime" / "miniconda3"
    runtime.mkdir(exist_ok=True)
    runtime_uninstaller = runtime / "Uninstall-Miniconda3.exe"
    runtime_uninstaller.touch()
    path = {"missing": "", "runtime": str(runtime), "contradictory": str(prefix)}[location]
    entry = cleanup.Registration("conda", "user", path, "Miniconda3 25", "", "25", "", f'"{runtime_uninstaller}"')
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: [entry])
    def uninstall(staged, root, stage):
        assert root == prefix and staged.name == runtime_uninstaller.name
        shutil.rmtree(root)
        return 0

    with patch.object(cleanup, "run_nsis", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
        call.assert_called_once()
    assert not prefix.exists() and runtime_uninstaller.is_file()


def make_model(home):
    model = home / "hub" / cleanup.MODEL
    snapshot = model / "snapshots" / "abcdef0"
    snapshot.mkdir(parents=True)
    (model / "refs").mkdir()
    (model / "refs/main").write_text("abcdef0", encoding="utf-8")
    for name in ("model.safetensors", "config.json", "tokenizer.json", "modules.json"):
        (snapshot / name).write_text(name, encoding="utf-8")
    return model


@pytest.mark.parametrize("evidence, removed", [("download", True), ("already-cached", True), ("different-copy", True),
                                               ("older-revision", True), ("half-finished", True),
                                               ("her-copy-incomplete", False)])
def test_model_requires_matching_private_copy_even_when_log_was_overwritten(pc, evidence, removed):
    # An old copy that differs from hers (older revision, half-finished download) still goes once hers is complete.
    source_hf = pc.home / ".cache" / "huggingface"
    old = make_model(source_hf)
    current = make_model(pc.hf_home)
    locks = old.parent / ".locks" / cleanup.MODEL
    locks.mkdir(parents=True)
    lines = [f"Downloading the memory model into {source_hf}...", "Her memory's search model is in place."]
    if evidence == "already-cached":
        lines.append("Her memory model was already cached.")
    if evidence == "different-copy":
        (current / "snapshots/abcdef0/config.json").write_text("another model", encoding="utf-8")
    if evidence == "older-revision":
        (old / "snapshots/abcdef0").rename(old / "snapshots/0123456")
        (old / "refs/main").write_text("0123456", encoding="utf-8")
    if evidence == "half-finished":
        (old / "blobs").mkdir()
        (old / "blobs" / ("0123abcd" * 8 + ".incomplete")).write_bytes(b"partial")
    if evidence == "her-copy-incomplete":
        (current / "snapshots/abcdef0/model.safetensors").unlink()
    write_log(pc, *lines)
    cleanup.cleanup(pc)
    assert old.exists() is not removed
    assert locks.exists() is not removed
    assert current.is_dir()


def file_symlink(link, target):
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("this test runner cannot create file symlinks")


def make_shared_model(pc, address="xet"):
    old = make_model(pc.home / ".cache/huggingface")
    snapshot = old / "snapshots/abcdef0/model.safetensors"
    payload = snapshot.read_bytes()
    sha256 = hashlib.sha256(payload).hexdigest()
    name = sha256 if address == "sha256" else "f2" * 32
    target = old.parent / "blobs" / name[:2] / name
    target.parent.mkdir(parents=True)
    target.write_bytes(payload)
    blob = old / "blobs" / sha256
    blob.parent.mkdir()
    file_symlink(blob, Path(os.path.relpath(target, blob.parent)))
    snapshot.unlink()
    file_symlink(snapshot, Path(os.path.relpath(blob, snapshot.parent)))
    tree = old / "trees/abcdef0.json"
    tree.parent.mkdir()
    tree.write_text(json.dumps({"format_version": 1, "files": {
        snapshot.name: {"size": len(payload), "blob_id": "a" * 40, "lfs_size": len(payload),
                        "lfs_sha256": sha256, "xet_hash": name},
    }}), encoding="utf-8")
    write_log(pc, f"Downloading the memory model into {old.parent.parent}...",
              "Her memory's search model is in place.")
    return old, target, blob, snapshot, tree


@pytest.mark.parametrize("address", ["sha256", "xet"])
@pytest.mark.parametrize("used_by", [None, "models--owner--other", "datasets--owner--other", "spaces--owner--other", "other"])
def test_copy_flattens_shared_blobs_and_cleanup_only_counts_unreferenced_payloads(
        pc, monkeypatch, capsys, address, used_by):
    old, target, blob, snapshot, tree = make_shared_model(pc, address)
    if used_by:
        link = old.parent / used_by / "blobs/also-used"
        link.parent.mkdir(parents=True)
        file_symlink(link, Path(os.path.relpath(target, link.parent)))
    current = pc.hf_home / "hub" / cleanup.MODEL
    current.parent.mkdir(parents=True)
    locks = old.parent / ".locks" / cleanup.MODEL
    locks.mkdir(parents=True)
    (locks / (blob.name + ".lock")).touch()
    contents = target.read_bytes()
    cleanup.copy_embedder(old, current)
    replacement = current / snapshot.relative_to(old)
    assert replacement.read_bytes() == contents and not replacement.is_symlink()
    assert not (current / "blobs").exists()
    assert (current / tree.relative_to(old)).is_file()
    assert blob.is_symlink() and snapshot.is_symlink() and target.is_file()

    monkeypatch.setattr(cleanup, "GIB", 1)
    freed = cleanup.size_of(old) + (0 if used_by else len(contents))
    cleanup.cleanup(pc)
    assert not old.exists() and not locks.exists() and replacement.read_bytes() == contents
    assert target.exists() == target.parent.exists() == bool(used_by)
    if used_by:
        assert link.read_bytes() == contents
    assert f"Removed: older copy of her memory model ({freed:.2f} GB" in capsys.readouterr().out


@pytest.mark.parametrize("change", ["outside", "wrong-shard", "wrong-hash", "no-tree-wrong-hash", "wrong-xet", "dir",
                                    "linked-shard"])
def test_shared_blob_validation_rejects_unverified_layouts_for_copy_and_cleanup(pc, change):
    old, target, blob, _, tree = make_shared_model(pc)
    current = make_model(pc.hf_home)
    if change in {"outside", "wrong-shard"}:
        other = (pc.home / target.name if change == "outside"
                 else target.parent.parent / "00" / target.name)
        other.parent.mkdir(exist_ok=True)
        other.write_bytes(target.read_bytes())
        blob.unlink()
        file_symlink(blob, other)
    elif change == "wrong-hash":
        target.write_bytes(b"x" * target.stat().st_size)
    elif change == "no-tree-wrong-hash":
        tree.unlink()
        target.write_bytes(b"x" * target.stat().st_size)
    elif change == "wrong-xet":
        tree.write_text(tree.read_text(encoding="utf-8").replace(target.name, "a" * 64), encoding="utf-8")
    elif change == "dir":
        target.unlink()
        target.mkdir()
    else:
        other = pc.home / "outside-shard"
        target.parent.rename(other)
        create_directory_link(target.parent, other)
    stage = current.with_name(current.name + ".stage")
    with pytest.raises(ValueError):
        cleanup.copy_embedder(old, stage)
    assert not stage.exists()
    cleanup.cleanup(pc)
    # The old copy may go (finding H: her own copy is complete), but its links are only unlinked: the shared
    # data they point at stays (an EMPTY folder in its place goes with the then-empty cache shell).
    assert target.exists() or change == "dir"


@pytest.mark.parametrize("used_by", [None, "models--owner--other"])
def test_shared_store_without_revision_tree_is_verified_by_checksum(pc, monkeypatch, capsys, used_by):
    # Report #5 (2026-12-05): huggingface_hub 1.33 links into its shared store and writes NO trees/<rev>.json.
    # The real SHA-256 proves the file: the copy works (no second download) and the cleanup retires the old copy.
    old, target, blob, snapshot, tree = make_shared_model(pc)
    tree.unlink()
    tree.parent.rmdir()
    if used_by:
        link = old.parent / used_by / "blobs/also-used"
        link.parent.mkdir(parents=True)
        file_symlink(link, Path(os.path.relpath(target, link.parent)))
    current = pc.hf_home / "hub" / cleanup.MODEL
    current.parent.mkdir(parents=True)
    contents = target.read_bytes()
    cleanup.copy_embedder(old, current)
    assert (current / snapshot.relative_to(old)).read_bytes() == contents
    monkeypatch.setattr(cleanup, "GIB", 1)
    freed = cleanup.size_of(old) + (0 if used_by else len(contents))
    cleanup.cleanup(pc)
    out = capsys.readouterr().out
    assert not old.exists() and "Left to remove" not in out
    assert target.exists() == bool(used_by)
    assert f"Removed: older copy of her memory model ({freed:.2f} GB" in out


def test_refused_shared_model_copy_shows_its_real_size_and_keeps_the_shared_data(pc, monkeypatch, capsys):
    # A refused old copy is mostly links: the summary counts the shared file behind them once and says that the
    # printed command removes only the links, with no delete command for the shared data.
    old, target, blob, snapshot, _ = make_shared_model(pc)
    extra = old / "blobs" / ("e" * 64)
    file_symlink(extra, Path(os.path.relpath(target, extra.parent)))   # a second link to the same shared file
    current = make_model(pc.hf_home)
    (current / "snapshots/abcdef0/model.safetensors").unlink()           # her copy is incomplete: refused
    monkeypatch.setattr(cleanup, "GIB", 1)
    assert cleanup.shared_model_files(old) == {target: target.stat().st_size}
    cleanup.cleanup(pc)
    out = capsys.readouterr().out
    line = next(row for row in out.splitlines() if "Left to remove: older copy of her memory model" in row)
    assert f"({cleanup.size_of(old) + target.stat().st_size:.2f} GB" in line
    assert "removes only its links" in out and str(target) in out
    assert not any(str(target) in row and ("rm " in row or "Remove-Item" in row) for row in out.splitlines())
    assert old.exists() and target.exists()


def test_copy_skips_a_half_finished_download_left_next_to_a_complete_model(pc):
    # WSL test PC (2026-12-05): an interrupted download left blobs/<hash>.<id>.incomplete next to a complete model,
    # and the copy refused with "unverified extra blobs" (one needless 1.2 GB download). The leftover is skipped,
    # never copied, and the old folder's cleanup still removes it with the rest.
    source_hf = pc.home / ".cache" / "huggingface"
    old = make_model(source_hf)
    (old / "blobs").mkdir()
    leftover = old / "blobs" / ("0437e45c" * 8 + ".5fc7e5f5.incomplete")
    leftover.write_bytes(b"partial")
    current = pc.hf_home / "hub" / cleanup.MODEL
    current.parent.mkdir(parents=True)
    cleanup.copy_embedder(old, current)
    assert not (current / "blobs").exists()
    for name in ("model.safetensors", "config.json", "tokenizer.json", "modules.json"):
        assert (current / "snapshots/abcdef0" / name).read_text(encoding="utf-8") == name
    (old.parent / ".locks" / cleanup.MODEL).mkdir(parents=True)
    write_log(pc, f"Downloading the memory model into {source_hf}...", "Her memory's search model is in place.")
    cleanup.cleanup(pc)
    assert not old.exists() and not leftover.exists() and current.is_dir()


@pytest.mark.parametrize("needed", ["missing", "linked"])
def test_copy_still_refuses_when_a_needed_model_file_is_the_half_finished_one(pc, needed):
    old = make_model(pc.home / ".cache" / "huggingface")
    (old / "blobs").mkdir()
    leftover = old / "blobs" / ("ab" * 32 + ".incomplete")
    leftover.write_bytes(b"partial")
    snapshot = old / "snapshots/abcdef0/model.safetensors"
    snapshot.unlink()
    if needed == "linked":
        file_symlink(snapshot, Path(os.path.relpath(leftover, snapshot.parent)))
    stage = pc.hf_home / "hub" / (cleanup.MODEL + ".stage")
    stage.parent.mkdir(parents=True)
    with pytest.raises(ValueError, match="half-finished" if needed == "linked" else "incomplete"):
        cleanup.copy_embedder(old, stage)
    assert not stage.exists()


@pytest.mark.parametrize("new_reference", [False, True])
def test_interrupted_shared_blob_removal_rescans_the_hub_on_resume(pc, monkeypatch, new_reference):
    old, target, _, _, _ = make_shared_model(pc)
    make_model(pc.hf_home)
    original = Path.unlink

    def interrupt(path, *args, **kwargs):
        if path == target:
            raise OSError("shared payload is busy")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as attempt:
        attempt.setattr(Path, "unlink", interrupt)
        cleanup.cleanup(pc)
    journal = pc.install / "runtime/outside_cleanup.json"
    record = json.loads(journal.read_text())[str(old)]
    assert record["shared_blobs"][target.relative_to(old.parent).as_posix()]["phase"] == "deleting"
    assert not old.exists() and target.is_file()

    pc.apply = False
    cleanup.cleanup(pc)
    assert target.is_file() and json.loads(journal.read_text())
    link = old.parent / "new-reference"
    if new_reference:
        file_symlink(link, target)
    pc.apply = True
    cleanup.cleanup(pc)
    assert target.exists() is new_reference
    if new_reference:
        assert link.read_bytes() == target.read_bytes()
    assert json.loads(journal.read_text()) == {}


@pytest.mark.parametrize("mode", ["relative", "nested-relative", "absolute", "flattened-runtime", "outside-target",
                                  "outside-through-blob", "directory-target", "junction", "extra-source-blob",
                                  "different-runtime-blob"])
def test_hugging_face_snapshot_links_only_use_regular_blobs_in_the_same_cache(pc, mode):
    source_hf = pc.home / ".cache" / "huggingface"
    old = make_model(source_hf)
    current = make_model(pc.hf_home)
    relative = Path("1_Pooling/config.json" if mode == "nested-relative" else "config.json")
    old_file = old / "snapshots" / "abcdef0" / relative
    runtime_file = current / "snapshots" / "abcdef0" / relative
    if mode == "nested-relative":
        for file in (old_file, runtime_file):
            file.parent.mkdir()
            file.write_text("pooling configuration", encoding="utf-8")
    original = old_file.read_bytes()
    old_file.unlink()
    outside = pc.home / "user-model-data"
    outside.write_bytes(original)
    blob = old / "blobs" / ("a" * 40)
    blob.parent.mkdir()
    if mode in {"directory-target", "junction"}:
        blob.mkdir()
    elif mode == "outside-through-blob":
        file_symlink(blob, outside)
    else:
        blob.write_bytes(original)
    if mode == "junction":
        if os.name != "nt":
            pytest.skip("junctions are specific to Windows")
        create_directory_link(old_file, blob)
    else:
        target = outside if mode == "outside-target" else blob
        if mode != "absolute":
            target = Path(os.path.relpath(target, old_file.parent))
        file_symlink(old_file, target)
    if mode == "extra-source-blob":
        (old / "blobs" / "user-file").touch()
    if mode in {"flattened-runtime", "different-runtime-blob"}:
        copied_blob = current / "blobs" / blob.name
        copied_blob.parent.mkdir()
        copied_blob.write_bytes(original if mode == "flattened-runtime" else b"unverified extra blob")
    write_log(pc, f"Downloading the memory model into {source_hf}...", "Her memory's search model is in place.")

    cleanup.cleanup(pc)
    # Links that point elsewhere are only unlinked, never followed (finding H): the old copy still goes then.
    removed = mode in {"relative", "nested-relative", "absolute", "flattened-runtime", "outside-target",
                       "outside-through-blob"} or (mode == "directory-target" and os.name != "nt")
    assert old.exists() is not removed
    assert runtime_file.read_bytes() == original
    assert outside.read_bytes() == original


@pytest.mark.parametrize("evidence, removed", [("legacy-download", True), ("failed", True), ("cached-only", True),
                                              ("new-installer", True), ("old-default-cache", False)])
def test_legacy_memory_cache_uses_arrival_date_instead_of_download_log(pc, monkeypatch, evidence, removed):
    old = make_model(pc.home / ".cache" / "huggingface")
    current = make_model(pc.hf_home)
    version = "v3.3.1" if evidence == "new-installer" else "v3.3.0"
    log = pc.install / "install_log.txt"
    lines = [f"Amadeus install (installer {version}) started {pc.event_time:%m/%d/%Y %H:%M:%S}"]
    when = pc.event_time.strftime("%H:%M:%S")
    if evidence != "cached-only":
        lines.append(f"{when}    Her memory's search model (about 1.2 GB) starts downloading in the background now.")
    result = ("Her memory's search model could not be downloaded right now - she fetches it at her first start."
              if evidence == "failed" else "Her memory's search model is in place.")
    lines.append(f"{when}    {result}")
    log.write_text("\n".join(lines), encoding="utf-8")
    if evidence == "old-default-cache":
        monkeypatch.setattr(cleanup, "installation_time", lambda path: pc.event_time - timedelta(days=1) if path == old else pc.event_time)
    cleanup.cleanup(pc)
    assert old.exists() is not removed
    assert current.is_dir()


def test_model_with_user_files_in_snapshot_is_kept(pc):
    source_hf = pc.home / ".cache" / "huggingface"
    old = make_model(source_hf)
    current = make_model(pc.hf_home)
    for folder in (old, current):
        (folder / "snapshots/abcdef0/my-experiment.txt").touch()
    write_log(pc, f"Downloaded the memory model into {source_hf}.")
    cleanup.cleanup(pc)
    assert (old / "snapshots/abcdef0/my-experiment.txt").is_file()


# A non-empty marker is no longer a reason to keep the old copy (finding H): her own copy is complete.
@pytest.mark.parametrize("marker, removed", [(b"", True), (b"not empty", True)])
def test_model_with_hugging_face_missing_file_markers_is_removed(pc, marker, removed):
    source_hf = pc.home / ".cache" / "huggingface"
    old = make_model(source_hf)
    make_model(pc.hf_home)
    missing = old / ".no_exist" / "abcdef0" / "adapter_config.json"
    missing.parent.mkdir(parents=True)
    missing.write_bytes(marker)
    write_log(pc, f"Downloaded the memory model into {source_hf}.")
    cleanup.cleanup(pc)
    assert old.exists() is not removed


def test_fresh_install_receipts_only_record_menu_entry_for_this_copy(pc):
    pc.receipts_only = True
    pc.menu = pc.home / "applications"
    pc.menu.mkdir()
    owned = pc.menu / "amadeus.desktop"
    owned.write_text(f"Path={pc.install / 'Amadeus-Project'}\n", encoding="utf-8")
    other = pc.menu / "amadeus-no-model.desktop"
    other.write_text(f"Path={pc.home / 'another-copy'}\n", encoding="utf-8")
    cleanup.cleanup(pc)
    receipts = json.loads((pc.install / "Amadeus-Project/.runtime/outside_installs.json").read_text())
    assert set(receipts) == {str(owned)}
    assert "sha256" in receipts[str(owned)]


def test_interrupted_tree_removal_resumes_only_after_startup(pc, monkeypatch, capsys):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    with patch.object(shutil, "rmtree", side_effect=OSError("busy")):
        cleanup.cleanup(pc)
    original_output = capsys.readouterr().out
    stage = cleanup.quarantine(prefix)
    assert stage.is_dir()
    assert not prefix.exists()
    assert "Left to remove: Conda" in original_output
    pc.apply = False
    cleanup.cleanup(pc)
    assert stage.is_dir()
    pc.apply = True
    cleanup.cleanup(pc)
    assert not stage.exists()
    assert json.loads((pc.install / "runtime/outside_cleanup.json").read_text()) == {}
    assert "Removed: Conda" in capsys.readouterr().out
    cleanup.cleanup(pc)
    assert "Removed: Conda" not in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["win-git", "win-node", "win-lfs"])
@pytest.mark.parametrize("case", ["owned", "delayed", "updated-again", "predating", "within-window", "incomplete", "no-runtime",
                                  "refused", "refused-both", "resume"])
def test_legacy_windows_tools_use_the_exact_registration_and_win_get_journal(pc, monkeypatch, capsys, kind, case):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    machine = pc.home / "Program Files"
    monkeypatch.setenv("ProgramFiles", str(machine))
    monkeypatch.delenv("ProgramW6432", raising=False)
    # Node.js's own uninstaller (msiexec) is the fallback after WinGet: give the fake PC one (also on Linux).
    system_root = pc.home / "Windows"
    (system_root / "System32").mkdir(parents=True)
    (system_root / "System32/msiexec.exe").touch()
    monkeypatch.setenv("SystemRoot", str(system_root))
    root = machine / cleanup.WINDOWS_TOOL_FOLDERS[kind]
    markers = list({"win-lfs": ("git-lfs.exe",), "win-git": ("cmd/git.exe",), "win-node": ("node.exe", "npm.cmd")}[kind])
    if kind == "win-node":
        key = "{4F69AE96-1DB2-4864-BFC5-13D73F54F2F1}"
        name, command, publisher = "Node.js", f"MsiExec.exe /I{key}", "OpenJS Foundation"
        markers.append("node_modules/npm/bin/npm-cli.js")
    else:
        key = "Git_is1" if kind == "win-git" else "{286391DE-F778-44EA-9375-1B21AAA04FF0}_is1"
        # Git LFS's Inno installer names itself "Git LFS version X" (finding K); older entries say "Git LFS".
        name = "Git version 2.56.0" if kind == "win-git" else ("Git LFS" if case == "predating" else "Git LFS version 3.7.1")
        command, publisher = f'"{root / "unins000.exe"}"', ""
        markers.extend(("unins000.exe", "unins000.dat"))
    for marker in markers[:-1] if case == "incomplete" else markers:
        file = root / marker
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"vendor file")
    current = pc.event_time
    registered = current - timedelta(days=2) if case == "predating" else current
    installed_at = current - timedelta(hours=1) if case == "within-window" else current
    monkeypatch.setattr(cleanup, "installation_time", lambda path: installed_at if path == root else current)
    entry = cleanup.Registration(key, "machine", "" if kind == "win-node" else str(root), name, "",
                                 "2.56.0", registered.strftime("%Y%m%d"), command, publisher)
    registrations = [entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: registrations)
    monkeypatch.setattr(cleanup, "winget_command", lambda: "winget.exe")
    pc.own_dev_tools_ready = case != "no-runtime"

    before, after = current - timedelta(seconds=3), current + timedelta(seconds=3)
    word = {"win-git": "Git", "win-node": "Node.js", "win-lfs": "Git LFS"}[kind]
    lines = [f"Amadeus install (installer v2) started {before - timedelta(seconds=1)}"]
    if case == "updated-again":
        lines.append(f"{after:%Y-%m-%d %H:%M:%S}  {word} already present.")
    elif kind == "win-lfs":
        lines.extend((f"{before:%Y-%m-%d %H:%M:%S}  FFmpeg already present.",
                      f"{after:%Y-%m-%d %H:%M:%S}  Git + LFS ready."))
    else:
        lines.extend((f"{before:%Y-%m-%d %H:%M:%S}  Installing {word} ... (can take a few minutes)",
                      f"{after:%Y-%m-%d %H:%M:%S}  Installed {word}."))
    (pc.install / "install_log.txt").write_text("\n".join(lines), encoding="utf-8")

    def remove(argv, **kwargs):
        if argv[0] == "winget.exe":
            assert argv == ["winget.exe", "uninstall", "--id", cleanup.WINDOWS_TOOL_IDS[kind], "--exact", "--scope",
                            "machine", "--source", "winget", "--silent", "--disable-interactivity",
                            "--accept-source-agreements"]
        else:   # WinGet failed: the tool's own uninstaller runs next in the same update (finding J)
            assert argv[1:] == (["/x", key, "/qn", "/norestart"] if kind == "win-node" else
                                ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        if case in {"refused", "refused-both", "resume"} and (argv[0] == "winget.exe" or case != "refused") and (
                case == "refused-both" or len(started) < 2):
            started.append(True)
            raise subprocess.CalledProcessError(1, argv)
        if case == "delayed":
            return  # the real uninstaller is still running in a temp copy; it finishes during the wait
        shutil.rmtree(root)
        registrations.clear()

    def finish_later(seconds):
        if root.exists():
            shutil.rmtree(root)
            registrations.clear()

    if case == "delayed":
        monkeypatch.setattr(cleanup, "VENDOR_SETTLE_SECONDS", 30)
        monkeypatch.setattr(cleanup.time, "sleep", finish_later)
    started = []
    with patch.object(cleanup.subprocess, "run", side_effect=remove) as command:
        cleanup.cleanup(pc)
        if case == "resume":
            assert root.is_dir()
            cleanup.cleanup(pc)
        expected_calls = {"resume": 3, "refused": 2, "refused-both": 2}.get(case, int(case not in {"predating", "no-runtime"}))
        assert command.call_count == expected_calls
    assert root.exists() == (case in {"predating", "no-runtime", "refused-both"})
    if root.exists() and case != "predating":
        assert f"winget uninstall --id {cleanup.WINDOWS_TOOL_IDS[kind]}" in capsys.readouterr().out


def write_mac_tools_log(pc, *lines):
    log = pc.install / "install_macos_legacy.mtime.abc123"
    log.write_text("\n".join((*lines, f"(Install log saved to: {pc.install / 'install_macos.log'})")), encoding="utf-8")
    end = pc.event_time + timedelta(minutes=20)
    os.utime(log, (end.timestamp(), end.timestamp()))


@pytest.mark.parametrize("formula", ["node", "git-lfs", "ffmpeg"])
@pytest.mark.parametrize("case", ["owned", "preclone", "dependency", "predating", "new-receipt", "failed-brew", "missing-marker"])
def test_legacy_mac_formula_cleanup_uses_receipt_date_and_preserves_dependents(pc, monkeypatch, formula, case):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "MACOS", True)
    homebrew = pc.home / "homebrew"
    monkeypatch.setattr(cleanup, "MAC_BREW_ROOTS", (homebrew,))
    monkeypatch.setattr(cleanup, "MAC_CLT", pc.home / "no Apple tools")
    brew = homebrew / "bin/brew"
    brew.parent.mkdir(parents=True)
    brew.touch()
    root = homebrew / "Cellar" / formula
    keg = root / "3.8.0"
    (keg / "bin").mkdir(parents=True)
    if case != "missing-marker":
        (keg / "bin" / formula).touch()
    stamp = pc.event_time + timedelta(days={"predating": -2, "new-receipt": 1}.get(case, 0))
    (keg / "INSTALL_RECEIPT.json").write_text(json.dumps(
        {"installed_on_request": True, "source": {"tap": "homebrew/core"}, "time": stamp.timestamp()}), encoding="utf-8")
    pc.own_dev_tools_ready = True
    if formula == "node":
        lights = ["Node.js: found yours (v3.8.0) - reusing it."] if case == "predating" else [
            "Node.js not found - installing it with Homebrew...",
            ("Node.js not found - installing the official build for this Mac (no admin password needed)..."
             if case == "failed-brew" else "Node.js ready (v3.8.0).")]
    else:
        lights = ["Git-LFS: present."] if case == "predating" else [
            "Installing Git-LFS (needed so the voice models download as real files)...",
            "(trying your Homebrew first...)", "Git-LFS ready."]
        if case != "failed-brew":
            (pc.install / "git-lfs-err.log").write_text(f"🍺  {keg}: 10 files, 1 MB\n", encoding="utf-8")
    write_mac_tools_log(pc, *lights)
    if case == "preclone":
        old_log = pc.install / "install_macos_legacy.mtime.abc123"
        old_log.write_text("\n".join(("STEP 0: How should Amadeus think?", "macOS version : 26.0",
                                      "STEP 2: Making sure the basic tools are present", *lights)), encoding="utf-8")
        end = pc.event_time + timedelta(minutes=20)
        os.utime(old_log, (end.timestamp(), end.timestamp()))

    def query(*argv):
        assert argv == (str(brew), "uses", "--installed", formula)
        return b"required-by-me" if case == "dependency" else b""

    def remove(argv, **kwargs):
        assert argv == [str(brew), "uninstall", "--force", formula]
        shutil.rmtree(root)

    with patch.object(cleanup, "mac_tool_output", side_effect=query), patch.object(cleanup.subprocess, "run", side_effect=remove) as call:
        cleanup.cleanup(pc)
        assert call.call_count == int(case not in {"predating", "dependency"})
    assert root.exists() == (case in {"predating", "dependency"})


@pytest.mark.parametrize("case", ["owned", "sudo-refused", "no-terminal", "predating", "new-receipt", "extra-file", "incomplete"])
def test_mac_clt_dates_and_retries_sudo_without_waiting_for_input_without_a_terminal(pc, monkeypatch, capsys, case):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "MACOS", True)
    monkeypatch.setattr(cleanup, "MAC_BREW_ROOTS", ())
    root = pc.home / "Library/Developer/CommandLineTools"
    monkeypatch.setattr(cleanup, "MAC_CLT", root)
    (root / "usr/bin").mkdir(parents=True)
    (root / "usr/bin/git").touch()
    if case != "incomplete":
        (root / "usr/bin/clang").touch()
    if case == "extra-file":
        (root / "added-after-install").touch()
    pc.own_dev_tools_ready = True
    write_mac_tools_log(pc, "Apple developer tools: present.")
    stamp = pc.event_time + timedelta(days={"predating": -2, "new-receipt": 1}.get(case, 0))

    def query(tool, arg, package):
        assert (tool, arg, package) == ("/usr/sbin/pkgutil", "--pkg-info-plist", cleanup.MAC_CLT_PKG)
        return plistlib.dumps({"install-time": int(stamp.timestamp())})

    def terminal(path, mode, *, buffering):
        assert (path, mode, buffering) == ("/dev/tty", "r+b", 0)
        if case == "no-terminal":
            raise OSError("no controlling terminal")
        return io.BytesIO()

    def sudo(argv, **kwargs):
        assert kwargs["stdin"] is kwargs["stdout"] is kwargs["stderr"]
        if argv == ["/usr/bin/sudo", "-v"]:
            assert kwargs["timeout"] == cleanup.SUDO_PROMPT_TIMEOUT
            if case == "sudo-refused":
                raise subprocess.CalledProcessError(1, argv)
        else:
            assert argv == ["/usr/bin/sudo", "-n", "/bin/rm", "-rf", "--", str(root)]
            shutil.rmtree(root)
        return subprocess.CompletedProcess(argv, 0)

    with patch.object(cleanup, "mac_tool_output", side_effect=query), patch.object(cleanup, "open", create=True,
            side_effect=terminal) as prompt, patch.object(cleanup.subprocess, "run", side_effect=sudo) as call:
        cleanup.cleanup(pc)
        if case == "sudo-refused":
            cleanup.cleanup(pc)
        assert prompt.call_count == {"predating": 0, "sudo-refused": 2}.get(case, 1)
        assert call.call_count == (0 if case in {"no-terminal", "predating"} else 2)
    assert root.exists() == (case in {"sudo-refused", "no-terminal", "predating"})
    output = capsys.readouterr().out
    if case in {"sudo-refused", "no-terminal"}:
        assert f"sudo /bin/rm -rf -- {cleanup.shlex.quote(str(root))}" in output
    if case == "no-terminal":
        assert "sudo needs an attached terminal" in output


@pytest.mark.parametrize("platform", ["windows", "linux", "macos"])
def test_half_finished_install_log_is_detected_without_a_project(pc, platform):
    shutil.rmtree(pc.install / "Amadeus-Project")
    assert not cleanup.has_legacy_install_log(pc.install)
    if platform == "windows":
        name = "install_log_legacy_" + "a" * 32 + ".txt"
        line = f"Amadeus install (installer v2) started {pc.event_time}\n"
    else:
        name = f"install_{platform}_legacy.mtime.abc123"
        line = " STEP 0: How should Amadeus think?\n STEP 2: Making sure the basic tools are present\n"
    log = pc.install / name
    log.write_text(line, encoding="utf-8")
    assert cleanup.has_legacy_install_log(pc.install)
    log.write_text(line + f"Install folder: {pc.home / 'somewhere else'}\n", encoding="utf-8")
    assert not cleanup.has_legacy_install_log(pc.install)


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("valid_clone", [False, True])
def test_old_temp_cleanup_uses_original_roots_and_requires_the_voice_clone_remote(pc, monkeypatch, capsys,
                                                                                   windows, valid_clone):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    old = pc.home / "original-temp"
    current = pc.install / "runtime" / "temp"
    pc.legacy_temp = [old, current]
    voice = old / "GPT-SoVITS-hf"
    (voice / ".git").mkdir(parents=True)
    current.mkdir()
    remote = ("https://huggingface.co/lj1995/GPT-SoVITS" if valid_clone else "https://example.org/my-repo")
    (voice / ".git/config").write_bytes(f'[remote "origin"]\r\n\turl = {remote}\r\n'.encode())
    (current / "GPT-SoVITS-hf").mkdir()
    (old / "node-unpack").mkdir()
    (old / "unrelated-unpack").mkdir()
    (old / "amadeus-node-unpack").mkdir()
    # Finding F8 (MH 2026-12-01): in the user's own temp folder only Amadeus's names go, never generic ones.
    generic = ["Miniconda3-latest-Windows-x86_64.exe" if windows else "Miniforge3-Linux-x86_64.sh", "node-v24.zip"]
    for name in generic:
        (old / name).write_bytes(b"the user's own download")
    names = ["amadeus-ffmpeg.zip", "amadeus-ffmpeg.zip.verified", "amadeus_defaults_123.a"]
    for name in names:
        (old / name).write_bytes(b"fixture")
        (current / name).touch()
    pc.apply = False
    cleanup.cleanup(pc)
    assert voice.exists() and (old / names[0]).is_file()
    pc.apply = True
    cleanup.cleanup(pc)
    output = capsys.readouterr().out
    assert voice.exists() is not valid_clone
    assert (old / "unrelated-unpack").is_dir() and (old / "node-unpack").is_dir()
    assert not (old / "amadeus-node-unpack").exists()
    assert all((old / name).is_file() for name in generic)
    for name in names:
        assert not (old / name).exists() and (current / name).exists()
        assert f"Removed: old installer temporary files (0.00 GB, {old / name})" in output
    if valid_clone:
        assert "Removed: old GPT-SoVITS voice-model clone" in output


@pytest.mark.parametrize("kind", ["win-git", "win-node"])
def test_windows_per_user_winget_git_and_node_need_no_elevation_after_an_overwritten_log(pc, monkeypatch, kind):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    pc.own_dev_tools_ready = True
    local = pc.home / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    path = local / "Programs" / cleanup.WINDOWS_TOOL_FOLDERS[kind]
    path.mkdir(parents=True)
    key = "Git_is1" if kind == "win-git" else "{4F69AE96-1DB2-4864-BFC5-13D73F54F2F1}"
    command = f'"{path / "unins000.exe"}"' if kind == "win-git" else f"MsiExec.exe /I{key}"
    name = "Git version 2.53" if kind == "win-git" else "Node.js"
    entry = cleanup.Registration(key, "user", str(path), name, cleanup.WINDOWS_TOOL_IDS[kind], "1.0", "", command)
    registrations = [entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: registrations)
    monkeypatch.setattr(cleanup, "winget_command", lambda: "winget.exe")
    write_log(pc, f"{name} already present.")

    def vendor(args, **kwargs):
        assert args[2:7] == ["--id", cleanup.WINDOWS_TOOL_IDS[kind], "--exact", "--scope", "user"]
        shutil.rmtree(path)
        registrations.clear()

    with patch.object(cleanup, "run_elevated_cleanup") as elevate, patch.object(subprocess, "run", side_effect=vendor) as run:
        cleanup.cleanup(pc)
        elevate.assert_not_called()
        run.assert_called_once()
    assert not path.exists()


@pytest.mark.parametrize("windows", [False, True])
def test_migration_dates_same_named_envs_and_tools_and_cleans_only_later_envs_in_a_user_conda(pc, monkeypatch, capsys,
                                                                                             windows):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    prefix = make_conda(pc, "anaconda3")
    # Her own env outside ("amadeus", 5 h ago) and her old tools folder date her arrival (own_outside_marks):
    # only what is more than 6 h older than that is the user's.
    old = pc.event_time - timedelta(hours=12)
    recent = pc.event_time - timedelta(hours=5)
    (prefix / "conda-meta/history").write_text(f"==> {old} <==\n", encoding="utf-8")
    if windows:
        (prefix / "Scripts").mkdir()
        (prefix / "Scripts/conda.exe").touch()
    older = prefix / "envs/amadeus-cm"
    later = prefix / "envs/amadeus"
    for folder, stamp in ((older, old), (later, recent)):
        (folder / "conda-meta").mkdir(parents=True)
        (folder / "conda-meta/history").write_text(f"==> {stamp} <==\n", encoding="utf-8")
    replacement = pc.install / "runtime/envs/amadeus" / ("python.exe" if windows else "bin/python")
    replacement.parent.mkdir(parents=True)
    replacement.touch()
    tools = pc.home / ".amadeus-tools"
    node, archive = tools / "node", tools / "git-lfs-unpack"
    node.mkdir(parents=True)
    archive.mkdir()
    (node / "important").touch()
    monkeypatch.setattr(cleanup, "installation_time",
                        lambda path: recent if path == node else history_birth(path, pc.event_time))
    assert cleanup.first_arrival(pc.install, pc.home) == recent
    assert set(cleanup.migration_paths(pc.install, pc.home)) == {("env", later)}
    cleanup.cleanup(pc)
    assert prefix.is_dir() and older.is_dir() and not node.exists()
    assert replacement.is_file() and not later.exists() and not archive.exists()
    output = capsys.readouterr().out
    assert f"Kept: Amadeus Conda environment ({older})" in output
    assert f"Removed: legacy Amadeus tool (0.00 GB, {node})" in output
    assert f"Removed: legacy Amadeus tool (0.00 GB, {archive})" in output


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("case", ["older-lfs", "recent-lfs", "custom-filter"])
def test_global_git_lfs_cleanup_preserves_user_tools_and_other_config(pc, monkeypatch, windows, case):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    binary = pc.home / "bin" / ("git-lfs.exe" if windows else "git-lfs")
    binary.parent.mkdir()
    binary.touch()
    old = pc.event_time - timedelta(hours=7)
    monkeypatch.setattr(cleanup, "installation_time",
                        lambda path: old if path == binary and case == "older-lfs" else pc.event_time)
    config = pc.home / ".gitconfig"
    unrelated = b"[core]\r\n\tignorecase = true\r\n"
    after = b"# user comment\r\n[clone]\r\n\tdefaultRemoteName = origin\r\n"
    block = b'[filter "lfs"]\r\n\tclean = git-lfs clean -- %f\r\n\tsmudge = git-lfs smudge -- %f\r\n'
    block += b"\tprocess = git-lfs filter-process\r\n\trequired = true\r\n"
    if case == "custom-filter":
        block += b"\textra = my-setting\r\n"
    before = unrelated + block + after
    config.write_bytes(before)
    cleanup.cleanup(pc)
    assert config.read_bytes() == (unrelated + after if case == "recent-lfs" else before)


@pytest.mark.parametrize("predating_config", [False, True])
def test_retained_conda_drops_generated_settings_but_keeps_channels_and_tos_that_predate_amadeus(
        pc, monkeypatch, predating_config):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc, "miniforge3")
    user = prefix / "envs" / "experiments"
    user.mkdir(parents=True)
    config = pc.home / ".condarc"
    config.write_bytes((cleanup.MINIFORGE_CHANNELS + "notify_outdated_conda: false\nchannel_priority: strict\n").encode())
    if predating_config:
        old = pc.event_time - timedelta(days=1)
        monkeypatch.setattr(cleanup, "installation_time", lambda path: old if path == config else pc.event_time)
    url = "https://repo.anaconda.com/pkgs/main"
    folder = pc.home / ".conda/tos" / cleanup.conda_tos_folder(url)
    folder.mkdir(parents=True)
    for version, delta in [(1, timedelta(days=1)), (2, timedelta())]:
        (folder / f"{version}.json").write_text(json.dumps({
            "version": version, "text": "", "support": "", "base_url": url, "tos_accepted": True,
            "acceptance_timestamp": (pc.event_time - delta).isoformat(),
        }), encoding="utf-8")
    cleanup.cleanup(pc)
    assert user.is_dir()
    keep = cleanup.MINIFORGE_CHANNELS if predating_config else ""
    assert config.read_bytes() == (keep + "channel_priority: strict\n").encode()
    assert {path.name for path in folder.iterdir()} == {"1.json"}


def test_late_cleanup_is_wired_after_move_commits_and_startup_checks():
    windows = (ROOT / "scripts/install_windows.ps1").read_text(encoding="utf-8-sig")
    assert windows.index("$OriginalInstallTemp =") < windows.index("Start-InstallScratch $Layout")
    assert windows.index("--remember-first-arrival") < windows.index("Save-RuntimePaths $proj $amPy")
    assert windows.index("Save-RuntimePaths $proj $amPy") < windows.index("\n    Invoke-OutsideCleanup\n")
    invocation = windows.split("function Invoke-OutsideCleanup", 1)[1].split("function Show-InstallSummary", 1)[0]
    assert "'--legacy-temp', $OriginalInstallTemp" in invocation
    assert invocation.index("--has-old-amadeus-items") < invocation.index("'--receipts-only'") < invocation.index("Test-CleanupStartup")
    assert invocation.index("Test-CleanupStartup") < invocation.index("'--apply'") < invocation.index("& $amPy -I -B $helper @arguments")
    assert "Test-PrivateDevTools" in invocation
    private_tools = windows.split("function Test-PrivateDevTools", 1)[1].split("function Invoke-OutsideCleanup", 1)[0]
    assert "Join-Path $ToolsDir $_" in private_tools and "Get-Command" not in private_tools
    assert "@arguments 2>&1" in invocation and "[System.Management.Automation.ErrorRecord]" in invocation
    assert "Write-LogOnly ($_.ToString())" in invocation
    for platform in ("linux", "macos"):
        unix = (ROOT / f"scripts/install_{platform}.sh").read_text(encoding="utf-8")
        assert unix.index('ORIGINAL_INSTALL_TEMP="$(') < unix.index('TMP="$INSTALL_SCRATCH/temp"')
        assert '"$TMP/GPT-SoVITS-hf"' not in unix
        assert unix.index("\nremember_first_arrival\n") < unix.index("\nwrite_runtime ||")
        if platform == "linux":
            assert unix.index("\nremember_first_arrival\n") < unix.index("\nif write_menu_entries")
        assert unix.index("\nwrite_runtime ||") < unix.index("\nretire_outside_installs\n")
        invocation = unix.split("retire_outside_installs() {", 1)[1].split("\n}\n", 1)[0]
        assert '--legacy-temp "$ORIGINAL_INSTALL_TEMP"' in invocation
        assert invocation.index("cleanup_startup_check") < invocation.index("--apply") < invocation.index('"$helper" \\')
        assert invocation.index("--has-old-amadeus-items") < invocation.index("--receipts-only") < invocation.index("cleanup_startup_check")
        assert "private_dev_tools_ready" in invocation
        assert '2>>"$INSTALL_LOG"' in invocation


def test_installers_use_verified_flattening_for_legacy_embedder_copy():
    windows = (ROOT / "scripts/install_windows.ps1").read_text(encoding="utf-8-sig")
    move = windows.split("function Invoke-RuntimeMove", 1)[1].split("function ", 1)[0]
    assert move.index("--copy-embedder") < move.index("[IO.Directory]::Move($stage, $move.To)")
    assert (windows.index("$amPy = Env-Python $EnvApp") < windows.index("Invoke-RuntimeMove $embedMove")
            < windows.index("Start-EmbedModelDownload $activeMemoryVenv"))
    for platform in ("linux", "macos"):
        unix = (ROOT / f"scripts/install_{platform}.sh").read_text(encoding="utf-8")
        assert 'helper="$PROJ/scripts/installer_cleanup.py"' in unix
        assert '"$helper" --copy-embedder "$2" "$3"' in unix
        assert 'move_python copy-embedder "$from" "$stage" && mv "$stage" "$to"' in unix


@pytest.mark.parametrize("user_line", [False, True])
def test_registry_drops_only_lines_for_the_removed_prefix_and_tools(pc, user_line):
    prefix = pc.home / "miniforge3"
    registry = pc.home / ".conda" / "environments.txt"
    registry.parent.mkdir()
    ours = [prefix / "envs" / "amadeus", prefix / "envs" / "GPTSoVITS", pc.home / ".amadeus-tools" / "basics"]
    other = pc.home / "research" / "envs" / "mine"
    lines = [*ours, *([other] if user_line else [])]
    registry.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    cleanup.prune_conda_env_registry(prefix, {}, pc.home)
    if user_line:
        assert registry.read_text(encoding="utf-8") == f"{other}\n"
    else:
        assert not registry.exists() and not registry.parent.exists()


@pytest.mark.parametrize("windows", [False, True])
def test_conda_download_build_date_is_not_an_install_date(pc, monkeypatch, capsys, windows):
    # Miniconda/Miniforge installers ship a history whose first entry is the date the download was BUILT.
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    prefix = make_conda(pc)
    built = pc.event_time - timedelta(days=25)
    (prefix / "conda-meta/history").write_text(
        f"==> {built} <==\n# cmd: constructor /tmp/tmp.abc/Miniforge3/ --platform linux-64\n", encoding="utf-8")
    monkeypatch.setattr(cleanup, "installation_time", lambda path: pc.event_time)
    cleanup.cleanup(pc)
    assert not prefix.is_dir()
    assert "Removed: Conda" in capsys.readouterr().out


def test_dead_conda_registry_lines_go_and_an_empty_registry_folder_is_removed(tmp_path):
    home = tmp_path / "home"
    registry = home / ".conda" / "environments.txt"
    registry.parent.mkdir(parents=True)
    alive = tmp_path / "users-own-env"
    alive.mkdir()
    unplugged = tmp_path / "usb-drive" / "envs" / "mine"   # missing, but not in an old Amadeus place: kept
    old = home / "miniconda3" / "envs" / "amadeus"         # inside the removed old Miniconda
    registry.write_text(f"{old}\n{alive}\n{unplugged}\n", encoding="utf-8")
    cleanup.tidy_conda_env_registry(home)
    assert registry.read_text(encoding="utf-8").splitlines() == [str(alive), str(unplugged)]
    registry.write_text(f"{old}\n", encoding="utf-8")
    cleanup.tidy_conda_env_registry(home)
    assert not (home / ".conda").exists()


def test_empty_hf_cache_shell_is_removed_but_never_one_with_a_model(tmp_path, capsys):
    home = tmp_path / "home"
    hub = home / ".cache" / "huggingface" / "hub"
    (hub / ".locks" / f"{cleanup.MODEL}").mkdir(parents=True)
    (hub / "blobs").mkdir()
    (hub / "CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55\n", encoding="utf-8")
    other = home / ".cache" / "pip"
    other.mkdir()
    cleanup.tidy_empty_hf_cache(home)
    assert not (home / ".cache" / "huggingface").exists()
    assert other.is_dir()                       # ~/.cache stays while anything else is in it
    (hub / "models--someone--else").mkdir(parents=True)
    cleanup.tidy_empty_hf_cache(home)
    assert (hub / "models--someone--else").is_dir()
    (hub / "models--someone--else").rmdir()
    (hub / "blobs").mkdir()
    (hub / "blobs" / "abc").write_bytes(b"weights")
    cleanup.tidy_empty_hf_cache(home)
    assert (hub / "blobs" / "abc").is_file()
    # Why it stayed goes to the install log (stderr), so a Sandbox run shows what blocks it.
    err = capsys.readouterr().err
    assert "models--someone--else" in err and "holds 7 bytes" in err


def test_registry_lines_for_her_own_install_go_too(tmp_path):
    home, install = tmp_path / "home", tmp_path / "Amadeus"
    (install / "runtime" / "miniconda3").mkdir(parents=True)
    registry = home / ".conda" / "environments.txt"
    registry.parent.mkdir(parents=True)
    registry.write_text(f"{install / 'runtime' / 'miniconda3'}\n\n", encoding="utf-8")
    cleanup.tidy_conda_env_registry(home, install)
    assert not (home / ".conda").exists()


def test_tree_removal_deletes_read_only_files(tmp_path):
    clone = tmp_path / "GPT-SoVITS-hf"
    pack = clone / ".git" / "objects" / "pack"
    pack.mkdir(parents=True)
    index = pack / "pack-1.idx"
    index.write_bytes(b"git")
    os.chmod(index, stat.S_IREAD)
    cleanup.remove_tree(clone)
    assert not clone.exists()


def test_blank_registry_with_an_emptied_package_cache_goes_too(tmp_path):
    # Seen in the Sandbox: environments.txt holding one blank line next to ~/.conda/pkgs emptied by the cache clean.
    home = tmp_path / "home"
    conda = home / ".conda"
    (conda / "pkgs" / "cache").mkdir(parents=True)
    (conda / "environments.txt").write_text("\n", encoding="utf-8")
    cleanup.tidy_conda_env_registry(home, tmp_path / "Amadeus")
    assert not conda.exists()
    (conda / "pkgs").mkdir(parents=True)          # no registry at all, only the emptied cache
    cleanup.tidy_conda_env_registry(home, tmp_path / "Amadeus")
    assert not conda.exists()
    (conda / "pkgs").mkdir(parents=True)
    (conda / "pkgs" / "urls.txt").write_text("https://example/pkg\n", encoding="utf-8")  # something real stays
    (conda / "environments.txt").write_text("\n", encoding="utf-8")
    cleanup.tidy_conda_env_registry(home, tmp_path / "Amadeus")
    assert (conda / "pkgs" / "urls.txt").is_file()


def test_fresh_install_drops_her_base_from_the_conda_registry(pc):
    # Seen in the Sandbox: her Miniconda's installer registers its base in ~\.conda on a fresh install, where the
    # cleanup runs in receipts-only mode.
    pc.receipts_only = True
    pc.apply = False
    registry = pc.home / ".conda" / "environments.txt"
    registry.parent.mkdir()
    registry.write_text(f"{pc.install / 'runtime' / 'miniconda3'}\n", encoding="utf-8")
    cleanup.cleanup(pc)
    assert not (pc.home / ".conda").exists()


def tos_record(folder, accepted):
    url = "https://repo.anaconda.com/pkgs/main"
    hashed = folder / "tos" / cleanup.conda_tos_folder(url)
    hashed.mkdir(parents=True, exist_ok=True)
    record = hashed / "1752577200.0.json"
    record.write_text(json.dumps({"version": 1, "text": "", "support": "", "base_url": url, "tos_accepted": True,
                                  "acceptance_timestamp": accepted.isoformat()}), encoding="utf-8")
    return record


def test_terms_folder_names_match_real_conda_records():
    # Folder names copied from a real Sandbox install (v340 round v1): conda-anaconda-tos hashes the channel's
    # location + name with no slash between them. The old "repo.anaconda.com/pkgs/main" guess never matched, so her
    # own records stayed in ~\.conda after every fresh install.
    assert {url.rsplit("/", 1)[1]: cleanup.conda_tos_folder(url) for url in (
        "https://repo.anaconda.com/pkgs/main", "https://repo.anaconda.com/pkgs/r",
        "https://repo.anaconda.com/pkgs/msys2")} == {
        "main": "3c9d068aa053e2a1c4313fe3391b7a8ee57c4fbd09c4e8aeae49ef333a740150",
        "r": "8c054ac91082b2ed4862701ed278dc96a78db796db69dedc296e13baab307527",
        "msys2": "af083a5740bb2f49d127a362ef07b9491dd648014948bcd835b4bdf0a1ca3b9f",
    }


def test_fresh_install_drops_real_shaped_terms_records(tmp_path, monkeypatch):
    home, install = tmp_path / "home", tmp_path / "Amadeus"
    conda = home / ".conda"
    arrived = datetime.now() - timedelta(minutes=1)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    for name, folder in (("main", "3c9d068aa053e2a1c4313fe3391b7a8ee57c4fbd09c4e8aeae49ef333a740150"),
                         ("r", "8c054ac91082b2ed4862701ed278dc96a78db796db69dedc296e13baab307527"),
                         ("msys2", "af083a5740bb2f49d127a362ef07b9491dd648014948bcd835b4bdf0a1ca3b9f")):
        (conda / "tos" / folder).mkdir(parents=True)
        (conda / "tos" / folder / "1752577200.0.json").write_text(json.dumps({
            "version": "2025-07-15T11:00:00Z", "text": "ANACONDA TERMS OF SERVICE",
            "support": "https://support.anaconda.com/", "base_url": f"https://repo.anaconda.com/pkgs/{name}",
            "tos_accepted": True, "acceptance_timestamp": stamp}, separators=(",", ":")), encoding="utf-8")
    (conda / "environments.txt").write_text("", encoding="utf-8")
    monkeypatch.setattr(cleanup, "installation_time", lambda path: datetime.now())
    cleanup.tidy_conda_env_registry(home, install, arrived)
    assert not conda.exists()


def test_parse_date_converts_a_zoned_stamp_to_local_time():
    utc = datetime(2026, 12, 1, 4, 34, 31, tzinfo=timezone.utc)
    assert cleanup.parse_date("2026-12-01T04:34:31Z") == utc.astimezone().replace(tzinfo=None)
    assert cleanup.parse_date("2026-12-01T12:34:31") == datetime(2026, 12, 1, 12, 34, 31)


def test_fresh_install_drops_its_own_terms_records_written_in_utc(tmp_path, monkeypatch):
    # rz9 (Sandbox, UTC+8): her Miniconda's terms step wrote acceptance_timestamp "...04:34:31Z" one minute after she
    # arrived at 12:33 local; read as 04:34 LOCAL it looked 8 h older than her arrival and was kept.
    home, install = tmp_path / "home", tmp_path / "Amadeus"
    conda = home / ".conda"
    arrived = datetime.now() - timedelta(minutes=1)
    record = tos_record(conda, datetime.now(timezone.utc))
    assert record.read_text(encoding="utf-8").count("+00:00") == 1
    (conda / "environments.txt").write_text("", encoding="utf-8")
    monkeypatch.setattr(cleanup, "installation_time", lambda path: datetime.now())
    cleanup.tidy_conda_env_registry(home, install, arrived)
    assert not conda.exists()


def test_conda_usage_tokens_and_terms_records_go_unless_they_predate_amadeus(tmp_path, monkeypatch):
    # Seen in the Sandbox after a v2.1.1 install: ~\.conda held aau_token(+_host) and tos\<hash>\<time>.json.
    home, install = tmp_path / "home", tmp_path / "Amadeus"
    conda = home / ".conda"
    arrived = datetime.now() - timedelta(days=1)
    tos_record(conda, datetime.now())
    (conda / "aau_token").write_text("x" * 22, encoding="utf-8")
    (conda / "aau_token_host").write_text("y" * 8, encoding="utf-8")
    (conda / "environments.txt").write_text("\n", encoding="utf-8")
    monkeypatch.setattr(cleanup, "installation_time", lambda path: datetime.now())
    cleanup.tidy_conda_env_registry(home, install, arrived)
    assert not conda.exists()
    # The same files from the user's own Conda, from before Amadeus arrived, stay.
    old = arrived - timedelta(days=30)
    record = tos_record(conda, old)
    (conda / "aau_token").write_text("x" * 22, encoding="utf-8")
    monkeypatch.setattr(cleanup, "installation_time", lambda path: old)
    monkeypatch.setattr(cleanup, "timestamp_date", lambda value: old)
    cleanup.tidy_conda_env_registry(home, install, arrived)
    assert (conda / "aau_token").is_file() and record.is_file()


def test_hf_shared_blob_store_bookkeeping_alone_does_not_keep_the_cache(tmp_path):
    # Sandbox v3.4.0 q2: huggingface_hub's shared blob store left its layout marker and per-payload `.refs` lists.
    home = tmp_path / "home"
    hub = home / ".cache" / "huggingface" / "hub"
    store = hub / "blobs"
    payload = "ab" + "c" * 62
    (store / payload[:2]).mkdir(parents=True)
    (store / ".huggingface-shared-blobs").write_text("1\n", encoding="utf-8")
    (store / payload[:2] / f"{payload}.refs").write_text("models--Qwen--x/blobs/e1\n", encoding="utf-8")
    (store / payload[:2] / f"{payload}.lock").write_bytes(b"")
    (hub / "CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55\n", encoding="utf-8")
    (store / payload[:2] / payload).write_bytes(b"weights")          # a payload is still there: keep everything
    cleanup.tidy_empty_hf_cache(home)
    assert (store / payload[:2] / payload).is_file()
    (store / payload[:2] / payload).unlink()                          # only bookkeeping left: the shell goes
    cleanup.tidy_empty_hf_cache(home)
    assert not (home / ".cache").exists()


def test_hf_home_goes_with_only_huggingface_hubs_own_registry_cache_left(tmp_path):
    # Sandbox v3.4.0 q4: huggingface_hub writes .agent_harnesses.json next to hub/ (a daily-refreshed registry).
    home = tmp_path / "home"
    root = home / ".cache" / "huggingface"
    (root / "hub" / ".locks").mkdir(parents=True)
    (root / ".agent_harnesses.json").write_text("{}", encoding="utf-8")
    cleanup.tidy_empty_hf_cache(home)
    assert not (home / ".cache").exists()
    # A later run whose hub/ is already gone still tidies the registry cache ...
    root.mkdir(parents=True)
    (root / ".agent_harnesses.json").write_text("{}", encoding="utf-8")
    cleanup.tidy_empty_hf_cache(home)
    assert not root.exists()
    # ... but never a folder with anything of the user's in it (here a sign-in token).
    root.mkdir(parents=True)
    (root / ".agent_harnesses.json").write_text("{}", encoding="utf-8")
    (root / "token").write_text("hf_x", encoding="utf-8")
    cleanup.tidy_empty_hf_cache(home)
    assert (root / "token").is_file() and (root / ".agent_harnesses.json").is_file()
