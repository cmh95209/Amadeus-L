"""Fake-PC coverage for the installers' final outside cleanup pass."""
from dataclasses import replace
from datetime import datetime, timedelta
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("amadeus_installer_cleanup", ROOT / "scripts/installer_cleanup.py")
cleanup = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = cleanup
SPEC.loader.exec_module(cleanup)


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
    monkeypatch.setattr(cleanup, "installation_time", lambda path: event_time)
    monkeypatch.setattr(cleanup, "VENDOR_SETTLE_SECONDS", 0)
    monkeypatch.setattr(cleanup, "windows_nsis_effects", lambda path, entry: [f"HKCU\\Uninstall\\{entry.key}"])
    monkeypatch.setattr(cleanup, "ffmpeg_archive_inventory", lambda version: {
        Path(f"ffmpeg-{version}-full_build/bin/ffmpeg.exe"): (0, 0),
        Path(f"ffmpeg-{version}-full_build/bin/ffprobe.exe"): (0, 0),
    })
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


@pytest.mark.parametrize("tail_size", [200, 1024 * 1024])
def test_ffmpeg_inventory_reads_only_the_publisher_zip_tail(monkeypatch, tail_size):
    stream = io.BytesIO()
    contents = b"archive members and file data" * 100
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("ffmpeg-9.1-full_build/bin/ffmpeg.exe", contents)
    archive = stream.getvalue()
    end = len(archive) - 1
    tail_start = max(0, len(archive) - tail_size)
    requests = []
    monkeypatch.setattr(cleanup, "ARCHIVE_TAIL", tail_size)

    class Response(io.BytesIO):
        status = 206

        def geturl(self):
            return "https://release-assets.githubusercontent.com/asset"

    def get_tail(request, timeout):
        assert request.full_url.endswith("/9.1/ffmpeg-9.1-full_build.zip")
        range_header = request.get_header("Range")
        requests.append(range_header)
        start, last = map(int, range_header.removeprefix("bytes=").split("-"))
        reply = Response(archive[start:last + 1])
        reply.headers = {"Content-Range": f"bytes {start}-{last}/{len(archive)}"}
        return reply

    monkeypatch.setattr(cleanup, "urlopen", get_tail)
    inventory = cleanup.ffmpeg_archive_inventory("9.1")
    assert inventory[Path("ffmpeg-9.1-full_build/bin/ffmpeg.exe")][0] == len(contents)
    assert requests == ["bytes=0-0", f"bytes={tail_start}-{end}"]


@pytest.mark.parametrize("failure", ["offline", "host", "status", "bounds", "length", "total"])
def test_ffmpeg_inventory_rejects_invalid_range_responses(monkeypatch, failure):
    class Response(io.BytesIO):
        status = 200 if failure == "status" else 206

        def geturl(self):
            return "https://untrusted.test/asset" if failure == "host" else "https://release-assets.githubusercontent.com/asset"

    def bad_reply(request, timeout):
        if failure == "offline":
            raise OSError("offline")
        if request.get_header("Range") == "bytes=0-0":
            reply = Response(b"" if failure == "length" else b"p")
            header = "bytes 1-1/2000" if failure == "bounds" else "bytes 0-0/2000"
        else:
            assert failure == "total"
            reply = Response(b"x" * 2000)
            header = "bytes 0-1999/2001"
        reply.headers = {"Content-Range": header}
        return reply

    monkeypatch.setattr(cleanup, "urlopen", bad_reply)
    with pytest.raises(ValueError, match="publisher"):
        cleanup.ffmpeg_archive_inventory("9.1")


WINDOWS_RELEASE_LOG_VERSIONS = (
    ("v1.0", "v2"), ("v1.1", "v2"), ("v2.0", "v4.11"), ("v2.1", "v4.12"),
    ("v2.1.1", "v4.12.1"), ("v3.0", "v4.13"), ("v3.0.1", "v4.13.4"), ("v3.0.2", "v4.13.4"),
    ("v3.0.3", "v4.13.4"), ("v3.1.0", "v4.13.4"), ("v3.1.1", "v3.1.1"),
    ("v3.2.0", "v3.2.0"), ("v3.2.1", "v3.2.1"), ("v3.3.0", "v3.3.0"),
)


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
    (meta / "history").write_text("==> 2025-01-01 12:00:00 <==\n# cmd: constructor\n+main::conda-25-1\n", encoding="utf-8")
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


@pytest.mark.parametrize("shell", ["bash", "zsh"])
@pytest.mark.parametrize("evidence", ["owned", "later-prefix", "changed-block"])
def test_undated_unix_conda_checks_birth_and_removes_only_the_stock_shell_block(pc, monkeypatch, shell, evidence):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc, "miniforge3")
    info = prefix / ".installer.info"
    info.write_text(json.dumps({"name": "Miniforge3", "version": "26.9.4-1", "type": "sh"}), encoding="utf-8")
    event = cleanup.Event("conda", prefix, pc.event_time, product="Miniforge3", unix_undated=True,
                          shell_init=True, notify_setting=True)
    monkeypatch.setattr(cleanup, "archived_events", lambda *args: [event])
    if evidence == "later-prefix":
        monkeypatch.setattr(cleanup, "installation_time", lambda path: pc.event_time + timedelta(days=1))
    rc = pc.home / f".{shell}rc"
    block = cleanup.conda_init_block(prefix, shell)
    if evidence == "changed-block":
        block = block.replace("unset __conda_setup", "unset __conda_setup # custom")
    before = "# My preferences\n" + block + "alias ls='ls -a'\n"
    rc.write_bytes(before.encode("utf-8"))
    cleanup.cleanup(pc)
    assert prefix.exists() == (evidence != "owned")
    assert rc.read_text(encoding="utf-8") == ("# My preferences\nalias ls='ls -a'\n" if evidence == "owned" else before)


@pytest.mark.parametrize("evidence, removed", [("matching", True), ("missing", False), ("copied", False), ("reinstall", False)])
def test_unix_conda_requires_current_install_evidence(pc, monkeypatch, evidence, removed):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc, "miniforge3")
    if evidence != "missing":
        owner = pc.home / "OtherAmadeus" if evidence == "copied" else None
        # Unix absolute paths start with /, while these portable fixtures can run on Windows too.
        write_log(pc, f"Installing Miniconda into {prefix} ...", f"Using conda: {prefix}/Scripts/conda.exe", owner=owner)
    if evidence == "reinstall":
        monkeypatch.setattr(cleanup, "installation_time", lambda path: pc.event_time + timedelta(days=1))
    cleanup.cleanup(pc)
    assert prefix.exists() is not removed


@pytest.mark.skipif(os.name == "nt", reason="uses native Unix legacy paths and links")
@pytest.mark.parametrize("platform,shell", [("linux", "bash"), ("macos", "zsh")])
@pytest.mark.parametrize("evidence", ["stock", "copied", "reinstalled", "user-config"])
def test_bannerless_miniforge_archive_drives_planning_and_conda_cleanup(pc, monkeypatch, platform, shell, evidence):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc, "miniforge3")
    identity = {"name": "Miniforge3", "version": "26.9.4-1", "type": "sh", "platform": f"{platform}-64"}
    (prefix / ".installer.info").write_text(json.dumps(identity), encoding="utf-8")
    runtime = pc.install / "runtime"
    active = pc.active_conda.parent.parent
    (active / ".installer.info").write_text(json.dumps(identity), encoding="utf-8")
    for root in (active, prefix):
        (root / "micromamba").write_bytes(b"stock bootstrap")
    (prefix / "_conda").symlink_to(prefix / "micromamba")
    archived = pc.install / f"install_{platform}_legacy.mtime.123abc"
    owner = pc.install if evidence != "copied" else pc.home / "other"
    archived.write_text(f"  Miniforge installed at {prefix}.\n  {cleanup.LEGACY_SHELL_INIT}\n"
                        f"(Install log saved to: {owner / f'install_{platform}.log'})\n"
                        f"  Install log also copied to: {owner / 'Amadeus-Project/logs/install_log.txt'}\n",
                        encoding="utf-8")
    os.utime(archived, (pc.event_time.timestamp(), pc.event_time.timestamp()))
    if evidence == "reinstalled":
        monkeypatch.setattr(cleanup, "installation_time", lambda path: pc.event_time + timedelta(days=1))
    assert cleanup.verified_legacy_conda_roots(pc.install, pc.home) == (
        [prefix] if evidence in {"stock", "user-config"} else [])

    channels = ("channels:\n  - conda-forge\nmirrored_channels:\n  conda-forge:\n"
                "    - https://conda.anaconda.org/conda-forge\n    - https://prefix.dev/conda-forge\n")
    (prefix / ".condarc").write_text(channels, encoding="utf-8")
    config = pc.home / ".condarc"
    preferences = channels + "\nnotify_outdated_conda: false\n"
    if evidence == "user-config":
        preferences += "envs_dirs:\n  - /user/work\n"
    config.write_text(preferences, encoding="utf-8")
    rc = pc.home / f".{shell}rc"
    initial = f"# my configuration\n{cleanup.conda_init_block(prefix, shell)}alias ll='ls -l'\n"
    rc.write_text(initial, encoding="utf-8")
    env = runtime / "envs/amadeus"
    env.mkdir(parents=True)
    (env / "keep").touch()
    old_env = prefix / "envs/amadeus"
    old_env.parent.mkdir()
    old_env.symlink_to(env, target_is_directory=True)
    (runtime / "env_links.txt").write_text(f"{old_env}\n{env}\n", encoding="utf-8")

    cleanup.cleanup(pc)
    assert (env / "keep").is_file()
    assert prefix.exists() == (evidence != "stock")
    if evidence == "stock":
        assert not config.exists()
        assert rc.read_text() == "# my configuration\nalias ll='ls -l'\n"
    else:
        assert config.read_text() == preferences and rc.read_text() == initial and old_env.is_symlink()


@pytest.mark.parametrize("platform", ["windows", "linux", "macos"])
@pytest.mark.parametrize("evidence", ["owned", "prefix-command", "changed-later", "created-later", "other-command",
                                      "other-prefix", "wrong-suffix", "old-runtime-record", "startup-failed", "interrupted"])
def test_failed_env_move_leftovers_require_install_history_and_a_smoked_replacement(pc, monkeypatch, platform, evidence):
    windows = platform == "windows"
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    prefix = make_conda(pc, "miniconda3" if windows else "miniforge3")
    event_time = pc.event_time
    finished = event_time + timedelta(minutes=20)
    registrations = []
    if windows:
        entry = make_nsis(pc, prefix)
        registrations.append(entry)
        old_log = pc.install / ("install_log_legacy_" + "a" * 32 + ".txt")
        start = event_time - timedelta(minutes=1)
        old_log.write_text(
            f"Amadeus install (installer v4.12.1) started {start}\n"
            f"{event_time:%H:%M:%S}  Installed Miniconda.\n"
            f"{event_time:%H:%M:%S}  Using conda: {prefix}/Scripts/conda.exe\n"
            f"{finished:%H:%M:%S}  (Install log saved to: {pc.install / 'install_log.txt'})\n",
            encoding="utf-8")
        assert list(cleanup.archived_events(pc.install, pc.install / "Amadeus-Project", pc.home))[-1].install_finished == finished
    else:
        (prefix / ".installer.info").write_text(json.dumps({"name": "Miniforge3", "version": "26.9.4-1", "type": "sh"}),
                                                 encoding="utf-8")
        event = cleanup.Event("conda", prefix, finished, product="Miniforge3", unix_undated=True)
        monkeypatch.setattr(cleanup, "archived_events", lambda *args: [event])
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: registrations)

    name = "amadeus-cm" if evidence == "wrong-suffix" else "amadeus-cm-project"
    runtime = pc.install / "runtime"
    config = pc.install / "Amadeus-Project" / ".runtime"
    (config / "env_suffix.txt").write_text("-project", encoding="utf-8")
    old_env = prefix / "envs" / name
    history = old_env / "conda-meta/history"
    history.parent.mkdir(parents=True)
    conda = prefix / ("Scripts/conda-script.py" if windows else "bin/conda")
    if evidence == "other-prefix":
        conda = pc.home / "other" / conda.name
    command = f'{conda} create -p "{old_env}"' if evidence == "prefix-command" else f"{conda} create -n {name}"
    if evidence == "other-command":
        command = command.replace(" create ", " install ")
    command += " python=3.13 -y" + (" -q" if not windows else "")
    created = finished + timedelta(minutes=1) if evidence == "created-later" else event_time + timedelta(minutes=2)
    contents = f"==> {created} <==\n# cmd: {command}\n+python-3.13-0\n"
    if evidence == "changed-later":
        contents += f"\n==> {finished + timedelta(days=1)} <==\n# cmd: {conda} install scipy\n"
    history.write_text(contents, encoding="utf-8")
    python = "python.exe" if windows else "bin/python"
    replacement = runtime / "envs" / name / python
    replacement.parent.mkdir(parents=True)
    replacement.touch()
    (config / "cm_python.txt").write_text(str(old_env / python if evidence == "old-runtime-record" else replacement),
                                         encoding="utf-8")
    registry = pc.home / ".conda/environments.txt"
    registry.parent.mkdir()
    other = pc.home / "user conda" / "envs" / name
    registry.write_bytes(b"\xef\xbb\xbf" + f"{other}\r\n{old_env}\r\n".encode("utf-8"))
    pc.apply = evidence != "startup-failed"

    def uninstall(staged, root, stage):
        shutil.rmtree(root)
        registrations.clear()
        return 0

    def interrupt(root, journal_record, home):
        raise OSError("registry file is busy")

    if evidence == "interrupted":
        with patch.object(cleanup, "run_nsis", side_effect=uninstall), patch.object(cleanup, "prune_conda_env_registry",
                                                                                side_effect=interrupt):
            cleanup.cleanup(pc)
        assert not prefix.exists()
        assert str(old_env) in registry.read_text(encoding="utf-8-sig")
        assert json.loads((runtime / "outside_cleanup.json").read_text())[str(prefix)]["conda_leftovers"] == [str(old_env)]
        pc.apply = False
        cleanup.cleanup(pc)
        assert str(old_env) in registry.read_text(encoding="utf-8-sig")
        pc.apply = True
    with patch.object(cleanup, "run_nsis", side_effect=uninstall):
        cleanup.cleanup(pc)
    removed = evidence in {"owned", "prefix-command", "interrupted"}
    assert prefix.exists() is not removed
    entries = f"{other}\r\n" + ("" if removed else f"{old_env}\r\n")
    assert registry.read_bytes() == b"\xef\xbb\xbf" + entries.encode("utf-8")
    assert replacement.is_file()


@pytest.mark.parametrize("addition", ["hidden-env", "package", "pip-package", "activation", "config"])
def test_user_changes_keep_conda_prefix(pc, monkeypatch, addition, capsys):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    added = {
        "hidden-env": prefix / "envs" / ".workspace" / "nested" / "conda-meta" / "history",
        "package": prefix / "conda-meta" / "custom-1-1.json",
        "pip-package": prefix / "lib" / "site-packages" / "custom.py",
        "activation": prefix / "etc" / "conda" / "activate.d" / "local.sh",
        "config": prefix / ".condarc",
    }[addition]
    added.parent.mkdir(parents=True, exist_ok=True)
    added.touch()
    cleanup.cleanup(pc)
    assert added.is_file()
    assert "Kept Conda" in capsys.readouterr().out


@pytest.mark.parametrize("extra", ["archive", "cache", "bind-mount"])
def test_conda_keeps_unverified_cache_entries_and_bind_mounts(pc, monkeypatch, extra, capsys):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    cache = prefix / "pkgs"
    if extra == "archive":
        added = cache / "my-work-1-0.conda"
    elif extra == "cache":
        added = cache / "cache" / "personal.json"
    else:
        mount = cache / "cache"
        added = mount / "keep.txt"
        monkeypatch.setattr(cleanup, "linux_mounts", lambda: {mount})
    added.parent.mkdir(parents=True)
    added.write_text("user data", encoding="utf-8")
    cleanup.cleanup(pc)
    assert added.read_text() == "user data"
    assert "Kept Conda" in capsys.readouterr().out


def test_stock_conda_package_cache_uses_the_installed_record_hash(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    record = prefix / "conda-meta" / "conda-25-1.json"
    channel = "https://repo.anaconda.com/pkgs/main/linux-64"
    name = "conda-25-1.conda"
    contents = b"installed package"
    checksum = hashlib.sha256(contents).hexdigest()
    package = {"files": ["bin/conda"], "fn": name, "sha256": checksum, "url": f"{channel}/{name}"}
    record.write_text(json.dumps(package), encoding="utf-8")
    cache = prefix / "pkgs" / "cache"
    cache.mkdir(parents=True)
    (cache.parent / name).write_bytes(contents)
    (cache / "12345678.json").write_text(json.dumps({"_url": channel, "packages.conda": {name: {"sha256": checksum}}}))
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    cleanup.cleanup(pc)
    assert not prefix.exists()


def add_runtime_package(prefix, record):
    meta = prefix / "conda-meta"
    meta.mkdir(parents=True)
    name = record["fn"].removesuffix(".conda")
    (meta / f"{name}.json").write_text(json.dumps(record), encoding="utf-8")


@pytest.mark.parametrize("case", ["owned", "build-info", "metapackage", "metapackage-extra", "dir-link", "dir-link-wrong-size", "dangling-link", "sharded", "shard-db-alone", "envs-probe", "envs-probe-data", "aau-token", "aau-token-notes", "suffixed", "md5-only", "user-env", "unrecorded-suffix", "archive-changed", "unpacked-extra",
                                  "wrong-package-url", "unknown-urls-line", "unused-channel", "unattributed-q", "unknown-channel",
                                  "unverified-q"])
def test_conda_cache_uses_only_verified_packages_and_repodata_from_owned_envs(pc, monkeypatch, case):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    runtime = pc.install / "runtime"
    env_name = {"user-env": "my-research", "suffixed": "amadeus-cm-sandbox", "unrecorded-suffix": "amadeus-private"}.get(case, "amadeus")
    env = runtime / "envs" / env_name
    if case == "suffixed":
        project = pc.install / "Amadeus-Project" / ".runtime"
        (project / "env_suffix.txt").write_text("-sandbox", encoding="utf-8")
    channel = "https://conda.anaconda.org/conda-forge/win-64"
    download = b"conda package archive"
    archive = "owned-package-1-0.conda"
    if case == "unused-channel":
        package_url = f"https://repo.anaconda.com/pkgs/main/win-64/{archive}"
    else:
        package_url = f"{channel}/{archive}"
    record = {"fn": archive, "url": package_url, "sha256": hashlib.sha256(download).hexdigest(),
              "md5": hashlib.md5(download, usedforsecurity=False).hexdigest()}
    if case == "md5-only":
        del record["sha256"]
    add_runtime_package(env, record)

    cache = prefix / "pkgs"
    (cache / "cache").mkdir(parents=True)
    (cache / archive).write_bytes(b"unverified replacement" if case == "archive-changed" else download)
    unpacked = cache / archive.removesuffix(".conda")
    (unpacked / "info").mkdir(parents=True)
    body = b"verified unpacked package data"
    (unpacked / "data.txt").write_bytes(body)
    details = dict(record, url=f"https://example.test/win-64/{archive}") if case == "wrong-package-url" else record
    (unpacked / "info" / "repodata_record.json").write_text(json.dumps(details), encoding="utf-8")
    (unpacked / "info" / "paths.json").write_text(json.dumps({"paths": [{"_path": "data.txt",
                                                        "sha256": hashlib.sha256(body).hexdigest()}]}), encoding="utf-8")
    if case == "unpacked-extra":
        (unpacked / "my-notes.txt").write_text("keep", encoding="utf-8")
    if case == "dangling-link":
        # freetype lists lib/libfreetype.so -> libfreetype.so.6.20.6, whose target may not be unpacked here.
        (unpacked / "lib").mkdir()
        try:
            (unpacked / "lib" / "libfreetype.so").symlink_to("libfreetype.so.6.20.6")
        except OSError:
            pytest.skip("this test runner cannot create symlinks")
        (unpacked / "info" / "paths.json").write_text(json.dumps({"paths": [
            {"_path": "data.txt", "sha256": hashlib.sha256(body).hexdigest()},
            {"_path": "lib/libfreetype.so", "path_type": "softlink", "sha256": "59" * 32, "size_in_bytes": 874488}]}),
            encoding="utf-8")
    if case.startswith("dir-link"):
        # xkeyboard-config ships share/X11/xkb -> ../xkeyboard-config-2: Conda records the link text's length.
        (unpacked / "share" / "X11").mkdir(parents=True)
        (unpacked / "share" / "xkeyboard-config-2").mkdir()
        try:
            (unpacked / "share" / "X11" / "xkb").symlink_to("../xkeyboard-config-2", target_is_directory=True)
        except OSError:
            pytest.skip("this test runner cannot create symlinks")
        size = 21 if case == "dir-link" else 7
        (unpacked / "info" / "paths.json").write_text(json.dumps({"paths": [
            {"_path": "data.txt", "sha256": hashlib.sha256(body).hexdigest()},
            {"_path": "share/X11/xkb", "path_type": "softlink", "sha256": hashlib.sha256(b"").hexdigest(),
             "size_in_bytes": size}]}), encoding="utf-8")
    if case.startswith("metapackage"):
        # python_abi and similar ship no files at all.
        (unpacked / "data.txt").unlink()
        (unpacked / "info" / "paths.json").write_text(json.dumps({"paths": [], "paths_version": 1}), encoding="utf-8")
        if case == "metapackage-extra":
            (unpacked / "my-notes.txt").write_text("keep", encoding="utf-8")
    if case == "build-info":
        # Real packages carry their recipe, licenses and tests under info\, outside paths.json.
        (unpacked / "info" / "recipe").mkdir()
        (unpacked / "info" / "recipe" / "meta.yaml").write_text("package: {}", encoding="utf-8")
        (unpacked / "info" / "hash_input.json").write_text("{}", encoding="utf-8")
    urls = f"{package_url}\n{package_url}#{record['md5']}\n"
    if case == "unknown-urls-line":
        urls += f"{channel}/someone-elses-package-2-0.conda\n"
    (cache / "urls.txt").write_text(urls, encoding="utf-8")
    if case == "unknown-channel":
        channel = "https://example.test/conda-forge/win-64"
    binary_index = b"personal notes" if case == "unverified-q" else b"\x80\x05}."
    (cache / "cache/9abcdef0.q").write_bytes(binary_index)
    if case != "unattributed-q":
        (cache / "cache/9abcdef0.info.json").write_text(json.dumps({"url": channel + "/repodata.json"}), encoding="utf-8")
        # Repository indexes list available packages that were never installed here.
        (cache / "cache/9abcdef0.json").write_text(json.dumps({"packages.conda": {"available-only-2-0.conda": {}}}),
                                                        encoding="utf-8")
    if case.startswith("aau-token"):
        # anaconda-anon-usage writes a random id to etc/aau_token on conda's first run.
        (prefix / "etc").mkdir(exist_ok=True)
        (prefix / "etc" / "aau_token").write_bytes(b"Xk3vQ9_aZ-1b2c3d4e5f6g7h" if case == "aau-token" else b"my secret notes\n")
    if case.startswith("envs-probe"):
        # Conda writes an empty envs/.conda_envs_dir_test to check it can use the folder.
        (prefix / "envs").mkdir(exist_ok=True)
        (prefix / "envs" / ".conda_envs_dir_test").write_bytes(b"" if case == "envs-probe" else b"notes")
    if case in ("sharded", "shard-db-alone"):
        # Newer conda caches a sharded index: <hash>.msgpack.zst plus a SQLite repodata_shards.db.
        (cache / "cache/repodata_shards.db").write_bytes(b"SQLite format 3\x00" + b"\x00" * 84)
        if case == "sharded":
            (cache / "cache/7abcdef0.info.json").write_text(
                json.dumps({"url": channel + "/repodata_shards.msgpack.zst"}), encoding="utf-8")
            (cache / "cache/7abcdef0.msgpack.zst").write_bytes(b"\x28\xb5\x2f\xfd")
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")

    cleanup.cleanup(pc)
    assert prefix.exists() == (case not in {"owned", "build-info", "metapackage", "dir-link", "dangling-link", "sharded", "envs-probe", "aau-token", "suffixed", "md5-only"})
    assert (env / "conda-meta" / "owned-package-1-0.json").is_file()


@pytest.mark.parametrize("auth, removed", [("stock", True), ("missing", False), ("modified", False)])
def test_conda_cloud_index_requires_stock_auth_configuration(pc, monkeypatch, auth, removed):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    cache = prefix / "pkgs/cache"
    cache.mkdir(parents=True)
    (cache / "d05a3ee1.info.json").write_text(
        '{"url":"https://repo.anaconda.cloud/repo/main-x/noarch"}', encoding="utf-8")
    (cache / "d05a3ee1.json").write_text('{"packages":{}}', encoding="utf-8")
    if auth != "missing":
        config = prefix / "condarc.d/anaconda-auth.yml"
        config.parent.mkdir()
        config.write_text(
            '# DO NOT EDIT THIS FILE.\n# This file was generated automatically for anaconda-auth.\n'
            'channel_settings:\n- channel: "https://repo.anaconda.cloud/*"\n'
            f'  auth: "{auth if auth == "modified" else "anaconda-auth"}"\n', encoding="utf-8")
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    cleanup.cleanup(pc)
    assert prefix.exists() is not removed


@pytest.mark.parametrize("index, state, extra, removed", [
    ("{}", {"mtime_ns": 0, "size": 2, "refresh_ns": 0}, False, True),
    ('{"packages":{}}', {"size": 15}, False, False),
    ("{}", {"user_note": True}, False, False),
    ("{}", {"url": None}, False, False),
    ("{}", {"size": 2}, True, False),
])
def test_conda_empty_index_stub_has_no_repository_or_extra_data(pc, monkeypatch, index, state, extra, removed):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    prefix = make_conda(pc)
    cache = prefix / "pkgs/cache"
    cache.mkdir(parents=True)
    (cache / "0c28c33b.info.json").write_text(json.dumps(state), encoding="utf-8")
    (cache / "0c28c33b.json").write_text(index, encoding="utf-8")
    if extra:
        (cache / "0c28c33b.q").write_bytes(b"\x80\x05}.")
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    cleanup.cleanup(pc)
    assert prefix.exists() is not removed


@pytest.mark.parametrize("index, verified", [("stock", True), ("foreign-channel", False),
                                             ("bad-solver-file", False), ("no-stock-mirror", False)])
def test_unix_conda_solver_cache_requires_a_recognized_stock_repository(pc, monkeypatch, index, verified):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    cache = pc.home / "cache"
    cache.mkdir()
    url = "https://unknown.example/conda-forge/linux-64" if index == "foreign-channel" else (
        "https://prefix.dev/conda-forge/osx-arm64")
    (cache / "d05a3ee1.info.json").write_text(json.dumps({"url": url}), encoding="utf-8")
    (cache / "d05a3ee1.json").write_bytes(b'{"packages":{}}')
    (cache / "d05a3ee1.solv").write_bytes(b"SOLV\0\0\0\x08" + b"\0" * 28 if index != "bad-solver-file" else b"notes")
    channels = {cleanup.CONDA_FORGE_MIRROR} if index != "no-stock-mirror" else {cleanup.CONDA_FORGE}
    if verified:
        cleanup.stock_cache_index(cache, channels)
    else:
        with pytest.raises(ValueError):
            cleanup.stock_cache_index(cache, channels)


@pytest.mark.parametrize("evidence", ["active-record", "recorded-link", "committed-journal", "committed-unix-journal",
                                      "uncommitted-journal", "name-only"])
def test_conda_cache_recognizes_durable_suffixed_env_ownership(pc, evidence):
    runtime = pc.install / "runtime"
    prefix = pc.home / "miniconda3"
    source = prefix / "envs" / "GPTSoVITS-sandbox"
    target = runtime / "envs" / source.name
    record = {"fn": "voice-package-1-0.conda", "url": "https://repo.anaconda.com/pkgs/main/noarch/voice-package-1-0.conda"}
    add_runtime_package(target, record)
    links = {}
    if evidence == "active-record":
        (pc.install / "Amadeus-Project/.runtime/voice_python.txt").write_text(str(target / "python.exe"), encoding="utf-8")
    elif evidence == "recorded-link":
        source.parent.mkdir(parents=True)
        create_directory_link(source, target)
        links[source] = target
    elif evidence == "committed-unix-journal":
        journal = runtime / ".move-journal"
        journal.mkdir()
        (journal / "plan").write_text(f"transfer\n{source}\n{target}\n", encoding="utf-8")
        (journal / "validated").touch()
        (journal / "committed").touch()
    elif evidence.endswith("-journal"):
        plan = {"Phase": "committed", "Validated": evidence == "committed-journal", "Mode": "rename", "Part": "voice",
                "From": str(source), "To": str(target)}
        (runtime / ".move-journal").write_text(json.dumps(plan), encoding="utf-8")
    found = cleanup.read_owned_env_records(prefix, runtime, links)
    approved = {"active-record", "recorded-link", "committed-journal", "committed-unix-journal"}
    assert found == ([("voice-package-1-0", record)] if evidence in approved else [])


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
def test_old_tools_folder_is_removed_only_when_every_child_is_an_owned_link(pc, monkeypatch, capsys, contents):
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

        def interrupt(old, target):
            if sum(1 for _ in root.iterdir()) == 1:
                raise OSError("interrupted")
            saved(old, target)

        with patch.object(cleanup, "unlink_link", side_effect=interrupt):
            cleanup.cleanup(pc)
        journal = json.loads((runtime / "outside_cleanup.json").read_text())
        assert journal[str(root)]["method"] == "links-only"
    cleanup.cleanup(pc)
    removed = contents in ("owned-links", "interrupted")
    assert root.exists() is not removed
    assert (runtime / "tools/git/keep.txt").is_file()
    assert (runtime / "tools/node/keep.txt").is_file()
    assert capsys.readouterr().out.count("Removed old Amadeus tool links") == int(removed)
    assert registry.read_text(encoding="utf-8") == (f"{mine}\n" if removed else f"{root / 'node'}\n{mine}\n")


@pytest.mark.skipif(os.name == "nt", reason="native Unix tool wrappers")
@pytest.mark.parametrize("case", ["stock", "changed", "extra", "unrecorded", "interrupted"])
def test_unix_legacy_bin_wrappers_retire_only_with_their_recorded_tools(pc, monkeypatch, case):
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
        unlink = Path.unlink

        def interrupt(path, *args, **kwargs):
            if path == wrapper:
                raise OSError("wrapper is busy")
            return unlink(path, *args, **kwargs)

        with monkeypatch.context() as attempt:
            attempt.setattr(Path, "unlink", interrupt)
            cleanup.cleanup(pc)
        journal = runtime / "outside_cleanup.json"
        assert json.loads(journal.read_text())[str(tools)]["bin"]["files"][wrapper.name]
        assert wrapper.is_file() and source.is_symlink()

    cleanup.cleanup(pc)
    assert executable.read_bytes() == b"preserve this tool"
    assert tools.exists() == (case in {"changed", "extra", "unrecorded"})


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


@pytest.mark.parametrize("case", ["stock", "cross-arch", "extra", "changed", "link", "no-record", "bad-zip", "resume"])
def test_mac_git_lfs_extraction_needs_the_recorded_move_and_publisher_inventory(pc, monkeypatch, case):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "MACOS", True)
    monkeypatch.setattr(cleanup, "MAC_BREW_ROOTS", ())
    monkeypatch.setattr(cleanup, "MAC_CLT", pc.home / "no Apple tools")
    monkeypatch.setattr(cleanup.platform, "machine", lambda: "arm64")
    tools = pc.home / ".amadeus-tools"
    extracted = tools / "git-lfs-3.8.0"
    (tools / "bin").mkdir(parents=True)
    runtime = pc.install / "runtime"
    moved = runtime / "tools/git-lfs"
    moved.parent.mkdir()
    source = tools / "git-lfs"
    native_binary, x64_binary = b"published arm64 binary", b"published x64 binary"
    binary = x64_binary if case == "cross-arch" else native_binary
    moved.write_bytes(binary)
    file_symlink(source, moved)
    if case != "no-record":
        (runtime / "env_links.txt").write_text(f"{source}\n{moved}\n", encoding="utf-8")
    regular = {"README.md": b"official README", "install.sh": b"official launcher",
               "man/man1/git-lfs.1": b"official manual"}
    for name, content in {**regular, "git-lfs": binary}.items():
        path = extracted / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    if case == "extra":
        (extracted / "notes.txt").write_text("user notes", encoding="utf-8")
    if case == "changed":
        (extracted / "README.md").write_text("user edits", encoding="utf-8")
    if case == "link":
        (extracted / "README.md").unlink()
        file_symlink(extracted / "README.md", moved)

    def archive_bytes(executable):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("git-lfs-3.8.0/", b"")
            for name, content in {**regular, "git-lfs": executable}.items():
                archive.writestr(f"git-lfs-3.8.0/{name}", content)
        return stream.getvalue()

    arm_zip, x64_zip = archive_bytes(native_binary), archive_bytes(x64_binary)
    monkeypatch.setattr(cleanup, "MAC_LFS_ARCHIVE_SHA256", {
        "arm64": hashlib.sha256(arm_zip).hexdigest(), "amd64": hashlib.sha256(x64_zip).hexdigest(),
    })

    class Asset(io.BytesIO):
        status = 200

        def geturl(self):
            return "https://release-assets.githubusercontent.com/asset"

    downloads = []

    def download(url, *, timeout):
        downloads.append(url)
        if case == "bad-zip":
            return Asset(b"unexpected response")
        return Asset(arm_zip if "darwin-arm64" in url else x64_zip)

    monkeypatch.setattr(cleanup, "urlopen", download)
    if case == "resume":
        unlink = Path.unlink

        def interrupt(path, *args, **kwargs):
            if path == extracted / "git-lfs":
                raise OSError("interrupted")
            return unlink(path, *args, **kwargs)

        with monkeypatch.context() as attempt:
            attempt.setattr(Path, "unlink", interrupt)
            cleanup.cleanup(pc)
        pending = json.loads((runtime / "outside_cleanup.json").read_text())
        assert "mac_lfs" in pending[str(tools)]
        assert not (extracted / "install.sh").exists()
        assert (extracted / "git-lfs").exists()

    cleanup.cleanup(pc)
    expected_downloads = 0 if case in {"link", "no-record"} else 2 if case == "cross-arch" else 1
    assert len(downloads) == expected_downloads
    assert tools.exists() == (case not in {"stock", "cross-arch", "resume"})
    assert moved.read_bytes() == binary
    if case == "extra":
        assert (extracted / "notes.txt").read_text() == "user notes"
    if case == "changed":
        assert (extracted / "README.md").read_text() == "user edits"


def test_conda_kept_for_user_environment_also_keeps_its_recorded_link(pc, monkeypatch):
    prefix = make_conda(pc)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    runtime = pc.install / "runtime"
    target = runtime / "envs" / "amadeus"
    target.mkdir(parents=True)
    user = prefix / "envs" / "my-research"
    user.mkdir(parents=True)
    old = user.with_name("amadeus")
    create_directory_link(old, target)
    (runtime / "env_links.txt").write_text(f"{old}\n{target}\n", encoding="utf-8")
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    cleanup.cleanup(pc)
    assert cleanup.same_link(old, target)
    assert user.is_dir()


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


@pytest.mark.parametrize("evidence", ["none", "missing-date", "other-date", "other-prefix", "replaced-folder",
                                      "missing-ffprobe", "valid", "preserved-zip-dates", "same-day-upgrade",
                                      "different-scope", "conflicting-scope", "user-file", "v2.1.1-log"])
def test_windows_ffmpeg_is_targeted_by_current_id_scope_and_version(pc, monkeypatch, capsys, evidence):
    path, entry = make_ffmpeg(pc)
    if evidence == "same-day-upgrade":
        write_ffmpeg_log(pc, version="7.0")
    elif evidence == "different-scope":
        write_ffmpeg_log(pc, scope="machine")
    elif evidence == "conflicting-scope":
        write_ffmpeg_log(pc, command_scope="machine")
    elif evidence == "v2.1.1-log":
        # v2.1.1 hid winget's output: no scope, id or version in its log.
        write_log(pc, "Installing FFmpeg ... (can take a few minutes)", "Installed FFmpeg.")
    elif evidence != "none":
        write_ffmpeg_log(pc)
    if evidence in ("missing-date", "other-date"):
        date = (pc.event_time + timedelta(days=1)).strftime("%Y%m%d") if evidence == "other-date" else ""
        entry = cleanup.Registration(entry.key, entry.scope, entry.path, entry.name, entry.package, entry.version, date, "")
    if evidence == "other-prefix":
        entry = cleanup.Registration(entry.key, entry.scope, str(path.with_name("different")), entry.name,
                                     entry.package, entry.version, entry.date, "")
    if evidence == "replaced-folder":
        monkeypatch.setattr(cleanup, "installation_time", lambda candidate: pc.event_time + timedelta(days=1))
    if evidence == "missing-ffprobe":
        next(path.rglob("ffprobe.exe")).unlink()
    if evidence == "user-file":
        (next(path.rglob("ffmpeg.exe")).parent / "personal-preset.txt").write_text("keep", encoding="utf-8")
    if evidence == "preserved-zip-dates":
        build_time = pc.event_time - timedelta(days=10)
        for file in path.rglob("*.exe"):
            os.utime(file, (build_time.timestamp(), build_time.timestamp()))
        monkeypatch.setattr(cleanup, "installation_time", lambda candidate: pc.event_time if candidate == path else build_time)
    records = [entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "winget_command", lambda: "winget.exe")

    def uninstall(command, **kwargs):
        assert command[:11] == ["winget.exe", "uninstall", "--id", "Gyan.FFmpeg", "--exact", "--scope", "user",
                                "--version", "7.1", "--source", "winget"]
        assert "--preserve" in command
        assert "--purge" not in command
        shutil.rmtree(path)
        records.clear()

    with patch.object(subprocess, "run", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
    removed = evidence in ("valid", "preserved-zip-dates", "v2.1.1-log")
    assert call.call_count == int(removed)
    assert path.exists() is not removed
    if evidence == "missing-ffprobe":
        output = capsys.readouterr()
        assert f"Kept FFmpeg (0.00 GB, {path}) because Amadeus could not verify this copy is safe to remove." in output.out
        assert "winget uninstall --id Gyan.FFmpeg --exact --scope user" in output.out
        diagnostic = "the WinGet package is missing files from the publisher's archive"
        assert diagnostic in output.err
        assert diagnostic not in output.out
    if evidence == "user-file":
        assert next(path.rglob("personal-preset.txt")).read_text() == "keep"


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
    assert "cleanup is incomplete" in output.out
    assert "the WinGet folder changed before uninstall" in output.err


def test_windows_orphan_requires_independent_registration_receipt_and_startup(pc, monkeypatch):
    path, entry = make_ffmpeg(pc)
    write_ffmpeg_log(pc)
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    records = []
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    cleanup.cleanup(pc)
    assert path.exists()
    records.append(entry)
    pc.apply = False
    cleanup.cleanup(pc)
    assert path.exists()
    assert json.loads((pc.install / "Amadeus-Project/.runtime/outside_installs.json").read_text())[str(path)]["version"] == "7.1"
    records.clear()
    pc.apply = True
    cleanup.cleanup(pc)
    assert not path.exists()


def test_both_winget_scopes_match_generic_log_so_neither_is_claimed(pc, monkeypatch):
    user_path, user_entry = make_ffmpeg(pc)
    pc.machine_packages = pc.home / "MachineWinGet" / "Packages"
    machine_path = pc.machine_packages / user_path.name
    machine_path.parent.mkdir(parents=True)
    shutil.copytree(user_path, machine_path)
    machine_entry = cleanup.Registration("portable", "machine", str(machine_path), "FFmpeg", "Gyan.FFmpeg", "7.1",
                                         pc.event_time.strftime("%Y%m%d"), "")
    write_log(pc, "Installed FFmpeg.")
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: [user_entry, machine_entry])
    cleanup.cleanup(pc)
    assert user_path.is_dir() and machine_path.is_dir()
    assert json.loads((pc.install / "Amadeus-Project/.runtime/outside_installs.json").read_text()) == {}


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
    assert "cleanup is incomplete" in capsys.readouterr().out.lower()

    def uninstall(command, **kwargs):
        shutil.rmtree(path)
        records.clear()

    pc.apply = True
    with patch.object(subprocess, "run", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
        assert call.call_count == 1
    assert "Removed FFmpeg" in capsys.readouterr().out


@pytest.mark.parametrize("include_location, real_hook", [(True, False), (False, False), (True, True)])
def test_windows_conda_requires_matching_registration_and_waits_for_vendor(pc, monkeypatch, include_location, real_hook):
    prefix = make_conda(pc)
    executable = prefix / "Uninstall-Miniconda3.exe"
    entry = make_nsis(pc, prefix, include_location)
    support = prefix / "pre_uninstall.bat"
    if real_hook:
        # Real builds ship a longer stock script; the same build in Amadeus's runtime has the identical one.
        script = b"@echo off\r\nrem stock constructor pre-uninstall hook\r\nset CONDA_ROOT=%~dp0\r\n"
        support.write_bytes(script)
        (pc.active_conda.parent.parent / "pre_uninstall.bat").write_bytes(script)
    build_time = pc.event_time - timedelta(days=10)
    for file in (prefix / "conda-meta" / "history", support):
        os.utime(file, (build_time.timestamp(), build_time.timestamp()))
    monkeypatch.setattr(cleanup, "installation_time", lambda candidate: pc.event_time if candidate == prefix else build_time)
    write_log(pc, f"Installing Miniconda into {prefix} ...", f"Using conda: {prefix}/Scripts/conda.exe")
    records = []
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    cleanup.cleanup(pc)
    assert prefix.exists()
    records.append(entry)

    def uninstall(staged, root, stage):
        assert root == prefix and staged.parent == stage and staged.name == executable.name
        shutil.rmtree(prefix)
        records.clear()
        return 0

    with patch.object(cleanup, "run_nsis", side_effect=uninstall):
        cleanup.cleanup(pc)
    assert not prefix.exists()


@pytest.mark.parametrize("change", ["build", "scope", "uninstaller", "hook"])
def test_windows_conda_keeps_unverified_uninstallers(pc, monkeypatch, change, capsys):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    prefix = make_conda(pc)
    entry = make_nsis(pc, prefix)
    if change == "build":
        entry = replace(entry, version="different-build")
    elif change == "scope":
        entry = replace(entry, scope="machine")
    elif change == "uninstaller":
        (prefix / "Uninstall-Miniconda3.exe").write_bytes(b"different executable")
    else:
        (prefix / "pre_uninstall.bat").write_text("echo unverified", encoding="utf-8")
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: [entry])
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    with patch.object(cleanup, "run_nsis") as call:
        cleanup.cleanup(pc)
        call.assert_not_called()
    assert prefix.is_dir()
    assert "Kept Conda" in capsys.readouterr().out


@pytest.mark.parametrize("installer", ["v3.3.0", "v4.12.1"])  # v4.12.1 = the v2.1.1 release
@pytest.mark.parametrize("keep_user_settings", [False, True])
def test_windows_stock_channels_and_only_the_logged_notify_key_are_handled(pc, monkeypatch, keep_user_settings, installer):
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
    assert prefix.exists() == keep_user_settings
    assert config.read_bytes() == (home_before if keep_user_settings else stock)
    assert tos.is_file()
    if not keep_user_settings:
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
    assert "Still present: Windows uninstall entry conda." in output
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
    with patch.object(subprocess, "run") as call:
        cleanup.cleanup(pc)
        call.assert_not_called()
    output = capsys.readouterr()
    assert prefix.is_dir() and runtime_uninstaller.is_file()
    assert "Kept Conda" in output.out
    assert "Windows Settings > Apps" not in output.out
    assert "no matching Conda uninstall registration" not in output.out
    assert "no matching Conda uninstall registration" in output.err


def make_model(home):
    model = home / "hub" / cleanup.MODEL
    snapshot = model / "snapshots" / "abcdef0"
    snapshot.mkdir(parents=True)
    (model / "refs").mkdir()
    (model / "refs/main").write_text("abcdef0", encoding="utf-8")
    for name in ("model.safetensors", "config.json", "tokenizer.json", "modules.json"):
        (snapshot / name).write_text(name, encoding="utf-8")
    return model


@pytest.mark.parametrize("evidence, removed", [("download", True), ("already-cached", False), ("different-copy", False)])
def test_model_requires_a_download_at_that_path_and_verified_owned_copy(pc, evidence, removed):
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
    assert f"Removed older copy of her memory model ({freed:.2f} GB" in capsys.readouterr().out


@pytest.mark.parametrize("change", ["outside", "wrong-shard", "wrong-hash", "missing-tree", "wrong-xet", "dir", "linked-shard"])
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
    elif change == "missing-tree":
        tree.unlink()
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
    assert old.is_dir() and target.exists()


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
    removed = mode in {"relative", "nested-relative", "absolute", "flattened-runtime"}
    assert old.exists() is not removed
    assert runtime_file.read_bytes() == original
    assert outside.read_bytes() == original


@pytest.mark.parametrize("evidence, removed", [("legacy-download", True), ("failed", False), ("cached-only", False),
                                              ("new-installer", False), ("old-default-cache", False)])
def test_legacy_background_download_respects_default_cache_and_timing(pc, monkeypatch, evidence, removed):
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
        monkeypatch.setattr(cleanup, "installation_time", lambda path: pc.event_time - timedelta(days=1))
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


@pytest.mark.parametrize("marker, removed", [(b"", True), (b"not empty", False)])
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
    assert "cleanup is incomplete" in original_output
    pc.apply = False
    cleanup.cleanup(pc)
    assert stage.is_dir()
    pc.apply = True
    cleanup.cleanup(pc)
    assert not stage.exists()
    assert json.loads((pc.install / "runtime/outside_cleanup.json").read_text()) == {}
    assert "Removed Conda" in capsys.readouterr().out
    cleanup.cleanup(pc)
    assert "Removed Conda" not in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["win-git", "win-node", "win-lfs"])
@pytest.mark.parametrize("case", ["owned", "delayed", "user", "wrong-date", "wrong-birth", "incomplete", "no-runtime", "refused", "resume"])
def test_legacy_windows_tools_use_the_exact_registration_and_win_get_journal(pc, monkeypatch, capsys, kind, case):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    machine = pc.home / "Program Files"
    monkeypatch.setenv("ProgramFiles", str(machine))
    monkeypatch.delenv("ProgramW6432", raising=False)
    root = machine / cleanup.WINDOWS_TOOL_FOLDERS[kind]
    markers = list(cleanup.WINDOWS_TOOL_FILES[kind])
    if kind == "win-node":
        key = "{4F69AE96-1DB2-4864-BFC5-13D73F54F2F1}"
        name, command, publisher = "Node.js", f"MsiExec.exe /I{key}", "OpenJS Foundation"
        markers.append("node_modules/npm/bin/npm-cli.js")
    else:
        key = "Git_is1" if kind == "win-git" else "{286391DE-F778-44EA-9375-1B21AAA04FF0}_is1"
        name = "Git version 2.56.0" if kind == "win-git" else "Git LFS"
        command, publisher = f'"{root / "unins000.exe"}"', ""
        markers.extend(("unins000.exe", "unins000.dat"))
    for marker in markers[:-1] if case == "incomplete" else markers:
        file = root / marker
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"vendor file")
    current = pc.event_time
    registered = current - timedelta(days=1) if case == "wrong-date" else current
    installed_at = current - timedelta(hours=1) if case == "wrong-birth" else current
    monkeypatch.setattr(cleanup, "installation_time", lambda path: installed_at)
    entry = cleanup.Registration(key, "machine", "" if kind == "win-node" else str(root), name, "",
                                 "2.56.0", registered.strftime("%Y%m%d"), command, publisher)
    registrations = [entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: registrations)
    monkeypatch.setattr(cleanup, "winget_command", lambda: "winget.exe")
    pc.own_dev_tools_ready = case != "no-runtime"

    before, after = current - timedelta(seconds=3), current + timedelta(seconds=3)
    word = {"win-git": "Git", "win-node": "Node.js", "win-lfs": "Git LFS"}[kind]
    lines = [f"Amadeus install (installer v2) started {before - timedelta(seconds=1)}"]
    if case == "user":
        lines.append(f"{after:%Y-%m-%d %H:%M:%S}  {word} already present.")
    elif kind == "win-lfs":
        lines.extend((f"{before:%Y-%m-%d %H:%M:%S}  FFmpeg already present.",
                      f"{after:%Y-%m-%d %H:%M:%S}  Git + LFS ready."))
    else:
        lines.extend((f"{before:%Y-%m-%d %H:%M:%S}  Installing {word} ... (can take a few minutes)",
                      f"{after:%Y-%m-%d %H:%M:%S}  Installed {word}."))
    (pc.install / "install_log.txt").write_text("\n".join(lines), encoding="utf-8")

    def remove(argv, **kwargs):
        assert argv == ["winget.exe", "uninstall", "--id", cleanup.WINDOWS_TOOL_IDS[kind], "--exact", "--scope",
                        "machine", "--source", "winget", "--silent", "--disable-interactivity"]
        if case in {"refused", "resume"} and not started:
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
        expected_calls = 2 if case == "resume" else int(case in {"owned", "delayed", "refused"})
        assert command.call_count == expected_calls
    assert root.exists() == (case not in {"owned", "delayed", "resume"})
    if root.exists():
        assert f"winget uninstall --id {cleanup.WINDOWS_TOOL_IDS[kind]}" in capsys.readouterr().out


def write_mac_tools_log(pc, *lines):
    log = pc.install / "install_macos_legacy.mtime.abc123"
    log.write_text("\n".join((*lines, f"(Install log saved to: {pc.install / 'install_macos.log'})")), encoding="utf-8")
    end = pc.event_time + timedelta(minutes=20)
    os.utime(log, (end.timestamp(), end.timestamp()))


@pytest.mark.parametrize("formula", ["node", "git-lfs"])
@pytest.mark.parametrize("case", ["owned", "preclone", "dependency", "user", "new-receipt", "failed-brew", "missing-marker"])
def test_legacy_mac_formula_cleanup_needs_the_original_receipt_and_no_dependents(pc, monkeypatch, formula, case):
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
    stamp = pc.event_time + (timedelta(days=1) if case == "new-receipt" else timedelta(0))
    (keg / "INSTALL_RECEIPT.json").write_text(json.dumps(
        {"installed_on_request": True, "source": {"tap": "homebrew/core"}, "time": stamp.timestamp()}), encoding="utf-8")
    pc.own_dev_tools_ready = True
    if formula == "node":
        lights = ["Node.js: found yours (v3.8.0) - reusing it."] if case == "user" else [
            "Node.js not found - installing it with Homebrew...",
            ("Node.js not found - installing the official build for this Mac (no admin password needed)..."
             if case == "failed-brew" else "Node.js ready (v3.8.0).")]
    else:
        lights = ["Git-LFS: present."] if case == "user" else [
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
        assert argv == [str(brew), "uninstall", formula]
        shutil.rmtree(root)

    with patch.object(cleanup, "mac_tool_output", side_effect=query), patch.object(cleanup.subprocess, "run", side_effect=remove) as call:
        cleanup.cleanup(pc)
        assert call.call_count == int(case in {"owned", "preclone"})
    assert root.exists() == (case not in {"owned", "preclone"})


@pytest.mark.parametrize("case", ["owned", "sudo-refused", "no-terminal", "user", "new-receipt", "extra-file", "incomplete"])
def test_mac_clt_uses_apple_receipts_and_leaves_the_prompt_to_sudo(pc, monkeypatch, capsys, case):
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
        (root / "owned-by-user").touch()
    pc.own_dev_tools_ready = True
    if case == "user":
        write_mac_tools_log(pc, "Apple developer tools: present.")
    else:
        write_mac_tools_log(pc, "Apple developer tools are not installed yet - asking macOS for them...",
                            "Apple developer tools installed - continuing.")
    stamp = pc.event_time + (timedelta(days=1) if case == "new-receipt" else timedelta(0))

    def query(tool, arg, *args):
        assert tool == "/usr/sbin/pkgutil"
        if arg == "--pkg-info-plist":
            return plistlib.dumps({"install-time": int(stamp.timestamp()), "install-location": str(root), "volume": "/"})
        if arg == "--files":
            return b"usr/bin/git\nusr/bin/clang\n"
        return (cleanup.MAC_CLT_PKG + "\n").encode()

    tty = io.BytesIO()

    def terminal(path, mode, *, buffering):
        assert path == "/dev/tty"
        assert (mode, buffering) == ("r+b", 0)
        if case == "no-terminal":
            raise OSError("no controlling terminal")
        return tty

    def sudo(argv, **kwargs):
        assert argv == ["/usr/bin/sudo", "/bin/rm", "-rf", "--", str(root)]
        assert kwargs["stdin"] is kwargs["stdout"] is kwargs["stderr"] is tty
        assert tty.getvalue() == b"" and tty.tell() == 0
        if case == "sudo-refused":
            return subprocess.CompletedProcess(argv, 1)
        shutil.rmtree(root)
        return subprocess.CompletedProcess(argv, 0)

    with patch.object(cleanup, "mac_tool_output", side_effect=query), patch.object(cleanup, "open", create=True,
            side_effect=terminal) as prompt, patch.object(cleanup.subprocess, "run", side_effect=sudo) as call:
        cleanup.cleanup(pc)
        assert prompt.call_count == int(case in {"owned", "sudo-refused", "no-terminal"})
        assert call.call_count == int(case in {"owned", "sudo-refused"})
    assert root.exists() == (case != "owned")
    output = capsys.readouterr()
    if case in {"sudo-refused", "no-terminal"}:
        assert f"sudo /bin/rm -rf -- {root}" in output.out
    if case == "no-terminal":
        assert "sudo needs an attached terminal" in output.err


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


def test_late_cleanup_is_wired_after_move_commits_and_startup_checks():
    windows = (ROOT / "scripts/install_windows.ps1").read_text(encoding="utf-8-sig")
    assert windows.index("Save-RuntimePaths $proj $amPy") < windows.index("\n    Invoke-OutsideCleanup\n")
    invocation = windows.split("function Invoke-OutsideCleanup", 1)[1].split("function Show-InstallSummary", 1)[0]
    assert invocation.index("--has-legacy-log") < invocation.index("'--receipts-only'") < invocation.index("Test-CleanupStartup")
    assert invocation.index("Test-CleanupStartup") < invocation.index("'--apply'") < invocation.index("& $amPy -I -B $helper @arguments")
    assert "Test-PrivateDevTools" in invocation
    private_tools = windows.split("function Test-PrivateDevTools", 1)[1].split("function Invoke-OutsideCleanup", 1)[0]
    assert "Join-Path $ToolsDir $_" in private_tools and "Get-Command" not in private_tools
    assert "@arguments 2>&1" in invocation and "[System.Management.Automation.ErrorRecord]" in invocation
    assert "Write-LogOnly ($_.ToString())" in invocation
    for platform in ("linux", "macos"):
        unix = (ROOT / f"scripts/install_{platform}.sh").read_text(encoding="utf-8")
        assert unix.index("\nwrite_runtime ||") < unix.index("\nretire_outside_installs\n")
        invocation = unix.split("retire_outside_installs() {", 1)[1].split("\n}\n", 1)[0]
        assert invocation.index("cleanup_startup_check") < invocation.index("--apply") < invocation.index('"$helper" \\')
        assert invocation.index("--has-legacy-log") < invocation.index("--receipts-only") < invocation.index("cleanup_startup_check")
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
