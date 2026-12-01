"""Rebase relocatable runtime prefixes for the installer and the launcher."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile


RECORDS = ("app_python.txt", "voice_python.txt", "cm_python.txt", "conda_exe.txt",
           "tools_dir.txt", "hf_home.txt", "cm_venv.txt", "conda_owned.txt")
ROOT_RECORD = "install_root.txt"
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
JUNCTION = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


def metadata(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE)


def ordinary(path):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(f"invalid runtime path: {path}")
    for part in (*reversed(path.parents), path):
        if (info := metadata(part)) and is_link(info):
            raise ValueError(f"runtime path points elsewhere: {part}")


def atomic_bytes(path, data, mode=None):
    ordinary(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".runtime-rebase-")
    stage = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        if mode is not None:
            stage.chmod(mode)
        stage.replace(path)
    finally:
        stage.unlink(missing_ok=True)


def replace_link(path, target, info):
    ordinary(path.parent)
    if getattr(info, "st_reparse_tag", None) == JUNCTION:
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        original = os.readlink(path)
        path.rmdir()
        command = ["New-Item -ItemType Junction -Path $env:AMADEUS_REPAIR_LINK "
                   "-Target $env:AMADEUS_REPAIR_TARGET -ErrorAction Stop | Out-Null"]
        environment = dict(os.environ, AMADEUS_REPAIR_LINK=str(path), AMADEUS_REPAIR_TARGET=target)
        try:
            subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", *command],
                           env=environment, check=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            environment["AMADEUS_REPAIR_TARGET"] = original
            subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", *command],
                           env=environment, check=True, timeout=30)
            raise
        return
    stage = path.with_name(path.name + ".amadeus-relocate")
    if metadata(stage):
        raise ValueError(f"runtime link staging path already exists: {stage}")
    try:
        stage.symlink_to(target, target_is_directory=path.is_dir())
        stage.replace(path)
    finally:
        stage.unlink(missing_ok=True)


def updated_bytes(data, path, source, target, *, windows):
    old, new = os.fsencode(source), os.fsencode(target)
    boundary = rb'(?=[\\/"\x27\s]|$)' if windows else rb'(?=[/"\x27\s]|$)'

    def replace_paths(text, before, after):
        token = rb'(?:' + re.escape(after) + rb'|(' + re.escape(before) + rb'))' + boundary
        return re.sub(token, lambda match: after if match[1] else match[0], text,
                      flags=re.IGNORECASE if windows else 0)

    if windows:
        def rebase(text):
            for before, after in ((old, new), (old.replace(b"\\", b"/"), new.replace(b"\\", b"/")),
                                  (old.replace(b"\\", b"\\\\"), new.replace(b"\\", b"\\\\"))):
                text = replace_paths(text, before, after)
            return text

        def quote(shebang):
            return re.sub(rb'\A#!([^"\r\n]*?\s[^"\r\n]*?pythonw?\.exe)(?=\s|$)', rb'#!"\1"',
                          shebang, flags=re.IGNORECASE)

        if path.suffix.lower() == ".exe":
            return re.sub(rb"#![^\r\n]*\r?\n(?=PK\x03\x04)",
                          lambda m: quote(rebase(m[0])) if rebase(m[0]) != m[0] else m[0], data)
        changed = rebase(data)
        return quote(changed) if changed != data and path.name.endswith("-script.py") else changed
    if old not in data:
        return data
    line, sep, rest = data.partition(b"\n")
    if line.startswith(b"#!" + old + b"/") and not line.startswith(b"#!" + new + b"/"):
        executable = re.match(rb"(/[^\r\n]*?/bin/python[0-9.]*)[ \t]*(.*)", line[2 + len(old):])
        executable = executable or re.match(rb"(/bin/python[0-9.]*)[ \t]*(.*)", line[2 + len(old):])
        if executable:
            binary = target / os.fsdecode(executable[1]).lstrip("/")
            relative = shlex.quote(os.path.relpath(binary, path.parent))
            arguments = b" " + executable[2] if executable[2] else b""
            trampoline = (b"#!/bin/sh\n'''exec' \"$(dirname \"$0\")\"/" + os.fsencode(relative)
                          + arguments + b' "$0" "$@"\n\' \'\'\'')
            return trampoline + sep + replace_paths(rest, old, new)
    wrapper = re.fullmatch(rb'#!/bin/sh\nexec "([^"\n]+)" "\$@"\n', data)
    if wrapper and wrapper[1].startswith(old + b"/") and not wrapper[1].startswith(new + b"/"):
        binary = target / os.fsdecode(wrapper[1][len(old) + 1:])
        relative = shlex.quote(os.path.relpath(binary, path.parent))
        return b'#!/bin/sh\nexec "$(dirname "$0")"/' + os.fsencode(relative) + b' "$@"\n'
    return replace_paths(data, old, new)


def set_file(path, replacement, *, undo=None, backup=None):
    info = path.lstat()
    linked = is_link(info)
    old = os.readlink(path) if linked else path.read_bytes()
    if old == replacement:
        return
    if undo is not None:
        record = {"path": str(path), "mode": stat.S_IMODE(info.st_mode), "link": linked,
                  "original": old if linked else old.hex()}
        undo.mkdir(parents=True, exist_ok=True)
        atomic_bytes(undo / f"{len(list(undo.glob('*.json')))}.json", json.dumps(record).encode(), 0o600)
    if backup is not None and not backup.exists():
        atomic_bytes(backup, old, stat.S_IMODE(info.st_mode))
    if linked:
        replace_link(path, replacement, info)
    else:
        atomic_bytes(path, replacement, stat.S_IMODE(info.st_mode))


def repair_file(path, source, target, *, windows=None, undo=None, backup=None):
    ordinary(path)
    data = path.read_bytes()
    if windows is None:
        windows = os.name == "nt"
    if b"\0" in data[:4096] and (not windows or path.suffix.lower() != ".exe"):
        return
    replaced = updated_bytes(data, path, source, target, windows=windows)
    set_file(path, replaced, undo=undo, backup=backup)


def repair_tree(root, source, target, *, undo=None, backup=None, nested=False, windows=None):
    ordinary(root)
    if not root.is_dir() or source == target:
        return
    files = set()
    if windows is None:
        windows = os.name == "nt"
    skipped = {"pkgs", ".git", "__pycache__"} | (set() if nested else {"envs"})
    for directory, dirs, names in os.walk(root):
        parent = Path(directory)
        dirs[:] = [name for name in dirs if name not in skipped]
        for name in [*dirs, *names]:
            path = parent / name
            info = path.lstat()
            if is_link(info):
                if name in dirs:
                    dirs.remove(name)
                value = os.readlink(path).removeprefix("\\\\?\\")
                original = Path(value)
                if (original.is_absolute() and original.is_relative_to(source) and ".." not in original.parts
                        and not (target.is_relative_to(source) and original.is_relative_to(target))):
                    rebased = target / original.relative_to(source)
                    set_file(path, str(rebased) if windows else os.path.relpath(rebased, parent), undo=undo)
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            extension = path.suffix.lower()
            if (extension in {".pth", ".egg-link", ".bat", ".cmd", ".ps1", ".sh", ".command"}
                    or name == "pyvenv.cfg" or parent.name.lower() in {"bin", "scripts", "conda-meta", "condabin"}):
                files.add(path)
            if parent.name == "conda-meta" and extension == ".json" and not windows:
                record = json.loads(path.read_bytes())
                for entry in (record.get("paths_data") or {}).get("paths", ()):
                    if entry.get("file_mode") == "text" and entry.get("prefix_placeholder"):
                        candidate = parent.parent / entry["_path"]
                        if candidate.is_relative_to(root) and ".." not in candidate.parts and candidate.is_file():
                            ordinary(candidate)
                            files.add(candidate)
    for path in sorted(files):
        repair_file(path, source, target, windows=windows, undo=undo,
                    backup=backup / path.relative_to(root) if backup else None)


def repair_memory_venv(venv, source, target, undo):
    config = venv / "pyvenv.cfg"
    ordinary(config)
    if not config.is_file():
        return
    data = config.read_bytes()
    home = os.fsencode(target / "bin")
    changed = re.sub(rb"(?m)^(home\s*=\s*)[^\r\n]+", lambda m: m[1] + home, data)
    changed = changed.replace(os.fsencode(source) + b"/bin/", home + b"/")
    set_file(config, changed, undo=undo)
    ordinary(venv / "bin")
    for entry in (venv / "bin").glob("python*"):
        if entry.is_symlink() and os.path.isabs(os.readlink(entry)):
            interpreter = target / "bin" / Path(os.readlink(entry)).name
            if interpreter.is_file():
                set_file(entry, os.path.relpath(interpreter, entry.parent), undo=undo)


def restore(undo):
    ordinary(undo)
    for entry in sorted(undo.glob("*.json"), key=lambda item: int(item.stem), reverse=True):
        ordinary(entry)
        backup = json.loads(entry.read_bytes())
        path = Path(backup["path"])
        if backup["link"]:
            replace_link(path, backup["original"], path.lstat())
        else:
            atomic_bytes(path, bytes.fromhex(backup["original"]), backup["mode"])
        entry.unlink()


def console_encoding():
    """The code page start_windows.bat reads app_python.txt with (the installer writes it the same way)."""
    if os.name != "nt":
        return "utf-8"
    page = 0
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Nls\CodePage") as key:
            page = int(winreg.QueryValueEx(key, "OEMCP")[0])
    except (OSError, ValueError):
        pass
    if page <= 0:
        import ctypes
        page = ctypes.windll.kernel32.GetOEMCP()
    return "utf-8" if page == 65001 else f"cp{page}"


def record_encoding(name):
    return console_encoding() if name == "app_python.txt" else "utf-8"


def decode_record(name, data):
    """app_python.txt is in the console code page on Windows; older repairs wrote UTF-8. Prefer the reading that
    names an existing path, then the console reading."""
    if os.name != "nt":
        return os.fsdecode(data.removeprefix(b"\xef\xbb\xbf")).strip()
    readings = []
    for encoding in dict.fromkeys((record_encoding(name), "utf-8")):
        try:
            readings.append(data.decode(encoding).lstrip("﻿").strip())
        except (LookupError, UnicodeDecodeError):
            continue
    if not readings:
        raise ValueError(f"unreadable runtime record: {name}")
    return next((value for value in readings if value and Path(value).exists()), readings[0])


def encode_record(name, value):
    if os.name != "nt" or name != "app_python.txt":
        return os.fsencode(value)
    try:
        return value.encode(record_encoding(name))
    except (LookupError, UnicodeEncodeError):
        return value.encode("utf-8")


def previous_root(project, current):
    records = project / ".runtime"
    marker = records / ROOT_RECORD
    ordinary(marker)
    if marker.is_file():
        value = Path(marker.read_text(encoding="utf-8-sig").strip())
        if value.is_absolute() and ".." not in value.parts:
            return value
    for name in RECORDS:
        record = records / name
        ordinary(record)
        if not record.is_file():
            continue
        value = Path(decode_record(name, record.read_bytes()))
        if not value.is_absolute() or ".." in value.parts:
            continue
        for parent in value.parents:
            if parent.name == "runtime" and metadata(current / "runtime" / value.relative_to(parent)):
                return parent.parent
    return current


def repair_install(project):
    root = project.parent
    runtime = root / "runtime"
    if project.name.casefold() != "amadeus-project" or not runtime.is_dir():
        return False
    ordinary(runtime)
    old = previous_root(project, root)
    if old != root:
        for part in ("envs", "tools", "miniconda3", "miniforge3"):
            repair_tree(runtime / part, old, root, nested=True)
        repair_tree(project / "memory_sidecar" / "venv", old, root, nested=True)
        for name in RECORDS:
            record = project / ".runtime" / name
            ordinary(record)
            if record.is_file():
                value = Path(decode_record(name, record.read_bytes()))
                if (value.is_absolute() and value.is_relative_to(old) and ".." not in value.parts
                        and not (root.is_relative_to(old) and value.is_relative_to(root))):
                    atomic_bytes(record, encode_record(name, str(root / value.relative_to(old))) + b"\n")
        links = runtime / "env_links.txt"
        ordinary(links)
        if links.is_file():
            # External aliases may still serve the original copy. This copy owns no aliases.
            atomic_bytes(links, b"")
    marker = project / ".runtime" / ROOT_RECORD
    ordinary(marker)
    if old != root or not marker.is_file():
        atomic_bytes(marker, os.fsencode(root) + b"\n")
    return old != root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("launch", "prefix", "file", "restore", "rebase"))
    parser.add_argument("values", nargs="+", type=Path)
    parser.add_argument("--unix", action="store_true", help="Use the Unix move journal format.")
    args = parser.parse_args()
    try:
        if args.action == "launch":
            repair_install(args.values[0])
        elif args.action == "restore":
            restore(args.values[0] / "undo")
        elif args.action == "file":
            path, source, target, backup = args.values
            repair_file(path, source, target, windows=True, backup=backup)
        elif args.action == "rebase":
            root, source, target = args.values
            repair_tree(root, source, target, windows=os.name == "nt" and not args.unix)
        else:
            root, source, target, journal = args.values[:4]
            if os.name == "nt" and not args.unix:
                repair_tree(root, source, target, backup=journal)
            else:
                undo = journal / "undo"
                repair_tree(root, source, target, undo=undo, windows=False)
                if len(args.values) == 5:
                    repair_memory_venv(args.values[4], source, target, undo)
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        print(f"Could not repair Amadeus's runtime paths: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
