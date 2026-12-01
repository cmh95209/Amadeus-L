"""The user's "N" (keep her tools where they are) and a fresh install's check for an earlier, deleted Amadeus.

MH 2026-12-01: "No" means nothing is moved and no old program is removed; only junk (old installer temp files, the
old voice-model clone) and the download caches go. A fresh install cleans only what an earlier Amadeus left.
"""
from datetime import timedelta

from test_installer_cleanup import cleanup, make_conda, pc  # noqa: F401  (pc is a fixture)


def test_no_keeps_programs_envs_tools_and_settings_but_clears_junk_and_caches(pc, monkeypatch):
    monkeypatch.setattr(cleanup, "WINDOWS", False)
    monkeypatch.setattr(cleanup, "MACOS", False)
    prefix = make_conda(pc)                                      # dated now: Amadeus's under the date rule
    env = prefix / "envs/amadeus"
    (env / "conda-meta").mkdir(parents=True)
    (env / "conda-meta/history").write_text(f"==> {pc.event_time} <==\n", encoding="utf-8")
    tool = pc.home / ".amadeus-tools/node"
    tool.mkdir(parents=True)
    settings = pc.home / ".condarc"
    settings.write_text("notify_outdated_conda: false\n", encoding="utf-8")
    temp = pc.home / "tmp"
    temp.mkdir()
    junk = temp / "amadeus-ffmpeg.zip"
    junk.write_bytes(b"old download")
    pip = pc.home / ".cache/pip"
    pip.mkdir(parents=True)
    (pip / "wheel").write_bytes(b"cached")
    pc.apply = False                     # N runs without the startup gate: nothing it touches is a program
    pc.keep_outside = True
    pc.legacy_temp = [temp]
    cleanup.cleanup(pc)
    assert prefix.is_dir() and env.is_dir() and tool.is_dir() and settings.read_text() != ""
    assert not junk.exists() and not pip.exists()
    assert (pc.install / "Amadeus-Project/.runtime" / cleanup.SHARED_CACHES_DONE).is_file()
    # The next N update leaves the user's new downloads alone.
    pip.mkdir(parents=True)
    (pip / "wheel").write_bytes(b"cached")
    cleanup.cleanup(pc)
    assert (pip / "wheel").is_file() and prefix.is_dir()


def test_a_fresh_install_finds_a_deleted_amadeus_by_its_own_leftovers(pc):
    assert not cleanup.has_old_amadeus_items(pc.install, pc.home)
    prefix = make_conda(pc)
    env = prefix / "envs/amadeus"
    (env / "conda-meta").mkdir(parents=True)
    (env / "conda-meta/history").write_text(f"==> {pc.event_time - timedelta(days=30)} <==\n", encoding="utf-8")
    assert cleanup.has_old_amadeus_items(pc.install, pc.home)
    # Another copy still in the default folder: its envs are not leftovers of a deleted one.
    other = pc.home / "Amadeus/Amadeus-Project/.git"
    other.mkdir(parents=True)
    assert not cleanup.has_old_amadeus_items(pc.install, pc.home)


def test_a_fresh_install_with_an_old_log_in_its_folder_still_counts(pc):
    (pc.install / "install_log.txt").write_text(
        f"Amadeus install (installer v3.3.0) started {pc.event_time:%m/%d/%Y %H:%M:%S}\n", encoding="utf-8")
    assert cleanup.has_old_amadeus_items(pc.install, pc.home) == cleanup.has_legacy_install_log(pc.install)
