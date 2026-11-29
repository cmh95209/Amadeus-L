"""Fake-PC coverage for the installers' final outside cleanup pass."""
from datetime import datetime, timedelta
import importlib.util
import json
import os
from pathlib import Path
import shutil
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


@pytest.fixture
def pc(tmp_path, monkeypatch):
    home, install = tmp_path / "home", tmp_path / "Amadeus"
    home.mkdir()
    (install / "Amadeus-Project" / ".runtime").mkdir(parents=True)
    runtime = install / "runtime"
    runtime.mkdir()
    active_conda = runtime / "conda"
    active_conda.touch()
    for name in ("CONDA_ENVS_PATH", "CONDA_ENVS_DIRS", "CONDA_PKGS_DIRS", "CONDA_PREFIX", "CONDA_EXE", "CONDARC", "ProgramData"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    event_time = datetime.now().replace(microsecond=0) + timedelta(seconds=30)
    monkeypatch.setattr(cleanup, "installation_time", lambda path: event_time)
    return SimpleNamespace(home=home, install=install, hf_home=runtime / "huggingface", active_conda=active_conda,
                           user_packages=None, machine_packages=None, menu=None, apply=True, own_ffmpeg_ready=True,
                           event_time=event_time, receipts_only=False)


def write_log(pc, *lines, owner=None):
    (pc.install / "install_log_legacy_fixture.txt").write_text(
        "\n".join((f"Install started at {pc.event_time}", f"Install folder: {owner or pc.install}", *lines)),
        encoding="utf-8")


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
        "23:10:47    Installed FFmpeg.",
        "23:12:35    Her memory's search model (about 1.2 GB) starts downloading in the background now.",
        "23:12:35    background download 'memory' (python pid 1352): Qwen/Qwen3-Embedding-0.6B",
        "23:16:12    Her memory's search model is in place.",
        f"23:16:12    Install log also copied to: {project / 'logs' / 'install_log.txt'}",
    )), encoding="utf-8")
    assert list(cleanup.archived_events(pc.install, project, pc.home)) == [
        cleanup.Event("conda", prefix, datetime(2026, 11, 29, 23, 10, 18), datetime(2026, 11, 29, 23, 9, 32), "Miniconda3"),
        cleanup.Event("ffmpeg", None, datetime(2026, 11, 29, 23, 10, 47), datetime(2026, 11, 29, 23, 10, 30)),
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


def make_conda(pc, kind="miniconda3"):
    prefix = pc.home / kind
    meta = prefix / "conda-meta"
    meta.mkdir(parents=True)
    (meta / "history").write_text("==> 2025-01-01 12:00:00 <==\n# cmd: constructor\n+main::conda-25-1\n", encoding="utf-8")
    (meta / "conda-25-1.json").write_text(json.dumps({"files": ["bin/conda"]}), encoding="utf-8")
    (prefix / "bin").mkdir()
    (prefix / "bin/conda").touch()
    return prefix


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
    executable.touch()
    entry = cleanup.Registration("conda", "user", "", "Miniconda3 25", "", "25", "", f'"{executable}"')
    records = [entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: records)
    write_log(pc, "Installed Miniconda.", f"Using conda: {prefix}/Scripts/conda.exe")
    target = pc.install / "runtime" / "envs" / "amadeus"
    target.mkdir(parents=True)
    (target / "python.exe").touch()
    old = prefix / "envs" / "amadeus"
    old.parent.mkdir()
    subprocess.run([powershell, "-NoProfile", "-Command",
                    "New-Item -ItemType Junction -Path $env:AMADEUS_TEST_LINK "
                    "-Target $env:AMADEUS_TEST_TARGET -ErrorAction Stop | Out-Null"],
                   env=dict(os.environ, AMADEUS_TEST_LINK=str(old), AMADEUS_TEST_TARGET=str(target)), check=True)
    (pc.install / "runtime" / "env_links.txt").write_text(f"{old}\n{target}\n", encoding="utf-8")

    def uninstall(command, **kwargs):
        assert command == [str(executable), "/S"]
        assert cleanup.metadata(old) is None
        assert (target / "python.exe").is_file()
        shutil.rmtree(prefix)
        records.clear()

    with patch.object(subprocess, "run", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
        call.assert_called_once()
    assert not prefix.exists()
    assert (target / "python.exe").is_file()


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
                                      "missing-ffprobe", "valid", "preserved-zip-dates"])
def test_windows_ffmpeg_is_targeted_by_current_id_scope_and_version(pc, monkeypatch, capsys, evidence):
    path, entry = make_ffmpeg(pc)
    if evidence != "none":
        write_log(pc, "Installed FFmpeg.")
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
        shutil.rmtree(path)
        records.clear()

    with patch.object(subprocess, "run", side_effect=uninstall) as call:
        cleanup.cleanup(pc)
    removed = evidence in ("valid", "preserved-zip-dates")
    assert call.call_count == int(removed)
    assert path.exists() is not removed
    if evidence == "missing-ffprobe":
        output = capsys.readouterr()
        assert f"Kept FFmpeg (0.00 GB, {path}) because Amadeus could not verify this copy is safe to remove." in output.out
        assert "winget uninstall --id Gyan.FFmpeg --exact --scope user" in output.out
        diagnostic = "the WinGet folder lacks a unique ffmpeg.exe and ffprobe.exe"
        assert diagnostic in output.err
        assert diagnostic not in output.out


def test_winget_payload_inventory_is_rechecked_before_uninstall(pc, monkeypatch, capsys):
    path, entry = make_ffmpeg(pc)
    write_log(pc, "Installed FFmpeg.")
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
    write_log(pc, "Installed FFmpeg.")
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
    write_log(pc, "Installed FFmpeg.")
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


@pytest.mark.parametrize("include_location", [True, False])
def test_windows_conda_requires_matching_registration_and_waits_for_vendor(pc, monkeypatch, include_location):
    prefix = make_conda(pc)
    executable = prefix / "Uninstall-Miniconda3.exe"
    executable.touch()
    support = prefix / "pre_uninstall.bat"
    support.touch()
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
    records.append(cleanup.Registration("conda", "user", str(prefix) if include_location else "", "Miniconda3 25",
                                        "", "25", "", f'"{executable}"'))

    def uninstall(command, **kwargs):
        assert command == [str(executable), "/S"]
        assert kwargs["timeout"] == cleanup.UNINSTALL_TIMEOUT
        shutil.rmtree(prefix)
        records.clear()

    with patch.object(subprocess, "run", side_effect=uninstall):
        cleanup.cleanup(pc)
    assert not prefix.exists()


@pytest.mark.parametrize("location", ["missing", "runtime", "contradictory"])
def test_runtime_conda_uninstall_registration_cannot_claim_old_conda(pc, monkeypatch, capsys, location):
    prefix = make_conda(pc)
    (prefix / "Uninstall-Miniconda3.exe").touch()
    runtime = pc.install / "runtime" / "miniconda3"
    runtime.mkdir()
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


def test_late_cleanup_is_wired_after_move_commits_and_startup_checks():
    windows = (ROOT / "scripts/install_windows.ps1").read_text(encoding="utf-8-sig")
    assert windows.index("Save-RuntimePaths $proj $amPy") < windows.index("\n    Invoke-OutsideCleanup\n")
    invocation = windows.split("function Invoke-OutsideCleanup", 1)[1].split("function Show-InstallSummary", 1)[0]
    assert invocation.index("Test-CleanupStartup") < invocation.index("'--apply'") < invocation.index("& $amPy")
    assert "@arguments 2>&1" in invocation and "[System.Management.Automation.ErrorRecord]" in invocation
    assert "Write-LogOnly ($_.ToString())" in invocation
    for platform in ("linux", "macos"):
        unix = (ROOT / f"scripts/install_{platform}.sh").read_text(encoding="utf-8")
        assert unix.index("\nwrite_runtime ||") < unix.index("\nretire_outside_installs\n")
        invocation = unix.split("retire_outside_installs() {", 1)[1].split("\n}\n", 1)[0]
        assert invocation.index("cleanup_startup_check") < invocation.index("--apply") < invocation.index('"$helper" \\')
        assert '2>>"$INSTALL_LOG"' in invocation
