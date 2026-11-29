"""Reconcile outside-install receipts and retire verified legacy components."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time


FFMPEG_ID = "Gyan.FFmpeg"
MODEL = "models--Qwen--Qwen3-Embedding-0.6B"
MODEL_FILES = frozenset(map(Path, (".gitattributes", "README.md", "config.json", "config_sentence_transformers.json",
                                  "generation_config.json", "merges.txt", "model.safetensors", "modules.json",
                                  "tokenizer.json", "tokenizer_config.json", "vocab.json", "1_Pooling/config.json")))
INSTALL_WINDOW = timedelta(minutes=15)
LOG_RESOLUTION = timedelta(seconds=1)
UNINSTALL_TIMEOUT = 180
VERIFY_INTERVAL = 2
VERIFY_TIMEOUT = 10
GIB = 1024**3
WINDOWS = os.name == "nt"
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
LABELS = {"ffmpeg": "FFmpeg", "conda": "Conda", "embedder": "older copy of her memory model"}
WINDOWS_LOG_HEADER = re.compile(r"Amadeus install \(installer (v\d+\.\d+\.\d+(?:-pinned)?)\) started (.+)")
UNIX_LOG_BANNER = re.compile(r"AMADEUS INSTALLER for (?:LINUX|MAC OS)\s+(v\d+\.\d+\.\d+(?:-pinned)?)")
LEGACY_EMBED_VERSIONS = re.compile(r"v3\.(?:2\.\d+|3\.0)(?:-pinned)?")
LEGACY_EMBED_START = "Her memory's search model (about 1.2 GB) starts downloading in the background now."


def metadata(path: Path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def linked(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE)


def ordinary(path: Path, *, leaf_link: bool = False) -> None:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("path is outside the approved locations")
    for part in (*reversed(path.parents), path):
        info = metadata(part)
        if info and linked(info) and (part != path or not leaf_link):
            raise ValueError("folder points elsewhere")


def tree_files(root: Path, *, allow_links=False, skip=(), include_dirs=False):
    """Yield entries without descending through symlinks, junctions or mounts."""
    ordinary(root)
    device = root.stat().st_dev

    def walk(folder):
        for path in folder.iterdir():
            info = path.lstat()
            relative = path.relative_to(root)
            if relative.parts in skip:
                continue
            if linked(info):
                if not allow_links:
                    raise ValueError("tree contains links")
                yield path, info
            elif info.st_dev != device or (os.name != "nt" and stat.S_ISDIR(info.st_mode) and path.is_mount()):
                raise ValueError("tree contains a mount")
            elif stat.S_ISDIR(info.st_mode):
                if include_dirs:
                    yield path, info
                yield from walk(path)
            elif stat.S_ISREG(info.st_mode):
                yield path, info
            else:
                raise ValueError("tree contains a special file")

    yield from walk(root)


def digest(path):
    with path.open("rb") as source:
        result = hashlib.sha256()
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
              "(Install log saved to: ": tuple(install / name for name in
                                               ("install_log.txt", "install_linux.log", "install_macos.log"))}
    has_owner = False
    for line in lines:
        for prefix, paths in owners.items():
            if line.startswith(prefix):
                owner = line[len(prefix):]
                if prefix.startswith("("):
                    owner = owner.removesuffix(")")
                if Path(owner) not in paths:
                    return False
                has_owner = True
    if has_owner:
        return True
    header = WINDOWS_LOG_HEADER.fullmatch(next((line for line in lines if line), ""))
    return bool(header and parse_date(header[2]) and log_path.parent in (install, project / "logs") and (
        log_path.name == "install_log.txt" or re.fullmatch(r"install_log_legacy_[0-9a-f]{32}\.txt", log_path.name)))


def legacy_events(lines, install, log_path, home):
    """Read dated install events from a log bound to this checkout."""
    clocks = r"^(?:(\d{4}-\d\d-\d\d) )?(\d\d:\d\d:\d\d)\s+"
    raw_lines = [re.sub(r"\x1b\[[0-9;]*m", "", line).strip() for line in lines]
    cleaned = [re.sub(clocks, "", line).strip() for line in raw_lines]
    if not log_is_bound(cleaned, install, log_path):
        return
    started = None
    legacy_embed = False
    install_starts = {}
    conda_install = None
    embed_download = None
    completed_embed = None
    for raw, line in zip(raw_lines, cleaned):
        windows_header = WINDOWS_LOG_HEADER.fullmatch(line)
        unix_banner = UNIX_LOG_BANNER.fullmatch(line)
        if version_line := windows_header or unix_banner:
            legacy_embed = bool(LEGACY_EMBED_VERSIONS.fullmatch(version_line[1]))
        date_line = re.fullmatch(r"Install started at (.+)", line)
        if windows_header or date_line:
            started = parse_date(windows_header[2] if windows_header else date_line[1])
            install_starts.clear()
            conda_install = embed_download = None
            continue
        clock = re.match(clocks, raw)
        when = started
        if clock and (started or clock[1]):
            when = parse_date(f"{clock[1] or started.date()} {clock[2]}")
            if started and when and not clock[1] and when < started.replace(microsecond=0):
                when += timedelta(days=1)
        if not when:
            continue
        installing = re.fullmatch(r"Installing (FFmpeg|Miniconda)(?: for (?:this user|all users))? \.\.\."
                                  r"(?: \(can take a few minutes\))?", line)
        if installing:
            install_starts[installing[1]] = when
        if line == "Installed FFmpeg.":
            yield Event("ffmpeg", None, when, install_starts.pop("FFmpeg", started))
        if line == "Installed Miniconda." and not conda_install:
            conda_install = (None, install_starts.pop("Miniconda", started))
        direct = re.fullmatch(r"Installing Miniconda into (.+) \.\.\.", line)
        if direct:
            conda_install = (Path(direct[1]), when)
        used = re.fullmatch(r"Using conda: (.+)[\\/]Scripts[\\/]conda\.exe", line)
        if used and conda_install:
            root = Path(used[1])
            if conda_install[0] in (None, root):
                yield Event("conda", root, when, conda_install[1], "Miniconda3")
            conda_install = None
        unix_conda = re.fullmatch(r"(Miniconda|Miniforge) installed at (/.+)\.", line)
        if unix_conda:
            yield Event("conda", Path(unix_conda[2]), when, product=unix_conda[1] + "3")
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
    if completed_embed:
        yield completed_embed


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

                        records.add(Registration(name, scope, field("InstallLocation"), field("DisplayName"),
                                                 field("WinGetPackageIdentifier"), field("DisplayVersion"),
                                                 field("InstallDate"), field("UninstallString")))
    return records


def instance(path):
    ordinary(path)
    info = path.stat()
    if not info.st_ino:
        raise ValueError("filesystem cannot identify the current instance")
    return [info.st_dev, info.st_ino]


def resolved_model_files(root):
    files = {}
    for path, info in tree_files(root, allow_links=True):
        relative = path.relative_to(root)
        if relative.parts[0] not in {"refs", "snapshots", "blobs"}:
            raise ValueError("the cache contains additional files")
        if linked(info) and relative.parts[0] != "snapshots":
            raise ValueError("unexpected link in model cache")
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise ValueError("model file points outside its cache")
        files[relative] = resolved
    ref = files.get(Path("refs/main"))
    revision = ref.read_text(encoding="utf-8").strip() if ref else ""
    if not re.fullmatch(r"[a-f0-9]{7,64}", revision):
        raise ValueError("missing model revision")
    snapshot = Path("snapshots", revision)
    referenced_blobs = {path for name, path in files.items() if name.is_relative_to(snapshot)
                        and path.is_relative_to(root / "blobs")}
    if any(path.parts[0] == "snapshots" and (not path.is_relative_to(snapshot)
                                            or path.relative_to(snapshot) not in MODEL_FILES) for path in files):
        raise ValueError("the cache contains unverified model files or revisions")
    if any((name.parts[0] == "refs" and name != Path("refs/main"))
           or (name.parts[0] == "blobs" and file not in referenced_blobs) for name, file in files.items()):
        raise ValueError("the cache contains extra model references or files")
    for name in ("model.safetensors", "config.json", "tokenizer.json", "modules.json"):
        if snapshot / name not in files or not files[snapshot / name].stat().st_size:
            raise ValueError("the model copy is incomplete")
    return files


def stock_conda(root, links, home, product):
    """Keep prefixes with unverified environments, package changes or config."""
    config_root = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    config_paths = (home / ".condarc", home / ".conda" / ".condarc", home / ".conda" / "condarc",
                    home / ".conda" / "condarc.d", config_root / "conda", home / ".conda" / "environments.d")
    if any(metadata(path) for path in config_paths):
        raise ValueError("Conda has user configuration")
    system = Path(os.environ["ProgramData"]) / "conda" if WINDOWS and os.environ.get("ProgramData") else Path("/etc/conda")
    if system.is_absolute() and any(metadata(system / name) for name in (".condarc", "condarc", "condarc.d")):
        raise ValueError("Conda has system configuration")
    for path in (root / "condarc", root / "condarc.d"):
        if metadata(path):
            raise ValueError("the prefix has Conda configuration")
    config = root / ".condarc"
    ordinary(config)
    if metadata(config) and (product != "Miniforge3" or
                             config.read_text(encoding="utf-8").split() != ["channels:", "-", "conda-forge"]):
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
        if profile.is_file() and str(root).lower() in profile.read_text(encoding="utf-8-sig", errors="replace").lower():
            raise ValueError("a shell profile refers to this Conda installation")
    registered_envs = home / ".conda" / "environments.txt"
    ordinary(registered_envs)
    if registered_envs.is_file():
        for entry in registered_envs.read_text(encoding="utf-8").splitlines():
            prefix = Path(entry)
            if prefix != root and prefix.is_relative_to(root) and prefix not in links and metadata(prefix):
                raise ValueError("Conda registers another environment in this prefix")
    envs = root / "envs"
    ordinary(envs)
    if envs.exists():
        for path in envs.iterdir():
            info = path.lstat()
            if path.name == ".conda_envs_dir_test" and stat.S_ISREG(info.st_mode) and not linked(info) and not info.st_size:
                continue
            if path not in links or not same_link(path, links[path]):
                raise ValueError("the prefix still contains an environment or other files")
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
             "Uninstall-Miniconda3.exe", "Uninstall-Miniforge3.exe", "uninstall.sh", "LICENSE.txt"}
    activation_hashes = {}
    for package in packages:
        record = read_json(package, {})
        known.add(package.relative_to(root).as_posix())
        known.update(record.get("files", ()))
        for file in record.get("paths_data", {}).get("paths", ()):
            name = file["_path"]
            if name.startswith(("etc/conda/activate.d/", "etc/conda/deactivate.d/")):
                activation_hashes[name] = file.get("sha256_in_prefix") or file.get("sha256")
    cache = root / "pkgs"
    ordinary(cache)
    if cache.is_dir():
        for item in cache.iterdir():
            ordinary(item)
            if item.name in {"cache", "urls", "urls.txt", ".constructor-build.info", "post_install.bat", "pre_install.bat"}:
                continue
            if item.is_dir() and (item / "info" / "index.json").is_file():
                continue
            if item.is_file() and (item.name.endswith((".conda", ".tar.bz2")) or item.name == ".conda_envs_dir_test"):
                continue
            raise ValueError("the Conda package cache contains unverified files")
    for path, info in tree_files(root, allow_links=True, skip=(("envs",),)):
        name = path.relative_to(root).as_posix()
        if linked(info) and (WINDOWS or not path.is_symlink() or not path.resolve(strict=True).is_relative_to(root)):
            raise ValueError("the prefix contains a link to an outside location")
        if name.startswith(("etc/conda/activate.d/", "etc/conda/deactivate.d/")):
            if linked(info) or not activation_hashes.get(name) or digest(path) != activation_hashes[name]:
                raise ValueError("the prefix has custom activation scripts")
        if name.startswith("pkgs/") and name.endswith("/conda-meta/history"):
            raise ValueError("the package cache contains a nested environment")
        if path.suffix == ".pyc" and path.parent.name == "__pycache__":
            source = path.parent.parent / (path.name.split(".", 1)[0] + ".py")
            if source.relative_to(root).as_posix() in known:
                continue
        if not name.startswith("pkgs/") and name not in known:
            raise ValueError("the prefix contains files outside the stock package inventory")


def same_link(path, target):
    ordinary(path, leaf_link=True)
    ordinary(target)
    info = metadata(path)
    return bool(info and linked(info) and Path(os.readlink(path).removeprefix('\\\\?\\')) == target
                and target.is_dir())


def unlink_link(path, target):
    if not same_link(path, target):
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


def archived_events(install, project, home):
    for directory, pattern in ((install, "install_log*.txt"), (project / "logs", "install_log*.txt"),
                               (install, "install_*legacy.*")):
        ordinary(directory)
        for log in directory.glob(pattern):
            ordinary(log)
            if log.is_file():
                lines = log.read_text(encoding="utf-8-sig", errors="replace").splitlines()
                yield from legacy_events(lines, install, log, home)


def candidates(home, user_packages, machine_packages):
    conda = [(home / "miniconda3", "user"), (home / ".amadeus-tools" / "miniconda3", "user")]
    if WINDOWS and os.environ.get("ProgramData"):
        conda.append((Path(os.environ["ProgramData"]) / "miniconda3", "machine"))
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


def size_of(path):
    return sum(info.st_size for _, info in tree_files(path, allow_links=True) if not linked(info)) / GIB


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
    return None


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


def embedder_proof(path, runtime_model, event):
    locks = path.parent / ".locks" / MODEL
    ordinary(locks)
    source = resolved_model_files(path)
    target = resolved_model_files(runtime_model)
    if source.keys() != target.keys() or not original_file(path / "refs" / "main", event):
        raise ValueError("its current revision does not match the recorded download and runtime copy")
    hashes, verified = {}, {}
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
    if metadata(locks):
        # The cache can store snapshot files directly on systems without symlinks.
        for name, file in source.items():
            if file == path / name and name.parts[0] == "snapshots":
                lock_names.add(hashes[file] + ".lock")
                if name.suffix != ".safetensors":
                    lock_names.add(git_blob_digest(file) + ".lock")
    return {"locks": model_locks(locks, lock_names) if metadata(locks) else None, "model": verified}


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


def proof(kind, path, events, registration, runtime_model, links, home, size):
    ordinary(path)
    event = next((event for event in reversed(events)
                  if event.kind == kind and event.path in (None, path) and near_event(path, event)), None)
    if event is None:
        raise ValueError("the current installation could not be matched to an Amadeus install event")
    if registration and (registration.date or kind == "ffmpeg") and registration.date != event.time.strftime("%Y%m%d"):
        raise ValueError("the registered install date differs from the Amadeus log")
    result = {"key": instance(path), "method": "tree", "size": size}
    if kind == "ffmpeg":
        if registration is None:
            raise ValueError("there is no matching WinGet installation record")
        # WinGet can preserve the zip's timestamps. Only the package directory dates this install.
        executables = [file for file, _ in tree_files(path) if file.name.lower() in ("ffmpeg.exe", "ffprobe.exe")]
        if sorted(file.name.lower() for file in executables) != ["ffmpeg.exe", "ffprobe.exe"]:
            raise ValueError("the WinGet folder lacks a unique ffmpeg.exe and ffprobe.exe")
        result.update(method="winget", files={str(file): instance(file) for file in executables}, tree=tree_inventory(path))
    elif kind == "conda":
        if WINDOWS and registration is None:
            raise ValueError("there is no matching Conda uninstall registration")
        installer = read_json(path / ".installer.info", {})
        if installer and (installer.get("name") != event.product or
                          (registration and registration.version != installer.get("version"))):
            raise ValueError("the installed Conda identity differs from the recorded installation")
        if registration and not registration.name.startswith(event.product + " ") and registration.name != event.product:
            raise ValueError("the registered Conda distribution differs from the log")
        stock_conda(path, links, home, event.product)
        executable = registered_uninstaller(path, registration) if WINDOWS else path / "uninstall.sh"
        ordinary(executable)
        # The vendor can ship history and its uninstaller support files with build-time timestamps.
        conda_files = [path / "conda-meta" / "history"]
        if executable.is_file():
            conda_files.append(executable)
            if WINDOWS:
                conda_files.extend(path / name for name in ("pre_uninstall.bat", "_conda.exe") if metadata(path / name))
            result["method"] = "conda-uninstaller"
        for file in conda_files:
            ordinary(file)
            if not file.is_file() or datetime.fromtimestamp(file.stat().st_mtime) > event.time + LOG_RESOLUTION:
                raise ValueError("Conda's history or uninstaller files changed after installation")
        if result["method"] == "conda-uninstaller":
            result["files"] = {str(file): instance(file) for file in conda_files}
            result["file_mtimes"] = {str(file): file.stat().st_mtime_ns for file in conda_files}
        result["product"] = event.product
        result["links"] = {str(old): str(new) for old, new in links.items() if old.parent == path / "envs"}
    else:
        result.update(embedder_proof(path, runtime_model, event))
    if registration:
        result["registration"] = asdict(registration)
    if result["method"] == "tree":
        result["tree"] = tree_inventory(path)
        for old in result.get("links", {}):
            result["tree"].pop(Path(old).relative_to(path).as_posix(), None)
    return result


def verify_payload(path, record):
    if instance(path) != record["key"]:
        raise ValueError("the installation at this location changed")
    for file, key in record.get("files", {}).items():
        mtime = record.get("file_mtimes", {}).get(file)
        file = Path(file)
        if (not file.is_relative_to(path) or instance(file) != key
                or (mtime is not None and file.stat().st_mtime_ns != mtime)):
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
    if tree_inventory(path) != receipt["tree"] or any(digest(Path(name)) != checksum
                                                      for name, checksum in receipt["hashes"].items()):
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


def vendor_removal(kind, path, scope, record):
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
        command = [winget, "uninstall", "--id", FFMPEG_ID, "--exact", "--scope", scope,
                   "--version", saved.version, "--source", "winget", "--silent", "--disable-interactivity"]
    else:
        executable = str(registered_uninstaller(path, saved)) if saved else str(path / "uninstall.sh")
        command = [executable, "/S"] if WINDOWS else ["/bin/bash", executable]
    environment = dict(os.environ)
    if not WINDOWS:
        environment.pop("BASH_ENV", None)
        environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=environment,
                   cwd=path.parent, timeout=UNINSTALL_TIMEOUT, check=True)
    deadline = time.monotonic() + VERIFY_TIMEOUT
    while not removal_finished(kind, path, scope, record) and time.monotonic() < deadline:
        time.sleep(VERIFY_INTERVAL)
    if not removal_finished(kind, path, scope, record):
        raise ValueError("the vendor uninstaller left files or a registration")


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
    if record["method"] == "tree":
        stage = quarantine(path)
        ordinary(stage)
        if record.get("locks"):
            lock = path.parent / ".locks" / MODEL
            ordinary(lock)
            if metadata(lock):
                return False
        return not metadata(stage)
    if "registration" in record:
        saved = Registration(**record["registration"])
        return not any(entry.scope == scope and (entry.key == saved.key or registration_prefix(entry, kind) == path)
                       for entry in windows_registrations())
    return True


def manual(kind, registration):
    if kind == "ffmpeg" and registration:
        return f"If you no longer need it, run winget uninstall --id {FFMPEG_ID} --exact --scope {registration.scope}."
    if kind == "conda":
        if WINDOWS and registration:
            return "If you no longer need it, remove it in Windows Settings > Apps."
        return "If you no longer need it, follow Conda's manual uninstall instructions for this folder."
    return "If you no longer need it, you can remove this folder yourself."


def show_result(kind, path, size, *, removed=False, reason="", registration=None, incomplete=False):
    amount = f"{size:.2f} GB" if size is not None else "size unavailable"
    location = f"{LABELS[kind]} ({amount}, {path})"
    if removed:
        warning = " Update any other Amadeus copy that used this Conda." if kind == "conda" else ""
        print(f"  Removed {location}. Amadeus installed it in an earlier version and now uses its own copy.{warning}")
    else:
        print(f"  Cleanup detail for {LABELS[kind]} at {path}: {reason}", file=sys.stderr)
        explanation = ("cleanup is incomplete and will be checked on the next run" if incomplete else
                       "Amadeus could not verify this copy is safe to remove")
        warning = " Other Amadeus copies that used this Conda may need to update." if kind == "conda" and incomplete else ""
        print(f"  Kept {location} because {explanation}. {manual(kind, registration)}{warning}")


def record_outside_changes(receipt, changes, links, install, menu):
    for source, target in links.items():
        try:
            if same_link(source, target):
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


def process_removal(kind, path, scope, record, links, home):
    if record["method"] == "tree" and metadata(quarantine(path)):
        limited_tree_removal(path, record)
        return
    if kind == "conda":
        stock_conda(path, links, home, record["product"])
        for source, target in record.get("links", {}).items():
            old, new = Path(source), Path(target)
            if old.parent != path / "envs" or links.get(old) != new:
                raise ValueError("the Conda link record changed")
            if metadata(old):
                unlink_link(old, new)
    if record["method"] == "tree":
        limited_tree_removal(path, record)
    else:
        vendor_removal(kind, path, scope, record)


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
            if not metadata(path) and not record:
                continue
            ordinary(path, leaf_link=True)
            if path in links and same_link(path, links[path]):
                continue
            ordinary(path)
            if record and removal_finished(kind, path, scope, record):
                eligible[kind, path, scope] = (record, registration)
                continue
            if size is None:
                size = size_of(path)
            if kind == "ffmpeg" and registration and not record:
                discovered_portables[path] = proof(kind, path, events, registration, runtime_model, links, args.home, size)
            if not args.apply:
                raise ValueError("the final startup check did not pass")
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
                    files = resolved_model_files(runtime_model)
                    if {name.as_posix(): digest(file) for name, file in files.items()} != record["model"]:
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
                new_record = proof(kind, path, events, registration, runtime_model, links, args.home, size)
            if record and any(record.get(field) != new_record.get(field) for field in ("method", "registration")):
                raise ValueError("the original uninstall information changed")
            eligible[kind, path, scope] = (new_record, registration)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            show_result(kind, path, size, reason=str(exc), registration=registration, incomplete=bool(record))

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
            if not removal_finished(kind, path, scope, record):
                pending[str(path)] = record
                save_json(journal, pending)
                process_removal(kind, path, scope, record, links, args.home)
            if not removal_finished(kind, path, scope, record):
                raise ValueError("files or an uninstall registration remain")
            pending.pop(str(path), None)
            changes.pop(str(path), None)
            for old in record.get("links", {}):
                changes.pop(old, None)
            save_json(receipt, changes)
            save_json(journal, pending)
            show_result(kind, path, record["size"], removed=True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            if kind == "conda":
                try:
                    restore_links(path, record, links)
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
            show_result(kind, path, record["size"], reason=str(exc), registration=registration, incomplete=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("install", "home", "hf-home", "active-conda"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    for option in ("user-packages", "machine-packages", "menu"):
        parser.add_argument(f"--{option}", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--own-ffmpeg-ready", action="store_true")
    parser.add_argument("--receipts-only", action="store_true")
    args = parser.parse_args()
    try:
        cleanup(args)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print(f"  Outside cleanup could not continue: {exc}", file=sys.stderr)
        print("  Could not check the outside-install records. Any unfinished cleanup will be checked on the next run.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
