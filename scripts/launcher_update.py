"""Update choices and platform installer handoff for the launcher."""
from __future__ import annotations

import math
import os
import re
import sys
import time
import webbrowser
from contextlib import contextmanager
from http.client import HTTPException
from pathlib import Path
from threading import Thread
from urllib.request import urlopen

from update_check import SNOOZE_DAYS, UPDATE_RESUME_NAME, UpdateCheck, version_key

# ---- TUNABLES ----
COUNTDOWN_SECONDS = 35
KEY_POLL_SECONDS = 0.05
INSTALLER_BASE = "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts"
DOWNLOAD_TIMEOUT_SECONDS = 20
MAX_INSTALLER_BYTES = 8 * 1024 * 1024
UPDATE_EXIT_CODE = 75
PENDING_UPDATE_NAME = "pending_update.txt"
PENDING_UPDATE_ARGS_NAME = "pending_update_args.txt"
UPDATE_SOURCE = "AMADEUS_UPDATE_SOURCE"
UPDATE_BRANCH = "AMADEUS_UPDATE_BRANCH"

_BRANCH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*")
_UNSAFE_SOURCE_CHARS = frozenset('"\'&|%!^<>`$;*?')


@contextmanager
def _console_keys():
    stdin = sys.stdin
    if not stdin or not stdin.isatty() or not sys.stdout.isatty():
        yield None
        return
    if os.name == "nt":
        import msvcrt

        def read():
            if not msvcrt.kbhit():
                return None
            key = msvcrt.getwch()
            if key in ("\x00", "\xe0"):
                msvcrt.getwch()
            return key

        yield read
        return

    import select
    import termios
    import tty

    fd = stdin.fileno()
    try:
        saved = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    except (OSError, termios.error):
        yield None
        return
    try:
        yield lambda: os.read(fd, 1).decode("ascii", "replace") if select.select([fd], [], [], 0)[0] else None
    finally:
        termios.tcsetattr(fd, termios.TCSAFLUSH, saved)


def _console_text(text: str) -> str:
    clean = "".join(ch if ch.isprintable() else " " for ch in text).strip()
    encoding = sys.stdout.encoding or "utf-8"
    return clean.encode(encoding, errors="replace").decode(encoding)


def check_at_start(runtime_dir: Path, say) -> str | None:
    """Return the release tag when the user asks to update before startup."""
    updates = UpdateCheck(runtime_dir)
    status = updates.status()
    if not status["version"] or not status["check_at_start"]:
        return None
    try:
        status = updates.check()
    except OSError:
        say("Could not check for updates.")
        return None
    if status["check_error"]:
        say("Could not check for updates.")
        return None
    release = status["release"]
    if not release or updates.snoozed():
        return None

    title = _console_text(release["title"])
    say(f'New version available: {release["tag"]} "{title}"  (you have {status["version"]})')
    say(f'Change log: {release["url"]}')
    with _console_keys() as read:
        if read is None:
            return None
        say()
        say(f"  U / Enter = update now    C = open change log    R = remind me in {SNOOZE_DAYS} days")
        say("  any other key = start Amadeus")
        deadline = time.monotonic() + COUNTDOWN_SECONDS
        previous = None
        try:
            while (left := math.ceil(deadline - time.monotonic())) > 0:
                if left != previous:
                    print(f"\rStarting Amadeus in {left:2} s...", end="", flush=True)
                    previous = left
                key = read()
                if key is None:
                    time.sleep(KEY_POLL_SECONDS)
                    continue
                if key.lower() == "c":
                    # Some Unix browser launchers block until the browser exits.
                    Thread(target=webbrowser.open, args=(release["url"],), daemon=True).start()
                    continue
                if key.lower() == "r":
                    try:
                        updates.snooze()
                    except OSError:
                        print("\nCould not save the update reminder.", end="")
                return release["tag"] if key.lower() in ("u", "\n", "\r") else None
        finally:
            print(flush=True)
    say("No choice made - starting Amadeus. You can still update: restart Amadeus, "
        "or open Settings > System in the app.")
    return None


def installer_name() -> str:
    if os.name == "nt":
        return "install_windows.ps1"
    return "install_macos.sh" if sys.platform == "darwin" else "install_linux.sh"


def _local_source(value: str) -> Path:
    source = Path(value).absolute()
    if (not value.isprintable() or not str(source).isprintable()
            or _UNSAFE_SOURCE_CHARS.intersection(value + str(source))):
        raise OSError(f"Invalid {UPDATE_SOURCE} path")
    if not (source / ".git").exists():
        raise OSError(f"{UPDATE_SOURCE} must contain .git")
    return source


def stage_update(runtime_dir: Path, tag: str, *, from_settings: bool, say) -> bool:
    """Stage the installer before asking the start script to take over."""
    if version_key(tag) is None:
        return False
    name = installer_name()
    installer = runtime_dir.parent.parent / "downloads" / "updater" / name
    pending = runtime_dir / PENDING_UPDATE_NAME
    pending_args = runtime_dir / PENDING_UPDATE_ARGS_NAME
    resume = runtime_dir / UPDATE_RESUME_NAME
    source_override = os.environ.get(UPDATE_SOURCE)
    branch_override = os.environ.get(UPDATE_BRANCH)
    try:
        branch = branch_override or "main"
        if not _BRANCH.fullmatch(branch):
            raise OSError(f"Invalid {UPDATE_BRANCH} name")
        source = _local_source(source_override) if source_override else None
        if source is None:
            say("Downloading the Amadeus installer...")
            with urlopen(f"{INSTALLER_BASE}/{name}", timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
                data = response.read(MAX_INSTALLER_BYTES + 1)
        else:
            with (source / "scripts" / name).open("rb") as file:
                data = file.read(MAX_INSTALLER_BYTES + 1)
        if not data or len(data) > MAX_INSTALLER_BYTES:
            raise OSError("Invalid installer download size")
        installer.parent.mkdir(parents=True, exist_ok=True)
        runtime_dir.mkdir(parents=True, exist_ok=True)
        temp = installer.with_suffix(".part")
        try:
            temp.write_bytes(data)
            if source is not None or branch_override:
                # One tab separates branch and source. There is no trailing newline.
                pending_args.write_text(f"{branch}\t{source or ''}", encoding="utf-8")
            else:
                pending_args.unlink(missing_ok=True)
            pending.write_text(tag + "\n", encoding="ascii")
            resume.write_text("settings" if from_settings else "console", encoding="ascii")
            temp.replace(installer)
        except OSError:
            temp.unlink(missing_ok=True)
            pending.unlink(missing_ok=True)
            pending_args.unlink(missing_ok=True)
            resume.unlink(missing_ok=True)
            raise
    except (OSError, HTTPException) as exc:
        say(f"Could not prepare the Amadeus update ({exc}).")
        return False
    return True


def take_update_resume(runtime_dir: Path) -> bool:
    """Consume the first-start marker. Settings already has a page open."""
    marker = runtime_dir / UPDATE_RESUME_NAME
    try:
        settings = marker.read_text(encoding="ascii") == "settings"
        marker.unlink()
        return settings
    except (OSError, ValueError):
        return False
