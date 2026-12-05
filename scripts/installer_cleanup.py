"""Retire outside legacy components after the private runtime passes startup checks."""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager, redirect_stdout
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import shlex
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import uuid


FFMPEG_ID = "Gyan.FFmpeg"
MODEL = "models--Qwen--Qwen3-Embedding-0.6B"
MODEL_FILES = frozenset(map(Path, (".gitattributes", "README.md", "config.json", "config_sentence_transformers.json",
                                  "generation_config.json", "merges.txt", "model.safetensors", "modules.json",
                                  "tokenizer.json", "tokenizer_config.json", "vocab.json", "1_Pooling/config.json")))
# TUNABLES
AMADEUS_ARRIVAL_WINDOW_HOURS = 6
UNINSTALL_TIMEOUT = 180
VENDOR_SETTLE_SECONDS = 180  # time a vendor uninstaller may keep deleting after it returns
VENDOR_POLL_SECONDS = 2
UNIX_INSTALL_WINDOW = timedelta(hours=8)
SUDO_PROMPT_TIMEOUT = 60

GIB = 1024**3
WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
DIRECTORY_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_DIRECTORY", 0x10)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
LABELS = {"ffmpeg": "FFmpeg", "conda": "Conda", "embedder": "older copy of her memory model",
          "tools": "old Amadeus tool links", "win-git": "Git", "win-lfs": "Git LFS", "win-node": "Node.js",
          "brew-node": "Homebrew Node.js", "brew-git-lfs": "Homebrew Git LFS", "brew-ffmpeg": "Homebrew FFmpeg", "clt": "Apple Command Line Tools",
          "conda-env": "Amadeus Conda environment", "pip-cache": "pip cache", "npm-cache": "npm cache",
          "conda-cache": "Conda package cache", "hf-xet-cache": "Hugging Face download cache", "voice-temp": "old GPT-SoVITS voice-model clone",
          "temp": "old installer temporary files", "tool-part": "legacy Amadeus tool", "settings": "legacy installer settings"}
WINDOWS_LOG_HEADER = re.compile(r"Amadeus install \(installer (v\d+(?:\.\d+){0,2}(?:-pinned)?)\) started (.+)")
DATED_INSTALL_LOG = re.compile(r"install_log_\d{4}-\d{2}-\d{2}_\d{6}\.txt")
LEGACY_WINDOWS_TOOLS = {"v2", "v4.11", "v4.12", "v4.12.1"}
WINDOWS_TOOL_IDS = {"win-lfs": "Git.LFS", "win-git": "Git.Git", "win-node": "OpenJS.NodeJS.LTS"}
WINDOWS_CONDA_IDS = {"ContinuumAnalytics.Miniconda3", "Anaconda.Miniconda3", "CondaForge.Miniforge3"}
LEGACY_TOOL_NAMES = {"git", "git-lfs", "node", "ffmpeg", "speech", "basics", "libs", "bin", "curl", "wget"}
LEGACY_TOOL_DOWNLOAD = re.compile(
    r"(?:amadeus-.+\.zip(?:\.(?:verified|part|tmp))?|"
    r"(?:amadeus-|git(?:-lfs)?|node|ffmpeg|speech|basics|libs|curl|wget)[\w.-]*-unpack|"
    r"(?:git(?:-lfs)?|node|ffmpeg|speech|basics|libs|curl|wget)"
    r"(?:-[\w.]+)?\.(?:zip|tar(?:\.gz|\.xz)|tgz)(?:\.(?:verified|part|tmp))?)", re.I)
LEGACY_CONDA_DOWNLOAD = re.compile(
    r"(?:miniforge(?:-setup)?\.sh|(?:miniconda3|miniforge3)-(?:[\w.-]+-)?"
    r"(?:windows|linux|macosx)-(?:x86_64|aarch64|arm64)\.(?:exe|sh))(?:\.(?:part|tmp))?", re.I)
LEGACY_DEFAULTS_SCRATCH = re.compile(r"amadeus_defaults_\d+\.[ab]")
# In the user's own temp folder only names that are Amadeus's (MH 2026-12-01): never generic downloads such as
# node-*.zip or a Miniconda installer, which the user may have fetched themselves.
AMADEUS_TEMP_NAME = re.compile(r"amadeus-.+\.zip(?:\.(?:verified|part|tmp))?|amadeus-[\w.-]*-unpack", re.I)
LEGACY_VOICE_TEMP = "GPT-SoVITS-hf"
WINDOWS_TOOL_FOLDERS = {"win-lfs": "Git LFS", "win-git": "Git", "win-node": "nodejs"}
MAC_BREW_ROOTS = (Path("/opt/homebrew"), Path("/usr/local"))
MAC_CLT = Path("/Library/Developer/CommandLineTools")
MAC_CLT_PKG = "com.apple.pkg.CLTools_Executables"
# Homebrew formulae old macOS installers ran `brew install` for (FFmpeg: installer v1.0-v1.1 only).
MAC_BREW_FORMULAE = {"brew-node": "node", "brew-git-lfs": "git-lfs", "brew-ffmpeg": "ffmpeg"}
MAC_LFS_VERSION = "3.8.0"
MAC_LFS_FOLDER = f"git-lfs-{MAC_LFS_VERSION}"
UNIX_LOG_BANNER = re.compile(r"AMADEUS INSTALLER for (?:LINUX|MAC OS)\s+(v\d+(?:\.\d+){1,2}(?:-pinned)?)")
LEGACY_EMBED_VERSIONS = re.compile(r"v3\.(?:2\.\d+|3\.0)(?:-pinned)?")
# Windows used different installer versions from the app tags through v3.1.0.
WINDOWS_BACKGROUND_EMBED = {"v4.13", "v4.13.4", "v3.1.1", "v3.2.0", "v3.2.1", "v3.3.0"}
WINDOWS_CONDA_DOWNLOAD_VERSIONS = {"v4.11", "v4.12", "v4.12.1", "v4.13"}
WINDOWS_CONDA_DOWNLOAD = "Downloading Miniconda from Anaconda (about 125 MB, can take a few minutes)..."
LEGACY_EMBED_START = "Her memory's search model (about 1.2 GB) starts downloading in the background now."
LEGACY_SHELL_INIT = "(Conda was also added to your terminal's startup file - undo with 'conda init --reverse'.)"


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
    """A naive LOCAL date: every other date here (file times, logs, registrations) is local, so a stamp with a zone
    (e.g. Conda's terms records, written in UTC with a "Z") is converted, never just stripped of it."""
    try:
        # Python before 3.11 cannot read a trailing "Z" (UTC).
        value = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
        return value.astimezone().replace(tzinfo=None) if value.tzinfo else value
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
    if header and parse_date(header[2]):
        if log_path.parent in (install, project / "logs"):
            return log_path.name == "install_log.txt" or bool(re.fullmatch(r"install_log_legacy_[0-9a-f]{32}\.txt", log_path.name))
        if log_path.parent in install_history_dirs(install, project):
            return bool(DATED_INSTALL_LOG.fullmatch(log_path.name))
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
            yield from with_install_finish(events, install_finished)
            events.clear()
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
                if line == f"Installing {name} ... (can take a few minutes)":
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
    yield from with_install_finish(events, install_finished)
    if completed_embed:
        yield completed_embed


def with_install_finish(events, finished):
    for event in events:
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
        try:
            result = subprocess.run([stat_tool, "-c", "%W", str(path)], capture_output=True, text=True, check=True)
            birth = int(result.stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    return timestamp_date(birth)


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
    if target.name != sha256 and tree:
        # Xet names the shared object separately from the LFS payload SHA-256. A revision tree that exists must
        # vouch for that name; without one (huggingface_hub 1.33 writes none) the SHA-256 check below proves it.
        entry = tree.get("files", {}).get(snapshot_name.as_posix()) if tree.get("format_version") == 1 else None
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
            if copied_blobs and path.name.endswith(".incomplete") and stat.S_ISREG(info.st_mode) and not linked(info):
                continue  # A half-finished download Hugging Face left behind: never copied, never part of the model.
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
                if target.name.endswith(".incomplete"):
                    raise ValueError("the model snapshot points at a half-finished download")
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


def edit_receipt(path, before, fragment, *, after=None, remove_empty=False):
    updated = before.replace(fragment, "", 1) if after is None else after
    result = {"path": str(path), "before": digest(path), "fragment": fragment,
              "after": hashlib.sha256(updated.encode("utf-8")).hexdigest(), "remove_empty": remove_empty}
    if after is not None:
        result["replacement"] = after
    return result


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


def conda_tos_folder(base_url):
    """Folder name conda-anaconda-tos gives a channel: sha256 of its location + name, joined with no slash
    (https://repo.anaconda.com/pkgs/main -> sha256('repo.anaconda.com' + 'pkgs/main'); checked on real records)."""
    location, _, name = base_url.removeprefix("https://").partition("/")
    return hashlib.sha256((location + name).encode("utf-8")).hexdigest()


def conda_tos_record(path, tos, arrived):
    relative = path.relative_to(tos)
    if (not arrived or len(relative.parts) != 2
            or not re.fullmatch(r"[a-f0-9]{64}", path.parent.name)
            or not re.fullmatch(r"\d+(?:\.\d+)?\.json", path.name)):
        return False
    data = read_json(path, {})
    if not isinstance(data, dict):
        return False
    channel = data.get("base_url", "")
    timestamp = data.get("acceptance_timestamp")
    accepted = parse_date(timestamp) if isinstance(timestamp, str) else None
    return bool(channel in {"https://repo.anaconda.com/pkgs/main", "https://repo.anaconda.com/pkgs/r", "https://repo.anaconda.com/pkgs/msys2"}
                and conda_tos_folder(channel) == path.parent.name
                and data.get("tos_accepted") is True and accepted
                and set(data) == {"version", "text", "support", "base_url", "tos_accepted", "acceptance_timestamp"}
                and not owned_before_arrival(accepted, arrived))


CONDA_ENV_NAMES = ('amadeus-cm', 'amadeus', 'gptsovits')


def recorded_env_suffix(runtime):
    suffix_file = runtime.parent / "Amadeus-Project" / ".runtime" / "env_suffix.txt"
    ordinary(suffix_file)
    suffix = suffix_file.read_text(encoding="utf-8-sig").strip() if suffix_file.is_file() else ""
    if suffix and not re.fullmatch(r"-[A-Za-z0-9_-]+", suffix):
        raise ValueError("the recorded Amadeus environment suffix is invalid")
    return suffix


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


def install_history_dirs(install, project):
    return (project / "logs/install-history", install / "downloads/.install-history")


def install_logs(install, project, *, archived_only=False):
    for directory, pattern in ((install, "install_log*.txt"), (project / "logs", "install_log*.txt"),
                               (install, "install_*legacy.*")):
        ordinary(directory)
        for log in directory.glob(pattern):
            ordinary(log)
            if log.is_file():
                if not archived_only or "legacy" in log.name:
                    yield log
    if not archived_only:
        for directory in install_history_dirs(install, project):
            ordinary(directory)
            for log in directory.glob("install_log_*.txt"):
                if DATED_INSTALL_LOG.fullmatch(log.name):
                    ordinary(log)
                    if log.is_file():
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
    try:
        for log in install_logs(install, project):
            try:
                # These archives preserve the old Unix log's modification time.
                preserved = re.fullmatch(r"install_(linux|macos)_legacy\.mtime\.[A-Za-z0-9]{6}", log.name)
                log_end = timestamp_date(log.stat().st_mtime) if preserved else None
                yield from legacy_events(read_install_log(log), install, log, home, log_end=log_end)
            except (OSError, ValueError):
                continue
    except (OSError, ValueError):
        return


RUNTIME_PATH_RECORDS = ("app_python.txt", "cm_python.txt", "voice_python.txt", "conda_exe.txt",
                        "tools_dir.txt", "hf_home.txt", "cm_venv.txt")


def console_encoding():
    """Windows saves .runtime/app_python.txt in the console code page (start_windows.bat reads it with set /p)."""
    page = 0
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Nls\CodePage") as key:
            page = int(winreg.QueryValueEx(key, "OEMCP")[0])
    except (ImportError, OSError, ValueError):
        pass
    if page <= 0:
        try:
            import ctypes
            page = ctypes.windll.kernel32.GetOEMCP()
        except (ImportError, AttributeError, OSError):
            return "utf-8"
    return "utf-8" if page == 65001 else f"cp{page}"


def runtime_record_path(record):
    """Read one .runtime/*.txt path record; app_python.txt may be in the console code page (or UTF-8 from older
    repairs): prefer the reading that names an existing path."""
    data = record.read_bytes()
    if not WINDOWS or record.name != "app_python.txt":
        return Path(data.decode("utf-8-sig").strip())
    readings = []
    for encoding in dict.fromkeys((console_encoding(), "utf-8")):
        try:
            readings.append(Path(data.decode(encoding).lstrip("﻿").strip()))
        except (LookupError, UnicodeDecodeError):
            continue
    if not readings:
        raise ValueError(f"unreadable runtime record: {record}")
    return next((path for path in readings if path.exists()), readings[0])


def known_checkout(path):
    for ancestor in (path, *path.parents):
        if ancestor.name == "Amadeus-Project":
            project = ancestor
        elif ancestor.name in {"runtime", "GPT-SoVITS"}:
            project = ancestor.parent / "Amadeus-Project"
        else:
            continue
        ordinary(project / ".git")
        ordinary(project / "backend" / "main.py")
        if (project / ".git").is_dir() and (project / "backend" / "main.py").is_file():
            return project.parent
    return None


def environment_registry(home):
    registry = home / ".conda" / "environments.txt"
    ordinary(registry)
    if registry.is_file():
        return [Path(line.strip()) for line in registry.read_text(encoding="utf-8-sig").splitlines()
                if line.strip()]
    return []


def arrival_paths(install, home, conda_roots):
    runtime = install / "Amadeus-Project" / ".runtime"
    for name in RUNTIME_PATH_RECORDS:
        record = runtime / name
        try:
            ordinary(record)
            if record.is_file():
                yield runtime_record_path(record)
        except (OSError, ValueError):
            continue
    try:
        yield from environment_registry(home)
    except (OSError, ValueError):
        pass
    if not WINDOWS and not MACOS:
        menu = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share") / "applications"
        try:
            ordinary(menu)
            for entry in menu.glob("amadeus*.desktop"):
                ordinary(entry)
                if entry.is_file():
                    yield from (Path(line[5:]) for line in entry.read_text(encoding="utf-8-sig").splitlines()
                                if line.startswith("Path="))
        except (OSError, ValueError):
            pass
    try:
        yield from read_links(install / "runtime", install)
    except (OSError, ValueError):
        pass
    for folder in (home / ".amadeus-tools", home / ".conda/envs", *(root / "envs" for root in conda_roots)):
        try:
            ordinary(folder)
            if folder.is_dir():
                yield from (entry for entry in folder.iterdir() if linked(entry.lstat()))
        except (OSError, ValueError):
            continue


def amadeus_installs(install, home, conda_roots):
    installs = {install}
    for path in arrival_paths(install, home, conda_roots):
        if not path.is_absolute() or ".." in path.parts:
            continue
        try:
            # A registered env can live below a junction rather than be a link itself.
            for candidate in (path, path.resolve(strict=True)) if path.exists() else (path,):
                if root := known_checkout(candidate):
                    installs.add(root)
        except (OSError, RuntimeError, ValueError):
            continue
    return installs


def clone_time(git_dir):
    log = git_dir / "logs" / "HEAD"
    ordinary(log)
    if log.is_file():
        with log.open(encoding="utf-8", errors="replace") as handle:
            first_line = handle.readline()
        match = re.search(r" (\d+) [+-]\d{4}\tclone:", first_line)
        if match:
            return timestamp_date(int(match[1]))
    return None


def timestamp_date(value):
    if type(value) in (int, float) and value > 0:
        try:
            return datetime.fromtimestamp(value)
        except (OSError, OverflowError, ValueError):
            pass
    return None


def oldest_date(*dates):
    return min((date for date in dates if date is not None), default=None)


# Amadeus-specific names every installer (v1.0 on) creates directly in the install folder; their birth times date
# Amadeus's arrival. Generic names (runtime, downloads, models) are left out: the user may have had them before.
AMADEUS_INSTALL_ENTRIES = ("Amadeus-Project", "Amadeus-Project/.git", "install_log.txt", "install_linux.log",
                           "voice_pip.log", "ffmpeg-err.log")


def first_arrival(install, home, *, installs=None):
    """Find the oldest known Amadeus installation across this user's PC."""
    if installs is None:
        roots = [path for kind, path, _ in candidates(home, None, None) if kind == "conda"]
        installs = amadeus_installs(install, home, roots)
    arrived = None
    for root in installs:
        project = root / "Amadeus-Project"
        git_dir = project / ".git"
        try:
            remembered = read_json(project / ".runtime" / "first_arrival.json", None)
            if isinstance(remembered, str):
                arrived = oldest_date(arrived, parse_date(remembered))
        except (OSError, ValueError):
            pass
        try:
            ordinary(root)
            arrived = oldest_date(arrived, clone_time(git_dir))
        except (OSError, ValueError):
            pass
        try:
            ordinary(root)
            # Never the chosen folder itself: it may have existed for years (e.g. D:\Programs) before Amadeus.
            birth = None
            for name in AMADEUS_INSTALL_ENTRIES:
                entry = root / name
                ordinary(entry)
                if (info := metadata(entry)) and not linked(info):
                    birth = oldest_date(birth, installation_time(entry))
            if birth is None:
                for path in (git_dir / "description", git_dir / "config"):
                    ordinary(path)
                    if path.is_file():
                        birth = oldest_date(birth, timestamp_date(path.stat().st_mtime))
            arrived = oldest_date(arrived, birth)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
    for date in own_outside_marks(install, home):
        arrived = oldest_date(arrived, date)
    return arrived


def own_outside_marks(install, home):
    """Dates of Amadeus-named things outside her folder that belong to THIS install: its own envs (its recorded
    env suffix only, so another copy's envs never move the date) and, for the default suffix, the old tools folder.
    They still date Amadeus's arrival after the folder was copied by hand or deleted and installed again."""
    try:
        suffix = recorded_env_suffix(install / "runtime").lower()
    except (OSError, ValueError):
        return
    # Not GPTSoVits: GPT-SoVITS's own setup guide names its env that way, so a user may have one of their own.
    names = {name + suffix for name in CONDA_ENV_NAMES if name.startswith("amadeus")}
    roots = [path for kind, path, _ in candidates(home, None, None) if kind == "conda"]
    try:
        envs = list(legacy_named_envs(install, home, roots, names))
    except (OSError, ValueError):
        envs = []
    for env in envs:
        try:
            if not linked(env.lstat()):
                yield conda_install_date(env)
        except (OSError, ValueError):
            continue
    if suffix:
        return
    tools = home / ".amadeus-tools"
    try:
        ordinary(tools)
        parts = [part for part in tools.iterdir() if legacy_tool_name(part.name)] if tools.is_dir() else []
    except (OSError, ValueError):
        return
    for part in parts:
        try:
            ordinary(part, leaf_link=True)
            if not linked(part.lstat()):
                yield made_on_this_pc(part)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue


def has_old_amadeus_items(install, home):
    """A fresh install cleans what an earlier Amadeus left: its log in this folder, or Amadeus-named leftovers of
    this copy's own (its env suffix) when no other Amadeus copy is found (a deleted copy, installed again)."""
    if has_legacy_install_log(install):
        return True
    roots = [path for kind, path, _ in candidates(home, None, None) if kind == "conda"]
    default = home / "Amadeus"
    if amadeus_installs(install, home, roots) != {install} or (
            default != install and (default / "Amadeus-Project" / ".git").exists()):
        return False
    return any(date is not None for date in own_outside_marks(install, home))


def remember_first_arrival(install, home):
    arrived = first_arrival(install, home)
    if arrived:
        # With its UTC offset: a later time zone change (travel, a VM) must not shift it against file dates.
        save_json(install / "Amadeus-Project" / ".runtime" / "first_arrival.json", arrived.astimezone().isoformat())


def bounded_by_change_time(birth, changed):
    """Unpacking an archive (tar, unzip, Homebrew bottles) sets modification times back to the archive's date, and
    on macOS that moves the birth time back with it. A change time is always set by this PC, so the date is never
    taken older than it: without a birth time it is the change time, on macOS the later of the two."""
    if birth is None or (MACOS and changed is not None and changed > birth):
        return changed
    return birth


def folder_install_date(path):
    if not path.is_dir():
        return None
    birth = installation_time(path)
    if WINDOWS or (birth is not None and not MACOS):
        return birth
    return bounded_by_change_time(birth, oldest_date(timestamp_date(path.stat().st_ctime), *(
        timestamp_date(info.st_ctime) for _, info in tree_files(path, allow_links=True, include_dirs=True)
        if not linked(info))))


def file_install_date(path):
    birth = installation_time(path)
    if WINDOWS or (birth is not None and not MACOS):
        return birth
    return bounded_by_change_time(birth, timestamp_date(path.stat().st_ctime))


def made_on_this_pc(path):
    return folder_install_date(path) if path.is_dir() else file_install_date(path)


def windows_install_date(registration):
    if registration and re.fullmatch(r"\d{8}", registration.date):
        try:
            # A day-only record proves precedence only after the whole day has passed.
            return datetime.strptime(registration.date, "%Y%m%d").replace(hour=23, minute=59, second=59,
                                                                          microsecond=999999)
        except ValueError:
            pass
    return None


def conda_install_date(path):
    """Date of the first real conda transaction in this prefix.

    Installers built with `constructor` (Miniconda, Miniforge) ship a history whose first entry is the date the
    download was BUILT, often weeks before anyone installed it. That entry, and any entry older than the folder
    itself, says nothing about when this copy arrived on the PC."""
    history = path / "conda-meta" / "history"
    ordinary(history)
    if not history.is_file():
        return None
    try:
        born = installation_time(path)
    except (OSError, ValueError, subprocess.SubprocessError):
        born = None
    transactions = []
    with history.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = re.fullmatch(r"==> (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) <==\s*", line)
            if match:
                transactions.append([parse_date(match[1]), ""])
            elif transactions and not transactions[-1][1] and line.startswith("# cmd:"):
                transactions[-1][1] = line
    for date, command in transactions:
        if date is None or re.search(r"\bconstructor\b", command):
            continue
        if born is not None and date < born - timedelta(minutes=1):
            continue
        return date
    return None


def brew_install_date(path):
    dates = []
    for keg in path.iterdir():
        try:
            ordinary(keg)
            if keg.is_dir():
                receipt = read_json(keg / "INSTALL_RECEIPT.json", {})
                if isinstance(receipt, dict):
                    dates.append(timestamp_date(receipt.get("time")))
        except (OSError, ValueError):
            continue
    return oldest_date(*dates)


def clt_install_date():
    try:
        receipt = plistlib.loads(mac_tool_output("/usr/sbin/pkgutil", "--pkg-info-plist", MAC_CLT_PKG))
        if isinstance(receipt, dict):
            return timestamp_date(receipt.get("install-time"))
    except (OSError, ValueError, plistlib.InvalidFileException, subprocess.SubprocessError):
        pass
    return None


def item_install_date(kind, path, registration):
    registered = windows_install_date(registration)
    if not path.is_dir():
        return registered
    dated = None
    try:
        if kind == "conda":
            dated = conda_install_date(path)
        elif kind in MAC_BREW_FORMULAE:
            dated = brew_install_date(path)
        elif kind == "clt":
            dated = clt_install_date()
    except (OSError, ValueError):
        pass
    try:
        birth = installation_time(path)
    except (OSError, ValueError, subprocess.SubprocessError):
        birth = None
    known = oldest_date(registered, dated, birth)
    # A conda with no dated transaction on a file system without birth times still gets its change-time date.
    if known is not None or kind in {"clt", *MAC_BREW_FORMULAE}:
        return known
    return folder_install_date(path)


def owned_before_arrival(installed, arrived):
    return bool(installed and arrived and installed < arrived - timedelta(hours=AMADEUS_ARRIVAL_WINDOW_HOURS))


# MH 2026-12-01: an item counts as Amadeus's only if an Amadeus installer that installs it was on the PC when it
# appeared. Last moment a released installer could put each item there (installers always run the newest script
# from the project; dates from its history). Items not listed are still installed by v3.3.0. A later run of an old
# installer that its own log shows installing the item moves the date later.
LAST_INSTALLED_BY_AMADEUS = {
    "win-git": "2026-11-07T20:24:20+08:00",     # v3.0 replaced winget Git, Node.js and Git LFS
    "win-node": "2026-11-07T20:24:20+08:00",
    "win-lfs": "2026-11-07T20:24:20+08:00",
    "brew-ffmpeg": "2026-10-09T20:53:03+08:00",  # macOS installer v1.2 stopped `brew install ffmpeg`
}


def last_amadeus_install(kind, events=()):
    stamp = LAST_INSTALLED_BY_AMADEUS.get(kind)
    if stamp is None:
        return None
    end = datetime.fromisoformat(stamp).astimezone().replace(tzinfo=None)
    return max([end, *(event.time for event in events if event.kind == kind and event.time)])


def installed_after_amadeus_stopped(kind, installed, events=()):
    end = last_amadeus_install(kind, events)
    return bool(end and installed and installed > end + timedelta(hours=AMADEUS_ARRIVAL_WINDOW_HOURS))


def after_amadeus_reason(kind, installed, events=()):
    return (f"you installed it on {installed:%Y-%m-%d %H:%M:%S}, after Amadeus stopped installing it "
            f"({last_amadeus_install(kind, events):%Y-%m-%d})")


def windows_tool_locations():
    for kind, folder in WINDOWS_TOOL_FOLDERS.items():
        for name in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            if parent := os.environ.get(name):
                yield kind, Path(parent) / folder, "machine"
        if (local := os.environ.get("LOCALAPPDATA")):
            yield kind, Path(local) / "Programs" / folder, "user"


def candidates(home, user_packages, machine_packages):
    conda = [(home / "miniconda3", "user"), (home / ".amadeus-tools" / "miniconda3", "user")]
    if WINDOWS and os.environ.get("ProgramData"):
        conda.append((Path(os.environ["ProgramData"]) / "miniconda3", "machine"))
    if WINDOWS and os.environ.get("LOCALAPPDATA"):
        local = Path(os.environ["LOCALAPPDATA"])
        conda.extend(((local / "Continuum/miniconda3", "user"), (local / "miniconda3", "user")))
    if WINDOWS:
        conda.append((home / "miniforge3", "user"))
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


def shared_model_files(path):
    """The files in Hugging Face's shared blob store (hub/blobs/xx/<hash>) that an old model copy's links point at,
    each once, with their sizes. Only counted and named, never removed here."""
    hub, found = path.parent, {}
    try:
        for link, info in tree_files(path, allow_links=True):
            if not file_link(info):
                continue
            target = read_link_target(link)
            if link.parent == path / "blobs" and shared_blob_name(hub, target):
                blob = metadata(target)
                if blob and stat.S_ISREG(blob.st_mode) and not linked(blob):
                    found[target] = blob.st_size
    except (OSError, ValueError):
        return {}
    return found


def legacy_conda_roots(install, home):
    allowed = [(path, scope) for kind, path, scope in candidates(home, None, None) if kind == "conda"]
    arrived = first_arrival(install, home)
    registrations = windows_registrations()
    for root, scope in sorted(allowed):
        if root.is_relative_to(install) or install.is_relative_to(root):
            continue
        try:
            conda = root / ("Scripts/conda.exe" if WINDOWS else "bin/conda")
            ordinary(conda)
            registration = matching_registration(registrations, "conda", root, scope)
            if conda.is_file() and not owned_before_arrival(item_install_date("conda", root, registration), arrived):
                yield root
        except (OSError, ValueError, subprocess.SubprocessError):
            continue


def conda_cache_roots(home, known, extra=()):
    roots = dict(known)
    try:
        registered = environment_registry(home)
    except (OSError, ValueError):
        registered = []
    bases = {path.parent.parent if path.parent.name == "envs" else path for path in registered}
    bases.update((home / "anaconda3", *extra))
    system = [Path(os.environ[name]) for name in ("ProgramData", "ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")
              if WINDOWS and os.environ.get(name)]
    for path in bases - roots.keys():
        try:
            conda = path / ("Scripts/conda.exe" if WINDOWS else "bin/conda")
            ordinary(conda)
            if conda.is_file():
                roots[path] = "machine" if any(path.is_relative_to(parent) for parent in system) else "user"
        except (OSError, ValueError):
            continue
    return roots.items()


def legacy_conda_locations(install, home, extra=()):
    known = [(path, scope) for kind, path, scope in candidates(home, None, None) if kind == "conda"]
    record = install / "Amadeus-Project/.runtime/conda_exe.txt"
    try:
        ordinary(record)
        if record.is_file():
            extra = (*extra, Path(record.read_text(encoding="utf-8-sig").strip()).parent.parent)
    except (OSError, ValueError):
        pass
    return {path: scope for path, scope in (*conda_cache_roots(home, known, extra), (home / ".conda", "user"))
            if not path.is_relative_to(install) and not install.is_relative_to(path)
            and path.parent.name.lower() != "runtime"}


def legacy_named_envs(install, home, roots, names):
    paths = set()
    for root in roots:
        folder = root / "envs"
        try:
            ordinary(folder)
            if folder.is_dir():
                paths.update(path for path in folder.iterdir() if path.name.lower() in names)
        except (OSError, ValueError):
            continue
    try:
        paths.update(path for path in environment_registry(home) if path.name.lower() in names)
    except (OSError, ValueError):
        pass
    records = install / "Amadeus-Project/.runtime"
    for file in ("app_python.txt", "cm_python.txt", "voice_python.txt"):
        try:
            record = records / file
            ordinary(record)
            if record.is_file():
                exe = runtime_record_path(record)
                path = exe.parent if WINDOWS else exe.parent.parent
                if path.name.lower() in names:
                    paths.add(path)
        except (OSError, ValueError):
            continue
    for path in sorted(paths):
        try:
            if (path.is_relative_to(install) or install.is_relative_to(path)
                    or path.parent.name.lower() == "envs" and path.parent.parent.name.lower() == "runtime"):
                continue
            ordinary(path, leaf_link=True)
            if (info := metadata(path)) and (linked(info) or stat.S_ISDIR(info.st_mode)):
                yield path
        except (OSError, ValueError):
            continue


def legacy_tool_name(name):
    return (name.lower() in LEGACY_TOOL_NAMES or LEGACY_TOOL_DOWNLOAD.fullmatch(name)
            or name.lower().endswith("-unpack") or LEGACY_CONDA_DOWNLOAD.fullmatch(name)
            or re.fullmatch(r"git-lfs-\d+(?:\.\d+)+", name, re.I))


def migration_paths(install, home, extra=()):
    roots = legacy_conda_locations(install, home, extra)
    installs = amadeus_installs(install, home, roots)
    arrived = first_arrival(install, home, installs=installs)
    for env in legacy_named_envs(install, home, roots, conda_env_names(installs)):
        try:
            ordinary(env)
            if not owned_before_arrival(conda_install_date(env), arrived):
                yield "env", env
        except (OSError, ValueError):
            continue
    tools = home / ".amadeus-tools"
    record = install / "Amadeus-Project/.runtime/tools_dir.txt"
    dirs = {tools}
    try:
        ordinary(record)
        if record.is_file():
            previous = Path(record.read_text(encoding="utf-8-sig").strip())
            if previous.name == "tools" and previous.parent.name == "runtime" and not previous.is_relative_to(install):
                dirs.add(previous)
    except (OSError, ValueError):
        pass
    for root in sorted(dirs):
        try:
            ordinary(root)
            if not root.is_dir():
                continue
            for part in root.iterdir():
                if legacy_tool_name(part.name):
                    ordinary(part, leaf_link=True)
                    info = metadata(part)
                    if info and not linked(info):
                        date = made_on_this_pc(part)
                        if owned_before_arrival(date, arrived):
                            yield "keep-tool", part
        except (OSError, ValueError, subprocess.SubprocessError):
            continue


def matching_registration(records, kind, path, scope):
    by_path = [entry for entry in records if entry.scope == scope and registration_prefix(entry, kind) == path]
    if len(by_path) != 1:
        return None
    entry = by_path[0]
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
        # Inno Setup's default name is "Git LFS version 3.x.y".
        return key == "{286391de-f778-44ea-9375-1b21aaa04ff0}_is1" and (name == "git lfs" or
                                                                         name.startswith("git lfs version "))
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
        if entry.scope == "user" and (local := os.environ.get("LOCALAPPDATA")):
            return Path(local) / "Programs" / WINDOWS_TOOL_FOLDERS[kind]
        if entry.scope != "machine":
            return None
        # Node.js's MSI records no folder: the 64-bit one is in Program Files, a 32-bit one in Program Files (x86).
        folders = [Path(parent) / "nodejs" for parent in dict.fromkeys(
            os.environ.get(name) for name in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")) if parent]
        present = [folder for folder in folders if (folder / "node.exe").is_file()]
        return present[0] if len(present) == 1 else (folders[0] if folders else None)
    location = Path(entry.path) if entry.path else None
    if kind != "conda":
        return location
    if not entry.name or entry.name.split(maxsplit=1)[0] not in {"Miniconda3", "Miniforge3"}:
        return None
    # Constructor's NSIS uninstall entry can omit InstallLocation.
    executable = conda_uninstaller_path(entry)
    if executable:
        return executable.parent if location is None or executable.parent == location else None
    return location


def registered_uninstaller(path, entry):
    executable = conda_uninstaller_path(entry) if entry else None
    if executable and executable.parent != path:
        raise ValueError("the registered Conda uninstaller is outside its prefix")
    candidates = [executable] if executable else [path / f"Uninstall-{name}.exe" for name in ("Miniconda3", "Miniforge3")]
    for candidate in candidates:
        ordinary(candidate)
        if candidate.is_file():
            return candidate
    return None


def windows_nsis_effects(path, registration):
    import winreg

    def read(hive, location, name):
        try:
            with winreg.OpenKey(hive, location) as key:
                return str(winreg.QueryValueEx(key, name)[0])
        except FileNotFoundError:
            return ""

    command_processor = r"Software\Microsoft\Command Processor"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        if "conda" in read(hive, command_processor, "AutoRun").lower():
            raise ValueError("a cmd.exe AutoRun entry could be changed by this Conda uninstaller")
    scope_key = "HKLM" if registration and registration.scope == "machine" else "HKCU"
    effects = [f"{scope_key}\\{UNINSTALL_KEY}\\{registration.key}"] if registration else []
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


def conda_vendor_record(path, registration):
    executable = registered_uninstaller(path, registration) if WINDOWS else path / "uninstall.sh"
    if executable is not None:
        ordinary(executable)
    if executable is None or not executable.is_file():
        if WINDOWS and registration and registration.package in WINDOWS_CONDA_IDS:
            return {"method": "winget"}
        return {}
    result = {"method": "conda-uninstaller", "files": {str(executable): instance(executable)},
              "executable": str(executable)}
    if WINDOWS:
        result["hashes"] = {str(executable): digest(executable)}
        result["expected_effects"] = windows_nsis_effects(path, registration)
    return result


def embedder_proof(path, runtime_model):
    locks = path.parent / ".locks" / MODEL
    ordinary(locks)
    shared = {}
    source = resolved_model_files(path, shared=shared)
    target = resolved_model_files(runtime_model, copied_blobs=True)
    if source.keys() != target.keys():
        raise ValueError("its current revision does not match the runtime copy")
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


def hf_cache_shaped(relative):
    """A file Hugging Face itself writes in a model's cache folder (any revision, finished or not)."""
    parts = relative.parts
    revision = r"[a-f0-9]{7,64}"
    if len(parts) == 2 and parts[0] == "refs":
        return True
    if len(parts) == 2 and parts[0] == "blobs":
        # huggingface_hub 1.33 also writes <etag>.<8 hex>.incomplete temporaries.
        return bool(re.fullmatch(r"[a-f0-9]{40,64}(?:(?:\.[a-f0-9]{8})?\.incomplete)?", parts[1]))
    if len(parts) == 2 and parts[0] == "trees":
        return bool(re.fullmatch(revision + r"\.json", parts[1]))
    if len(parts) >= 3 and parts[0] in {"snapshots", ".no_exist"} and re.fullmatch(revision, parts[1]):
        return parts[0] == ".no_exist" or Path(*parts[2:]) in MODEL_FILES
    return False


def partial_embedder_proof(path, runtime_model, reason):
    """Proof for an old model copy that does not match hers file for file: only that her own copy is complete and
    that no download holds the old copy's locks. Links in it are removed, never followed."""
    resolved_model_files(runtime_model, copied_blobs=True)
    for file, info in tree_files(path, allow_links=True):
        if linked(info) and not file_link(info):
            raise ValueError(f"{reason}; it also contains a folder link")
        if not hf_cache_shaped(file.relative_to(path)):
            raise ValueError(f"{reason}; it also holds other files ({file.relative_to(path).as_posix()})")
    locks = path.parent / ".locks" / MODEL
    ordinary(locks)
    names = {item.name for item in locks.iterdir()} if locks.is_dir() else set()
    return {"locks": model_locks(locks, names) if metadata(locks) else None, "model": {}, "shared_blobs": {},
            "partial": reason}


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
        if item.is_relative_to(path) and ".." not in item.parts:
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


def windows_tool_proof(kind, path, registration, size):
    method = "winget" if registration else "tree"
    result = {"method": method, "key": instance(path) if metadata(path) else None,
              "size": size, "tree": tree_inventory(path) if metadata(path) else {}}
    if registration:
        if kind in {"win-git", "win-lfs"}:
            uninstaller = inno_tool_uninstaller(registration)
            if not uninstaller or uninstaller.parent != path:
                raise ValueError("the registered Inno uninstaller is outside the program folder")
        result["registration"] = asdict(registration)
    elif kind in {"win-git", "win-lfs"} and metadata(path):
        uninstallers = [file for file in path.glob("unins*.exe") if re.fullmatch(r"unins\d{3}\.exe", file.name, re.I)]
        if len(uninstallers) == 1:
            executable = uninstallers[0]
            ordinary(executable)
            result.update(method="inno", executable=str(executable), files={str(executable): instance(executable)})
    return result


def mac_tool_output(*command):
    environment = dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_ANALYTICS="1")
    return subprocess.run(command, capture_output=True, check=True, timeout=UNINSTALL_TIMEOUT, env=environment).stdout




def brew_executable(path):
    root = path.parent.parent
    for candidate in (root / "Homebrew/bin/brew", root / "bin/brew"):
        if candidate.is_symlink():
            continue
        ordinary(candidate)
        if candidate.is_file():
            return candidate
    raise ValueError("the associated Homebrew executable is unavailable")


def mac_tool_proof(kind, path, size):
    return {"method": "clt" if kind == "clt" else "brew", "key": instance(path),
            "size": size, "tree": tree_inventory(path)}


def conda_env_names(installs):
    suffixes = {""}
    for install in installs:
        try:
            suffixes.add(recorded_env_suffix(install / "runtime"))
        except (OSError, ValueError):
            continue
    return {name + suffix.lower() for name in CONDA_ENV_NAMES for suffix in suffixes}


def conda_contents(root, home, links, names, arrived=None):
    """Return the user's work and the Amadeus environments within this prefix."""
    envs = root / "envs"
    ordinary(envs)
    user, amadeus = set(), set()
    if envs.is_dir():
        for path in envs.iterdir():
            info = path.lstat()
            if path.name == ".conda_envs_dir_test" and stat.S_ISREG(info.st_mode) and not info.st_size:
                continue
            if path in links and same_link(path, links[path]):
                amadeus.add(path)
            elif (not linked(info) and stat.S_ISDIR(info.st_mode) and path.name.lower() in names
                  and not owned_before_arrival(conda_install_date(path), arrived)):
                amadeus.add(path)
            else:
                user.add(path)
    for file, info in tree_files(root, allow_links=True, skip=(("envs",),)):
        if not linked(info) and file.name == "history" and file.parent.name == "conda-meta" and file.parent.parent != root:
            user.add(file.parent.parent)
    for path in root.iterdir():
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode) and not linked(info) and any(metadata(path / marker) for marker in (".git", "pyproject.toml")):
            user.add(path)
    for path in environment_registry(home):
        if path != root and path.is_relative_to(root) and path not in amadeus and ".." not in path.parts:
            ordinary(path, leaf_link=True)
            if metadata(path):
                user.add(path)
    return user, amadeus


def cleanup_conda_edits(root, home, arrived, *, removing):
    edits = []
    settings = home / ".condarc"
    ordinary(settings)
    if settings.is_file():
        data = settings.read_bytes().decode("utf-8")
        info = settings.stat()
        birth = installation_time(settings)
        edited = timestamp_date(info.st_mtime)
        dates = [date for date in (birth, edited) if date is not None]
        if not owned_before_arrival(max(dates, default=None), arrived):
            matches = re.findall(r"(?m)^notify_outdated_conda: false(?:\r?\n|$)", data)
            newline = "\r\n" if "\r\n" in data else "\n"
            stock = MINIFORGE_CHANNELS.replace("\n", newline)
            channel = "channels:" + newline + "  - conda-forge" + newline
            fragment = matches[0] if len(matches) == 1 else ""
            after = data.replace(fragment, "", 1) if fragment else data
            if (not WINDOWS and root.name.lower() == "miniforge3"
                    and not owned_before_arrival(birth, arrived)):
                for generated in (stock, channel):
                    if (after.startswith(generated) or newline + generated in after) and after.count(generated) == 1:
                        tail = after.split(generated, 1)[1]
                        if not tail.startswith((" ", "\t", "-")):
                            after = after.replace(generated, "", 1)
                            break
            if data != after:
                # A .condarc left with nothing but Amadeus' settings in it is removed, also when the conda stays.
                edits.append(edit_receipt(settings, data, data, after=after, remove_empty=True))
    if removing and not WINDOWS:
        for shell in ("bash", "zsh"):
            profile = home / f".{shell}rc"
            ordinary(profile)
            if profile.is_file():
                contents = profile.read_bytes().decode("utf-8")
                block = conda_init_block(root, shell)
                matches = [fragment for fragment in (block, block.replace("\n", "\r\n"))
                           if contents.count(fragment) == 1]
                if len(matches) == 1:
                    edits.append(edit_receipt(profile, contents, matches[0]))
    return edits


def assert_vendor_tree(path):
    # Vendor commands can run their own recursive cleanup. Do not pass them any
    # junctions or external symlinks.
    for file, info in tree_files(path, allow_links=True):
        if linked(info):
            if WINDOWS:
                raise ValueError("the vendor folder contains an unexpected link")
            confined_conda_link(file, path)


def proof(kind, path, registration, runtime_model, links, size, *, conda_envs=(), edits=()):
    ordinary(path)
    if kind in WINDOWS_TOOL_IDS:
        return windows_tool_proof(kind, path, registration, size)
    if kind in MAC_BREW_FORMULAE or kind == "clt":
        return mac_tool_proof(kind, path, size)
    exists = bool(metadata(path))
    result = {"key": instance(path) if exists else None, "method": "tree", "size": size,
              "tree": tree_inventory(path) if exists else {}}
    if kind == "ffmpeg" and registration:
        result["method"] = "winget"
        if exists:
            verify_portable_targets(path, registration, result["tree"])
    elif kind == "conda":
        result["edits"] = edits
        result["conda_leftovers"] = sorted(str(env) for env in conda_envs - links.keys())
        result["links"] = {str(old): str(links[old]) for old in conda_envs & links.keys()}
        result.update(conda_vendor_record(path, registration))
        for old in result["links"]:
            result["tree"].pop(Path(old).relative_to(path).as_posix(), None)
    elif kind == "embedder":
        try:
            result.update(embedder_proof(path, runtime_model))
        except ValueError as exc:
            # An older revision or a half-finished download of the same model. The date rule already says it is
            # Amadeus's; her own copy must still be complete before it goes.
            result.update(partial_embedder_proof(path, runtime_model, str(exc)))
    if registration:
        result["registration"] = asdict(registration)
    return result


def verify_payload(path, record):
    if (instance(path) if metadata(path) else None) != record["key"]:
        raise ValueError("the installation at this location changed")
    for file, key in record.get("files", {}).items():
        mtime = record.get("file_mtimes", {}).get(file)
        checksum = record.get("hashes", {}).get(file)
        file = Path(file)
        if (not file.is_relative_to(path) or instance(file) != key
                or (mtime is not None and file.stat().st_mtime_ns != mtime)
                or (checksum is not None and digest(file) != checksum)):
            raise ValueError("the installed files changed")


def verify_portable_targets(path, registration, tree):
    index = path / f"{registration.key}.db"
    if index.parent != path or ".." in index.parts:
        raise ValueError("the WinGet registration has an invalid inventory name")
    if metadata(index):
        verify_winget_index(index, path, {Path(relative) for relative in tree})


def quarantine(path):
    return path.with_name(f".amadeus-retiring-{path.name}")


def tree_inventory(path):
    return {file.relative_to(path).as_posix(): [info.st_dev, info.st_ino] + (
        [] if stat.S_ISDIR(info.st_mode) and not linked(info) else [info.st_size, info.st_mtime_ns])
            for file, info in tree_files(path, allow_links=True, include_dirs=True)}


def remove_tree(path):
    """shutil.rmtree that also deletes read-only files (Git keeps its pack files read-only on Windows)."""
    def clear_read_only(function, name, _error):
        info = os.lstat(name)
        if linked(info) or not WINDOWS:
            raise
        os.chmod(name, stat.S_IWRITE)
        function(name)

    shutil.rmtree(path, onerror=clear_read_only)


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
        remove_tree(stage)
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
                    print(f"  Shared model blob kept ({target}): "
                          + ("its lock is held" if not acquired else f"{info.st_nlink} links to it"), file=sys.stderr)
                else:
                    current = regular_shared_blob(hub, target, mounts)
                    if (instance(target) != blob["key"] or instance(target.parent) != blob["parent"]
                            or current.st_nlink != 1 or digest(target) != blob["sha256"]):
                        raise ValueError("the shared model blob changed after verification")
                    if hub_references(hub, target):
                        blob["phase"] = "retained"
                        print(f"  Shared model blob kept ({target}): another cached model uses it", file=sys.stderr)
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
        subprocess.run(["/usr/bin/sudo", "-v"], stdin=tty, stdout=tty, stderr=tty,
                       timeout=SUDO_PROMPT_TIMEOUT, check=True)
        if path != MAC_CLT or tree_inventory(path) != record["tree"]:
            raise ValueError("the Apple tools folder changed before removal")
        checkpoint("removal-in-progress")
        result = subprocess.run(["/usr/bin/sudo", "-n", "/bin/rm", "-rf", "--", str(path)],
                                stdin=tty, stdout=tty, stderr=tty, timeout=UNINSTALL_TIMEOUT)
    record["vendor_status"] = result.returncode
    checkpoint("vendor-exited")
    result.check_returncode()


def vendor_removal(kind, path, scope, record, runtime, checkpoint):
    commands = []
    saved = Registration(**record["registration"]) if "registration" in record else None
    if saved and matching_registration(windows_registrations(), kind, path, scope) != saved:
        raise ValueError("the uninstall registration changed")
    verify_payload(path, record)
    if record["method"] == "winget":
        if metadata(path) and tree_inventory(path) != record["tree"]:
            raise ValueError("the WinGet folder changed before uninstall")
        if kind == "ffmpeg" and metadata(path):
            verify_portable_targets(path, saved, record["tree"])
        winget = winget_command()
        commands = [[winget, *winget_uninstall_args(kind, scope, saved)]] if winget else []
        # The tool's own uninstaller: without WinGet, or when WinGet fails (offline, catalog id changed).
        if kind in {"win-git", "win-lfs"}:
            executable = inno_tool_uninstaller(saved)
            ordinary(executable)
            commands.append([str(executable), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        elif kind == "win-node" and os.environ.get("SystemRoot"):
            commands.append([str(Path(os.environ["SystemRoot"]) / "System32/msiexec.exe"),
                             "/x", saved.key, "/qn", "/norestart"])
        if not commands:
            raise ValueError("WinGet is unavailable")
        command = commands[0]
        if metadata(path):
            assert_vendor_tree(path)
    elif record["method"] == "inno":
        executable = Path(record["executable"])
        if executable.parent != path or tree_inventory(path) != record["tree"]:
            raise ValueError("the Inno uninstaller or its folder changed")
        assert_vendor_tree(path)
        command = [str(executable), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    elif record["method"] == "brew":
        brew = str(brew_executable(path))
        formula = MAC_BREW_FORMULAE[kind]
        if mac_tool_output(brew, "uses", "--installed", formula).strip():
            raise ValueError("other installed Homebrew formulae depend on this formula")
        if tree_inventory(path) != record["tree"]:
            raise ValueError("the Homebrew formula changed before uninstall")
        command = [brew, "uninstall", "--force", formula]
    elif record["method"] == "clt":
        remove_apple_tools(path, record, checkpoint)
        return
    else:
        if WINDOWS:
            if windows_nsis_effects(path, saved) != record.get("expected_effects"):
                raise ValueError("the Conda uninstaller's registry or shell scope changed")
            executable = registered_uninstaller(path, saved)
            if executable is None or str(executable) != record.get("executable", str(executable)):
                raise ValueError("the Conda uninstaller changed")
            assert_vendor_tree(path)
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
        assert_vendor_tree(path)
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
    fallbacks = [attempt for attempt in commands[1:] if Path(attempt[0]).is_file()] if record["method"] == "winget" else []
    for attempt in (command, *fallbacks):
        try:
            subprocess.run(attempt, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env=environment, cwd=path.parent, timeout=UNINSTALL_TIMEOUT, check=True)
            break
        except subprocess.CalledProcessError as exc:
            if attempt is not (fallbacks or [command])[-1]:
                continue    # WinGet failed: the tool's own uninstaller runs next, in the same update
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
    if "registration" in record:
        saved = Registration(**record["registration"])
        if remaining_registrations(kind, path, scope, saved):
            return False
    if record["method"] == "tree":
        if record.get("locks"):
            lock = path.parent / ".locks" / MODEL
            ordinary(lock)
            if metadata(lock):
                return False
        return all(blob["phase"] in {"retained", "removed", "absent"}
                   for blob in record.get("shared_blobs", {}).values())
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


def tree_without_recorded_links(path, record):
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
            time.sleep(VENDOR_POLL_SECONDS)
    if removal_finished(kind, path, scope, record):
        return
    if "registration" in record and remaining_registrations(kind, path, scope, Registration(**record["registration"])):
        raise ValueError("the vendor uninstaller left a Windows uninstall entry")
    if kind in WINDOWS_TOOL_IDS:
        if metadata(path) and instance(path) == record["key"] and not any(path.iterdir()):
            path.rmdir()
            return
        raise ValueError("the vendor uninstaller left files at the original location")
    actual = record.get("tree", {})
    if metadata(path):
        if instance(path) != record["key"]:
            raise ValueError("the vendor folder was replaced")
        actual = tree_without_recorded_links(path, record)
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
        after = before.replace(fragment, edit.get("replacement", "").encode("utf-8"), 1)
        if fragment not in before or hashlib.sha256(after).hexdigest() != edit["after"]:
            raise ValueError(f"the verified Conda setting could not be located: {path}")
        if not after.strip() and edit.get("remove_empty") and path.name == ".condarc":
            path.unlink()
            continue
        replace_config(path, before, after)


def prune_conda_env_registry(root, record, home, *, keep_base=False):
    """Drop Conda's registry lines for environments that went away with the removed prefix."""
    removed = {Path(name) for name in record.get("conda_leftovers", ())}
    if any(env.parent != root / "envs" or ".." in env.parts for env in removed):
        raise ValueError("the cleanup receipt names an unexpected Conda environment")
    registry = home / ".conda" / "environments.txt"
    ordinary(registry)
    if not registry.is_file() or (not keep_base and metadata(root)):
        return None
    old_tools = home / ".amadeus-tools"

    def gone(entry):
        # Only lines for folders that no longer exist and that lived in the removed prefix (or the retired
        # ~/.amadeus-tools): a line for any other environment, existing or not, is the user's.
        if not entry.is_absolute() or ".." in entry.parts or metadata(entry):
            return False
        if keep_base:
            return entry in removed
        return entry == root or entry.is_relative_to(root) or (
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


def empty_folder(item):
    """A real folder (no link) with no files anywhere inside, e.g. ~/.conda/pkgs after its cache was cleared."""
    info = item.lstat()
    if linked(info) or not stat.S_ISDIR(info.st_mode):
        return False
    return not any(True for _ in tree_files(item, include_dirs=False))


CONDA_USAGE_TOKENS = ("aau_token", "aau_token_host")


def retire_conda_bookkeeping(folder, arrived):
    """Conda's anonymous-usage tokens and terms-of-service acceptance records in ~/.conda, written by the Conda
    old installers (and her own Miniconda's installer runs) put on the PC. Kept only when their own date shows the
    user had them before Amadeus first arrived."""
    def predates(path):
        try:
            return owned_before_arrival(oldest_date(installation_time(path), timestamp_date(path.stat().st_mtime)),
                                        arrived)
        except (OSError, ValueError, subprocess.SubprocessError):
            return True
    for name in CONDA_USAGE_TOKENS:
        token = folder / name
        ordinary(token)
        info = metadata(token)
        if info and stat.S_ISREG(info.st_mode) and info.st_size < 4096 and not predates(token):
            token.unlink()
    tos = folder / "tos"
    ordinary(tos)
    info = metadata(tos)
    if not info or linked(info) or not stat.S_ISDIR(info.st_mode):
        return
    for record in tos.glob("*/*.json"):
        ordinary(record)
        if record.is_file() and conda_tos_record(record, tos, arrived):   # same rule as retire_conda_settings
            record.unlink()
    for directory in sorted((path for path in tos.rglob("*") if path.is_dir()), key=lambda path: len(path.parts),
                            reverse=True):
        if not any(directory.iterdir()):
            directory.rmdir()
    if not any(tos.iterdir()):
        tos.rmdir()


def tidy_conda_env_registry(home, install=None, arrived=None):
    """Drop ~/.conda/environments.txt lines for her own install (its Miniconda installer registers its base; her
    envs are always used by path), blank lines, and lines for folders that no longer exist inside the places old
    installers put Conda (a line for any other folder may be the user's, e.g. on a drive that is not plugged in).
    Also retires Conda's usage tokens and terms records (retire_conda_bookkeeping). Remove the file and the folder
    when nothing else is left in them."""
    registry = home / ".conda" / "environments.txt"
    local = Path(os.environ["LOCALAPPDATA"]) if WINDOWS and os.environ.get("LOCALAPPDATA") else None
    program_data = Path(os.environ["ProgramData"]) if WINDOWS and os.environ.get("ProgramData") else None
    legacy = [home / "miniconda3", home / "miniforge3", home / ".amadeus-tools",
              *([local / "Continuum" / "miniconda3"] if local else []),
              *([program_data / "miniconda3"] if program_data else [])]
    try:
        ordinary(registry.parent)
        ordinary(registry)
        if registry.parent.is_dir() and not linked(registry.parent.lstat()):
            if arrived is None and install is not None:
                arrived = first_arrival(install, home)
            retire_conda_bookkeeping(registry.parent, arrived)
        if not registry.is_file():
            folder = registry.parent
            if folder.is_dir() and not linked(folder.lstat()) and all(empty_folder(item) for item in folder.iterdir()):
                for item in folder.iterdir():
                    remove_tree(item)
                folder.rmdir()
                show_result("settings", folder, 0.0, removed=True)
            return
        before = registry.read_bytes()
        bom = b"\xef\xbb\xbf" if before.startswith(b"\xef\xbb\xbf") else b""
        kept = []
        for line in before[len(bom):].splitlines(keepends=True):
            text = line.decode("utf-8", errors="replace").strip()
            if not text:        # Path("") would read as "."
                continue
            entry = Path(text)
            if install is not None and entry.is_absolute() and entry.is_relative_to(install):
                continue        # her own Conda and envs: always used by path, never through this list
            if (not entry.is_absolute() or ".." in entry.parts or metadata(entry)
                    or not any(entry.is_relative_to(root) and not metadata(root) for root in legacy)):
                kept.append(line)
        folder = registry.parent
        others = [item for item in folder.iterdir() if item.name != "environments.txt"]


        if not b"".join(kept).strip() and all(empty_folder(item) for item in others):
            if registry.read_bytes() != before:
                raise ValueError(f"the config file changed during cleanup: {registry}")
            for item in others:
                remove_tree(item)
            registry.unlink()
            folder.rmdir()
            show_result("settings", folder, 0.0, removed=True)
        elif len(kept) != len(before[len(bom):].splitlines(keepends=True)):
            replace_config(registry, before, bom + b"".join(kept))
    except (OSError, ValueError) as exc:
        show_result("settings", registry, None, reason=str(exc), incomplete=True)


HF_SHELL = {".locks", "blobs", "refs", "CACHEDIR.TAG", "version.txt"}
# huggingface_hub's own small caches next to hub/ (no model, no settings): the AI agent registry it re-fetches daily.
HF_HOME_CACHES = {".agent_harnesses.json"}


def kept_hf_cache(hub, why):
    """Why the default Hugging Face cache was left in place: for the install log only (stderr)."""
    print(f"  Hugging Face cache kept ({hub}): {why}", file=sys.stderr)


def hf_store_bookkeeping(hub, file, info):
    """huggingface_hub's shared blob store (hub/blobs) keeps a small layout marker and a `<hash>.refs` list per
    payload. With the payload gone they hold no model data (Sandbox v3.4.0 q2: the marker kept the shell)."""
    store = hub / "blobs"
    if file.parent == store:
        return (info.st_size <= 64 and (file.name == ".huggingface-shared-blobs"
                or re.fullmatch(r"\.huggingface-shared-blobs\.[0-9a-f]{8}\.tmp", file.name) is not None))
    match = re.fullmatch(r"([0-9a-f]{64})\.refs", file.name)
    return (match is not None and file.parent.parent == store and file.parent.name == match[1][:2]
            and not metadata(file.with_name(match[1])))


def tidy_empty_hf_cache(home):
    """Remove the default Hugging Face cache when only its empty shell is left (no model of anyone's in it),
    then ~/.cache/huggingface and ~/.cache if they became empty."""
    hub = home / ".cache" / "huggingface" / "hub"
    try:
        ordinary(hub)
        if not hub.is_dir():
            return tidy_hf_home_caches(hub.parent)
        entries = list(hub.iterdir())
        others = sorted(entry.name for entry in entries if entry.name not in HF_SHELL)
        if others:
            return kept_hf_cache(hub, "it still holds " + ", ".join(others[:3]))
        for entry in entries:
            ordinary(entry, leaf_link=True)
            if linked(entry.lstat()):
                return kept_hf_cache(hub, f"{entry.name} is a link")
            if entry.is_dir():
                full = [(file, info) for file, info in tree_files(entry, allow_links=False)
                        if not stat.S_ISDIR(info.st_mode) and info.st_size and not hf_store_bookkeeping(hub, file, info)]
                if full:
                    file, info = full[0]
                    return kept_hf_cache(hub, f"{file.relative_to(hub)} holds {info.st_size} bytes "
                                              f"({len(full)} such file(s), {info.st_nlink} link(s) to it)")
        remove_tree(hub)
        show_result("temp", hub, 0.0, removed=True)
        tidy_hf_home_caches(hub.parent)
    except (OSError, ValueError) as exc:
        show_result("settings", hub, None, reason=str(exc), incomplete=True)


def tidy_hf_home_caches(root):
    """With no hub/ left, ~/.cache/huggingface goes when it holds only huggingface_hub's own small caches (Sandbox
    v3.4.0 q4: .agent_harnesses.json), then ~/.cache if it became empty. Anything else in it (a token, xet, another
    tool's folder) keeps it."""
    ordinary(root)
    if not root.is_dir() or linked(root.lstat()):
        return
    entries = list(root.iterdir())
    for entry in entries:
        ordinary(entry, leaf_link=True)
        info = entry.lstat()
        if entry.name not in HF_HOME_CACHES or not stat.S_ISREG(info.st_mode):
            if entry.name != "hub":
                kept_hf_cache(root, f"it still holds {entry.name}")
            return
    for entry in entries:
        entry.unlink()
    root.rmdir()
    if root.parent.is_dir() and not any(root.parent.iterdir()):
        root.parent.rmdir()


def winget_uninstall_args(kind, scope, registration):
    package = registration.package if kind == "conda" else WINDOWS_TOOL_IDS.get(kind, FFMPEG_ID)
    command = ["uninstall", "--id", package, "--exact", "--scope", scope]
    if kind == "ffmpeg" and registration.version:
        command += ["--version", registration.version]
    command += ["--source", "winget", "--silent", "--disable-interactivity", "--accept-source-agreements"]
    if kind == "ffmpeg":
        command.append("--preserve")
    return command


def manual(kind, path, registration, scope, record):
    if kind in WINDOWS_TOOL_IDS or (kind == "ffmpeg" and registration):
        if registration:
            return " ".join(["winget", *winget_uninstall_args(kind, scope, registration)])
        if record and record.get("method") == "inno":
            return f'"{record["executable"]}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART'
    if kind in MAC_BREW_FORMULAE:
        return f"brew uninstall --force {MAC_BREW_FORMULAE[kind]}"
    if kind == "clt":
        return f"sudo /bin/rm -rf -- {shlex.quote(str(path))}"
    if kind == "conda-cache":
        command = "conda clean --packages --tarballs --index-cache"
        if WINDOWS:
            escaped = str(path).replace("'", "''")
            return f"$env:CONDA_PKGS_DIRS = '{escaped}'; {command}"
        return f"CONDA_PKGS_DIRS={shlex.quote(str(path))} {command}"
    if kind == "conda" and record and record.get("executable"):
        executable = record["executable"]
        if WINDOWS:
            return f'"{executable}" /S /RemoveCaches=0 /RemoveUserData=0 /RemoveConfigFiles=none'
        return f"/bin/bash {shlex.quote(executable)}"
    if kind == "conda" and registration and registration.package in WINDOWS_CONDA_IDS:
        return " ".join(["winget", *winget_uninstall_args(kind, scope, registration)])
    if WINDOWS:
        escaped = str(path).replace("'", "''")
        if kind == "conda-env" and record and record.get("is_link"):
            return f"[IO.Directory]::Delete('{escaped}')"
        return f"Remove-Item -LiteralPath '{escaped}' -Recurse -Force"
    return f"rm -rf -- {shlex.quote(str(path))}"


def reinstall(kind):
    if kind in WINDOWS_TOOL_IDS or kind == "ffmpeg" and WINDOWS:
        return f"winget install --id {WINDOWS_TOOL_IDS.get(kind, FFMPEG_ID)} --exact"
    if kind in MAC_BREW_FORMULAE:
        return f"brew install {MAC_BREW_FORMULAE[kind]}"
    return {
        "clt": "xcode-select --install",
        "conda": "download the Miniconda or Miniforge installer",
        "conda-env": "recreate the environment with Conda",
        "embedder": "download Qwen/Qwen3-Embedding-0.6B from Hugging Face",
        "tools": "update any other Amadeus copy that used these links",
        "pip-cache": "pip rebuilds this cache when downloading packages",
        "npm-cache": "npm rebuilds this cache when downloading packages",
        "conda-cache": "Conda rebuilds this cache when downloading packages",
        "hf-xet-cache": "Hugging Face rebuilds this cache when downloading models",
        "voice-temp": "download lj1995/GPT-SoVITS from Hugging Face",
        "temp": "rerun the original installer",
        "tool-part": "update Amadeus or reinstall the tool from its publisher",
        "settings": "restore the setting in Git LFS or Conda",
    }.get(kind, "reinstall it from its publisher")


CACHE_KINDS = {"pip-cache", "npm-cache", "conda-cache", "hf-xet-cache"}
# Kinds of old Amadeus items this run removed or still has to remove; the shared caches are cleared once, on the
# first update that finds any (MH 2026-12-01).
OLD_ITEMS_FOUND = []
SHARED_CACHES_DONE = "shared_caches_cleared.txt"


def show_result(kind, path, size, *, removed=False, reason="", registration=None, scope="user",
                incomplete=False, remaining=(), waiting=False, record=None, shared=()):
    amount = f"{size:.2f} GB" if size is not None else "size unavailable"
    if (removed or incomplete) and kind not in CACHE_KINDS:
        OLD_ITEMS_FOUND.append(kind)
    if removed:
        print(f"  Removed: {LABELS[kind]} ({amount}, {path}) - to get it back: {reinstall(kind)}")
    elif incomplete:
        print(f"  Left to remove: {LABELS[kind]} ({amount}, {path}) - {reason}")
        if remaining:
            print(f"    Still present: {', '.join(remaining)}")
        if waiting:
            print("    Amadeus is waiting for the uninstaller to stop.")
        else:
            prompt = "Run as administrator" if WINDOWS and scope == "machine" else "Run"
            print(f"    {prompt}: {manual(kind, path, registration, scope, record)}")
        if shared:
            print("    That removes only its links. The model data itself stays in Hugging Face's shared store, "
                  "because other models may use it: " + ", ".join(str(file) for file in shared))
    else:
        print(f"  Kept: {LABELS[kind]} ({path}) - {reason}")


def show_parts_left(root, parts, reason):
    """A Conda the user keeps could not give up Amadeus's environments: no delete command for the Conda itself."""
    OLD_ITEMS_FOUND.append("conda-env")
    print(f"  Left to remove: Amadeus Conda environments inside your Conda ({root}) - {reason}")
    if parts:
        print(f"    Still present: {', '.join(str(part) for part in sorted(parts))}")
    print("    Your own Conda and environments stay. Run the update again to finish.")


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


def process_removal(kind, path, scope, record, links, runtime, checkpoint):
    if kind == "conda" and metadata(path) and not metadata(quarantine(path)):
        if tree_without_recorded_links(path, record) != record["tree"]:
            raise ValueError("the Conda contents changed before removal")
        remove_conda_links(path, record, links)
    if record["method"] == "tree":
        limited_tree_removal(path, record)
        if kind == "embedder":
            retire_shared_model_blobs(path.parent, record, checkpoint)
    else:
        vendor_removal(kind, path, scope, record, runtime, checkpoint)


def is_vendor(record):
    return record["method"] in ("winget", "inno", "conda-uninstaller", "brew", "clt")


def vendor_retry_is_intact(kind, path, scope, record):
    if not record.get("vendor_status") or not metadata(path):
        return False
    try:
        verify_payload(path, record)
        if tree_without_recorded_links(path, record) != record.get("tree"):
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
        if path.is_file() and path.name in {"Uninstall-Miniconda3.exe", "Uninstall-Miniforge3.exe", "complete.txt", "complete.txt.new"}:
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


def mac_lfs_extraction_inventory(path):
    files, size = {}, 0
    for child, info in tree_files(path, include_dirs=True):
        folder = stat.S_ISDIR(info.st_mode)
        files[child.relative_to(path).as_posix()] = None if folder else digest(child)
        if not folder:
            size += info.st_size
    return files, size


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
    record = pending[str(root)]
    try:
        ordinary(root)
        if root in linux_mounts() or (os.name != "nt" and root.is_mount()):
            raise ValueError("the old tools folder is a mount")
        if metadata(root):
            actual = set(root.iterdir())
            bin_dir = root / "bin"
            lfs_extraction = root / MAC_LFS_FOLDER
            has_lfs_extraction = MACOS and not WINDOWS and lfs_extraction in actual
            if has_lfs_extraction:
                actual.remove(lfs_extraction)
            if not WINDOWS:
                actual.discard(bin_dir)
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


def check_conda_replacements(envs, links, runtime):
    suffix = recorded_env_suffix(runtime)
    executable = "python.exe" if WINDOWS else "bin/python"
    for env in envs:
        if env in links and same_link(env, links[env]):
            continue
        name = next((name for name in CONDA_ENV_NAMES if env.name.lower() == name or
                     env.name.lower().startswith(name + "-")), None)
        folder = runtime / "envs"
        ordinary(folder)
        candidates = [candidate / executable for candidate in folder.iterdir()
                      if name and candidate.name.lower() == name + suffix.lower()]
        for candidate in candidates:
            ordinary(candidate, leaf_link=not WINDOWS)
            if candidate.is_symlink():
                confined_conda_link(candidate, candidate.parent.parent)
            if candidate.is_file():
                break
        else:
            raise ValueError(f"the checked runtime replacement for {env.name} is missing")


def remove_tree_item(path, journal, pending):
    record = pending.get(str(path))
    if record is None:
        record = {"method": "tree", "key": instance(path), "tree": tree_inventory(path), "size": size_of(path)}
        pending[str(path)] = record
        save_json(journal, pending)
    limited_tree_removal(path, record)
    pending.pop(str(path))
    save_json(journal, pending)
    return record["size"]


def retire_conda_parts(root, home, envs, links, names, journal, pending, receipt, changes):
    removed = {str(path) for path in environment_registry(home)
               if path.parent == root / "envs" and path.name.lower() in names and not metadata(path)}
    for path in sorted(envs):
        if path in links and metadata(path):
            unlink_link(path, links[path])
            changes.pop(str(path), None)
            size = 0.0
        else:
            size = remove_tree_item(path, journal, pending)
        removed.add(str(path))
        show_result("conda-env", path, size, removed=True)
    prune_conda_env_registry(root, {"conda_leftovers": removed}, home, keep_base=True)
    save_json(receipt, changes)


def conda_linked_packages(prefixes, cache):
    linked_packages = set()
    for prefix in prefixes:
        if not prefix.is_dir():
            continue
        ordinary(prefix)
        for file, info in tree_files(prefix, allow_links=True, skip=(("pkgs",),)):
            if linked(info):
                target = file.resolve()
                if target != cache and target.is_relative_to(cache):
                    linked_packages.add(target.relative_to(cache).parts[0])
    return linked_packages


def clear_conda_cache(path, prefixes, journal, pending):
    ordinary(path)
    if not path.is_dir():
        return None
    entries = list(path.iterdir())
    # Check for package links only when there are extracted packages to retire.
    packages = []
    for entry in entries:
        ordinary(entry, leaf_link=True)
        if linked(entry.lstat()) or not entry.is_dir() or entry.name == "cache" or entry.name.startswith(".amadeus-retiring-"):
            continue
        index = entry / "info/index.json"
        ordinary(index)
        if index.is_file() and str(entry) not in pending:
            packages.append(entry)
    in_use = conda_linked_packages(prefixes, path) if packages else set()
    size = None
    for name in tuple(pending):
        entry = Path(name)
        if entry.parent == path:
            size = (size or 0.0) + remove_tree_item(entry, journal, pending)
    for entry in packages:
        if entry.name not in in_use and not any(info.st_nlink > 1 for _, info in
                                               tree_files(entry, allow_links=True) if not linked(info)):
            size = (size or 0.0) + remove_tree_item(entry, journal, pending)
    for entry in entries:
        info = metadata(entry)
        if info and not linked(info):
            if stat.S_ISREG(info.st_mode) and entry.name.endswith((".conda", ".tar.bz2")):
                if instance(entry) == [info.st_dev, info.st_ino]:
                    entry.unlink()
                    size = (size or 0.0) + info.st_size / GIB
            elif entry.name == "cache" and stat.S_ISDIR(info.st_mode):
                size = (size or 0.0) + remove_tree_item(entry, journal, pending)
    return size


def shared_caches_due(args):
    """The shared caches are cleared once: on the first update that finds old Amadeus items (or uses her old tools
    in place), until that clearing finished. After that they hold only the user's own downloads."""
    marker = args.install / "Amadeus-Project" / ".runtime" / SHARED_CACHES_DONE
    ordinary(marker)
    return not metadata(marker) and bool(OLD_ITEMS_FOUND or getattr(args, "keep_outside", False))


def clear_shared_caches_once(args, conda_roots, journal, pending):
    args.clear_shared_caches = True
    if clear_caches(args, conda_roots, journal, pending) and not getattr(args, "machine_cleanup", False):
        marker = args.install / "Amadeus-Project" / ".runtime" / SHARED_CACHES_DONE
        marker.write_text(datetime.now().astimezone().isoformat(), encoding="utf-8")


def clear_own_caches(args, journal, pending):
    """Her own download caches inside her folder, after every run. Never her memory model (cache/huggingface/hub),
    her environments or tools: only npm's cache, Hugging Face's download cache and her Conda's package downloads."""
    runtime = args.install / "runtime"
    directories = [("npm-cache", runtime / "cache/npm"), ("hf-xet-cache", runtime / "cache/huggingface/xet")]
    bases = [runtime / "miniconda3", runtime / "miniforge3"]
    prefixes = {*bases, runtime / "envs"}
    directories.extend(("conda-cache", base / "pkgs") for base in bases)
    for kind, path in directories:
        try:
            ordinary(path)
            if kind == "conda-cache":
                size = clear_conda_cache(path, prefixes, journal, pending)
                if size:
                    show_result(kind, path, size, removed=True)
            elif path.is_dir() or str(path) in pending:
                size = remove_tree_item(path, journal, pending)
                if size is None or size >= 0.005:   # her own near-empty cache is not worth a summary line
                    show_result(kind, path, size, removed=True)
        except (OSError, ValueError, RuntimeError) as exc:
            show_result(kind, path, None, reason=str(exc), incomplete=True)


def clear_caches(args, conda_roots, journal, pending):
    home, install = args.home, args.install
    local = Path(os.environ["LOCALAPPDATA"]) if WINDOWS and os.environ.get("LOCALAPPDATA") else None
    if WINDOWS:
        directories = [("pip-cache", local / "pip/Cache"), ("npm-cache", local / "npm-cache")] if local else []
    else:
        cache_home = home / "Library/Caches" if MACOS else Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache")
        directories = [("pip-cache", cache_home / "pip"), ("npm-cache", home / ".npm")]
    directories.append(("conda-cache", home / ".conda/pkgs"))
    hf_cache = Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache") if not WINDOWS and not MACOS else home / ".cache"
    directories.append(("hf-xet-cache", hf_cache / "huggingface/xet"))
    machine_only = getattr(args, "machine_cleanup", False)
    if machine_only:
        directories.clear()
    kept = {root for root, _ in conda_roots
            if (info := metadata(root)) and not linked(info) and stat.S_ISDIR(info.st_mode)}
    prefixes = kept | {args.active_conda.parent.parent, install / "runtime/envs"}
    try:
        prefixes.update(path for path in environment_registry(home) if path.is_absolute() and ".." not in path.parts
                        and metadata(path) and not linked(path.lstat()))
    except (OSError, ValueError):
        pass
    for root, scope in conda_roots:
        if root in kept and (scope == "machine") == machine_only:
            directories.append(("conda-cache", root / "pkgs"))
    failed = False
    for kind, path in dict.fromkeys(directories):
        if path.is_relative_to(install) or install.is_relative_to(path):
            continue
        try:
            ordinary(path)
            if kind == "conda-cache":
                size = clear_conda_cache(path, prefixes, journal, pending)
                if size is not None:
                    show_result(kind, path, size, removed=True)
            elif path.is_dir() or str(path) in pending:
                show_result(kind, path, remove_tree_item(path, journal, pending), removed=True)
        except (OSError, ValueError, RuntimeError) as exc:
            show_result(kind, path, None, reason=str(exc), incomplete=True)
            failed = True
    return not failed


def powershell_executable():
    return Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"


def run_elevated_cleanup(args, runtime):
    """Start one elevated worker. It owns the journal until it exits."""
    output = runtime / f".outside-cleanup-{uuid.uuid4().hex}.txt"
    ordinary(output)
    command = ["-I", "-B", str(Path(__file__).resolve()), "--apply", "--machine-cleanup",
               "--install", str(args.install), "--home", str(args.home), "--hf-home", str(args.hf_home),
               "--active-conda", str(args.active_conda), "--elevated-report", str(output)]
    if args.machine_packages:
        command += ["--machine-packages", str(args.machine_packages)]
    for path in getattr(args, "legacy_conda_root", ()):
        command += ["--legacy-conda-root", str(path)]
    if args.own_ffmpeg_ready:
        command.append("--own-ffmpeg-ready")
    if getattr(args, "own_dev_tools_ready", False):
        command.append("--own-dev-tools-ready")
    if getattr(args, "clear_shared_caches", False):
        command.append("--clear-shared-caches")
    executable = str(Path(sys.executable)).replace("'", "''")
    arguments = subprocess.list2cmdline(command).replace("'", "''")
    program = (
        "$ErrorActionPreference = 'Stop'\n"
        f"$process = Start-Process -FilePath '{executable}' -ArgumentList '{arguments}' "
        "-Verb RunAs -Wait -PassThru -WindowStyle Hidden\n"
        "exit $process.ExitCode"
    )
    encoded = base64.b64encode(program.encode("utf-16-le")).decode("ascii")
    result = subprocess.run([str(powershell_executable()), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ordinary(output)
    if output.is_file():
        print(output.read_text(encoding="utf-8"), end="")
        output.unlink()
    return result.returncode == 0


def queue_elevated_conda_parts(queue, envs, links, pending):
    for env in sorted(envs):
        is_link = env in links and same_link(env, links[env])
        amount = 0.0 if is_link else pending.get(str(env), {}).get("size")
        if amount is None and env.is_dir():
            amount = size_of(env)
        queue["conda-env", env, "machine"] = ({"size": amount, "is_link": is_link}, None)


def predating_reason(installed, arrived):
    return (f"you had it since {installed:%Y-%m-%d %H:%M:%S}, "
            f"before Amadeus first arrived ({arrived:%Y-%m-%d %H:%M:%S})")


def remove_legacy_item(kind, path, journal, pending):
    ordinary(path)
    info = metadata(path)
    if str(path) in pending or (info and stat.S_ISDIR(info.st_mode)):
        size = remove_tree_item(path, journal, pending)
    else:
        if not info or not stat.S_ISREG(info.st_mode) or metadata(path) != info:
            raise ValueError("the legacy file changed or is not a regular file")
        path.unlink()
        size = info.st_size / GIB
    show_result(kind, path, size, removed=True)


def voice_temp_clone(path):
    config = path / ".git/config"
    ordinary(config)
    if not config.is_file():
        return False
    text = config.read_text(encoding="utf-8-sig", errors="replace")
    remotes = re.findall(r'(?mi)^\s*\[remote "[^"\r\n]+"\][^\r\n]*\r?\n([^\[]*)', text)
    return any(re.search(r"(?mi)^\s*url\s*=\s*https://huggingface\.co/lj1995/GPT-SoVITS(?:\.git)?/?[ \t]*\r?$",
                         remote) for remote in remotes)


def retire_legacy_temp(args, arrived, journal, pending):
    for root in dict.fromkeys(getattr(args, "legacy_temp", ())):
        if root.is_relative_to(args.install):
            continue
        try:
            ordinary(root)
            if not root.is_dir():
                continue
            entries = set(root.iterdir()) | {Path(name) for name in pending if Path(name).parent == root}
        except (OSError, ValueError) as exc:
            show_result("temp", root, None, reason=str(exc), incomplete=True)
            continue
        for path in sorted(entries):
            if path.is_relative_to(args.install) or args.install.is_relative_to(path):
                continue
            clone = path.name == LEGACY_VOICE_TEMP     # checked below: its git remote must be the voice models
            if not (clone or AMADEUS_TEMP_NAME.fullmatch(path.name) or LEGACY_DEFAULTS_SCRATCH.fullmatch(path.name)):
                continue
            kind = "voice-temp" if clone else "temp"
            try:
                ordinary(path)
                if str(path) not in pending:
                    if clone and not voice_temp_clone(path):
                        show_result(kind, path, None, reason="no matching Hugging Face clone remote")
                        continue
                    date = made_on_this_pc(path)
                    if clone:
                        date = oldest_date(date, clone_time(path / ".git"))
                    if owned_before_arrival(date, arrived):
                        show_result(kind, path, None, reason=predating_reason(date, arrived))
                        continue
                remove_legacy_item(kind, path, journal, pending)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                show_result(kind, path, None, reason=str(exc), incomplete=True)


def retire_legacy_tool_parts(args, arrived, links, journal, pending, receipt, changes):
    root = args.home / ".amadeus-tools"
    if root.is_relative_to(args.install) or args.install.is_relative_to(root) or args.active_conda.is_relative_to(root):
        return
    if pending.get(str(root), {}).get("method") == "links-only":
        retire_old_tool_links(args, args.install, links, journal, pending, receipt, changes)
        if str(root) in pending:
            return
    try:
        ordinary(root)
        if root in linux_mounts() or (os.name != "nt" and root.is_mount()):
            raise ValueError("the old tools folder is a mount")
        if not root.is_dir():
            return
        entries = set(root.iterdir()) | {Path(name) for name in pending if Path(name).parent == root}
        staging = {quarantine(Path(name)) for name in pending if Path(name).parent == root}
        for path in sorted(entries - staging):
            # Conda bases are handled by the vendor/extra-environment pass.
            if path.name.lower() in {"miniconda3", "miniforge3"} and path not in links:
                continue
            try:
                if path in links and same_link(path, links[path], allow_file=legacy_flat_lfs(path, links[path], args.install)):
                    unlink_link(path, links[path], allow_file=legacy_flat_lfs(path, links[path], args.install))
                    changes.pop(str(path), None)
                    save_json(receipt, changes)
                    prune_conda_env_registry(path, {}, args.home)
                    show_result("tool-part", path, 0.0, removed=True)
                    continue
                if not legacy_tool_name(path.name):
                    show_result("tool-part", path, None, reason="its name does not match an old installer file")
                    continue
                ordinary(path)
                if str(path) not in pending:
                    date = made_on_this_pc(path)
                    if owned_before_arrival(date, arrived):
                        show_result("tool-part", path, None, reason=predating_reason(date, arrived))
                        continue
                remove_legacy_item("tool-part", path, journal, pending)
                prune_conda_env_registry(path, {}, args.home)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                show_result("tool-part", path, None, reason=str(exc), incomplete=True)
        if not any(root.iterdir()):
            root.rmdir()
            prune_conda_env_registry(root, {}, args.home)
            show_result("tools", root, 0.0, removed=True)
    except (OSError, ValueError) as exc:
        show_result("tools", root, None, reason=str(exc), incomplete=True)


def user_has_git_lfs(install, home, arrived, registrations, events=()):
    if not arrived:
        return False
    paths = []
    legacy = home / ".amadeus-tools/git-lfs"
    if legacy.is_file() or (legacy / ("git-lfs.exe" if WINDOWS else "bin/git-lfs")).is_file():
        paths.append(("tool-part", legacy, None))
    if WINDOWS:
        for kind, path, scope in windows_tool_locations():
            bundled = kind == "win-git" and any((path / marker).is_file() for marker in ("mingw64/bin/git-lfs.exe", "bin/git-lfs.exe"))
            if kind == "win-lfs" or bundled:
                paths.append((kind, path, matching_registration(registrations, kind, path, scope)))
    elif MACOS:
        paths.extend(("brew-git-lfs", root / "Cellar/git-lfs", None) for root in MAC_BREW_ROOTS)
    binary = "git-lfs.exe" if WINDOWS else "git-lfs"
    binary_dirs = [home / ".local/bin", home / "bin"]
    binary_dirs.extend(Path(part) for part in os.environ.get("PATH", "").split(os.pathsep) if Path(part).is_absolute())
    if not WINDOWS:
        binary_dirs.extend((Path("/usr/bin"), Path("/usr/local/bin"), Path("/opt/homebrew/bin")))
    paths.extend(("tool-part", directory / binary, None) for directory in dict.fromkeys(binary_dirs))
    for kind, path, registration in paths:
        try:
            if path.exists():
                path = path.resolve(strict=True)
            if not path.is_absolute() or path.is_relative_to(install):
                continue
            ordinary(path)
            date = item_install_date(kind, path, registration)
            if path.is_file():
                date = file_install_date(path)
            if owned_before_arrival(date, arrived) or installed_after_amadeus_stopped(kind, date, events):
                return True
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            continue
    return False


LFS_SETTINGS = {"clean": "git-lfs clean -- %f", "smudge": "git-lfs smudge -- %f",
                "process": "git-lfs filter-process", "required": "true"}


def retire_git_lfs_settings(home, keep):
    path = home / ".gitconfig"
    try:
        ordinary(path)
        if not path.is_file():
            return
        before = path.read_bytes()
        text = before.decode("utf-8")
        body = text.removeprefix("\ufeff")
        matches = list(re.finditer(r'(?mi)^[ \t]*\[filter "lfs"\][ \t]*\r?\n([^\[]*)', body))
        if len(matches) != 1:
            return
        block = matches[0]
        settings = {}
        retained = []
        for raw in block[1].splitlines(keepends=True):
            line = raw.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith(("#", ";")):
                retained.append(raw)
                continue
            match = re.fullmatch(r"[ \t]*(clean|smudge|process|required)[ \t]*=[ \t]*(.*?)[ \t]*", line)
            if not match or match[1] in settings or LFS_SETTINGS[match[1]] != match[2]:
                return
            settings[match[1]] = match[2]
        if not {"clean", "smudge", "required"} <= settings.keys():
            return
        if keep:
            show_result("settings", path, None, reason="your Git LFS predates Amadeus")
            return
        cleaned = body[:block.start()] + "".join(retained) + body[block.end():]
        after = (("\ufeff" if text.startswith("\ufeff") else "") + cleaned).encode("utf-8")
        replace_config(path, before, after)
        show_result("settings", path, (len(before) - len(after)) / GIB, removed=True)
    except (OSError, ValueError) as exc:
        show_result("settings", path, None, reason=str(exc), incomplete=True)


def retire_conda_settings(home, roots, arrived):
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    candidates = [home / ".conda" / "tos", config_home / "conda" / "tos"]
    # Conda's own config folder per system (platformdirs): Windows %LOCALAPPDATA%\conda\conda, macOS Application Support.
    if WINDOWS and os.environ.get("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "conda" / "conda" / "tos")
    if MACOS:
        candidates.append(home / "Library" / "Application Support" / "conda" / "tos")
    for root in roots:
        if root.name != ".conda" and root.is_dir() and not linked(root.lstat()):
            candidates.append(root / "conda-meta" / "tos")
    for tos in candidates:
        try:
            ordinary(tos)
            if not tos.is_dir():
                continue
            for path in tos.glob("*/*.json"):
                ordinary(path)
                if path.is_file() and conda_tos_record(path, tos, arrived):
                    size = path.stat().st_size / GIB
                    path.unlink()
                    show_result("settings", path, size, removed=True)
            # Folders left empty (by this run or an earlier one) go too; anything with a file in it stays.
            for directory in sorted((item for item in tos.rglob("*") if item.is_dir() and not linked(item.lstat())),
                                    key=lambda item: len(item.parts), reverse=True):
                if not any(directory.iterdir()):
                    directory.rmdir()
            if not any(tos.iterdir()):
                tos.rmdir()
        except (OSError, ValueError) as exc:
            show_result("settings", tos, None, reason=str(exc), incomplete=True)
    root = next((path for path in roots if path.name.lower() == "miniforge3" and path.is_dir()), home / "miniconda3")
    try:
        edits = cleanup_conda_edits(root, home, arrived, removing=False)
        if edits:
            apply_config_edits({"edits": edits}, home)
            show_result("settings", home / ".condarc", 0.0, removed=True)
    except (OSError, ValueError) as exc:
        show_result("settings", home / ".condarc", None, reason=str(exc), incomplete=True)


def retire_extra_conda_envs(args, roots, handled, names, links, arrived, runtime, journal, pending, receipt, changes, elevate):
    if not args.active_conda.is_relative_to(runtime) or not args.active_conda.is_file():
        return
    machine_only = getattr(args, "machine_cleanup", False)
    paths = set(legacy_named_envs(args.install, args.home, roots, names))
    paths.update(Path(name) for name in pending if Path(name).name.lower() in names
                 and Path(name).parent.parent in roots)
    for env in sorted(paths):
        root = env.parent.parent
        if root in handled or (machine_only and roots.get(root) != "machine"):
            continue
        try:
            ordinary(env, leaf_link=True)
            moved = env in links and same_link(env, links[env])
            if not moved:
                ordinary(env)
                installed = conda_install_date(env)
                if owned_before_arrival(installed, arrived):
                    if not machine_only:
                        show_result("conda-env", env, None, reason=predating_reason(installed, arrived))
                    continue
            if WINDOWS and roots.get(root) == "machine" and not machine_only:
                queue_elevated_conda_parts(elevate, {env}, links, pending)
                continue
            if metadata(env):
                check_conda_replacements({env}, links, runtime)
            if env.parent.name == "envs":
                retire_conda_parts(root, args.home, {env}, links, names, journal, pending, receipt, changes)
            else:
                # Registered custom-prefix environments need the same path-scoped pruning.
                if moved:
                    unlink_link(env, links[env])
                    changes.pop(str(env), None)
                    save_json(receipt, changes)
                    show_result("conda-env", env, 0.0, removed=True)
                else:
                    remove_legacy_item("conda-env", env, journal, pending)
                prune_conda_env_registry(env, {}, args.home)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            show_result("conda-env", env, None, reason=str(exc), incomplete=True)


def cleanup(args):
    install, project, runtime = args.install, args.install / "Amadeus-Project", args.install / "runtime"
    home = args.home
    for path in (install, project, runtime, project / ".runtime", home):
        ordinary(path)
    receipt = project / ".runtime" / "outside_installs.json"
    journal = runtime / "outside_cleanup.json"
    changes = read_json(receipt, {})
    pending = read_json(journal, {})
    links = read_links(runtime, install)
    machine_only = getattr(args, "machine_cleanup", False)
    if not machine_only:
        OLD_ITEMS_FOUND.clear()
        record_outside_changes(receipt, changes, links, install, args.menu)
        clear_own_caches(args, journal, pending)
        # Safe in every mode (it only drops lines for her own install, blank lines and dead lines in old Amadeus
        # places): a fresh install's Miniconda installer registers her base in ~/.conda, outside her folder.
        if not args.apply and not getattr(args, "keep_outside", False):
            tidy_conda_env_registry(home, install)
    if args.receipts_only:
        return
    events = list(archived_events(install, project, home))
    registrations = windows_registrations()
    runtime_model = args.hf_home / "hub" / MODEL
    allowed = list(candidates(home, args.user_packages, args.machine_packages))
    conda_roots = [(path, scope) for kind, path, scope in allowed if kind == "conda"
                   and not path.is_relative_to(install) and not install.is_relative_to(path)]
    roots = legacy_conda_locations(install, home, getattr(args, "legacy_conda_root", ()))
    cache_roots = list(roots.items())
    installs = amadeus_installs(install, home, (path for path, _ in conda_roots))
    arrived = first_arrival(install, home, installs=installs)
    env_names = conda_env_names(installs)
    if getattr(args, "keep_outside", False):
        # The user answered N: nothing Amadeus put outside her folder is moved or removed (programs, envs, tools,
        # settings). Only junk goes: old installer temp files and the download caches (shared ones once).
        if not machine_only:
            retire_legacy_temp(args, arrived, journal, pending)
            if shared_caches_due(args):
                clear_shared_caches_once(args, [], journal, pending)
        return
    keep_lfs = (args.apply and not machine_only and metadata(home / ".gitconfig")
                and user_has_git_lfs(install, home, arrived, registrations, events))
    # Reconcile portable packages that already lost their original folders.
    for name in pending:
        path = Path(name)
        for parent, scope in ((args.user_packages, "user"), (args.machine_packages, "machine")):
            if parent and path.parent == parent and path.name.startswith(f"{FFMPEG_ID}_"):
                allowed.append(("ffmpeg", path, scope))
    if WINDOWS:
        for entry in registrations:
            if entry.package == FFMPEG_ID and entry.path:
                path = Path(entry.path)
                parent = args.machine_packages if entry.scope == "machine" else args.user_packages
                if path.parent == parent and path.name.startswith(f"{FFMPEG_ID}_"):
                    allowed.append(("ffmpeg", path, entry.scope))
    eligible, elevate = {}, {}
    for kind, path, scope in dict.fromkeys(allowed):
        if path.is_relative_to(install) or install.is_relative_to(path) or (machine_only and scope != "machine"):
            continue
        registration = matching_registration(registrations, kind, path, scope)
        record = pending.get(str(path))
        size = record.get("size") if record else None
        needs_admin = WINDOWS and scope == "machine" and not machine_only
        # Set while only Amadeus's environments are taken out of a Conda that stays (the user's own).
        kept_base_parts = None
        try:
            predating_base = False
            exists = bool(metadata(path))
            if not (exists or record or registration):
                continue
            ordinary(path, leaf_link=True)
            if path in links and same_link(path, links[path]):
                continue
            ordinary(path)
            if not record or record.get("phase") == "prepared":
                installed = item_install_date(kind, path, registration)
                if installed_after_amadeus_stopped(kind, installed, events):
                    if not machine_only:
                        show_result(kind, path, size, reason=after_amadeus_reason(kind, installed, events))
                    continue
                if owned_before_arrival(installed, arrived):
                    if not machine_only:
                        show_result(kind, path, size, reason=(
                            f"you had it since {installed:%Y-%m-%d %H:%M:%S}, "
                            f"before Amadeus first arrived ({arrived:%Y-%m-%d %H:%M:%S})"))
                    if kind != "conda" or not args.apply or not exists:
                        continue
                    predating_base = True
            if size is None and exists:
                size = size_of(path)
            if not args.apply:
                raise ValueError("the final startup check did not pass")
            if kind in {*WINDOWS_TOOL_IDS, *MAC_BREW_FORMULAE, "clt"} - {"brew-ffmpeg"} and not getattr(
                    args, "own_dev_tools_ready", False):
                raise ValueError("Amadeus's own Git, Git LFS and Node.js have not passed their checks")
            if kind in {"ffmpeg", "brew-ffmpeg"} and not args.own_ffmpeg_ready:
                raise ValueError("Amadeus's own FFmpeg has not passed its check")
            if kind == "conda":
                if not args.active_conda.is_relative_to(runtime):
                    raise ValueError("Amadeus does not have a working Conda inside its own folder")
                ordinary(args.active_conda)
                if not args.active_conda.is_file():
                    raise ValueError("Amadeus's runtime Conda is missing")
            if kind == "embedder" and not runtime_model.is_relative_to(runtime):
                raise ValueError("Amadeus's model copy is still outside its runtime")

            queue = elevate if needs_admin else eligible
            if record and is_vendor(record):
                phase = record.get("phase")
                nsis = WINDOWS and record["method"] == "conda-uninstaller"
                if phase == "removal-in-progress" and nsis:
                    status = vendor_exit(runtime, record)
                    if status is not None and not needs_admin:
                        record.update(phase="vendor-exited", vendor_status=status)
                        save_json(journal, pending)
                        phase = record["phase"]
                    elif status is not None:
                        queue[kind, path, scope] = (record, registration)
                        continue
                if phase == "removal-in-progress" and not nsis and removal_finished(kind, path, scope, record):
                    if not needs_admin:
                        record["phase"] = "vendor-exited"
                        save_json(journal, pending)
                    phase = "vendor-exited"
                if phase in (None, "removal-in-progress"):
                    raise ValueError("the vendor process tree has not been confirmed stopped")
                if phase == "vendor-exited" and not vendor_retry_is_intact(kind, path, scope, record):
                    queue[kind, path, scope] = (record, registration)
                    continue
            if record and record["method"] == "tree" and not exists:
                stage = quarantine(path)
                if metadata(stage) and instance(stage) != record["key"]:
                    raise ValueError("the cleanup staging folder changed")
                if kind == "embedder" and not record.get("partial"):
                    files = resolved_model_files(runtime_model, copied_blobs=True)
                    expected = {name: checksum for name, checksum in record["model"].items() if not name.startswith("blobs/")}
                    if {name.as_posix(): digest(file) for name, file in files.items()} != expected:
                        raise ValueError("the runtime model copy changed since cleanup started")
                queue[kind, path, scope] = (record, registration)
                continue
            envs, edits = set(), []
            if kind == "conda" and exists:
                user, envs = conda_contents(path, home, links, env_names, arrived)
                retired = {Path(name) for name in pending
                           if Path(name).parent == path / "envs" and Path(name).name.lower() in env_names}
                user.difference_update(quarantine(env) for env in retired)
                if user or predating_base:
                    kept_base_parts = envs | retired
                    if not machine_only and user and not predating_base:
                        show_result(kind, path, size, reason="kept because your own environments "
                                    + ", ".join(sorted(env.name for env in user)) + " are inside")
                    if not machine_only:
                        for env in sorted(user):
                            if env.name.lower() in env_names and not linked(env.lstat()):
                                date = conda_install_date(env)
                                if owned_before_arrival(date, arrived):
                                    show_result("conda-env", env, None, reason=predating_reason(date, arrived))
                    if needs_admin:
                        queue_elevated_conda_parts(queue, envs | retired, links, pending)
                        continue
                    check_conda_replacements(envs, links, runtime)
                    retire_conda_parts(path, home, envs | retired, links, env_names, journal, pending, receipt, changes)
                    continue
                check_conda_replacements(envs, links, runtime)
                edits = cleanup_conda_edits(path, home, arrived, removing=True)
            if record:
                verify_payload(path, record)
            new_record = proof(kind, path, registration, runtime_model, links, size, conda_envs=envs, edits=edits)
            if record and any(record.get(field) != new_record.get(field) for field in ("method", "registration")):
                raise ValueError("the original uninstall information changed")
            if record and is_vendor(record) and not needs_admin:
                discard_vendor_stage(runtime, record)
            queue[kind, path, scope] = (new_record, registration)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            if kept_base_parts is not None:
                # The Conda itself stays: never offer to delete it, name only Amadeus's parts.
                show_parts_left(path, kept_base_parts, str(exc))
                continue
            remaining = vendor_remainders(kind, path, scope, record) if record else ()
            waiting = bool(record and is_vendor(record) and record.get("phase") in (None, "removal-in-progress"))
            shared = shared_model_files(path) if kind == "embedder" and metadata(path) else {}
            if shared:
                # size_of skips links: the model data behind them counts once each.
                try:
                    base = size_of(path) if size is None else size
                except (OSError, ValueError):
                    base = size or 0.0
                size = base + sum(shared.values()) / GIB
            show_result(kind, path, size, reason=str(exc), registration=registration, scope=scope, incomplete=True,
                        remaining=remaining, waiting=waiting, record=record, shared=sorted(shared))

    # Inno's Git LFS uninstaller can use Git to deregister its filters.
    order = sorted(eligible, key=lambda item: item[0] == "win-git")
    for kind, path, scope in order:
        record, registration = eligible[kind, path, scope]
        try:
            def checkpoint(phase):
                record["phase"] = phase
                save_json(journal, pending)

            if is_vendor(record) and record.get("phase") == "vendor-exited":
                reconcile_vendor(kind, path, scope, record, links)
            elif not removal_finished(kind, path, scope, record):
                pending[str(path)] = record
                if WINDOWS and record["method"] == "conda-uninstaller":
                    record["vendor_token"] = uuid.uuid4().hex[:12]
                checkpoint("prepared")
                process_removal(kind, path, scope, record, links, runtime, checkpoint)
                if is_vendor(record):
                    reconcile_vendor(kind, path, scope, record, links)
            if not removal_finished(kind, path, scope, record):
                raise ValueError("files or an uninstall registration remain")
            apply_config_edits(record, home)
            registry = prune_conda_env_registry(path, record, home) if kind == "conda" else None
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
            logged = [event.time for event in events if event.kind == kind and event.path in (None, path)]
            if logged:
                print(f"    An earlier installer logged this component on {min(logged):%Y-%m-%d}.")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            if kind == "conda" and record.get("phase") in {"prepared", "vendor-exited"}:
                try:
                    restore_links(path, record, links)
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
            show_result(kind, path, record["size"], reason=str(exc), registration=registration, scope=scope,
                        incomplete=True, record=record, remaining=vendor_remainders(kind, path, scope, record),
                        waiting=record.get("phase") == "removal-in-progress")
    if args.apply:
        retire_extra_conda_envs(args, roots, {path for path, _ in conda_roots}, env_names, links, arrived,
                                runtime, journal, pending, receipt, changes, elevate)
        if not machine_only:
            retire_legacy_tool_parts(args, arrived, links, journal, pending, receipt, changes)
            retire_legacy_temp(args, arrived, journal, pending)
            retire_git_lfs_settings(home, keep_lfs)
        retire_conda_settings(home, [root for root, scope in cache_roots if (scope == "machine") == machine_only], arrived)
        # The elevated worker clears the all-users caches only when the user's run found them due.
        shared_due = getattr(args, "clear_shared_caches", False) if machine_only else shared_caches_due(args)
        if shared_due:
            clear_shared_caches_once(args, cache_roots, journal, pending)
        if not machine_only:
            tidy_conda_env_registry(home, args.install, arrived)
            tidy_empty_hf_cache(home)
        if WINDOWS and not machine_only and shared_due:
            for root, scope in cache_roots:
                cache = root / "pkgs"
                if scope == "machine" and ("conda", root, scope) not in elevate:
                    try:
                        ordinary(cache)
                        if cache.is_dir() and (any(Path(name).parent == cache for name in pending) or
                                               any(file.name == "cache" or file.name.endswith((".conda", ".tar.bz2"))
                                                  or (file.is_dir() and not linked(file.lstat()) and
                                                      (file / "info/index.json").is_file()) for file in cache.iterdir())):
                            elevate["conda-cache", cache, scope] = ({"size": size_of(cache)}, None)
                    except (OSError, ValueError):
                        continue
    if elevate:
        try:
            elevated = run_elevated_cleanup(args, runtime)
        except (OSError, ValueError, subprocess.SubprocessError):
            elevated = False
        if not elevated:
            for (kind, path, scope), (record, registration) in elevate.items():
                show_result(kind, path, record["size"], reason="administrator cleanup was declined or failed",
                            registration=registration, scope=scope, incomplete=True, record=record)


def main():
    if sys.argv[1:2] == ["--legacy-migration-paths"]:
        parser = argparse.ArgumentParser(description="Find dated legacy migration sources.")
        parser.add_argument("--legacy-migration-paths", type=Path, nargs="+", required=True)
        args = parser.parse_args().legacy_migration_paths
        if len(args) < 2:
            parser.error("supply INSTALL and HOME")
        try:
            for category, path in migration_paths(args[0], args[1], args[2:]):
                print(f"{category}\t{path}")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"  Could not date legacy migration sources: {exc}", file=sys.stderr)
            return 1
        return 0
    if sys.argv[1:2] == ["--remember-first-arrival"]:
        parser = argparse.ArgumentParser(description="Save the oldest known Amadeus installation date.")
        parser.add_argument("--remember-first-arrival", type=Path, nargs=2, required=True, metavar=("INSTALL", "HOME"))
        try:
            remember_first_arrival(*parser.parse_args().remember_first_arrival)
        except (OSError, ValueError) as exc:
            print(f"  Could not save Amadeus's first installation date: {exc}", file=sys.stderr)
            return 1
        return 0
    if sys.argv[1:2] == ["--has-legacy-log"]:
        parser = argparse.ArgumentParser(description="Find evidence of a previous installer run.")
        parser.add_argument("--has-legacy-log", type=Path, required=True, metavar="INSTALL")
        try:
            return 0 if has_legacy_install_log(parser.parse_args().has_legacy_log) else 1
        except (OSError, ValueError) as exc:
            print(f"  Could not check old install logs: {exc}", file=sys.stderr)
            return 1
    if sys.argv[1:2] == ["--has-old-amadeus-items"]:
        parser = argparse.ArgumentParser(description="Find leftovers of an earlier Amadeus for a fresh install.")
        parser.add_argument("--has-old-amadeus-items", type=Path, nargs=2, required=True, metavar=("INSTALL", "HOME"))
        try:
            return 0 if has_old_amadeus_items(*parser.parse_args().has_old_amadeus_items) else 1
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"  Could not check for an earlier Amadeus: {exc}", file=sys.stderr)
            return 1
    if sys.argv[1:2] == ["--legacy-conda-roots"]:
        parser = argparse.ArgumentParser(description="Find Conda prefixes eligible for legacy migration.")
        parser.add_argument("--legacy-conda-roots", type=Path, nargs=2, required=True, metavar=("INSTALL", "HOME"))
        try:
            for root in legacy_conda_roots(*parser.parse_args().legacy_conda_roots):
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
    parser.add_argument("--legacy-temp", type=Path, action="append", default=[])
    parser.add_argument("--legacy-conda-root", type=Path, action="append", default=[])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--own-ffmpeg-ready", action="store_true")
    parser.add_argument("--own-dev-tools-ready", action="store_true")
    parser.add_argument("--receipts-only", action="store_true")
    parser.add_argument("--machine-cleanup", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--clear-shared-caches", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--keep-outside", action="store_true",
                        help="the user chose to keep her old tools where they are: remove only junk and caches")
    parser.add_argument("--elevated-report", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.machine_cleanup:
            import ctypes

            if not WINDOWS or not ctypes.windll.shell32.IsUserAnAdmin():
                raise ValueError("the Windows machine cleanup worker needs administrator access")
            runtime = args.install / "runtime"
            ordinary(args.elevated_report)
            if args.elevated_report.parent != runtime or not re.fullmatch(
                    r"\.outside-cleanup-[a-f0-9]{32}\.txt", args.elevated_report.name):
                raise ValueError("the elevated report must be in the runtime folder")
            with args.elevated_report.open("x", encoding="utf-8") as report, redirect_stdout(report):
                cleanup(args)
        else:
            cleanup(args)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print(f"  Outside cleanup could not continue: {exc}", file=sys.stderr)
        print("  Could not check the outside-install records. See the install log for details.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
