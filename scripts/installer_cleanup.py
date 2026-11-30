"""Reconcile outside-install receipts and retire verified legacy components."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import plistlib
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import uuid
import zipfile
import zlib


FFMPEG_ID = "Gyan.FFmpeg"
MODEL = "models--Qwen--Qwen3-Embedding-0.6B"
MODEL_FILES = frozenset(map(Path, (".gitattributes", "README.md", "config.json", "config_sentence_transformers.json",
                                  "generation_config.json", "merges.txt", "model.safetensors", "modules.json",
                                  "tokenizer.json", "tokenizer_config.json", "vocab.json", "1_Pooling/config.json")))
INSTALL_WINDOW = timedelta(minutes=15)
LOG_RESOLUTION = timedelta(seconds=1)
UNINSTALL_TIMEOUT = 180
VENDOR_SETTLE_SECONDS = 180  # time a vendor uninstaller may keep deleting after it returns
ARCHIVE_TAIL = 1024 * 1024
ARCHIVE_TIMEOUT = 12
UNIX_INSTALL_WINDOW = timedelta(hours=8)
GIB = 1024**3
WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
DIRECTORY_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_DIRECTORY", 0x10)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
LABELS = {"ffmpeg": "FFmpeg", "conda": "Conda", "embedder": "older copy of her memory model",
          "tools": "old Amadeus tool links", "win-git": "Git", "win-lfs": "Git LFS", "win-node": "Node.js",
          "brew-node": "Homebrew Node.js", "brew-git-lfs": "Homebrew Git LFS", "clt": "Apple Command Line Tools"}
WINDOWS_LOG_HEADER = re.compile(r"Amadeus install \(installer (v\d+(?:\.\d+){0,2}(?:-pinned)?)\) started (.+)")
LEGACY_WINDOWS_TOOLS = {"v2", "v4.11", "v4.12", "v4.12.1"}
WINDOWS_TOOL_IDS = {"win-lfs": "Git.LFS", "win-git": "Git.Git", "win-node": "OpenJS.NodeJS.LTS"}
WINDOWS_TOOL_FOLDERS = {"win-lfs": "Git LFS", "win-git": "Git", "win-node": "nodejs"}
WINDOWS_TOOL_FILES = {"win-lfs": ("git-lfs.exe",), "win-git": ("cmd/git.exe",), "win-node": ("node.exe", "npm.cmd")}
MAC_BREW_ROOTS = (Path("/opt/homebrew"), Path("/usr/local"))
MAC_CLT = Path("/Library/Developer/CommandLineTools")
MAC_CLT_PKG = "com.apple.pkg.CLTools_Executables"
MAC_BREW_FORMULAE = {"brew-node": "node", "brew-git-lfs": "git-lfs"}
MAC_LFS_VERSION = "3.8.0"
MAC_LFS_FOLDER = f"git-lfs-{MAC_LFS_VERSION}"
MAC_LFS_ARCHIVE_LIMIT = 8 * 1024 * 1024
# Published checksums for the two ZIPs used by the v2.0–v3.3.0 Mac installers.
MAC_LFS_ARCHIVE_SHA256 = {
    "arm64": "caff76a7d070d8160c89bc39b6e85d98f24135b6fed038a3b4de2590d25102d8",
    "amd64": "f1c17aeca0b4eaab9ea606226477dbed3b84b56fe0811a9f967d2ea2b2393c53",
}
UNIX_LOG_BANNER = re.compile(r"AMADEUS INSTALLER for (?:LINUX|MAC OS)\s+(v\d+(?:\.\d+){1,2}(?:-pinned)?)")
LEGACY_EMBED_VERSIONS = re.compile(r"v3\.(?:2\.\d+|3\.0)(?:-pinned)?")
# Windows used different installer versions from the app tags through v3.1.0.
WINDOWS_BACKGROUND_EMBED = {"v4.13", "v4.13.4", "v3.1.1", "v3.2.0", "v3.2.1", "v3.3.0"}
WINDOWS_CONDA_DOWNLOAD_VERSIONS = {"v4.11", "v4.12", "v4.12.1", "v4.13"}
WINDOWS_CONDA_DOWNLOAD = "Downloading Miniconda from Anaconda (about 125 MB, can take a few minutes)..."
LEGACY_EMBED_START = "Her memory's search model (about 1.2 GB) starts downloading in the background now."
LEGACY_SHELL_INIT = "(Conda was also added to your terminal's startup file - undo with 'conda init --reverse'.)"
# The NSIS build observed in the v3.3.0 Windows Sandbox migration.
KNOWN_NSIS_BUILDS = {"py314_26.9.4-1"}


def metadata(path: Path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def linked(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE)


def file_link(info):
    return stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & DIRECTORY_ATTRIBUTE)


def ordinary(path: Path, *, leaf_link: bool = False) -> None:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("path is outside the approved locations")
    for part in (*reversed(path.parents), path):
        info = metadata(part)
        if info and linked(info) and (part != path or not leaf_link):
            raise ValueError("folder points elsewhere")


def linux_mounts():
    if not sys.platform.startswith("linux"):
        return set()
    rows = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="surrogateescape").splitlines()
    return {Path(re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), row.split()[4])) for row in rows}


def tree_files(root: Path, *, allow_links=False, skip=(), include_dirs=False):
    """Yield entries without descending through symlinks, junctions or mounts."""
    ordinary(root)
    mounts = linux_mounts()
    if root in mounts or (os.name != "nt" and root.is_mount()):
        raise ValueError("cleanup folder is a mount")
    device = root.stat().st_dev

    def walk(folder):
        for path in folder.iterdir():
            info = path.lstat()
            relative = path.relative_to(root)
            if path in mounts or info.st_dev != device or (os.name != "nt" and stat.S_ISDIR(info.st_mode) and path.is_mount()):
                raise ValueError("tree contains a mount")
            if relative.parts in skip:
                continue
            if linked(info):
                if not allow_links:
                    raise ValueError("tree contains links")
                yield path, info
            elif stat.S_ISDIR(info.st_mode):
                if include_dirs:
                    yield path, info
                yield from walk(path)
            elif stat.S_ISREG(info.st_mode):
                yield path, info
            else:
                raise ValueError("tree contains a special file")

    yield from walk(root)


def digest(path, algorithm="sha256"):
    with path.open("rb") as source:
        result = hashlib.new(algorithm, usedforsecurity=algorithm != "md5")
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            result.update(chunk)
        return result.hexdigest()


def git_blob_digest(path):
    result = hashlib.sha1(f"blob {path.stat().st_size}\0".encode(), usedforsecurity=False)
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def read_json(path, default):
    ordinary(path)
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default


def save_json(path, value):
    ordinary(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".cleanup-")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class Event:
    kind: str
    path: Path | None
    time: datetime
    started: datetime | None = None
    product: str | None = None
    version: str | None = None
    scope: str | None = None
    unix_undated: bool = False
    shell_init: bool = False
    notify_setting: bool = False
    install_finished: datetime | None = None


def parse_date(text):
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %I:%M:%S %p", "%d/%m/%Y %H:%M:%S"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
        return None


def default_embedder(home):
    return home / ".cache" / "huggingface" / "hub" / MODEL


def log_is_bound(lines, install, log_path):
    project = install / "Amadeus-Project"
    owners = {"Install folder: ": (install,), "App and voice files: ": (project,),
              "Install log also copied to: ": (project / "logs" / "install_log.txt",),
              "- the app (into: ": (install,),
              "(Install log saved to: ": tuple(install / name for name in
                                               ("install_log.txt", "install_linux.log", "install_macos.log"))}
    has_owner = False
    for line in lines:
        for prefix, paths in owners.items():
            if line.startswith(prefix):
                owner = line[len(prefix):]
                if prefix in {"(Install log saved to: ", "- the app (into: "}:
                    owner = owner.removesuffix(")")
                if Path(owner) not in paths:
                    return False
                has_owner = True
    if has_owner:
        return True
    header = WINDOWS_LOG_HEADER.fullmatch(next((line for line in lines if line), ""))
    if header and parse_date(header[2]) and log_path.parent in (install, project / "logs"):
        return log_path.name == "install_log.txt" or bool(re.fullmatch(r"install_log_legacy_[0-9a-f]{32}\.txt", log_path.name))
    # The older Unix scripts could truncate their banner and stop before writing an owner footer.
    archive = re.fullmatch(r"install_(linux|macos)_legacy\.mtime\.[A-Za-z0-9]{6}", log_path.name)
    if archive and log_path.parent == install:
        os_label = "Linux version" if archive[1] == "linux" else "macOS version"
        return ("STEP 0: How should Amadeus think?" in lines
                and any(line.startswith(os_label) for line in lines)
                and "STEP 2: Making sure the basic tools are present" in lines)
    return False


def legacy_events(lines, install, log_path, home, *, log_end=None):
    """Read dated install events from a log bound to this checkout."""
    clocks = r"^(?:(\d{4}-\d\d-\d\d) )?(\d\d:\d\d:\d\d)\s+"
    raw_lines = [re.sub(r"\x1b\[[0-9;]*m", "", line).strip() for line in lines]
    cleaned = [re.sub(clocks, "", line).strip() for line in raw_lines]
    if not log_is_bound(cleaned, install, log_path):
        return
    if log_end and (log_path.name.startswith("install_macos_legacy.mtime.") or
                    f"(Install log saved to: {install / 'install_macos.log'})" in cleaned):
        yield from legacy_mac_tool_events(cleaned, log_end)
    started = None
    legacy_embed = False
    install_starts = {}
    ffmpeg_scopes = set()
    ffmpeg_ids = set()
    ffmpeg_versions = set()
    conda_install = None
    windows_version = ""
    old_windows_tools = False
    prior_clock = None
    already_present = set()
    events = []
    install_finished = None
    embed_download = None
    completed_embed = None
    # Released Windows installers from v2.0 / installer v4.11 run `conda config --set
    # notify_outdated_conda false` right after logging this terms-of-service line.
    windows_log = any(WINDOWS_LOG_HEADER.fullmatch(line) for line in cleaned)
    notify_setting = windows_log and any(line.startswith("Conda terms of service handled") for line in cleaned)
    shell_init = LEGACY_SHELL_INIT in cleaned
    for raw, line in zip(raw_lines, cleaned):
        windows_header = WINDOWS_LOG_HEADER.fullmatch(line)
        unix_banner = UNIX_LOG_BANNER.fullmatch(line)
        if windows_header:
            windows_version = windows_header[1].removesuffix("-pinned")
            legacy_embed = windows_version in WINDOWS_BACKGROUND_EMBED
        elif unix_banner:
            legacy_embed = bool(LEGACY_EMBED_VERSIONS.fullmatch(unix_banner[1]))
        date_line = re.fullmatch(r"Install started at (.+)", line)
        if windows_header or date_line:
            yield from with_install_finish(events, install_finished, already_present)
            events.clear()
            already_present.clear()
            old_windows_tools = bool(windows_header and windows_version in LEGACY_WINDOWS_TOOLS)
            started = parse_date(windows_header[2] if windows_header else date_line[1])
            install_starts.clear()
            ffmpeg_scopes.clear()
            ffmpeg_ids.clear()
            ffmpeg_versions.clear()
            conda_install = embed_download = None
            install_finished = None
            prior_clock = None
            if not windows_header:
                windows_version = ""
            continue
        clock = re.match(clocks, raw)
        when = started
        if clock and (started or clock[1]):
            when = parse_date(f"{clock[1] or started.date()} {clock[2]}")
            if started and when and not clock[1] and when < started.replace(microsecond=0):
                when += timedelta(days=1)
        unix_conda = re.fullmatch(r"(Miniconda|Miniforge) installed at (/.+)\.", line)
        if unix_conda and (when or log_end):
            events.append(Event("conda", Path(unix_conda[2]), when or log_end, product=unix_conda[1] + "3",
                                unix_undated=not bool(when), shell_init=shell_init, notify_setting=shell_init))
        if line.startswith("(Install log saved to: ") and line.endswith(")"):
            install_finished = when if clock else log_end
        if not when:
            continue
        if old_windows_tools and clock:
            for name, kind in (("Git", "win-git"), ("Node.js", "win-node")):
                if line == f"{name} already present.":
                    already_present.add(kind)
                elif line == f"Installing {name} ... (can take a few minutes)":
                    install_starts[kind] = when
                elif line == f"Installed {name}." and kind in install_starts:
                    events.append(Event(kind, None, when, install_starts.pop(kind)))
            if line == "Git + LFS ready." and prior_clock and prior_clock <= when:
                events.append(Event("win-lfs", None, when, prior_clock))
            if line:
                prior_clock = when
        installing = re.fullmatch(r"Installing (FFmpeg|Miniconda)(?: for (this user|all users))? \.\.\."
                                  r"(?: \(can take a few minutes\))?", line)
        if installing:
            install_starts[installing[1]] = when
            if installing[1] == "FFmpeg":
                ffmpeg_scopes.clear()
                ffmpeg_ids.clear()
                ffmpeg_versions.clear()
                if installing[2]:
                    ffmpeg_scopes.add("user" if installing[2] == "this user" else "machine")
        winget = re.fullmatch(r">>> Installing FFmpeg[^:]*: .*\bwinget(?:\.exe)?\"?\s+install\s+(.+)", line, re.I)
        if winget:
            install_starts.setdefault("FFmpeg", when)
            for flag, values in (("scope", ffmpeg_scopes), ("id", ffmpeg_ids), ("version", ffmpeg_versions)):
                values.update(re.findall(rf'(?:^|\s)--{flag}(?:\s+|=)"?([\w.\-]+)', winget[1], re.I))
        found = re.fullmatch(r"\|\s+Found .+ \[([^]]+)\] Version (\S+)", line)
        if found and "FFmpeg" in install_starts:
            ffmpeg_ids.add(found[1])
            ffmpeg_versions.add(found[2])
        if line == "Installed FFmpeg.":
            events.append(Event("ffmpeg", None, when, install_starts.pop("FFmpeg", started),
                                next(iter(ffmpeg_ids)) if len(ffmpeg_ids) == 1 else None,
                                next(iter(ffmpeg_versions)) if len(ffmpeg_versions) == 1 else None,
                                next(iter(ffmpeg_scopes)) if len(ffmpeg_scopes) == 1 else None))
            ffmpeg_scopes.clear()
            ffmpeg_ids.clear()
            ffmpeg_versions.clear()
        if line == "Installed Miniconda." and not conda_install:
            conda_install = (None, install_starts.pop("Miniconda", started))
        # Before the direct installer logged its destination, these builds
        # always downloaded the official installer to install into the home prefix.
        if line == WINDOWS_CONDA_DOWNLOAD and windows_version in WINDOWS_CONDA_DOWNLOAD_VERSIONS:
            conda_install = (home / "miniconda3", when)
        direct = re.fullmatch(r"Installing Miniconda into (.+) \.\.\.", line)
        if direct:
            conda_install = (Path(direct[1]), when)
        # The direct-install branch also logs this stock status before "Using conda".
        if (line.startswith("Miniconda download/install failed:") or
                (line.startswith("Miniconda already present") and "(Amadeus' own copy)" not in line)):
            conda_install = None
        used = re.fullmatch(r"Using conda: (.+)[\\/]Scripts[\\/]conda\.exe", line)
        if used and conda_install:
            root = Path(used[1])
            if conda_install[0] in (None, root):
                events.append(Event("conda", root, when, conda_install[1], "Miniconda3", notify_setting=notify_setting))
            conda_install = None
        download = re.fullmatch(r"Downloading the memory model into (.+)\.\.\.", line)
        if download:
            embed_download = (Path(download[1]) / "hub" / MODEL, when)
        elif legacy_embed and line == LEGACY_EMBED_START:
            embed_download = (default_embedder(home), when)
        finished = re.fullmatch(r"Downloaded the memory model into (.+)\.", line)
        if finished:
            completed_embed = Event("embedder", Path(finished[1]) / "hub" / MODEL, when)
            if embed_download and embed_download[0] == completed_embed.path:
                completed_embed = Event("embedder", completed_embed.path, when, embed_download[1])
        elif line == "Her memory's search model is in place." and embed_download:
            completed_embed = Event("embedder", embed_download[0], when, embed_download[1])
        if "already cached" in line.lower() or "could not be downloaded" in line.lower():
            embed_download = None
            completed_embed = None
    yield from with_install_finish(events, install_finished, already_present)
    if completed_embed:
        yield completed_embed


def with_install_finish(events, finished, already_present=()):
    for event in events:
        if event.kind in already_present:
            continue
        if event.kind == "conda" and finished and finished > event.time:
            event = replace(event, install_finished=finished)
        yield event


def legacy_mac_tool_events(lines, ended):
    attempted = set()
    complete = {}
    for line in lines:
        if line == "Apple developer tools are not installed yet - asking macOS for them...":
            attempted.add("clt")
        elif line == "Apple developer tools installed - continuing." and "clt" in attempted:
            complete["clt"] = None
        elif line == "Node.js not found - installing it with Homebrew...":
            attempted.add("brew-node")
        elif match := re.fullmatch(r"Node\.js ready \(v([0-9.]+)\)\.", line):
            if "brew-node" in attempted:
                complete["brew-node"] = match[1]
        elif line.startswith("Node.js not found - installing the official build"):
            complete.pop("brew-node", None)
            attempted.discard("brew-node")
        elif line == "Installing Git-LFS (needed so the voice models download as real files)...":
            attempted.add("brew-git-lfs")
        elif line == "(trying your Homebrew first...)" and "brew-git-lfs" in attempted:
            attempted.add("brew-lfs-attempt")
        elif line == "(this Mac does not offer 'unzip' yet - using the built-in bsdtar...)":
            attempted.discard("brew-lfs-attempt")
        elif line == "Git-LFS ready." and "brew-lfs-attempt" in attempted:
            complete["brew-git-lfs"] = None
    for kind, version in complete.items():
        yield Event(kind, None, ended, ended - UNIX_INSTALL_WINDOW, version=version)


def installation_time(path):
    info = path.stat()
    birth = getattr(info, "st_birthtime", None)
    if birth is None and WINDOWS:
        birth = info.st_ctime
    if birth is None and sys.platform.startswith("linux"):
        stat_tool = next((tool for tool in ("/usr/bin/stat", "/bin/stat") if Path(tool).is_file()), None)
        if stat_tool is None:
            return None
        result = subprocess.run([stat_tool, "-c", "%W", str(path)], capture_output=True, text=True, check=True)
        birth = int(result.stdout.strip())
    return datetime.fromtimestamp(birth) if birth else None


def near_event(path, event):
    birth = installation_time(path)
    modified = datetime.fromtimestamp(path.stat().st_mtime)
    earliest = (event.started - LOG_RESOLUTION) if event.started else event.time - INSTALL_WINDOW
    latest = event.time + LOG_RESOLUTION
    return birth is not None and earliest <= birth <= latest and (path.is_dir() or modified <= latest)


def conda_event_matches(path, event):
    if not event.unix_undated:
        return near_event(path, event)
    history = path / "conda-meta" / "history"
    ordinary(history)
    installer = read_json(path / ".installer.info", {})
    if installer.get("name") != event.product or not installer.get("version"):
        return False
    first = re.match(r"==> (.+) <==", history.read_text(encoding="utf-8"))
    built = parse_date(first[1]) if first else None
    birth = installation_time(path)
    info_birth = installation_time(path / ".installer.info")
    return bool(built and birth and info_birth and built <= birth + LOG_RESOLUTION
                and abs(info_birth - birth) <= INSTALL_WINDOW
                and event.time - UNIX_INSTALL_WINDOW <= birth <= event.time + LOG_RESOLUTION)


def original_file(path, event):
    ordinary(path)
    return path.is_file() and near_event(path, event)


@dataclass(frozen=True)
class Registration:
    key: str
    scope: str
    path: str
    name: str
    package: str
    version: str
    date: str
    uninstaller: str
    publisher: str = ""


def windows_registrations():
    if not WINDOWS:
        return []
    import winreg

    records = set()
    for hive, scope in ((winreg.HKEY_CURRENT_USER, "user"), (winreg.HKEY_LOCAL_MACHINE, "machine")):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                root = winreg.OpenKey(hive, UNINSTALL_KEY, 0, winreg.KEY_READ | view)
            except FileNotFoundError:
                continue
            with root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    name = winreg.EnumKey(root, index)
                    with winreg.OpenKey(root, name, 0, winreg.KEY_READ | view) as entry:
                        def field(key):
                            try:
                                return str(winreg.QueryValueEx(entry, key)[0]).strip().strip('"')
                            except FileNotFoundError:
                                return ""

                        display = field("DisplayName")
                        records.add(Registration(name, scope, field("InstallLocation"), display,
                                                 field("WinGetPackageIdentifier"), field("DisplayVersion"),
                                                 field("InstallDate"), field("UninstallString"),
                                                 field("Publisher") if display.casefold() == "node.js" else ""))
    return records


def instance(path):
    ordinary(path)
    info = path.stat()
    if not info.st_ino:
        raise ValueError("filesystem cannot identify the current instance")
    return [info.st_dev, info.st_ino]


def read_link_target(path):
    raw = os.readlink(path)
    if os.name == "nt" and raw[:8].lower() == "\\\\?\\unc\\":
        raw = "\\\\" + raw[8:]
    target = Path(raw.removeprefix("\\\\?\\") if os.name == "nt" else raw)
    if target.is_absolute():
        if ".." not in target.parts:
            return target
    elif not target.anchor:
        parent = path.parent
        parts = iter(target.parts)
        for part in parts:
            if part != "..":
                tail = (part, *parts)
                if ".." not in tail:
                    return parent.joinpath(*tail)
                break
            if parent == parent.parent:
                break
            parent = parent.parent
    raise ValueError("a cache link has an ambiguous target")


def confined_conda_link(path, root):
    """Resolve package links component by component without visiting a path outside the package."""
    target = read_link_target(path)
    visited = {path}
    while target.is_relative_to(root):
        for entry in (*reversed(target.parents), target):
            if entry == root or not entry.is_relative_to(root):
                continue
            info = metadata(entry)
            if not info:
                return target
            if linked(info):
                if entry in visited or not stat.S_ISLNK(info.st_mode):
                    raise ValueError("the Conda tree contains an unverified link")
                visited.add(entry)
                target = read_link_target(entry) / target.relative_to(entry)
                break
        else:
            return target
    raise ValueError("a Conda link points outside its own tree")


def shared_blob_name(hub, target):
    name = target.name
    return (re.fullmatch(r"[0-9a-f]{64}", name) is not None
            and target == hub / "blobs" / name[:2] / name)


def regular_shared_blob(hub, target, mounts):
    if not shared_blob_name(hub, target):
        raise ValueError("the model blob points outside the shared Hugging Face blob layout")
    ordinary(target)
    info = metadata(target)
    if (not info or not stat.S_ISREG(info.st_mode)
            or any(mount.is_relative_to(hub) and target.is_relative_to(mount) for mount in mounts)
            or (os.name != "nt" and any(folder.is_mount() for folder in (target.parent, target.parent.parent)))):
        raise ValueError("the shared model blob is not an ordinary cache file")
    return info


def shared_model_blob(root, blob, snapshot_name, tree, shared, mounts):
    target = read_link_target(blob)
    info = regular_shared_blob(root.parent, target, mounts)
    sha256 = blob.name
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("the shared model blob has no payload SHA-256")
    if target.name != sha256:
        entry = tree.get("files", {}).get(snapshot_name.as_posix()) if tree.get("format_version") == 1 else None
        # Xet names the shared object separately from the LFS payload SHA-256.
        if (not isinstance(entry, dict) or entry.get("xet_hash") != target.name
                or entry.get("lfs_sha256") != sha256 or entry.get("size") != info.st_size
                or entry.get("lfs_size") != info.st_size):
            raise ValueError("the revision tree does not verify the shared model blob address")
    if target not in shared:
        if digest(target) != sha256:
            raise ValueError("the shared model blob has the wrong SHA-256")
        shared[target] = {"sha256": sha256, "key": instance(target), "parent": instance(target.parent),
                          "bytes": info.st_size, "phase": "pending"}
    elif shared[target]["sha256"] != sha256:
        raise ValueError("the revision tree assigns conflicting checksums to a shared model blob")
    return target


def resolved_model_files(root, *, copied_blobs=False, shared=None, auxiliary=None):
    mounts = linux_mounts()
    if any(mount.is_relative_to(root) for mount in mounts):
        raise ValueError("the model cache contains a mount")
    ref = root / "refs" / "main"
    ordinary(ref)
    revision = ref.read_text(encoding="utf-8").strip() if ref.is_file() else ""
    if not re.fullmatch(r"[a-f0-9]{7,64}", revision):
        raise ValueError("missing model revision")
    snapshot = Path("snapshots", revision)
    tree_path = root / "trees" / (revision + ".json")
    ordinary(tree_path)
    tree = {}
    if metadata(tree_path):
        if not tree_path.is_file():
            raise ValueError("the revision tree is not a file")
        tree = read_json(tree_path, {})
        if not isinstance(tree, dict) or tree.get("format_version") != 1 or not isinstance(tree.get("files"), dict):
            raise ValueError("the model revision tree is invalid")
    if shared is None:
        shared = {}
    files = {}
    blobs, referenced = set(), set()
    for path, info in tree_files(root, allow_links=True):
        relative = path.relative_to(root)
        if path == ref:
            files[relative] = path
        elif relative.parent == Path("blobs") and (not linked(info) or file_link(info)):
            blobs.add(path)
        elif path == tree_path:
            if auxiliary is not None:
                auxiliary[relative] = path
        elif relative.is_relative_to(snapshot) and relative.relative_to(snapshot) in MODEL_FILES:
            if linked(info):
                if not file_link(info):
                    raise ValueError("the model snapshot contains a junction or an unsupported link")
                target = read_link_target(path)
                if target.parent != root / "blobs":
                    raise ValueError("the model snapshot link points outside its cache blobs")
                ordinary(target, leaf_link=True)
                blob_info = metadata(target)
                if not blob_info:
                    raise ValueError("the model snapshot link target is not a regular blob file")
                referenced.add(target)
                if file_link(blob_info):
                    files[relative] = shared_model_blob(root, target, relative.relative_to(snapshot), tree, shared, mounts)
                elif stat.S_ISREG(blob_info.st_mode) and not linked(blob_info):
                    files[relative] = target
                else:
                    raise ValueError("the model snapshot link target is not a regular blob file")
            else:
                files[relative] = path
        elif relative.parts[0] == ".no_exist" and info.st_size == 0 and not linked(info):
            # Hugging Face's empty "this file does not exist upstream" markers.
            if auxiliary is not None:
                auxiliary[relative] = path
        else:
            raise ValueError(f"the cache contains unverified model files, links or revisions ({relative.as_posix()})")
    extra_blobs = blobs - referenced
    if extra_blobs:
        if not copied_blobs:
            raise ValueError("the model cache contains unreferenced blobs")
        # On Windows the installer copies both the blobs and the contents of the snapshot pointers.
        snapshots = {digest(file) for name, file in files.items() if name.is_relative_to(snapshot)}
        if any(linked(blob.lstat()) or digest(blob) not in snapshots for blob in extra_blobs):
            raise ValueError("the runtime model cache contains unverified extra blobs")
    for name in ("model.safetensors", "config.json", "tokenizer.json", "modules.json"):
        if snapshot / name not in files or not files[snapshot / name].stat().st_size:
            raise ValueError("the model copy is incomplete")
    return files


def copy_embedder(source, destination):
    """Copy the verified snapshot as regular files, leaving the hub and its links intact."""
    ordinary(destination)
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("the runtime copy overlaps the old model cache")
    shared, auxiliary = {}, {}
    files = resolved_model_files(source, copied_blobs=True, shared=shared, auxiliary=auxiliary)
    destination.mkdir()
    for relative, original in {**files, **auxiliary}.items():
        ordinary(original)
        output = destination / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, output)
        if output.stat().st_size != original.stat().st_size:
            raise ValueError("the copied model file changed size")
        if original in shared and digest(output) != shared[original]["sha256"]:
            raise ValueError("the copied shared model blob has the wrong SHA-256")


MINIFORGE_CHANNELS = """channels:
  - conda-forge
mirrored_channels:
  conda-forge:
    - https://conda.anaconda.org/conda-forge
    - https://prefix.dev/conda-forge
"""


def stock_channels(text, product):
    channel = "conda-forge" if product == "Miniforge3" else "defaults"
    if text.split() in ([], ["channels:", "-", channel]):
        return True
    return not WINDOWS and product == "Miniforge3" and text.split() == MINIFORGE_CHANNELS.split()


def read_config(path):
    ordinary(path)
    return path.read_bytes().decode("utf-8-sig")


def edit_receipt(path, before, fragment):
    return {"path": str(path), "before": digest(path), "fragment": fragment,
            "after": hashlib.sha256(before.replace(fragment, "", 1).encode("utf-8")).hexdigest()}


def conda_init_block(root, shell):
    return ("# >>> conda initialize >>>\n"
            "# !! Contents within this block are managed by 'conda init' !!\n"
            f"__conda_setup=\"$('{root}/bin/conda' 'shell.{shell}' 'hook' 2> /dev/null)\"\n"
            'if [ $? -eq 0 ]; then\n'
            '    eval "$__conda_setup"\n'
            'else\n'
            f'    if [ -f "{root}/etc/profile.d/conda.sh" ]; then\n'
            f'        . "{root}/etc/profile.d/conda.sh"\n'
            '    else\n'
            f'        export PATH="{root}/bin:$PATH"\n'
            '    fi\n'
            'fi\n'
            'unset __conda_setup\n'
            '# <<< conda initialize <<<\n')


def conda_home_config(root, home, product, event):
    path = home / ".condarc"
    if not metadata(path):
        return None
    ordinary(path)
    text = path.read_bytes().decode("utf-8")
    setting = re.findall(r"(?m)^notify_outdated_conda: false(?:\r?\n|$)", text)
    if len(setting) > 1 or not stock_channels(text.replace(setting[0], "", 1) if setting else text, product):
        raise ValueError("Conda has user configuration")
    # Setting the preference on a fresh Unix install materialized the stock channels in this file.
    if not WINDOWS and setting and event and event.shell_init and event.notify_setting:
        birth = installation_time(path)
        lower = installation_time(root)
        if birth and lower and lower - LOG_RESOLUTION <= birth <= event.time + LOG_RESOLUTION:
            return {**edit_receipt(path, text, text), "remove_empty": True}
    if setting:
        if not event or not event.notify_setting:
            raise ValueError("the Conda notification setting could not be attributed")
        birth = installation_time(path)
        lower = installation_time(root) if event.unix_undated else event.started or event.time - INSTALL_WINDOW
        if birth and lower and lower - LOG_RESOLUTION <= birth <= event.time + INSTALL_WINDOW:
            return edit_receipt(path, text, setting[0])
        raise ValueError("the Conda notification setting predates Amadeus's install or could not be dated")
    return None


def stock_auth_config(folder, product):
    if not metadata(folder):
        return False
    ordinary(folder)
    expected = folder / "anaconda-auth.yml"
    entries = set(folder.iterdir())
    if not entries:
        return False
    if product == "Miniconda3" and entries == {expected} and read_config(expected).split() == (
        '# DO NOT EDIT THIS FILE. # This file was generated automatically for anaconda-auth. '
        'channel_settings: - channel: "https://repo.anaconda.cloud/*" auth: "anaconda-auth"').split():
        return True
    raise ValueError("the prefix has custom Conda channel settings")


def conda_tos_record(path, root, event):
    relative = path.relative_to(root)
    if (not event or not event.notify_setting or len(relative.parts) != 4
            or relative.parts[:2] != ("conda-meta", "tos") or not re.fullmatch(r"[a-f0-9]{64}", path.parent.name)
            or not re.fullmatch(r"\d+(?:\.\d+)?\.json", path.name)):
        return False
    data = read_json(path, {})
    channel = data.get("base_url", "")
    accepted = parse_date(data.get("acceptance_timestamp", ""))
    return bool(channel in {"https://repo.anaconda.com/pkgs/main", "https://repo.anaconda.com/pkgs/r", "https://repo.anaconda.com/pkgs/msys2"}
                and hashlib.sha256(channel.removeprefix("https://").encode()).hexdigest() == path.parent.name
                and data.get("tos_accepted") is True and accepted
                and set(data) == {"version", "text", "support", "base_url", "tos_accepted", "acceptance_timestamp"}
                and (event.time - UNIX_INSTALL_WINDOW if event.unix_undated else event.started or event.time - INSTALL_WINDOW)
                <= accepted <= event.time + INSTALL_WINDOW)


DEFAULT_CONDA_CHANNELS = {f"https://repo.anaconda.com/pkgs/{name}" for name in ("main", "r", "msys2")}
CONDA_FORGE = "https://conda.anaconda.org/conda-forge"
CONDA_FORGE_MIRROR = "https://prefix.dev/conda-forge"
ANACONDA_CLOUD = "https://repo.anaconda.cloud/repo"
CONDA_ENV_NAMES = ("amadeus", "amadeus-cm", "gptsovits")


def conda_channel(url):
    match = re.fullmatch(r"(https://(?:repo\.anaconda\.com/pkgs/(?:main|r|msys2)|(?:conda\.anaconda\.org|prefix\.dev)/conda-forge))"
                         r"(?:/[a-z0-9_-]+)?(?:/(?:current_)?repodata\.json|/repodata_shards\.msgpack\.zst)?/?", url)
    if match:
        return match[1]
    cloud = re.fullmatch(r"https://repo\.anaconda\.cloud/repo/[a-z0-9_-]+"
                         r"(?:/[a-z0-9_-]+)?(?:/(?:current_)?repodata\.json|/repodata_shards\.msgpack\.zst)?/?", url)
    return ANACONDA_CLOUD if cloud else None


def stock_cache_index(cache, channels):
    groups = {}
    shard_db = []
    for file in cache.iterdir():
        ordinary(file)
        if file.name in ("repodata_shards.db", "repodata_shards.db-wal", "repodata_shards.db-shm") and file.is_file():
            # Conda's sharded-index cache (SQLite); accepted only next to a verified sharded channel index below.
            shard_db.append(file)
            continue
        match = re.fullmatch(r"([a-f0-9]{8}1?)\.(json|info\.json|q|solv|msgpack\.zst)", file.name)
        if not file.is_file() or not match or (WINDOWS and match[2] == "solv"):
            raise ValueError(f"the Conda index cache contains unverified files ({file.name})")
        groups.setdefault(match[1], {})[match[2]] = file
    if shard_db:
        sharded = [read_json(files["info.json"], {}).get("url", "") for files in groups.values() if "info.json" in files]
        main = next((file for file in shard_db if file.name == "repodata_shards.db"), None)
        if (not main or not any(isinstance(url, str) and url.endswith("/repodata_shards.msgpack.zst") for url in sharded)
                or main.open("rb").read(16) != b"SQLite format 3\x00"):
            raise ValueError("the Conda index cache contains an unverified shard database")

    for files in groups.values():
        state = read_json(files["info.json"], {}) if "info.json" in files else {}
        repodata = read_json(files["json"], {}) if "json" in files else {}
        if not isinstance(state, dict) or not isinstance(repodata, dict):
            raise ValueError("the Conda index cache is not in a recognized format")
        if set(state) - {"url", "_url", "etag", "_etag", "mod", "_mod", "cache_control", "_cache_control", "mtime_ns",
                         "size", "refresh_ns", "has_zst", "has_shards", "has_repodata_shards", "has_jlap", "jlap",
                         "blake2_256_nominal", "blake2_256", "_blake2_256_actual"}:
            raise ValueError("the Conda index cache has unknown metadata")
        if ("url" not in state and "_url" not in state and set(files) == {"json", "info.json"}
                and files["json"].stat().st_size == 2 and files["json"].read_bytes() == b"{}"):
            continue
        urls = [url for url in (state.get("url"), state.get("_url"), repodata.get("_url")) if url]
        repositories = {conda_channel(url) for url in urls if isinstance(url, str)}
        if not urls or any(not isinstance(url, str) for url in urls) or len(repositories) != 1 or not repositories <= channels:
            raise ValueError("the Conda index cache contains an unverified repository")
        if set(repodata) - {"_url", "_etag", "_mod", "_cache_control", "info", "packages", "packages.conda", "removed",
                            "repodata_version", "signatures"}:
            raise ValueError("the Conda index cache contains unknown metadata")
        if not isinstance(repodata.get("signatures", {}), dict):
            raise ValueError("the Conda index cache has unverified signature metadata")
        for field in ("packages", "packages.conda"):
            packages = repodata.get(field, {})
            if not isinstance(packages, dict) or any(not name.endswith((".conda", ".tar.bz2")) or not isinstance(entry, dict)
                                                     for name, entry in packages.items()):
                raise ValueError("the Conda index cache contains unverified package metadata")
        if "solv" in files:
            with files["solv"].open("rb") as source:
                if ("json" not in files or "info.json" not in files or source.read(8) not in {
                        b"SOLV\x00\x00\x00\x08", b"SOLV\x00\x00\x00\x09"} or len(source.read(28)) != 28):
                    raise ValueError("the Conda solver index cache has an unverified format")
        if "q" in files:
            # Conda writes this companion with the highest binary pickle protocol.
            # Inspect its framing without deserializing anything from the cache.
            with files["q"].open("rb") as source:
                header = source.read(2)
                if header not in {b"\x80\x02", b"\x80\x03", b"\x80\x04", b"\x80\x05"}:
                    raise ValueError("the Conda binary index cache has an unverified format")
                source.seek(-1, os.SEEK_END)
                if source.read(1) != b".":
                    raise ValueError("the Conda binary index cache is incomplete")


def recorded_env_suffix(runtime):
    suffix_file = runtime.parent / "Amadeus-Project" / ".runtime" / "env_suffix.txt"
    ordinary(suffix_file)
    suffix = suffix_file.read_text(encoding="utf-8-sig").strip() if suffix_file.is_file() else ""
    if suffix and not re.fullmatch(r"-[A-Za-z0-9_-]+", suffix):
        raise ValueError("the recorded Amadeus environment suffix is invalid")
    return suffix


def legacy_env_create(command, root, env):
    executable, separator, arguments = command.partition(" create ")
    base_commands = (root / "Scripts/conda.exe", root / "Scripts/conda-script.py") if WINDOWS else (root / "bin/conda",)
    if not separator or Path(executable.strip('"')) not in base_commands:
        return False
    create = re.fullmatch(r"(-[np]) (.+) python=\d+\.\d+(?:\.\d+)? -y(?: -q(?: -c conda-forge --override-channels)?)?",
                          arguments)
    if not create:
        return False
    target = create[2].strip('"')
    return target == env.name if create[1] == "-n" else Path(target) == env


def owned_legacy_env(env, root, runtime, event):
    if not runtime or not event:
        return False
    end = event.time if event.unix_undated else event.install_finished
    if not end:
        return False
    start = installation_time(root) if event.unix_undated else event.time
    if not start or start > end:
        return False
    suffix = recorded_env_suffix(runtime).lower()
    roles = dict(zip((name + suffix for name in CONDA_ENV_NAMES), ("app", "cm", "voice")))
    role = roles.get(env.name.lower())
    if not role:
        return False
    filename = runtime.parent / "Amadeus-Project" / ".runtime" / f"{role}_python.txt"
    ordinary(filename)
    if not filename.is_file():
        return False
    encoding = "oem" if WINDOWS and os.name == "nt" and role == "app" else "utf-8-sig"
    executable = Path(filename.read_text(encoding=encoding).lstrip("\ufeff").strip())
    replacement = executable.parent if WINDOWS else executable.parent.parent
    if (replacement.parent != runtime / "envs" or replacement.name.lower() != env.name.lower()
            or executable != replacement / ("python.exe" if WINDOWS else "bin/python")):
        return False
    ordinary(executable)
    if not executable.is_file():
        return False
    history = env / "conda-meta" / "history"
    ordinary(history)
    if not history.is_file():
        return False
    contents = history.read_text(encoding="utf-8")
    entries = re.split(r"(?m)^==> (.*?) <==$", contents)
    if len(entries) < 3 or entries[0].strip() or len(re.findall(r"(?m)^==>", contents)) != len(entries[1::2]):
        return False
    for timestamp in entries[1::2]:
        when = parse_date(timestamp)
        if not when or not start - LOG_RESOLUTION <= when <= end + LOG_RESOLUTION:
            return False
    commands = re.findall(r"(?m)^# cmd: (.+)$", entries[2])
    if len(commands) != 1 or not legacy_env_create(commands[0], root, env):
        return False
    for file, info in tree_files(env, allow_links=not WINDOWS):
        if file.name == "history" and file.parent.name == "conda-meta" and file != history:
            raise ValueError("the old Amadeus environment contains a nested environment")
        if linked(info):
            confined_conda_link(file, root)
    return True


def read_owned_env_records(root, runtime, links, home=None, *, leftovers=()):
    if runtime is None:
        return []
    envs = runtime / "envs"
    ordinary(envs)
    project_runtime = runtime.parent / "Amadeus-Project" / ".runtime"
    suffix = recorded_env_suffix(runtime)
    trusted = {envs / f"{name}{suffix}" for name in (*CONDA_ENV_NAMES, "GPTSoVITS", "GPTSoVits")}
    trusted.update(leftovers)

    def is_env_target(target):
        return (target.parent == envs and any(re.fullmatch(rf"{name}(?:-[a-z0-9_-]+)?", target.name.lower())
                                              for name in CONDA_ENV_NAMES))

    for name in ("app_python", "cm_python", "voice_python"):
        record = project_runtime / f"{name}.txt"
        ordinary(record)
        if record.is_file():
            try:
                encoding = "oem" if os.name == "nt" and name == "app_python" else "utf-8-sig"
                executable = Path(record.read_text(encoding=encoding).lstrip("\ufeff").strip())
            except UnicodeError:
                continue
            if executable.name.lower() == "python.exe" and is_env_target(executable.parent):
                trusted.add(executable.parent)
            elif executable.name == "python" and executable.parent.name == "bin" and is_env_target(executable.parent.parent):
                trusted.add(executable.parent.parent)

    for source, target in links.items():
        if (source.parent == root / "envs" and source.name.lower() == target.name.lower()
                and is_env_target(target) and same_link(source, target)):
            trusted.add(target)

    if not WINDOWS and home:
        for part in ("basics", "ffmpeg", "libs"):
            source, target = home / ".amadeus-tools" / part, runtime / "tools" / part
            # runtime/tools sits inside Amadeus's own folder: its Conda prefixes are hers even after an earlier
            # run retired the old ~/.amadeus-tools links that pointed here.
            ordinary(target)
            if (links.get(source) == target and same_link(source, target)) or (target.is_dir() and not target.is_symlink()):
                trusted.add(target / "conda" if part == "ffmpeg" else target)

    journal = runtime / ".move-journal"
    ordinary(journal)
    move = None
    if journal.is_file():
        plan = read_json(journal, {})
        if (plan.get("Phase") == "committed" and plan.get("Validated") is True
                and plan.get("Part") in {"app", "cm", "voice"} and plan.get("Mode") in {"rename", "copy"}):
            move = (Path(plan["From"]), Path(plan["To"]))
    elif journal.is_dir():
        names = [journal / name for name in ("plan", "validated", "committed")]
        for name in names:
            ordinary(name)
        if all(name.is_file() for name in names):
            plan = names[0].read_text(encoding="utf-8").splitlines()
            if len(plan) == 3 and plan[0] in {"rename", "transfer"}:
                move = (Path(plan[1]), Path(plan[2]))
    if move:
        source, target = move
        if source.parent == root / "envs" and source.name.lower() == target.name.lower() and is_env_target(target):
            ordinary(source, leaf_link=True)
            if not metadata(source) or (links.get(source) == target and same_link(source, target)):
                trusted.add(target)

    records = []
    mounts = linux_mounts()
    for prefix in trusted:
        meta = prefix / "conda-meta"
        ordinary(meta)
        if any(mount.is_relative_to(prefix) for mount in mounts):
            raise ValueError("an Amadeus environment contains a mount")
        for file in meta.glob("*.json"):
            record = read_json(file, {})
            if not isinstance(record, dict):
                continue
            archive = record.get("fn", "")
            url = record.get("url")
            if (isinstance(archive, str) and archive in {f"{file.stem}.conda", f"{file.stem}.tar.bz2"}
                    and isinstance(url, str) and url.rsplit("/", 1)[-1] == archive):
                records.append((file.stem, record))
    return records


def archive_hashes(records):
    hashes = {}
    for record in records:
        algorithm = "sha256" if record.get("sha256") else "md5"
        if checksum := record.get(algorithm):
            hashes.setdefault(algorithm, set()).add(checksum)
    return hashes


def cached_package_matches(data, records):
    if not isinstance(data, dict):
        return False
    for record in records:
        if not record.get("fn") or not record.get("url") or any(data.get(key) != record[key] for key in ("fn", "url")):
            continue
        # Conda's installed record can carry stronger hashes than its cached metadata.
        hashes = [key for key in ("sha256", "md5") if record.get(key) and data.get(key)]
        if hashes and all(data[key] == record[key] for key in hashes):
            return True
    return False


def conda_file_stamp(path, info, root):
    if linked(info):
        confined_conda_link(path, root)
        return "link", os.readlink(path)
    return "file", digest(path)


def unpacked_conda_file(path, info, root, record):
    expected = record.get("sha256")
    if not linked(info):
        return (WINDOWS or record.get("path_type") != "softlink") and expected and digest(path) == expected
    if WINDOWS or record.get("path_type") != "softlink" or not stat.S_ISLNK(info.st_mode):
        return False
    target = confined_conda_link(path, root)
    if not metadata(target):
        # A dangling link the package lists (its target was not unpacked here) holds no data.
        return True
    if target.is_file():
        return expected and digest(target) == expected
    # Conda uses an empty SHA-256 for directory or unresolved links; their size is 0 or the link text's length.
    return (record.get("size_in_bytes") in (0, len(os.fsencode(os.readlink(path))))
            and expected == hashlib.sha256(b"").hexdigest())


def stock_conda_cache(cache, records, reference, owned_records, product, stock_auth=False, stock_mirror=False):
    ordinary(cache)
    if not metadata(cache):
        return
    packages, distributions = {}, {}
    channels = {CONDA_FORGE} if product == "Miniforge3" else set(DEFAULT_CONDA_CHANNELS)
    urls = set()
    for name, record in (*records.items(), *owned_records):
        distributions.setdefault(name, []).append(record)
        if archive := record.get("fn"):
            packages.setdefault(archive, []).append(record)
        url = record.get("url")
        if isinstance(url, str) and url:
            urls.add(url)
            if record.get("md5"):
                urls.add(f"{url}#{record['md5']}")
            channel = conda_channel(url.rsplit("/", 1)[0])
            if channel and channel not in {ANACONDA_CLOUD, CONDA_FORGE_MIRROR}:
                channels.add(channel)
    if stock_auth:
        channels.add(ANACONDA_CLOUD)
    if stock_mirror:
        channels.add(CONDA_FORGE_MIRROR)
    for item in cache.iterdir():
        ordinary(item)
        if item.name == "cache" and item.is_dir():
            stock_cache_index(item, channels)
        elif item.name in {"urls", "urls.txt"} and item.is_file():
            for line in read_config(item).splitlines():
                if line and line not in urls:
                    raise ValueError("the Conda cache lists downloads outside the Amadeus package inventory")
        elif item.name in {".constructor-build.info", "post_install.bat", "pre_install.bat", ".conda_envs_dir_test"} and item.is_file():
            if item.name == ".constructor-build.info" and not read_json(item, {}).get("constructor"):
                raise ValueError("the Conda cache has unverified installer metadata")
        elif item.is_dir() and item.name in distributions:
            data = read_json(item / "info" / "repodata_record.json", {})
            other = reference / "pkgs" / item.name if reference else None
            if not cached_package_matches(data, distributions[item.name]):
                # Only the base inventory can use the existing stock-runtime comparison as a fallback.
                if item.name not in records or not other or not other.is_dir() or data:
                    raise ValueError("the unpacked Conda package does not match the Amadeus package inventory")
            if other and other.is_dir() and (
                    not data or cached_package_matches(read_json(other / "info" / "repodata_record.json", {}), [data])):
                expected = {file.relative_to(other): conda_file_stamp(file, info, other)
                            for file, info in tree_files(other, allow_links=not WINDOWS)}
                odd = next((file for file, info in tree_files(item, allow_links=not WINDOWS)
                            if expected.get(file.relative_to(item)) != conda_file_stamp(file, info, item)), None)
                if odd:
                    raise ValueError(f"the Conda cache contains unverified unpacked package files ({odd.relative_to(cache).as_posix()})")
            else:
                listing = read_json(item / "info" / "paths.json", {})
                paths = listing.get("paths", ()) if isinstance(listing, dict) else ()
                inventory = {Path(entry["_path"]): entry for entry in paths}
                # A metapackage (e.g. python_abi) ships no files: its paths.json lists none.
                empty_listing = isinstance(listing, dict) and listing.get("paths") == []
                metadata_files = {Path("info") / name for name in ("index.json", "repodata_record.json", "paths.json", "files",
                                  "about.json", "link.json", "has_prefix", "no_link", "run_exports.json")}
                # info\ holds the package's own build metadata (recipe, licenses, tests): never user data.
                odd = None if inventory or empty_listing else item / "info" / "paths.json"
                odd = odd or next((file for file, info in tree_files(item, allow_links=not WINDOWS)
                                   if (linked(info) or (file.relative_to(item) not in metadata_files
                                       and file.relative_to(item).parts[0] != "info"))
                                   and not unpacked_conda_file(file, info, item,
                                                              inventory.get(file.relative_to(item), {}))), None)
                if odd:
                    raise ValueError(f"the Conda cache contains unverified unpacked package files ({odd.relative_to(cache).as_posix()})")
        elif item.is_file() and item.name in packages:
            if not any(digest(item, algorithm) in hashes for algorithm, hashes in archive_hashes(packages[item.name]).items()):
                raise ValueError("a cached Conda archive does not match the Amadeus package inventory")
        else:
            raise ValueError("the Conda package cache contains unverified files")


def stock_conda(root, links, home, product, event=None, reference=None, *, check_cache=True, runtime=None, leftovers=None):
    """Keep prefixes with unverified environments, package changes or config."""
    if any(mount.is_relative_to(root) for mount in linux_mounts()):
        raise ValueError("the Conda prefix contains a mount")
    if not WINDOWS and os.environ.get("ZDOTDIR") and Path(os.environ["ZDOTDIR"]) != home:
        raise ValueError("zsh has startup files outside the usual home location")
    config_root = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    config_paths = [directory / name for directory in (home / ".conda", config_root / "conda")
                    for name in (".condarc", "condarc", "condarc.d", "environments.d")]
    if any(metadata(path) for path in config_paths):
        raise ValueError("Conda has user configuration")
    system = Path(os.environ["ProgramData"]) / "conda" if WINDOWS and os.environ.get("ProgramData") else Path("/etc/conda")
    if system.is_absolute() and any(metadata(system / name) for name in (".condarc", "condarc", "condarc.d")):
        raise ValueError("Conda has system configuration")
    edits = []
    if config_edit := conda_home_config(root, home, product, event):
        edits.append(config_edit)
    if metadata(root / "condarc"):
        raise ValueError("the prefix has custom Conda configuration")
    stock_auth = stock_auth_config(root / "condarc.d", product)
    config = root / ".condarc"
    ordinary(config)
    prefix_config = read_config(config) if metadata(config) else ""
    if metadata(config) and (not prefix_config.strip() or not stock_channels(prefix_config, product)):
        raise ValueError("the prefix has custom Conda configuration")
    if any(os.environ.get(name) for name in ("CONDA_ENVS_PATH", "CONDA_ENVS_DIRS", "CONDARC", "CONDA_PKGS_DIRS")):
        raise ValueError("Conda has custom locations")
    if any(Path(os.environ.get(name, ".")).is_relative_to(root) for name in ("CONDA_PREFIX", "CONDA_EXE")):
        raise ValueError("the Conda base is active in this shell")
    known_shells = (home / ".bashrc", home / ".bash_profile", home / ".profile", home / ".zshrc",
                    config_root / "fish" / "config.fish", home / "Documents" / "PowerShell" / "profile.ps1",
                    home / "Documents" / "WindowsPowerShell" / "profile.ps1")
    for profile in known_shells:
        ordinary(profile)
        if profile.is_file():
            data = profile.read_bytes()
            if str(root).lower().encode("utf-8") not in data.lower():
                continue
            if not WINDOWS and event and event.shell_init and profile.name in (".bashrc", ".zshrc"):
                contents = data.decode("utf-8")
                block = conda_init_block(root, profile.name[1:-2])
                if contents.count(block) == 1 and str(root) not in contents.replace(block, "", 1):
                    edits.append(edit_receipt(profile, contents, block))
                    continue
            raise ValueError("a shell profile has an unverified reference to this Conda installation")
    proven = set()
    envs = root / "envs"
    ordinary(envs)
    if envs.exists():
        for path in envs.iterdir():
            info = path.lstat()
            if path.name == ".conda_envs_dir_test" and stat.S_ISREG(info.st_mode) and not linked(info) and not info.st_size:
                continue
            if path in links and same_link(path, links[path]):
                continue
            if stat.S_ISDIR(info.st_mode) and not linked(info) and owned_legacy_env(path, root, runtime, event):
                proven.add(path)
                continue
            raise ValueError("the prefix still contains an unverified environment or other files")
    registered_envs = home / ".conda" / "environments.txt"
    ordinary(registered_envs)
    if registered_envs.is_file():
        for entry in registered_envs.read_text(encoding="utf-8-sig").splitlines():
            prefix = Path(entry)
            if prefix != root and prefix.is_relative_to(root) and prefix not in links and prefix not in proven:
                ordinary(prefix, leaf_link=True)
                if metadata(prefix):
                    raise ValueError("Conda registers another environment in this prefix")
    if leftovers is not None:
        leftovers.update(proven)
    meta = root / "conda-meta"
    history = meta / "history"
    ordinary(history)
    contents = history.read_text(encoding="utf-8")
    installed = {line[1:].rsplit("::", 1)[-1] for line in contents.splitlines() if line.startswith("+")}
    packages = list(meta.glob("*.json"))
    if (len(re.findall(r"(?m)^==> .* <==$", contents)) != 1 or not installed
            or installed != {path.stem for path in packages}
            or re.search(r"(?m)^-\S", contents)):
        raise ValueError("the base package history differs from the first install")
    bootstrap = re.search(r"(?m)^# cmd: .*\bconstructor\b", contents)
    if not bootstrap:
        raise ValueError("the stock installer transaction could not be identified")
    known = {"conda-meta/history", "conda-meta/initial-state.explicit.txt", ".amadeus-managed", ".nonadmin",
             "_conda", "_conda.exe", ".installer.info", "pre_uninstall.bat", "install.log", ".condarc",
             "Uninstall-Miniconda3.exe", "Uninstall-Miniforge3.exe", "uninstall.sh", "LICENSE.txt", "EULA.txt", "cwp.py", "Menu/menuinst.toml",
             "condarc.d/anaconda-auth.yml"}
    if not WINDOWS and product == "Miniforge3" and metadata(root / "micromamba") and reference:
        bootstrap = root / "micromamba"
        other = reference / bootstrap.name
        ordinary(bootstrap)
        ordinary(other)
        identity = read_json(root / ".installer.info", {})
        if (other.is_file() and identity and identity == read_json(reference / ".installer.info", {})
                and digest(bootstrap) == digest(other)):
            known.add(bootstrap.name)
    activation_hashes = {}
    records = {}
    for package in packages:
        record = read_json(package, {})
        records[package.stem] = record
        known.add(package.relative_to(root).as_posix())
        known.update(record.get("files", ()))
        for file in record.get("paths_data", {}).get("paths", ()):
            name = file["_path"]
            if name.startswith(("etc/conda/activate.d/", "etc/conda/deactivate.d/")):
                activation_hashes[name] = file.get("sha256_in_prefix") or file.get("sha256")
    if check_cache:
        cache = root / "pkgs"
        ordinary(cache)
        if metadata(cache):
            owned_records = read_owned_env_records(root, runtime, links, home, leftovers=proven)
            stock_mirror = not WINDOWS and product == "Miniforge3" and prefix_config.split() == MINIFORGE_CHANNELS.split()
            stock_conda_cache(cache, records, reference, owned_records, product, stock_auth, stock_mirror)
    for path, info in tree_files(root, allow_links=True, skip=(("envs",),)):
        name = path.relative_to(root).as_posix()
        if linked(info):
            if WINDOWS or not stat.S_ISLNK(info.st_mode):
                raise ValueError("the prefix contains an unverified link")
            confined_conda_link(path, root)
        if name.startswith(("etc/conda/activate.d/", "etc/conda/deactivate.d/")):
            if linked(info) or not activation_hashes.get(name) or digest(path) != activation_hashes[name]:
                raise ValueError("the prefix has custom activation scripts")
        if name.startswith("pkgs/") and name.endswith("/conda-meta/history"):
            raise ValueError("the package cache contains a nested environment")
        if path.suffix == ".pyc" and path.parent.name == "__pycache__":
            source = path.parent.parent / (path.name.split(".", 1)[0] + ".py")
            if source.relative_to(root).as_posix() in known:
                continue
        if name == "envs/.conda_envs_dir_test" and not linked(info) and info.st_size == 0:
            continue  # Conda's own empty "can I write here" probe.
        if (name == "etc/aau_token" and not linked(info) and info.st_size <= 64
                and re.fullmatch(rb"[A-Za-z0-9_-]{8,64}\s*", path.read_bytes())):
            continue  # The random install id Anaconda's anonymous-usage plugin writes on conda's first run.
        if not name.startswith("pkgs/") and name not in known and not conda_tos_record(path, root, event):
            raise ValueError(f"the prefix contains files outside the stock package inventory ({name})")
    return edits


def same_link(path, target, *, allow_file=False):
    ordinary(path, leaf_link=True)
    ordinary(target)
    info = metadata(path)
    return bool(info and linked(info) and Path(os.readlink(path).removeprefix('\\\\?\\')) == target
                and (target.is_dir() or (allow_file and not WINDOWS and target.is_file())))


def unlink_link(path, target, *, allow_file=False):
    if not same_link(path, target, allow_file=allow_file):
        raise ValueError("the recorded link changed")
    if WINDOWS and not path.is_symlink():
        path.rmdir()
    else:
        path.unlink()


def read_links(runtime, install):
    record = runtime / "env_links.txt"
    ordinary(record)
    if not record.is_file():
        return {}
    lines = record.read_text(encoding="utf-8-sig").splitlines()
    return {Path(source): Path(target) for source, target in zip(lines[::2], lines[1::2])
            if Path(source).is_absolute() and not Path(source).is_relative_to(install)
            and Path(target).is_relative_to(runtime) and ".." not in (*Path(source).parts, *Path(target).parts)}


def install_logs(install, project, *, archived_only=False):
    for directory, pattern in ((install, "install_log*.txt"), (project / "logs", "install_log*.txt"),
                               (install, "install_*legacy.*")):
        ordinary(directory)
        for log in directory.glob(pattern):
            ordinary(log)
            if log.is_file():
                if not archived_only or "legacy" in log.name:
                    yield log


def read_install_log(log):
    return log.read_text(encoding="utf-8-sig", errors="replace").splitlines()


def has_legacy_install_log(install):
    for log in install_logs(install, install / "Amadeus-Project", archived_only=True):
        lines = [re.sub(r"\x1b\[[0-9;]*m", "", line).strip() for line in read_install_log(log)]
        unclocked = [re.sub(r"^(?:\d{4}-\d\d-\d\d )?\d\d:\d\d:\d\d\s+", "", line).strip() for line in lines]
        if log_is_bound(unclocked, install, log):
            return True
        unix_archive = re.fullmatch(r"install_(linux|macos)_legacy\.mtime\.[A-Za-z0-9]{6}", log.name)
        if unix_archive and not any(line.startswith(("Install folder: ", "App and voice files: ", "(Install log saved to: ",
                                                     "- the app (into: ",
                                                     "Install log also copied to: ")) for line in unclocked):
            if (any(UNIX_LOG_BANNER.fullmatch(line) or line == "STEP 0: How should Amadeus think?" for line in unclocked)
                    or any(line.startswith(("STEP 1: Checking your ", "STEP 2: Making sure the basic tools")) for line in unclocked)):
                return True
    return False


def archived_events(install, project, home):
    for log in install_logs(install, project):
        # These archives preserve the old Unix log's modification time.
        preserved = re.fullmatch(r"install_(linux|macos)_legacy\.mtime\.[A-Za-z0-9]{6}", log.name)
        log_end = datetime.fromtimestamp(log.stat().st_mtime) if preserved else None
        yield from legacy_events(read_install_log(log), install, log, home, log_end=log_end)


def windows_tool_locations():
    for kind, folder in WINDOWS_TOOL_FOLDERS.items():
        for name in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            if parent := os.environ.get(name):
                yield kind, Path(parent) / folder, "machine"
        if kind == "win-lfs" and (local := os.environ.get("LOCALAPPDATA")):
            yield kind, Path(local) / "Programs" / folder, "user"


def candidates(home, user_packages, machine_packages):
    conda = [(home / "miniconda3", "user"), (home / ".amadeus-tools" / "miniconda3", "user")]
    if WINDOWS and os.environ.get("ProgramData"):
        conda.append((Path(os.environ["ProgramData"]) / "miniconda3", "machine"))
    if WINDOWS and os.environ.get("LOCALAPPDATA"):
        conda.append((Path(os.environ["LOCALAPPDATA"]) / "Continuum" / "miniconda3", "user"))
    if not WINDOWS:
        conda.extend((path / "miniforge3", "user") for path in (home, home / ".amadeus-tools"))
    for path, scope in conda:
        yield "conda", path, scope
    for path, scope in ((user_packages, "user"), (machine_packages, "machine")):
        if path is not None:
            try:
                ordinary(path)
                for folder in path.glob(f"{FFMPEG_ID}_*"):
                    yield "ffmpeg", folder, scope
            except (OSError, ValueError):
                continue
    yield "embedder", default_embedder(home), "user"
    if WINDOWS:
        yield from windows_tool_locations()
    elif MACOS:
        for root in MAC_BREW_ROOTS:
            for kind, name in MAC_BREW_FORMULAE.items():
                yield kind, root / "Cellar" / name, "user"
        yield "clt", MAC_CLT, "machine"


def size_of(path):
    return sum(info.st_size for _, info in tree_files(path, allow_links=True) if not linked(info)) / GIB


def verified_legacy_conda_roots(install, home):
    project = install / "Amadeus-Project"
    allowed = {path for kind, path, _ in candidates(home, None, None) if kind == "conda"}
    verified = set()
    for event in archived_events(install, project, home):
        root = event.path
        if (event.kind != "conda" or root not in allowed or root in verified
                or root.is_relative_to(install) or install.is_relative_to(root)):
            continue
        try:
            conda = root / "bin" / "conda"
            ordinary(conda)
            info = read_json(root / ".installer.info", {})
            if (conda.is_file() and isinstance(info, dict) and info.get("name") == event.product
                    and info.get("type") == "sh" and info.get("version") and conda_event_matches(root, event)):
                verified.add(root)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
    return sorted(verified)


def matching_registration(records, kind, path, scope):
    by_path = [entry for entry in records if entry.scope == scope and registration_prefix(entry, kind) == path]
    if len(by_path) != 1:
        return None
    entry = by_path[0]
    if not entry.version:
        return None
    if kind == "ffmpeg" and entry.package == FFMPEG_ID:
        return entry
    if kind == "conda":
        return entry
    if kind in WINDOWS_TOOL_IDS:
        return entry
    return None


def windows_tool_registration(entry, kind):
    if entry.package and entry.package.casefold() != WINDOWS_TOOL_IDS[kind].casefold():
        return False
    key, name = entry.key.casefold(), entry.name.casefold()
    if kind == "win-git":
        return key == "git_is1" and (name == "git" or name.startswith("git version "))
    if kind == "win-lfs":
        return key == "{286391de-f778-44ea-9375-1b21aaa04ff0}_is1" and name == "git lfs"
    return (name == "node.js" and bool(re.fullmatch(r"\{[0-9a-f-]{36}\}", key))
            and "msiexec" in entry.uninstaller.casefold() and key in entry.uninstaller.casefold()
            and (bool(entry.package) or entry.publisher in {"Node.js Foundation", "OpenJS Foundation", "Node.js"}))


def inno_tool_uninstaller(entry):
    command = re.match(r'^"?(.+?[\\/]unins\d{3}\.exe)"?(?:\s|$)', entry.uninstaller, re.I)
    return Path(command[1]) if command and Path(command[1]).is_absolute() else None


def conda_uninstaller_path(entry):
    product = entry.name.split(maxsplit=1)[0] if entry.name else ""
    if product not in {"Miniconda3", "Miniforge3"}:
        return None
    match = re.match(r'^\s*"?(.+?\.exe)(?:"|\s|$)', entry.uninstaller, re.IGNORECASE)
    executable = Path(match[1]) if match else None
    if executable and executable.is_absolute() and executable.name.lower() == f"uninstall-{product.lower()}.exe":
        return executable
    return None


def registration_prefix(entry, kind):
    if kind in WINDOWS_TOOL_IDS:
        if not windows_tool_registration(entry, kind):
            return None
        if entry.path:
            return Path(entry.path)
        if kind != "win-node":
            executable = inno_tool_uninstaller(entry)
            return executable.parent if executable else None
        system_programs = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles")
        return Path(system_programs) / "nodejs" if system_programs and entry.scope == "machine" else None
    location = Path(entry.path) if entry.path else None
    if kind != "conda":
        return location
    # Constructor's NSIS uninstall entry can omit InstallLocation.
    executable = conda_uninstaller_path(entry)
    if executable and (location is None or executable.parent == location):
        return executable.parent
    return None


def registered_uninstaller(path, entry):
    executable = conda_uninstaller_path(entry)
    if not executable or executable.parent != path:
        raise ValueError("the original Conda uninstaller could not be verified")
    ordinary(executable)
    if not executable.is_file():
        raise ValueError("the original Conda uninstaller is missing")
    return executable


def windows_nsis_effects(path, registration):
    import winreg

    def read(hive, location, name):
        try:
            with winreg.OpenKey(hive, location) as key:
                return str(winreg.QueryValueEx(key, name)[0])
        except FileNotFoundError:
            return ""

    command_processor = r"Software\Microsoft\Command Processor"
    for hive, environment in ((winreg.HKEY_CURRENT_USER, "Environment"),
                              (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        if "conda" in read(hive, command_processor, "AutoRun").lower():
            raise ValueError("a cmd.exe AutoRun entry could be changed by this Conda uninstaller")
        if any(Path(os.path.expandvars(entry.strip(' "'))).is_relative_to(path)
               for entry in read(hive, environment, "Path").split(";") if entry.strip()):
            raise ValueError("the Conda prefix has a saved PATH entry of unknown ownership")

    effects = [f"HKCU\\{UNINSTALL_KEY}\\{registration.key}"]
    python_core = r"Software\Python\PythonCore"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, python_core) as key:
            for index in range(winreg.QueryInfoKey(key)[0]):
                version = winreg.EnumKey(key, index)
                if Path(read(winreg.HKEY_CURRENT_USER, f"{python_core}\\{version}\\InstallPath", "")) == path:
                    effects.append(f"HKCU\\{python_core}\\{version}")
    except FileNotFoundError:
        pass
    if os.environ.get("APPDATA"):
        start_menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        effects.append(f"Conda-managed shortcuts for {path} in {start_menu}")
    return effects


def verified_nsis(path, registration, reference):
    if registration.scope != "user" or registration.version not in KNOWN_NSIS_BUILDS or not reference:
        raise ValueError("this Conda uninstaller build or scope has not been verified")
    marker = path / ".nonadmin"
    ordinary(marker)
    if not marker.is_file() or marker.stat().st_size:
        raise ValueError("the Conda uninstaller's per-user scope could not be verified")
    current = read_json(reference / ".installer.info", {})
    original = read_json(path / ".installer.info", {})
    if (not current or original != current or original.get("name") != "Miniconda3"
            or original.get("version") != registration.version or original.get("type") != "exe"):
        raise ValueError("there is no matching trusted Miniconda build in Amadeus's runtime")
    hook = path / "pre_uninstall.bat"
    trusted_hook = reference / "pre_uninstall.bat"
    ordinary(trusted_hook)
    # The same Miniconda build in Amadeus's runtime carries the stock script: an identical copy is stock too.
    if metadata(hook) and read_config(hook).strip() != ":: this is an empty pre uninstall .bat script" and not (
            trusted_hook.is_file() and not trusted_hook.is_symlink() and hook.read_bytes() == trusted_hook.read_bytes()):
        raise ValueError("the Conda uninstaller has an unverified pre-uninstall script")
    files = [registered_uninstaller(path, registration), path / "_conda.exe", path / "condabin" / "conda.bat"]
    if metadata(hook):
        files.append(hook)
    hashes = {}
    for file in files:
        copy = reference / file.relative_to(path)
        ordinary(file)
        ordinary(copy)
        if not file.is_file() or not copy.is_file() or (checksum := digest(file)) != digest(copy):
            raise ValueError("the Conda uninstaller files differ from the matching trusted build")
        hashes[str(file)] = checksum
    return {"hashes": hashes, "expected_effects": windows_nsis_effects(path, registration)}


def embedder_proof(path, runtime_model, event):
    locks = path.parent / ".locks" / MODEL
    ordinary(locks)
    shared = {}
    source = resolved_model_files(path, shared=shared)
    target = resolved_model_files(runtime_model, copied_blobs=True)
    if source.keys() != target.keys() or not original_file(path / "refs" / "main", event):
        raise ValueError("its current revision does not match the recorded download and runtime copy")
    hashes = {file: data["sha256"] for file, data in shared.items()}
    verified = {}
    for name, file in source.items():
        if file not in hashes:
            hashes[file] = digest(file)
        replacement = target[name]
        if replacement not in hashes:
            hashes[replacement] = digest(replacement)
        if hashes[file] != hashes[replacement]:
            raise ValueError("the runtime model copy differs from the download")
        verified[name.as_posix()] = hashes[file]
    lock_names = {file.name + ".lock" for file in source.values() if file.is_relative_to(path / "blobs")}
    lock_names.update(data["sha256"] + ".lock" for data in shared.values())
    if metadata(locks):
        # The cache can store snapshot files directly on systems without symlinks.
        for name, file in source.items():
            if file == path / name and name.parts[0] == "snapshots":
                lock_names.add(hashes[file] + ".lock")
                if name.suffix != ".safetensors":
                    lock_names.add(git_blob_digest(file) + ".lock")
    return {"locks": model_locks(locks, lock_names) if metadata(locks) else None, "model": verified,
            "shared_blobs": {file.relative_to(path.parent).as_posix(): data for file, data in shared.items()}}


def model_locks(folder, allowed):
    ordinary(folder)
    files = {}
    for path in folder.iterdir():
        ordinary(path)
        if path.name not in allowed or not path.is_file() or path.stat().st_size:
            raise ValueError("the model lock folder has unverified files")
        try:
            with path.open("r+b" if WINDOWS else "rb") as handle:
                if WINDOWS:
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("the model download may still be in use") from exc
        files[path.name] = instance(path)
    return {"key": instance(folder), "files": files}


def ffmpeg_archive_inventory(version):
    """Read the publisher's ZIP directory without downloading the binaries."""
    if not re.fullmatch(r"\d+(?:\.\d+){1,3}", version):
        raise ValueError("the logged FFmpeg archive version is unsupported")
    url = f"https://github.com/GyanD/codexffmpeg/releases/download/{version}/ffmpeg-{version}-full_build.zip"

    def read_range(start, end, total=None):
        request = Request(url, headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"})
        with urlopen(request, timeout=ARCHIVE_TIMEOUT) as response:
            origin = urlsplit(response.geturl())
            bounds = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
            if (origin.scheme != "https" or origin.hostname not in ("github.com", "release-assets.githubusercontent.com",
                                                                    "objects.githubusercontent.com")
                    or response.status != 206 or not bounds):
                raise ValueError("the publisher's FFmpeg archive directory was unavailable")
            first, last, archive_size = map(int, bounds.groups())
            if (first, last) != (start, end) or last >= archive_size or (total is not None and archive_size != total):
                raise ValueError("the publisher returned a different FFmpeg archive range")
            length = end - start + 1
            body = response.read(length + 1)
            if len(body) != length:
                raise ValueError("the publisher returned an incomplete or oversized FFmpeg archive range")
            return archive_size, body

    try:
        total, _ = read_range(0, 0)
        _, tail = read_range(max(0, total - ARCHIVE_TAIL), total - 1, total)
        with zipfile.ZipFile(io.BytesIO(tail)) as archive:
            return {Path(file.filename): None if file.is_dir() else (file.file_size, file.CRC) for file in archive.infolist()}
    except (OSError, zipfile.BadZipFile):
        raise ValueError("the publisher's FFmpeg archive inventory could not be read") from None


def verify_winget_index(index, path, inventory):
    ordinary(index)
    try:
        with sqlite3.connect(index.as_uri() + "?mode=ro&immutable=1", uri=True) as database:
            rows = database.execute("SELECT filepath, symlinktarget FROM portable").fetchall()
    except sqlite3.Error as exc:
        raise ValueError("the WinGet file index could not be read") from exc
    aliases = path.parent.parent / "Links"
    for entry, target in rows:
        item = Path(entry)
        if item.is_relative_to(path) and item.relative_to(path) in inventory:
            ordinary(item)
            continue
        destination = Path(target or "")
        if (item.parent != aliases or item.name.lower() not in {"ffmpeg.exe", "ffprobe.exe", "ffplay.exe"}
                or not destination.is_relative_to(path) or destination.relative_to(path) not in inventory
                or item.name.lower() != destination.name.lower()):
            raise ValueError("the WinGet index contains an unexpected removal target")
        ordinary(item, leaf_link=True)
        if metadata(item) and (not item.is_symlink() or Path(os.readlink(item).removeprefix('\\\\?\\')) != destination):
            raise ValueError("a WinGet command alias has changed")


def stock_ffmpeg(path, registration):
    inventory = ffmpeg_archive_inventory(registration.version)
    for relative in tuple(inventory):
        for parent in relative.parents:
            inventory.setdefault(parent, None)
    index = path / f"{registration.key}.db"
    if index.parent != path:
        raise ValueError("the WinGet registration has an invalid inventory name")
    if metadata(index):
        verify_winget_index(index, path, inventory)
    seen = set()
    executables = []
    for file, info in tree_files(path, include_dirs=True):
        if file == index:
            continue
        relative = file.relative_to(path)
        if relative not in inventory or (inventory[relative] is None) != stat.S_ISDIR(info.st_mode):
            raise ValueError("the WinGet package contains unverified files or folders")
        if inventory[relative] is None:
            continue
        size, checksum = inventory[relative]
        if info.st_size != size:
            raise ValueError("a WinGet package file differs from the publisher's archive")
        crc = 0
        with file.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                crc = zlib.crc32(chunk, crc)
        if crc != checksum:
            raise ValueError("a WinGet package file differs from the publisher's archive")
        seen.add(relative)
        if file.name.lower() in ("ffmpeg.exe", "ffprobe.exe"):
            executables.append(file)
    if seen != {relative for relative, entry in inventory.items() if entry is not None}:
        raise ValueError("the WinGet package is missing files from the publisher's archive")
    if sorted(file.name.lower() for file in executables) != ["ffmpeg.exe", "ffprobe.exe"]:
        raise ValueError("the WinGet folder lacks a unique ffmpeg.exe and ffprobe.exe")
    return executables


def windows_tool_proof(kind, path, events, registration, size):
    if not registration:
        raise ValueError("there is no matching uninstall registration")
    if not any(event.started.strftime("%Y%m%d") <= registration.date <= event.time.strftime("%Y%m%d")
               and near_event(path, event) for event in events):
        raise ValueError("the registered installation does not match the legacy install window")
    markers = [path / relative for relative in WINDOWS_TOOL_FILES[kind]]
    if kind == "win-node":
        markers.append(path / "node_modules/npm/bin/npm-cli.js")
    else:
        uninstaller = inno_tool_uninstaller(registration)
        if not uninstaller or uninstaller.parent != path:
            raise ValueError("the registered Inno uninstaller is outside the program folder")
        markers += [uninstaller, uninstaller.with_suffix(".dat")]
    for item in markers:
        ordinary(item)
        if not item.is_file() or not item.stat().st_size:
            raise ValueError("the legacy program is missing files from a complete installation")
    return {"method": "winget", "key": instance(path), "size": size, "registration": asdict(registration),
            "tree": tree_inventory(path)}


def mac_tool_output(*command):
    environment = dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_ANALYTICS="1")
    return subprocess.run(command, capture_output=True, check=True, timeout=UNINSTALL_TIMEOUT, env=environment).stdout


def mac_clt_inventory(path):
    prefix_info = plistlib.loads(mac_tool_output("/usr/sbin/pkgutil", "--pkg-info-plist", MAC_CLT_PKG))
    if not isinstance(prefix_info, dict) or not isinstance(prefix_info.get("install-time"), (int, float)):
        raise ValueError("the Apple package receipt has no installation date")
    installed = datetime.fromtimestamp(prefix_info["install-time"])
    known = set()
    packages = mac_tool_output("/usr/sbin/pkgutil", "--pkgs=com.apple.pkg.CLTools_.*").decode().splitlines()
    if MAC_CLT_PKG not in packages:
        raise ValueError("the Apple Command Line Tools package receipt is missing")
    for package in packages:
        if not re.fullmatch(r"com\.apple\.pkg\.CLTools_[A-Za-z0-9_.-]+", package):
            continue
        receipt = plistlib.loads(mac_tool_output("/usr/sbin/pkgutil", "--pkg-info-plist", package))
        if not isinstance(receipt, dict) or not isinstance(receipt.get("install-location"), str):
            raise ValueError("an Apple package receipt has no installation location")
        location = Path("/") / receipt["install-location"]
        if ".." in location.parts or receipt.get("volume", "/") != "/":
            raise ValueError("an Apple package receipt names an unexpected location")
        for entry in mac_tool_output("/usr/sbin/pkgutil", "--files", package).decode().splitlines():
            file = location / entry
            if ".." not in file.parts and file.is_relative_to(path):
                known.add(file)
    for marker in (path / "usr/bin/git", path / "usr/bin/clang"):
        ordinary(marker)
        if marker not in known or not marker.is_file():
            raise ValueError("the Apple tools installation is incomplete")
    if any(file not in known for file, _ in tree_files(path, allow_links=True)):
        raise ValueError("the Apple tools folder contains files outside Apple's package receipts")
    return installed


def brew_executable(path):
    root = path.parent.parent
    for candidate in (root / "Homebrew/bin/brew", root / "bin/brew"):
        if candidate.is_symlink():
            continue
        ordinary(candidate)
        if candidate.is_file():
            return candidate
    raise ValueError("the associated Homebrew executable is unavailable")


def mac_tool_proof(kind, path, events, size, install):
    if not events:
        raise ValueError("there is no matching legacy install log")
    if kind == "clt":
        installed = mac_clt_inventory(path)
        version = None
        method = "clt"
    else:
        formula = MAC_BREW_FORMULAE[kind]
        kegs = list(path.iterdir())
        if len(kegs) != 1:
            raise ValueError("the formula does not have one verifiable installed version")
        keg = kegs[0]
        receipt = read_json(keg / "INSTALL_RECEIPT.json", {})
        marker = keg / "bin" / formula
        ordinary(marker)
        source = receipt.get("source") if isinstance(receipt, dict) else None
        if (not marker.is_file() or not isinstance(source, dict) or source.get("tap") != "homebrew/core"
                or not receipt.get("installed_on_request") or not isinstance(receipt.get("time"), (int, float))):
            raise ValueError("the Homebrew keg is missing its executable or a stock install receipt")
        installed = datetime.fromtimestamp(receipt["time"])
        version = keg.name
        method = "brew"
        if formula == "git-lfs":
            # "Git-LFS ready" also followed the ZIP fallback. The separate
            # Brew transcript must actually name the installed Cellar keg.
            log = install / "git-lfs-err.log"
            if not metadata(log) or not any(
                    line.lstrip("🍺 ").startswith(str(keg) + ":") for line in read_config(log).splitlines()):
                raise ValueError("the Git LFS log does not confirm Homebrew installed this keg")
    if not any(event.started <= installed <= event.time + LOG_RESOLUTION
               and (not event.version or event.version == version) for event in events):
        raise ValueError("the package receipt does not match the legacy install window and version")
    return {"method": method, "key": instance(path), "size": size, "tree": tree_inventory(path)}


def proof(kind, path, events, registration, runtime_model, links, home, size, reference=None, *, runtime=None):
    ordinary(path)
    applicable = [event for event in reversed(events) if event.kind == kind and event.path in (None, path)]
    if kind in WINDOWS_TOOL_IDS:
        return windows_tool_proof(kind, path, applicable, registration, size)
    if kind in MAC_BREW_FORMULAE or kind == "clt":
        return mac_tool_proof(kind, path, applicable, size, runtime.parent)
    if kind == "ffmpeg" and registration:
        installed = [entry for entry in windows_registrations() if entry.package == FFMPEG_ID]

        def logged(event):
            if (event.product, event.version, event.scope) == (None, None, None) and len(installed) == 1:
                # Older installers (v2.1.1 onward) ran `winget install -e --id Gyan.FFmpeg` with its output hidden:
                # winget's default scope for this portable package is the current user; the version was not logged.
                return FFMPEG_ID, registration.version, "user"
            return event.product, event.version, event.scope
        applicable = [event for event in applicable if logged(event) ==
                      (registration.package, registration.version, registration.scope)]
        if not applicable:
            raise ValueError("the logged FFmpeg package, version and scope do not match the WinGet registration")
    event = next((event for event in applicable if (conda_event_matches(path, event) if kind == "conda"
                                                   else near_event(path, event))), None)
    if event is None:
        raise ValueError("the current installation could not be matched to an Amadeus install event")
    if registration and (registration.date or kind == "ffmpeg") and registration.date != event.time.strftime("%Y%m%d"):
        raise ValueError("the registered install date differs from the Amadeus log")
    result = {"key": instance(path), "method": "tree", "size": size}
    if kind == "ffmpeg":
        if registration is None:
            raise ValueError("there is no matching WinGet installation record")
        # WinGet can preserve the zip's timestamps. Only the package directory dates this install.
        inventory = tree_inventory(path)
        executables = stock_ffmpeg(path, registration)
        if tree_inventory(path) != inventory:
            raise ValueError("the WinGet folder changed while checking the archive")
        result.update(method="winget", files={str(file): instance(file) for file in executables}, tree=inventory)
    elif kind == "conda":
        if WINDOWS and registration is None:
            raise ValueError("there is no matching Conda uninstall registration")
        installer = read_json(path / ".installer.info", {})
        if installer and (installer.get("name") != event.product or
                          (registration and registration.version != installer.get("version"))):
            raise ValueError("the installed Conda identity differs from the recorded installation")
        if registration and not registration.name.startswith(event.product + " ") and registration.name != event.product:
            raise ValueError("the registered Conda distribution differs from the log")
        leftovers = set()
        result["edits"] = stock_conda(path, links, home, event.product, event, reference, runtime=runtime, leftovers=leftovers)
        if leftovers:
            result["conda_leftovers"] = sorted(str(env) for env in leftovers)
        result["conda_event"] = {"time": event.time.isoformat(), "started": event.started.isoformat() if event.started else None,
                                 "unix_undated": event.unix_undated, "shell_init": event.shell_init,
                                 "notify_setting": event.notify_setting,
                                 "install_finished": event.install_finished.isoformat() if event.install_finished else None}
        if WINDOWS:
            result.update(verified_nsis(path, registration, reference))
        executable = registered_uninstaller(path, registration) if WINDOWS else path / "uninstall.sh"
        ordinary(executable)
        # The vendor can ship history and its uninstaller support files with build-time timestamps.
        conda_files = [path / "conda-meta" / "history"]
        if executable.is_file():
            conda_files.append(executable)
            if WINDOWS:
                names = ("pre_uninstall.bat", "_conda.exe", "condabin/conda.bat")
                conda_files.extend(path / name for name in names if metadata(path / name))
            result["method"] = "conda-uninstaller"
        for file in conda_files:
            ordinary(file)
            if not file.is_file() or datetime.fromtimestamp(file.stat().st_mtime) > event.time + LOG_RESOLUTION:
                raise ValueError("Conda's history or uninstaller files changed after installation")
        if result["method"] == "conda-uninstaller":
            result["files"] = {str(file): instance(file) for file in conda_files}
            result["file_mtimes"] = {str(file): file.stat().st_mtime_ns for file in conda_files}
        result["product"] = event.product
        result["links"] = {str(old): str(new) for old, new in links.items()
                           if old.parent == path / "envs" and old not in leftovers}
    else:
        result.update(embedder_proof(path, runtime_model, event))
    if registration:
        result["registration"] = asdict(registration)
    if result["method"] == "tree" or kind == "conda":
        result["tree"] = tree_inventory(path)
        for old in result.get("links", {}):
            result["tree"].pop(Path(old).relative_to(path).as_posix(), None)
    return result


def verify_payload(path, record):
    if instance(path) != record["key"]:
        raise ValueError("the installation at this location changed")
    for file, key in record.get("files", {}).items():
        mtime = record.get("file_mtimes", {}).get(file)
        checksum = record.get("hashes", {}).get(file)
        file = Path(file)
        if (not file.is_relative_to(path) or instance(file) != key
                or (mtime is not None and file.stat().st_mtime_ns != mtime)
                or (checksum is not None and digest(file) != checksum)):
            raise ValueError("the installed files changed")


def portable_receipt(proof):
    return {"kind": "legacy-ffmpeg", "key": proof["key"], "scope": proof["registration"]["scope"],
            "version": proof["registration"]["version"], "files": proof["files"],
            "hashes": {name: digest(Path(name)) for name in proof["files"]}, "tree": proof["tree"]}


def orphan_proof(path, scope, size, receipt, registrations):
    if (not receipt or receipt.get("kind") != "legacy-ffmpeg" or receipt.get("scope") != scope
            or any(entry.scope == scope and (entry.package == FFMPEG_ID or (entry.path and Path(entry.path) == path))
                   for entry in registrations)):
        raise ValueError("there is no independently verified WinGet receipt for this folder")
    verify_payload(path, receipt)
    if tree_inventory(path) != receipt["tree"]:
        raise ValueError("the orphaned WinGet files no longer match the receipt")
    return {"key": receipt["key"], "method": "tree", "tree": receipt["tree"], "size": size}


def quarantine(path):
    return path.with_name(f".amadeus-retiring-{path.name}")


def tree_inventory(path):
    return {file.relative_to(path).as_posix(): [info.st_dev, info.st_ino] + (
        [] if stat.S_ISDIR(info.st_mode) and not linked(info) else [info.st_size, info.st_mtime_ns])
            for file, info in tree_files(path, allow_links=True, include_dirs=True)}


def limited_tree_removal(path, record):
    stage = quarantine(path)
    ordinary(stage)
    if metadata(path):
        if metadata(stage):
            raise ValueError("both the original location and the cleanup staging folder exist")
        verify_payload(path, record)
        if tree_inventory(path) != record["tree"]:
            raise ValueError("the cleanup folder's contents changed")
        path.rename(stage)
    if metadata(stage):
        if instance(stage) != record["key"]:
            raise ValueError("the cleanup staging folder changed")
        if any(record["tree"].get(name) != key for name, key in tree_inventory(stage).items()):
            raise ValueError("the cleanup staging folder has new or changed files")
        # rmtree never follows symlinks. The inventory also rejects mounts and junctions.
        for file, info in tree_files(stage, allow_links=True):
            if linked(info) and not file.is_symlink():
                raise ValueError("the cleanup staging folder contains an unexpected junction")
        shutil.rmtree(stage)
    if record.get("locks"):
        lock = path.parent / ".locks" / MODEL
        ordinary(lock)
        if metadata(lock):
            expected = record["locks"]
            actual = model_locks(lock, expected["files"])
            if actual["key"] != expected["key"] or any(expected["files"].get(name) != key
                                                       for name, key in actual["files"].items()):
                raise ValueError("the model lock folder was replaced")
            for name in actual["files"]:
                item = lock / name
                ordinary(item)
                item.unlink()
            lock.rmdir()


@contextmanager
def shared_blob_lock(target):
    """Use the Hugging Face writer lock while checking and unlinking a shared payload."""
    path = target.with_name(target.name + ".lock")
    soft = target.with_name(target.name + ".lock.soft")
    ordinary(path)
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    created = False
    if metadata(soft):
        yield False
        return
    try:
        fd = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
    except FileExistsError:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("the shared model blob has an unexpected lock")
        fd = os.open(path, flags)
    info = os.fstat(fd)
    key = [info.st_dev, info.st_ino]
    acquired = False
    try:
        if info.st_size or instance(path) != key:
            raise ValueError("the shared model blob lock changed")
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            pass
        else:
            acquired = not metadata(soft) and instance(path) == key
        yield acquired
    finally:
        os.close(fd)
        if acquired and created and metadata(path) and instance(path) == key:
            try:
                path.unlink()
            except PermissionError:
                pass  # Another Hugging Face process may have opened the lock.


def hub_references(hub, target):
    for link, info in tree_files(hub, allow_links=True):
        if linked(info):
            if not stat.S_ISLNK(info.st_mode):
                return True
            try:
                reference = read_link_target(link)
            except ValueError:
                return True
            if not reference.is_relative_to(hub) or target.is_relative_to(reference):
                return True
            if os.name == "nt" and any("~" in part for part in reference.relative_to(hub).parts):
                return True  # A Windows short name may refer to the blob or a parent.
    return False


def retire_shared_model_blobs(hub, record, checkpoint):
    blobs = record.get("shared_blobs", {})
    mounts = linux_mounts() if blobs else set()
    for relative, blob in blobs.items():
        target = hub / relative
        ordinary(target)
        if not shared_blob_name(hub, target):
            raise ValueError("the recorded shared model blob path is invalid")
        if blob["phase"] in {"retained", "removed", "absent"}:
            continue
        if not metadata(target):
            blob["phase"] = "absent"
        else:
            info = regular_shared_blob(hub, target, mounts)
            if instance(target) != blob["key"] or instance(target.parent) != blob["parent"]:
                raise ValueError("the shared model blob was replaced")
            with shared_blob_lock(target) as acquired:
                if not acquired or info.st_nlink != 1:
                    blob["phase"] = "retained"
                else:
                    current = regular_shared_blob(hub, target, mounts)
                    if (instance(target) != blob["key"] or instance(target.parent) != blob["parent"]
                            or current.st_nlink != 1 or digest(target) != blob["sha256"]):
                        raise ValueError("the shared model blob changed after verification")
                    if hub_references(hub, target):
                        blob["phase"] = "retained"
                    else:
                        blob["phase"] = "deleting"
                        checkpoint("shared-blobs")
                        final = regular_shared_blob(hub, target, mounts)
                        if (instance(target) != blob["key"] or final.st_nlink != 1
                                or (final.st_size, final.st_mtime_ns) != (current.st_size, current.st_mtime_ns)):
                            raise ValueError("the unreferenced shared blob changed before removal")
                        target.unlink()
                        blob["phase"] = "removed"
        if (blob["phase"] in {"removed", "absent"} and metadata(target.parent)
                and instance(target.parent) == blob["parent"] and not any(target.parent.iterdir())):
            target.parent.rmdir()
        checkpoint("shared-blobs")


def vendor_stage(runtime, record):
    token = record.get("vendor_token", "")
    if not re.fullmatch(r"[a-f0-9]{12}", token):
        raise ValueError("the vendor receipt has an invalid staging name")
    stage = runtime / f".vendor-{token}"
    ordinary(stage)
    return stage


def vendor_exit(runtime, record):
    result = vendor_stage(runtime, record) / "complete.txt"
    ordinary(result)
    if result.is_file():
        return int(result.read_text(encoding="ascii"))
    return None


def run_nsis(executable, prefix, stage):
    powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    # The staged copy keeps its own executable out of the removal tree. _?=
    # disables NSIS's temp relaunch. Start-Process -Wait also waits for descendants.
    program = r"""
$ErrorActionPreference = 'Stop'
$flags = '/S /RemoveCaches=0 /RemoveUserData=0 /RemoveConfigFiles=none _?=' + $env:AMADEUS_VENDOR_PREFIX
$result = Start-Process -FilePath $env:AMADEUS_VENDOR_EXE -ArgumentList $flags -Wait -PassThru -WindowStyle Hidden
$receipt = Join-Path $env:AMADEUS_VENDOR_STAGE 'complete.txt'
[IO.File]::WriteAllText($receipt + '.new', [string]$result.ExitCode, [Text.Encoding]::ASCII)
[IO.File]::Move($receipt + '.new', $receipt)
"""
    environment = dict(os.environ, AMADEUS_VENDOR_EXE=str(executable), AMADEUS_VENDOR_PREFIX=str(prefix),
                       AMADEUS_VENDOR_STAGE=str(stage))
    # The stock pre_uninstall.bat deletes %USERPROFILE%\.anaconda when this is 1: never inherit it.
    for name in [key for key in environment if key.upper() == "UNINSTALLER_REMOVE_USER_DATA"]:
        environment.pop(name)
    waiter = subprocess.Popen([str(powershell), "-NoProfile", "-NonInteractive", "-Command", program], env=environment,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        waiter.wait(timeout=UNINSTALL_TIMEOUT)
    except subprocess.TimeoutExpired:
        # Leave the waiter alive to write the receipt after the real process tree exits.
        raise ValueError("the Conda uninstaller process tree has not finished") from None
    result = stage / "complete.txt"
    ordinary(result)
    if not result.is_file():
        raise ValueError("the Conda uninstaller process tree could not be confirmed stopped")
    return int(result.read_text(encoding="ascii"))


def remove_apple_tools(path, record, checkpoint):
    try:
        tty = open("/dev/tty", "r+b", buffering=0)
    except OSError as exc:
        raise ValueError("sudo needs an attached terminal to remove Apple Command Line Tools") from exc
    with tty:
        if path != MAC_CLT or tree_inventory(path) != record["tree"]:
            raise ValueError("the Apple tools folder changed before removal")
        checkpoint("removal-in-progress")
        result = subprocess.run(["/usr/bin/sudo", "/bin/rm", "-rf", "--", str(path)],
                                stdin=tty, stdout=tty, stderr=tty, timeout=UNINSTALL_TIMEOUT)
    record["vendor_status"] = result.returncode
    checkpoint("vendor-exited")
    result.check_returncode()


def vendor_removal(kind, path, scope, record, runtime, checkpoint):
    saved = Registration(**record["registration"]) if "registration" in record else None
    if saved and matching_registration(windows_registrations(), kind, path, scope) != saved:
        raise ValueError("the uninstall registration changed")
    verify_payload(path, record)
    if record["method"] == "winget":
        if tree_inventory(path) != record["tree"]:
            raise ValueError("the WinGet folder changed before uninstall")
        winget = winget_command()
        if not winget:
            raise ValueError("WinGet is unavailable")
        package = WINDOWS_TOOL_IDS.get(kind, FFMPEG_ID)
        command = [winget, "uninstall", "--id", package, "--exact", "--scope", scope]
        if kind == "ffmpeg":
            command += ["--version", saved.version]
        command += ["--source", "winget", "--silent", "--disable-interactivity"]
        if kind == "ffmpeg":
            command.append("--preserve")
    elif record["method"] == "brew":
        brew = str(brew_executable(path))
        formula = MAC_BREW_FORMULAE[kind]
        if mac_tool_output(brew, "uses", "--installed", formula).strip():
            raise ValueError("other installed Homebrew formulae depend on this formula")
        if tree_inventory(path) != record["tree"]:
            raise ValueError("the Homebrew formula changed before uninstall")
        command = [brew, "uninstall", formula]
    elif record["method"] == "clt":
        remove_apple_tools(path, record, checkpoint)
        return
    else:
        if WINDOWS:
            if windows_nsis_effects(path, saved) != record.get("expected_effects"):
                raise ValueError("the Conda uninstaller's registry or shell scope changed")
            executable = registered_uninstaller(path, saved)
            stage = vendor_stage(runtime, record)
            stage.mkdir()
            staged = stage / executable.name
            shutil.copyfile(executable, staged)
            if digest(staged) != record["hashes"][str(executable)]:
                raise ValueError("the staged Conda uninstaller differs from the verified build")
            if tree_inventory(path) != record["tree"]:
                raise ValueError("the Conda folder changed before uninstall")
            checkpoint("removal-in-progress")
            status = run_nsis(staged, path, stage)
            record["vendor_status"] = status
            checkpoint("vendor-exited")
            return
        if tree_inventory(path) != record["tree"]:
            raise ValueError("the Conda folder changed before uninstall")
        command = ["/bin/bash", str(path / "uninstall.sh")]
    environment = dict(os.environ)
    if not WINDOWS:
        environment.pop("BASH_ENV", None)
        environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        if record["method"] == "brew":
            environment.update(HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_ANALYTICS="1")
    elif kind == "win-lfs":
        # The vendor runs Git LFS deregistration. Keep the active runtime's filter configuration.
        environment.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        bundled_git = next((folder / "cmd" for name, folder, _ in windows_tool_locations()
                            if name == "win-git" and (folder / "cmd/git.exe").is_file()), None)
        if bundled_git:
            ordinary(bundled_git / "git.exe")
            environment["PATH"] = str(bundled_git) + os.pathsep + environment.get("PATH", "")
    checkpoint("removal-in-progress")
    try:
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=environment,
                       cwd=path.parent, timeout=UNINSTALL_TIMEOUT, check=True)
    except subprocess.CalledProcessError as exc:
        record["vendor_status"] = exc.returncode
        checkpoint("vendor-exited")
        raise
    record["vendor_status"] = 0
    checkpoint("vendor-exited")


def winget_command():
    local = os.environ.get("LOCALAPPDATA")
    if local:
        exe = Path(local) / "Microsoft" / "WindowsApps" / "winget.exe"
        if metadata(exe):
            return str(exe)
    return None


def removal_finished(kind, path, scope, record):
    ordinary(path)
    if metadata(path):
        return False
    stage = quarantine(path)
    ordinary(stage)
    if metadata(stage):
        return False
    if record["method"] == "tree":
        if record.get("locks"):
            lock = path.parent / ".locks" / MODEL
            ordinary(lock)
            if metadata(lock):
                return False
        return all(blob["phase"] in {"retained", "removed", "absent"}
                   for blob in record.get("shared_blobs", {}).values())
    if "registration" in record:
        saved = Registration(**record["registration"])
        return not remaining_registrations(kind, path, scope, saved)
    return True


def remaining_registrations(kind, path, scope, saved):
    return [entry for entry in windows_registrations() if entry.scope == scope and
            (entry.key == saved.key or registration_prefix(entry, kind) == path)]


def vendor_remainders(kind, path, scope, record):
    folder = path if metadata(path) else quarantine(path)
    locations = [str(folder)] if metadata(folder) else []
    if "registration" in record:
        saved = Registration(**record["registration"])
        locations.extend(f"Windows uninstall entry {entry.key}" for entry in remaining_registrations(kind, path, scope, saved))
    locations.extend(edit["path"] for edit in record.get("edits", ()) if metadata(Path(edit["path"])))
    if kind == "embedder":
        locations.extend(str(path.parent / relative) for relative, blob in record.get("shared_blobs", {}).items()
                         if blob["phase"] in {"pending", "deleting"} and shared_blob_name(path.parent, path.parent / relative))
    return locations


def stock_tree_without_links(path, record):
    actual = tree_inventory(path)
    for old, target in record.get("links", {}).items():
        source = Path(old)
        if source.parent != path / "envs":
            raise ValueError("the Conda link record changed")
        if metadata(source):
            if not same_link(source, Path(target)):
                raise ValueError("a recorded Conda link has changed")
            actual.pop(source.relative_to(path).as_posix())
    return actual


def reconcile_vendor(kind, path, scope, record, links):
    if kind in WINDOWS_TOOL_IDS:
        # Git's Inno uninstaller re-launches from a temp copy and returns at once; MSI can finish deleting
        # a moment later. Give the real removal time to end before judging what is left.
        deadline = time.monotonic() + VENDOR_SETTLE_SECONDS
        while time.monotonic() < deadline and not removal_finished(kind, path, scope, record):
            if metadata(path) and not any(path.iterdir()) and not (
                    "registration" in record and remaining_registrations(kind, path, scope, Registration(**record["registration"]))):
                break
            time.sleep(2)
    if removal_finished(kind, path, scope, record):
        return
    if "registration" in record and remaining_registrations(kind, path, scope, Registration(**record["registration"])):
        raise ValueError("the vendor uninstaller left a Windows uninstall entry")
    if kind in WINDOWS_TOOL_IDS or kind in MAC_BREW_FORMULAE or kind == "clt":
        if metadata(path) and instance(path) == record["key"] and not any(path.iterdir()):
            path.rmdir()
            return
        raise ValueError("the vendor removal left files at the original location")
    actual = record.get("tree", {})
    if metadata(path):
        if instance(path) != record["key"]:
            raise ValueError("the vendor folder was replaced")
        actual = stock_tree_without_links(path, record)
        if any(record.get("tree", {}).get(name) != stamp for name, stamp in actual.items()):
            raise ValueError("the vendor folder has changed or unverified remaining files")
        remove_conda_links(path, record, links)
    remnants = {"key": record["key"], "tree": actual}
    limited_tree_removal(path, remnants)


def replace_config(path, before, after):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".amadeus-conda-")
    stage = Path(name)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(after)
        ordinary(path)
        stage.chmod(stat.S_IMODE(path.stat().st_mode))
        if path.read_bytes() != before:
            raise ValueError(f"the config file changed during cleanup: {path}")
        stage.replace(path)
    finally:
        stage.unlink(missing_ok=True)


def apply_config_edits(record, home):
    for edit in record.get("edits", ()):
        path = Path(edit["path"])
        if path.parent != home or path.name not in {".condarc", ".bashrc", ".zshrc"}:
            raise ValueError("the cleanup receipt names an unexpected config file")
        ordinary(path)
        if not path.is_file():
            continue
        before = path.read_bytes()
        checksum = hashlib.sha256(before).hexdigest()
        if checksum == edit["after"]:
            continue
        if checksum != edit["before"]:
            raise ValueError(f"the config file changed during cleanup: {path}")
        fragment = edit["fragment"].encode("utf-8")
        after = before.replace(fragment, b"", 1)
        if fragment not in before or hashlib.sha256(after).hexdigest() != edit["after"]:
            raise ValueError(f"the verified Conda setting could not be located: {path}")
        if not after and edit.get("remove_empty") and path.name == ".condarc" and not WINDOWS:
            path.unlink()
            continue
        replace_config(path, before, after)


def prune_conda_env_registry(root, record, home):
    """Drop Conda's registry lines for environments that went away with the removed prefix."""
    removed = {Path(name) for name in record.get("conda_leftovers", ())}
    if any(env.parent != root / "envs" or ".." in env.parts for env in removed):
        raise ValueError("the cleanup receipt names an unexpected Conda environment")
    registry = home / ".conda" / "environments.txt"
    ordinary(registry)
    if not registry.is_file() or metadata(root):
        return None
    old_tools = home / ".amadeus-tools"

    def gone(entry):
        # Only lines for folders that no longer exist and that lived in the removed prefix (or the retired
        # ~/.amadeus-tools): a line for any other environment, existing or not, is the user's.
        if not entry.is_absolute() or ".." in entry.parts or metadata(entry):
            return False
        return entry in removed or entry == root or entry.is_relative_to(root) or (
            entry.is_relative_to(old_tools) and not metadata(old_tools))

    before = registry.read_bytes()
    bom = b"\xef\xbb\xbf" if before.startswith(b"\xef\xbb\xbf") else b""
    lines = before[len(bom):].splitlines(keepends=True)
    kept = [line for line in lines if not gone(Path(line.decode("utf-8").strip()))]
    after = bom + b"".join(kept)
    if after == before:
        return None
    folder = registry.parent
    if not b"".join(kept).strip() and {item.name for item in folder.iterdir()} == {"environments.txt"}:
        # Nothing but our own registry lines was in it: remove the file and the folder Conda made for it.
        if registry.read_bytes() != before:
            raise ValueError(f"the config file changed during cleanup: {registry}")
        registry.unlink()
        folder.rmdir()
    else:
        replace_config(registry, before, after)
    return str(registry)


def manual(kind, registration):
    if kind in WINDOWS_TOOL_IDS:
        scope = registration.scope if registration else "machine"
        return f"If you no longer need it, run winget uninstall --id {WINDOWS_TOOL_IDS[kind]} --exact --scope {scope}."
    if kind in MAC_BREW_FORMULAE:
        return f"If you no longer need it, run brew uninstall {MAC_BREW_FORMULAE[kind]}."
    if kind == "clt":
        return f"If you no longer need it, run sudo /bin/rm -rf -- {MAC_CLT}."
    if kind == "ffmpeg" and registration:
        return f"If you no longer need it, run winget uninstall --id {FFMPEG_ID} --exact --scope {registration.scope} --preserve."
    if kind == "conda":
        if WINDOWS and registration:
            return "If you no longer need it, remove it in Windows Settings > Apps."
        return "If you no longer need it, follow Conda's manual uninstall instructions for this folder."
    return "If you no longer need it, you can remove this folder yourself."


def show_result(kind, path, size, *, removed=False, reason="", registration=None, incomplete=False, remaining=(), waiting=False):
    amount = f"{size:.2f} GB" if size is not None else "size unavailable"
    location = f"{LABELS[kind]} ({amount}, {path})"
    if removed:
        if kind == "tools":
            print(f"  Removed {location}. Other Amadeus copies that used these links need to update.")
        else:
            warning = " Update any other Amadeus copy that used this Conda." if kind == "conda" else ""
            print(f"  Removed {location}. Amadeus installed it in an earlier version and now uses its own copy.{warning}")
    else:
        print(f"  Cleanup detail for {LABELS[kind]} at {path}: {reason}", file=sys.stderr)
        explanation = ("cleanup is incomplete" if incomplete else
                       "Amadeus could not verify this copy is safe to remove")
        warning = " Other Amadeus copies that used this Conda may need to update." if kind == "conda" and incomplete else ""
        detail = f" Still present: {', '.join(remaining)}." if remaining else ""
        if waiting:
            detail += " Amadeus is waiting for confirmation that the uninstaller has stopped."
        next_steps = "" if waiting else " " + manual(kind, registration)
        print(f"  Kept {location} because {explanation}.{detail}{next_steps}{warning}")


def record_outside_changes(receipt, changes, links, install, menu):
    for source, target in links.items():
        try:
            if same_link(source, target, allow_file=legacy_flat_lfs(source, target, install)):
                changes[str(source)] = {"kind": "link", "target": str(target),
                                        "key": list((source.lstat().st_dev, source.lstat().st_ino))}
        except (OSError, ValueError):
            continue
    if menu and not menu.is_relative_to(install):
        for name in ("amadeus.desktop", "amadeus-no-model.desktop"):
            entry = menu / name
            ordinary(entry)
            if entry.is_file() and f"Path={install / 'Amadeus-Project'}" in entry.read_text(encoding="utf-8").splitlines():
                changes[str(entry)] = {"kind": "desktop-entry", "key": instance(entry), "sha256": digest(entry)}
    save_json(receipt, changes)


def restore_links(path, record, links):
    ordinary(path)
    if not path.is_dir() or instance(path) != record["key"]:
        return
    for source in record.get("links", {}):
        old = Path(source)
        target = links.get(old)
        if old.parent != path / "envs" or target is None or str(target) != record["links"][source]:
            continue
        ordinary(old.parent)
        ordinary(target)
        if not old.parent.is_dir() or metadata(old) or not target.is_dir():
            continue
        if WINDOWS:
            powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command",
                            "New-Item -ItemType Junction -Path $env:AMADEUS_CLEANUP_LINK "
                            "-Target $env:AMADEUS_CLEANUP_TARGET -ErrorAction Stop | Out-Null"],
                           env=dict(os.environ, AMADEUS_CLEANUP_LINK=str(old), AMADEUS_CLEANUP_TARGET=str(target)),
                           check=True, timeout=UNINSTALL_TIMEOUT)
        else:
            old.symlink_to(target, target_is_directory=True)


def remove_conda_links(path, record, links):
    for source, target in record.get("links", {}).items():
        old, new = Path(source), Path(target)
        if old.parent != path / "envs" or links.get(old) != new:
            raise ValueError("the Conda link record changed")
        if metadata(old):
            unlink_link(old, new)


def process_removal(kind, path, scope, record, links, home, reference, runtime, checkpoint):
    if kind == "conda" and not (record["method"] == "tree" and metadata(quarantine(path))):
        saved = record.get("conda_event", {})
        event = Event("conda", path, parse_date(saved["time"]), parse_date(saved["started"]) if saved["started"] else None,
                      record["product"], unix_undated=saved["unix_undated"], shell_init=saved["shell_init"],
                      notify_setting=saved["notify_setting"],
                      install_finished=parse_date(saved["install_finished"]) if saved.get("install_finished") else None) if saved else None
        leftovers = set()
        if stock_conda(path, links, home, record["product"], event, reference, check_cache=False,
                       runtime=runtime, leftovers=leftovers) != record.get("edits", []):
            raise ValueError("the Conda configuration changed after it was checked")
        if leftovers != {Path(env) for env in record.get("conda_leftovers", ())}:
            raise ValueError("the old Amadeus environments changed after they were checked")
        remove_conda_links(path, record, links)
    if record["method"] == "tree":
        limited_tree_removal(path, record)
        if kind == "embedder":
            retire_shared_model_blobs(path.parent, record, checkpoint)
    else:
        vendor_removal(kind, path, scope, record, runtime, checkpoint)


def is_vendor(record):
    return record["method"] in ("winget", "conda-uninstaller", "brew", "clt")


def vendor_retry_is_intact(kind, path, scope, record):
    if not record.get("vendor_status") or record.get("attempts", 1) >= 2 or not metadata(path):
        return False
    try:
        verify_payload(path, record)
        if stock_tree_without_links(path, record) != record.get("tree"):
            return False
        if "registration" in record:
            saved = Registration(**record["registration"])
            return matching_registration(windows_registrations(), kind, path, scope) == saved
    except (OSError, ValueError):
        return False
    return True


def discard_vendor_stage(runtime, record):
    if not record.get("vendor_token"):
        return
    stage = vendor_stage(runtime, record)
    if not metadata(stage):
        return
    for path in stage.iterdir():
        ordinary(path)
        if path.is_file() and path.name in {"Uninstall-Miniconda3.exe", "complete.txt", "complete.txt.new"}:
            path.unlink()
    stage.rmdir()


def legacy_tool_wrappers(root, links):
    folder = root / "bin"
    ordinary(folder)
    if not metadata(folder):
        return None
    part = root / "basics"
    target = links.get(part)
    files = {}
    for wrapper, info in tree_files(folder, include_dirs=True):
        if (not stat.S_ISREG(info.st_mode) or wrapper.parent != folder
                or wrapper.name not in {"git", "curl", "git-lfs"} or target is None):
            raise ValueError("the old tools bin folder contains an unverified file")
        expected = f'#!/bin/sh\nexec "{part}/bin/{wrapper.name}" "$@"\n'.encode("utf-8")
        replacement = target / "bin" / wrapper.name
        ordinary(replacement)
        if (info.st_size != len(expected) or wrapper.read_bytes() != expected
                or not replacement.is_file() or not os.access(replacement, os.X_OK)):
            raise ValueError("the old tools bin folder contains an unverified wrapper")
        files[wrapper.name] = {"key": instance(wrapper), "bytes": len(expected)}
    return {"key": instance(folder), "files": files}


def legacy_flat_lfs(source, target, install):
    return (not WINDOWS and source.parent.name == ".amadeus-tools" and source.name == "git-lfs"
            and target == install / "runtime/tools/git-lfs")


def mac_lfs_archive_inventory(arch):
    tag = f"v{MAC_LFS_VERSION}"
    url = f"https://github.com/git-lfs/git-lfs/releases/download/{tag}/git-lfs-darwin-{arch}-{tag}.zip"
    with urlopen(url, timeout=ARCHIVE_TIMEOUT) as response:
        origin = urlsplit(response.geturl())
        if (response.status != 200 or origin.scheme != "https"
                or origin.hostname not in {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}):
            raise ValueError("the Git LFS archive did not come from the publisher")
        data = response.read(MAC_LFS_ARCHIVE_LIMIT + 1)
    if len(data) > MAC_LFS_ARCHIVE_LIMIT or hashlib.sha256(data).hexdigest() != MAC_LFS_ARCHIVE_SHA256[arch]:
        raise ValueError("the Git LFS archive does not match the published checksum")
    inventory = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for entry in archive.infolist():
                path = PurePosixPath(entry.filename)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if (not path.parts or path.parts[0] != MAC_LFS_FOLDER or ".." in path.parts
                        or mode not in {0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG}):
                    raise ValueError("the published Git LFS archive has an unexpected layout")
                if len(path.parts) == 1 and entry.is_dir():
                    continue
                name = path.relative_to(MAC_LFS_FOLDER).as_posix()
                inventory[name] = None if entry.is_dir() else hashlib.sha256(archive.read(entry)).hexdigest()
                for parent in PurePosixPath(name).parents:
                    if parent.parts:
                        inventory.setdefault(parent.as_posix(), None)
    except zipfile.BadZipFile as exc:
        raise ValueError("the published Git LFS inventory could not be read") from exc
    return inventory


def mac_lfs_extraction_inventory(path):
    files, size = {}, 0
    for child, info in tree_files(path, include_dirs=True):
        folder = stat.S_ISDIR(info.st_mode)
        files[child.relative_to(path).as_posix()] = None if folder else digest(child)
        if not folder:
            size += info.st_size
    return files, size


def prove_mac_lfs_extraction(path, links, install):
    source = path.with_name("git-lfs")
    moved = links.get(source)
    if moved is None or not legacy_flat_lfs(source, moved, install) or not same_link(source, moved, allow_file=True):
        raise ValueError("the Git LFS extraction has no recorded move for its executable")
    actual, size = mac_lfs_extraction_inventory(path)
    checksum = actual.get("git-lfs")
    if not checksum or checksum != digest(moved):
        raise ValueError("the Git LFS extraction does not match the moved executable")
    native = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "amd64"
    alternate = "amd64" if native == "arm64" else "arm64"
    for arch in (native, alternate):
        stock = mac_lfs_archive_inventory(arch)
        if stock.get("git-lfs") == checksum:
            if all(name in stock and stock[name] == value for name, value in actual.items()):
                return {"key": instance(path), "contents": actual, "bytes": size}
            raise ValueError("the Git LFS extraction contains files that differ from the published archive")
    raise ValueError("the Git LFS executable does not match either published Mac build")


def retire_mac_lfs_extraction(path, planned):
    if instance(path) != planned["key"]:
        raise ValueError("the Git LFS extraction folder was replaced")
    actual, _ = mac_lfs_extraction_inventory(path)
    expected = planned["contents"]
    if any(name not in expected or expected[name] != value for name, value in actual.items()):
        raise ValueError("the Git LFS extraction changed after verification")
    for name, checksum in sorted(actual.items(), reverse=True):
        child = path / name
        ordinary(child)
        if checksum is None:
            child.rmdir()
        else:
            child.unlink()
    path.rmdir()


def retire_old_tool_links(args, install, links, journal, pending, receipt, changes):
    root = args.home / ".amadeus-tools"
    if root.is_relative_to(install) or install.is_relative_to(root) or args.active_conda.is_relative_to(root):
        return
    record = pending.get(str(root))
    try:
        ordinary(root)
        if root in linux_mounts() or (os.name != "nt" and root.is_mount()):
            raise ValueError("the old tools folder is a mount")
        if not args.apply or os.environ.get("AMADEUS_SHARED_TOOLS") == "1" or metadata(root / ".shared"):
            return
        if not metadata(root):
            if not record:
                return
        else:
            actual = set(root.iterdir())
            bin_dir = root / "bin"
            lfs_extraction = root / MAC_LFS_FOLDER
            has_lfs_extraction = MACOS and not WINDOWS and lfs_extraction in actual
            if has_lfs_extraction:
                actual.remove(lfs_extraction)
            if not WINDOWS:
                actual.discard(bin_dir)
            if not record:
                if not actual or any(item not in links or not same_link(
                        item, links[item], allow_file=legacy_flat_lfs(item, links[item], install)) for item in actual):
                    if has_lfs_extraction:
                        raise ValueError("the old tools folder contains files or links of unknown ownership")
                    return
                originals = {item: links[item] for item in actual}
                wrappers = legacy_tool_wrappers(root, originals) if not WINDOWS else None
                if (wrappers is not None and not wrappers["files"] and
                        not any(legacy_flat_lfs(old, new, install) and new.is_file() for old, new in originals.items())):
                    return
                extraction = prove_mac_lfs_extraction(lfs_extraction, links, install) if has_lfs_extraction else None
                record = {"method": "links-only", "key": instance(root), "size": 0.0,
                          "links": {str(old): str(new) for old, new in originals.items()}}
                if wrappers:
                    record["bin"] = wrappers
                    record["size"] = sum(entry["bytes"] for entry in wrappers["files"].values()) / GIB
                if extraction:
                    record["mac_lfs"] = extraction
                    record["size"] += extraction["bytes"] / GIB
                pending[str(root)] = record
                save_json(journal, pending)
            if record["method"] != "links-only" or instance(root) != record["key"]:
                raise ValueError("the old tools folder changed")
            expected = {Path(old): Path(new) for old, new in record["links"].items()}
            if any(item not in expected or links.get(item) != expected[item] or not same_link(
                    item, expected[item], allow_file=legacy_flat_lfs(item, expected[item], install))
                   for item in actual):
                raise ValueError("the old tools folder has files or links of unknown ownership")
            if has_lfs_extraction:
                if "mac_lfs" not in record:
                    raise ValueError("a Git LFS extraction appeared after verification")
                retire_mac_lfs_extraction(lfs_extraction, record["mac_lfs"])
            if not WINDOWS and metadata(bin_dir):
                wrappers = legacy_tool_wrappers(root, expected)
                planned = record.get("bin", {})
                if (wrappers["key"] != planned.get("key")
                        or any(planned["files"].get(name) != stamp for name, stamp in wrappers["files"].items())):
                    raise ValueError("the old tools bin folder changed after verification")
                for name in wrappers["files"]:
                    (bin_dir / name).unlink()
                bin_dir.rmdir()
            for item in actual:
                if legacy_flat_lfs(item, expected[item], install) and expected[item].is_file():
                    unlink_link(item, expected[item], allow_file=True)
                else:
                    unlink_link(item, expected[item])
            root.rmdir()
        # Conda listed the old tool prefixes (basics, ffmpeg/conda, libs) as environments: drop those lines too.
        prune_conda_env_registry(root, {}, args.home)
        for old in record["links"]:
            changes.pop(old, None)
        pending.pop(str(root), None)
        save_json(receipt, changes)
        save_json(journal, pending)
        show_result("tools", root, record["size"], removed=True)
    except (OSError, ValueError) as exc:
        show_result("tools", root, 0.0, reason=str(exc), incomplete=bool(record), remaining=(str(root),))


def cleanup(args):
    install, project, runtime = args.install, args.install / "Amadeus-Project", args.install / "runtime"
    for path in (install, project, runtime, project / ".runtime", args.home):
        ordinary(path)
    receipt = project / ".runtime" / "outside_installs.json"
    journal = runtime / "outside_cleanup.json"
    changes = read_json(receipt, {})
    pending = read_json(journal, {})
    links = read_links(runtime, install)
    record_outside_changes(receipt, changes, links, install, args.menu)
    if args.receipts_only:
        return
    events = list(archived_events(install, project, args.home))
    registrations = windows_registrations()
    runtime_model = args.hf_home / "hub" / MODEL
    conda_bin = args.active_conda.parent
    reference = conda_bin.parent if conda_bin.name.lower() in {"scripts", "bin"} and conda_bin.is_relative_to(runtime) else None
    allowed = list(candidates(args.home, args.user_packages, args.machine_packages))
    # An interrupted uninstall can have removed the original folder already.
    # Admit only the same exact portable names under the two approved WinGet roots.
    for name in pending:
        path = Path(name)
        for parent, scope in ((args.user_packages, "user"), (args.machine_packages, "machine")):
            if parent and path.parent == parent and path.name.startswith(f"{FFMPEG_ID}_"):
                allowed.append(("ffmpeg", path, scope))
    eligible, discovered_portables = {}, {}
    for kind, path, scope in dict.fromkeys(allowed):
        if path.is_relative_to(install) or install.is_relative_to(path):
            continue
        registration = matching_registration(registrations, kind, path, scope)
        record = pending.get(str(path))
        size = record.get("size") if record else None
        try:
            if not metadata(path) and not record and not (kind in WINDOWS_TOOL_IDS and registration):
                continue
            ordinary(path, leaf_link=True)
            if path in links and same_link(path, links[path]):
                continue
            ordinary(path)
            if (record and not is_vendor(record)
                    and (args.apply or not (record.get("edits") or record.get("conda_leftovers")))
                    and removal_finished(kind, path, scope, record)):
                eligible[kind, path, scope] = (record, registration)
                continue
            if size is None and metadata(path):
                size = size_of(path)
            if kind == "ffmpeg" and registration and not record:
                discovered_portables[path] = proof(kind, path, events, registration, runtime_model, links, args.home, size)
            if not args.apply:
                raise ValueError("the final startup check did not pass")
            if (kind in WINDOWS_TOOL_IDS or kind in MAC_BREW_FORMULAE or kind == "clt") and not getattr(
                    args, "own_dev_tools_ready", False):
                raise ValueError("Amadeus's own Git, Git LFS and Node.js have not passed their checks")
            if record and is_vendor(record):
                phase = record.get("phase")
                if phase == "removal-in-progress" and kind == "conda" and WINDOWS:
                    status = vendor_exit(runtime, record)
                    if status is not None:
                        record.update(phase="vendor-exited", vendor_status=status)
                        save_json(journal, pending)
                        phase = record["phase"]
                if phase == "removal-in-progress" and kind != "conda" and removal_finished(kind, path, scope, record):
                    record["phase"] = phase = "vendor-exited"
                    save_json(journal, pending)
                if phase == "removal-in-progress" or phase is None:
                    raise ValueError("the vendor process tree has not been confirmed stopped")
                if phase == "vendor-exited" and not vendor_retry_is_intact(kind, path, scope, record):
                    eligible[kind, path, scope] = (record, registration)
                    continue
            if kind == "ffmpeg" and not args.own_ffmpeg_ready:
                raise ValueError("Amadeus's own FFmpeg has not passed its check")
            if kind == "conda":
                if not args.active_conda.is_relative_to(runtime):
                    raise ValueError("Amadeus does not have a working Conda inside its own folder")
                ordinary(args.active_conda)
                if not args.active_conda.is_file():
                    raise ValueError("Amadeus's runtime Conda is missing")
            if kind == "embedder" and not runtime_model.is_relative_to(runtime):
                raise ValueError("Amadeus's model copy is still outside its runtime")
            if record and record["method"] == "tree" and not metadata(path):
                stage = quarantine(path)
                if metadata(stage) and instance(stage) != record["key"]:
                    raise ValueError("the cleanup staging folder changed")
                if kind == "embedder":
                    files = resolved_model_files(runtime_model, copied_blobs=True)
                    expected = {name: checksum for name, checksum in record["model"].items() if not name.startswith("blobs/")}
                    if {name.as_posix(): digest(file) for name, file in files.items()} != expected:
                        raise ValueError("the runtime model copy changed since cleanup started")
                eligible[kind, path, scope] = (record, registration)
                continue
            if record:
                verify_payload(path, record)
            if kind == "ffmpeg" and path in discovered_portables:
                new_record = discovered_portables[path]
            elif kind == "ffmpeg" and registration is None and (not record or record["method"] == "tree"):
                new_record = orphan_proof(path, scope, size, changes.get(str(path)), registrations)
            else:
                new_record = proof(kind, path, events, registration, runtime_model, links, args.home, size, reference, runtime=runtime)
            if record and any(record.get(field) != new_record.get(field) for field in ("method", "registration")):
                raise ValueError("the original uninstall information changed")
            if record and is_vendor(record):
                discard_vendor_stage(runtime, record)
                new_record["attempts"] = record.get("attempts", 0)
            eligible[kind, path, scope] = (new_record, registration)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            remaining = vendor_remainders(kind, path, scope, record) if record else ()
            waiting = bool(record and is_vendor(record) and record.get("phase") in (None, "removal-in-progress"))
            show_result(kind, path, size, reason=str(exc), registration=registration, incomplete=bool(record),
                        remaining=remaining, waiting=waiting)

    if len(discovered_portables) == 1:
        path, matching = next(iter(discovered_portables.items()))
        changes[str(path)] = portable_receipt(matching)
        save_json(receipt, changes)
    for (kind, path, scope), (record, registration) in eligible.items():
        if kind == "ffmpeg" and len(discovered_portables) > 1 and path in discovered_portables:
            show_result(kind, path, record["size"], reason="more than one WinGet installation matches the log",
                        registration=registration)
            continue
        try:
            def checkpoint(phase):
                record["phase"] = phase
                save_json(journal, pending)

            if is_vendor(record) and record.get("phase") == "vendor-exited":
                reconcile_vendor(kind, path, scope, record, links)
            elif not removal_finished(kind, path, scope, record):
                pending[str(path)] = record
                if is_vendor(record):
                    record["attempts"] = record.get("attempts", 0) + 1
                    if kind == "conda" and WINDOWS:
                        record["vendor_token"] = uuid.uuid4().hex[:12]
                checkpoint("prepared")
                process_removal(kind, path, scope, record, links, args.home, reference, runtime, checkpoint)
                if is_vendor(record):
                    reconcile_vendor(kind, path, scope, record, links)
            if not removal_finished(kind, path, scope, record):
                raise ValueError("files or an uninstall registration remain")
            apply_config_edits(record, args.home)
            registry = prune_conda_env_registry(path, record, args.home) if kind == "conda" else None
            discard_vendor_stage(runtime, record)
            pending.pop(str(path), None)
            changes.pop(str(path), None)
            if record.get("expected_effects") or record.get("edits") or registry:
                config_files = [edit["path"] for edit in record.get("edits", [])]
                if registry:
                    config_files.append(registry)
                changes[str(path)] = {"kind": "retired-conda", "vendor_effects": record.get("expected_effects", []),
                                      "config_files_edited": config_files}
            for old in record.get("links", {}):
                changes.pop(old, None)
            save_json(receipt, changes)
            save_json(journal, pending)
            size = record["size"]
            if size is not None:
                size += sum(blob["bytes"] for blob in record.get("shared_blobs", {}).values()
                            if blob["phase"] == "removed") / GIB
            show_result(kind, path, size, removed=True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            if kind == "conda" and record.get("phase") in {"prepared", "vendor-exited"}:
                try:
                    restore_links(path, record, links)
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
            show_result(kind, path, record["size"], reason=str(exc), registration=registration, incomplete=True,
                        remaining=vendor_remainders(kind, path, scope, record),
                        waiting=record.get("phase") == "removal-in-progress")
    retire_old_tool_links(args, install, links, journal, pending, receipt, changes)


def main():
    if sys.argv[1:2] == ["--has-legacy-log"]:
        parser = argparse.ArgumentParser(description="Find evidence of a previous installer run.")
        parser.add_argument("--has-legacy-log", type=Path, required=True, metavar="INSTALL")
        try:
            return 0 if has_legacy_install_log(parser.parse_args().has_legacy_log) else 1
        except (OSError, ValueError) as exc:
            print(f"  Could not check old install logs: {exc}", file=sys.stderr)
            return 1
    if sys.argv[1:2] == ["--legacy-conda-roots"]:
        parser = argparse.ArgumentParser(description="Identify legacy Unix Conda prefixes installed by Amadeus.")
        parser.add_argument("--legacy-conda-roots", type=Path, nargs=2, required=True, metavar=("INSTALL", "HOME"))
        try:
            for root in verified_legacy_conda_roots(*parser.parse_args().legacy_conda_roots):
                print(root)
        except (OSError, ValueError) as exc:
            print(f"  Could not verify old Conda installations: {exc}", file=sys.stderr)
            return 1
        return 0
    if sys.argv[1:2] == ["--copy-embedder"]:
        parser = argparse.ArgumentParser(description="Copy a verified Hugging Face model into the runtime.")
        parser.add_argument("--copy-embedder", type=Path, nargs=2, required=True, metavar=("SOURCE", "DESTINATION"))
        try:
            copy_embedder(*parser.parse_args().copy_embedder)
        except (OSError, ValueError) as exc:
            print(f"  Could not copy the memory model: {exc}", file=sys.stderr)
            return 1
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("install", "home", "hf-home", "active-conda"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    for option in ("user-packages", "machine-packages", "menu"):
        parser.add_argument(f"--{option}", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--own-ffmpeg-ready", action="store_true")
    parser.add_argument("--own-dev-tools-ready", action="store_true")
    parser.add_argument("--receipts-only", action="store_true")
    args = parser.parse_args()
    try:
        cleanup(args)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print(f"  Outside cleanup could not continue: {exc}", file=sys.stderr)
        print("  Could not check the outside-install records. See the install log for details.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
