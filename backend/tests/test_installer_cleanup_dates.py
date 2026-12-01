"""Which outside items count as Amadeus's: end dates, the arrival date and change-time-bounded dates.

Review findings of 2026-12-01 (v3.4 installer reviews): C (programs Amadeus never installed), D (an install
folder older than Amadeus), E (arrival dated from her own marks outside) and G (unpacked files that look older).
"""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch

import pytest

from test_installer_cleanup import cleanup, make_conda, pc  # noqa: F401  (pc is a fixture)

REAL_END_DATES = dict(cleanup.LAST_INSTALLED_BY_AMADEUS)


def set_arrival(pc, when):
    cleanup.save_json(pc.install / "Amadeus-Project/.runtime/first_arrival.json", when.isoformat())


def winget_tool(pc, monkeypatch, kind, installed):
    monkeypatch.setattr(cleanup, "WINDOWS", True)
    monkeypatch.setattr(cleanup, "LAST_INSTALLED_BY_AMADEUS", REAL_END_DATES)
    pc.own_dev_tools_ready = True
    local = pc.home / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    path = local / "Programs" / cleanup.WINDOWS_TOOL_FOLDERS[kind]
    path.mkdir(parents=True)
    key = "Git_is1" if kind == "win-git" else "{4F69AE96-1DB2-4864-BFC5-13D73F54F2F1}"
    command = f'"{path / "unins000.exe"}"' if kind == "win-git" else f"MsiExec.exe /I{key}"
    name = "Git" if kind == "win-git" else "Node.js"
    entry = cleanup.Registration(key, "user", str(path), name, cleanup.WINDOWS_TOOL_IDS[kind], "1.0", "", command)
    registrations = [entry]
    monkeypatch.setattr(cleanup, "windows_registrations", lambda: registrations)
    monkeypatch.setattr(cleanup, "winget_command", lambda: "winget.exe")
    birth = cleanup.installation_time
    monkeypatch.setattr(cleanup, "installation_time", lambda item: installed if item == path else birth(item))

    def vendor(args, **kwargs):
        shutil.rmtree(path)
        registrations.clear()

    return path, vendor


@pytest.mark.parametrize("kind", ["win-git", "win-node"])
def test_a_program_installed_after_amadeus_stopped_installing_it_is_kept(pc, monkeypatch, capsys, kind):
    set_arrival(pc, datetime(2026, 10, 1, 12))
    path, vendor = winget_tool(pc, monkeypatch, kind, datetime(2026, 12, 5, 9))
    with patch.object(subprocess, "run", side_effect=vendor) as run:
        cleanup.cleanup(pc)
        run.assert_not_called()
    assert path.is_dir()
    assert "after Amadeus stopped installing it (2026-11-07)" in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["win-git", "win-node"])
def test_a_program_from_amadeus_years_is_still_removed(pc, monkeypatch, kind):
    set_arrival(pc, datetime(2026, 10, 1, 12))
    path, vendor = winget_tool(pc, monkeypatch, kind, datetime(2026, 10, 1, 12, 5))
    with patch.object(subprocess, "run", side_effect=vendor) as run:
        cleanup.cleanup(pc)
        run.assert_called_once()
    assert not path.exists()


def test_a_later_logged_run_of_an_old_installer_moves_the_end_date(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "LAST_INSTALLED_BY_AMADEUS", REAL_END_DATES)
    late = datetime(2026, 12, 2, 8)
    events = [cleanup.Event("win-git", None, late)]
    assert cleanup.installed_after_amadeus_stopped("win-git", datetime(2026, 12, 2, 9), ())
    assert not cleanup.installed_after_amadeus_stopped("win-git", datetime(2026, 12, 2, 9), events)
    assert not cleanup.installed_after_amadeus_stopped("conda", datetime(2030, 1, 1), ())   # still installed
    assert not cleanup.installed_after_amadeus_stopped("win-git", None, ())                 # unknown date


def test_arrival_ignores_an_install_folder_that_existed_before_amadeus(pc, monkeypatch):
    folder_made, project_made = datetime(2019, 3, 1), datetime(2026, 10, 20, 9)
    project = pc.install / "Amadeus-Project"
    monkeypatch.setattr(cleanup, "installation_time",
                        lambda item: folder_made if item == pc.install else project_made)
    assert cleanup.first_arrival(pc.install, pc.home) == project_made
    # A Git for Windows from 2023 is the user's, not "after Amadeus".
    assert cleanup.owned_before_arrival(datetime(2023, 5, 1), cleanup.first_arrival(pc.install, pc.home))
    # A folder of the user's with a generic name does not date Amadeus either.
    (pc.install / "models").mkdir()
    monkeypatch.setattr(cleanup, "installation_time",
                        lambda item: folder_made if item.name in {"Amadeus", "models"} else project_made)
    assert cleanup.first_arrival(pc.install, pc.home) == project_made
    assert project.is_dir()


@pytest.mark.parametrize("windows", [False, True])
def test_arrival_uses_this_copys_own_envs_outside_but_not_other_copies_or_gptsovits(pc, monkeypatch, windows):
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    prefix = make_conda(pc)
    early, earlier, earliest = (pc.event_time - timedelta(days=days) for days in (10, 20, 30))
    for name, stamp in (("amadeus", early), ("amadeus-test", earlier), ("GPTSoVits", earliest)):
        meta = prefix / "envs" / name / "conda-meta"
        meta.mkdir(parents=True)
        (meta / "history").write_text(f"==> {stamp} <==\n", encoding="utf-8")
    assert cleanup.first_arrival(pc.install, pc.home) == early
    # A copy installed with -EnvSuffix test is dated by its own envs only.
    (pc.install / "Amadeus-Project/.runtime/env_suffix.txt").write_text("-test", encoding="utf-8")
    assert cleanup.first_arrival(pc.install, pc.home) == earlier


def test_arrival_uses_the_old_tools_folder_after_a_fresh_reinstall(pc, monkeypatch):
    part = pc.home / ".amadeus-tools/node"
    part.mkdir(parents=True)
    made = pc.event_time - timedelta(days=40)
    birth = cleanup.installation_time
    monkeypatch.setattr(cleanup, "installation_time", lambda item: made if item == part else birth(item))
    assert cleanup.first_arrival(pc.install, pc.home) == made


def test_an_unpacked_mac_tool_is_dated_by_its_change_time(pc, monkeypatch, tmp_path):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "MACOS", True)
    archive_date = datetime(2025, 6, 1)
    folder = tmp_path / "git-lfs-3.8.0"
    (folder / "bin").mkdir(parents=True)
    (folder / "bin/git-lfs").write_bytes(b"binary")
    monkeypatch.setattr(cleanup, "installation_time", lambda item: archive_date)   # birth moved back by unzip
    assert cleanup.folder_install_date(folder) > archive_date + timedelta(days=30)
    assert cleanup.file_install_date(folder / "bin/git-lfs") > archive_date + timedelta(days=30)
    monkeypatch.setattr(cleanup, "MACOS", False)            # Linux with a birth time: tar cannot move it back
    assert cleanup.folder_install_date(folder) == archive_date


def test_linux_git_lfs_without_birth_time_is_dated_by_change_not_modification_time(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "installation_time", lambda item: None)
    binary = pc.home / ".local/bin/git-lfs"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"binary")
    built = datetime(2024, 1, 1).timestamp()
    os.utime(binary, (built, built))                    # a package's file keeps its build date as modification time
    arrived = pc.event_time - timedelta(days=1)
    assert cleanup.file_install_date(binary) > arrived     # its change time (now), not its 2024 modification time
    # Only this fake binary counts here, not a Git LFS the test PC has itself (/usr/bin, PATH).
    monkeypatch.setenv("PATH", "")
    real = Path
    monkeypatch.setattr(cleanup, "Path", lambda *parts: real(pc.home / "no-such" / real(*parts).name)
                        if str(real(*parts)).startswith(("/usr", "/opt")) else real(*parts))
    assert not cleanup.user_has_git_lfs(pc.install, pc.home, arrived, [])


def test_homebrew_ffmpeg_after_macos_installer_v1_1_is_the_users(pc, monkeypatch, capsys):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "MACOS", True)
    monkeypatch.setattr(cleanup, "LAST_INSTALLED_BY_AMADEUS", REAL_END_DATES)
    homebrew = pc.home / "homebrew"
    monkeypatch.setattr(cleanup, "MAC_BREW_ROOTS", (homebrew,))
    monkeypatch.setattr(cleanup, "MAC_CLT", pc.home / "no Apple tools")
    (homebrew / "bin").mkdir(parents=True)
    (homebrew / "bin/brew").touch()
    keg = homebrew / "Cellar/ffmpeg/8.0"
    (keg / "bin").mkdir(parents=True)
    (keg / "bin/ffmpeg").touch()
    (keg / "INSTALL_RECEIPT.json").write_text(json.dumps({"time": datetime(2026, 11, 20).timestamp()}),
                                              encoding="utf-8")
    set_arrival(pc, datetime(2026, 10, 9, 15))
    with patch.object(cleanup.subprocess, "run") as run:
        cleanup.cleanup(pc)
        run.assert_not_called()
    assert keg.is_dir()
    assert "Kept: Homebrew FFmpeg" in capsys.readouterr().out


def test_macos_update_replaces_homebrew_ffmpeg_with_her_own_and_proves_it_before_cleanup():
    from pathlib import Path
    text = (Path(cleanup.__file__).parent / "install_macos.sh").read_text(encoding="utf-8")
    step = text[text.index("homebrew_ffmpeg_on_path() {"):text.index('log "  FFmpeg: present on this Mac')]
    assert '[ "${PREFER_PRIVATE_MAC_TOOLS:-0}" = 1 ] && homebrew_ffmpeg_on_path' in step
    assert 'ffmpeg_works "$FFMPEG_BIN"; then args+=(--own-ffmpeg-ready)' in text


def test_a_linux_conda_with_only_its_installer_entry_gets_a_change_time_date(pc, monkeypatch):
    # Finding P: no birth time and no real conda transaction used to leave no date at all ("no proof" -> removed).
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "installation_time", lambda item: None)
    prefix = make_conda(pc)                      # its history holds only the "constructor" entry
    years_ago = datetime(2024, 2, 1)
    monkeypatch.setattr(cleanup, "folder_install_date", lambda item: years_ago if item == prefix else None)
    assert cleanup.item_install_date("conda", prefix, None) == years_ago


def test_first_arrival_is_saved_with_its_utc_offset(pc):
    # Finding Q: a saved local time without a zone would move against file dates after a time zone change.
    cleanup.remember_first_arrival(pc.install, pc.home)
    saved = cleanup.read_json(pc.install / "Amadeus-Project/.runtime/first_arrival.json", None)
    assert datetime.fromisoformat(saved).tzinfo is not None
    assert cleanup.parse_date(saved) == cleanup.first_arrival(pc.install, pc.home)


@pytest.mark.parametrize("windows", [False, True])
def test_a_condarc_left_empty_is_removed_on_every_system(pc, monkeypatch, windows):
    # Finding R: Windows installers also wrote "notify_outdated_conda: false"; an empty file stayed behind.
    monkeypatch.setattr(cleanup, "WINDOWS", windows)
    config = pc.home / ".condarc"
    config.write_text("notify_outdated_conda: false\n", encoding="utf-8")
    edits = cleanup.cleanup_conda_edits(pc.home / "miniconda3", pc.home, pc.event_time - timedelta(days=1),
                                        removing=False)
    cleanup.apply_config_edits({"edits": edits}, pc.home)
    assert not config.exists()
