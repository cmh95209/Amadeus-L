"""Durable recovery for an installer updating an existing checkout."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile


JOURNAL = Path("runtime/.update-transaction")
RECOVERY_SCRIPT = Path("runtime/.update-recovery.py")
RECOVERY_PYTHON = Path("runtime/.update-python")
SNAPSHOTS = tuple(map(Path, (
    "runtime/env_links.txt", "runtime/.move-journal", "runtime/.move-backups",
    "runtime/.miniforge-installing", "Amadeus-Project/.runtime",
    "Amadeus-Project/memory_sidecar/.venv_installed",
    # Moving her memory base env rewrites the memory venv's base path in place; a rollback must put it back.
    "Amadeus-Project/memory_sidecar/venv/pyvenv.cfg",
)))
# Her app window's browser profile lives in .runtime but is not a record: the window stays open during an in-app
# update and the browser locks its cache files (Sandbox v3.4.0: "Permission denied ... app-window\...\data_0" stopped
# the update at once). The snapshot skips it and a rollback leaves it where it is.
SNAPSHOT_SKIP = {Path("Amadeus-Project/.runtime"): frozenset({"app-window"})}
PART_ROOTS = (Path("runtime/envs"), Path("runtime/tools"))
PARTS = tuple(map(Path, (
    "runtime/miniconda3", "runtime/miniforge3",
    "runtime/cache/huggingface/hub/models--Qwen--Qwen3-Embedding-0.6B",
    "Amadeus-Project/frontend/node_modules", "Amadeus-Project/memory_sidecar/venv",
    "Amadeus-Project/GPT-SoVITS",
)))
PROJECTS = (Path("Amadeus-Project"), Path("Amadeus-Project/GPT-SoVITS"))
GIT_TIMEOUT_SECONDS = 120
RECOVERY_PYTHON_LIMIT_BYTES = 100_000_000
REBUILD_SUFFIX = ".amadeus-update-new"
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
REGULAR_GIT_MODES = (b"100644", b"100755")
PERSONAL_PATH = re.compile(
    r"(?:llm_server|llm_model|personality|api_key|chatgpt_model|chatgpt_reasoning)\.txt"
    r"|chatgpt_(?:auth|settings)\.json|memory_bridge\.secret",
    re.IGNORECASE if os.name == "nt" else 0,
)


class RepairBlocked(ValueError):
    pass


def info(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def link(meta):
    return stat.S_ISLNK(meta.st_mode) or bool(getattr(meta, "st_file_attributes", 0) & REPARSE)


def ordinary(path, *, leaf=False):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("the update path is invalid")
    for part in (*reversed(path.parents), path):
        if (meta := info(part)) and link(meta) and (part != path or not leaf):
            raise ValueError(f"the update path points elsewhere: {part}")


def copy_snapshot(source, target, skip=frozenset()):
    meta = source.lstat()
    if stat.S_ISLNK(meta.st_mode):
        target.symlink_to(os.readlink(source), target_is_directory=source.is_dir())
    elif link(meta) or (stat.S_ISDIR(meta.st_mode) and os.path.ismount(source)):
        raise ValueError(f"the update cannot snapshot a linked or mounted directory: {source}")
    elif stat.S_ISDIR(meta.st_mode):
        target.mkdir()
        for child in source.iterdir():
            if child.name not in skip:
                copy_snapshot(child, target / child.name)
        shutil.copystat(source, target)
    elif stat.S_ISREG(meta.st_mode):
        shutil.copy2(source, target)
    else:
        raise ValueError(f"the update cannot snapshot a special file: {source}")


def identity(path):
    meta = info(path)
    return [meta.st_dev, meta.st_ino] if meta else None


def save(folder, state):
    file = folder / "state.json"
    ordinary(file)
    fd, name = tempfile.mkstemp(dir=folder, prefix="state-")
    pending = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(file)
    finally:
        pending.unlink(missing_ok=True)


def read(folder):
    file = folder / "state.json"
    ordinary(file)
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else None


@contextmanager
def recovery_lock(install):
    path = install / "runtime/.update-recovery.lock"
    ordinary(path)
    with path.open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("another process is using the update recovery checkpoint") from exc
        yield


# Folders holding the Git and Git LFS the installer used (saved in the journal). A recovery started by the
# launcher has a plain PATH; without them a Git LFS hook in the checkout makes every checkout fail.
TOOL_PATH = []


def tool_path(executable):
    folders = [str(Path(executable).parent)] if executable and Path(executable).is_absolute() else []
    lfs = shutil.which("git-lfs")
    if lfs:
        folders.append(str(Path(lfs).parent))
    return list(dict.fromkeys(folders))


def git(executable, project, *options, optional=False):
    environment = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1", GIT_TERMINAL_PROMPT="0")
    environment["PATH"] = os.pathsep.join([*TOOL_PATH, environment.get("PATH", "")])
    if options and options[0] == "checkout":
        # Git LFS's hooks only track file locks; `git lfs checkout` below fills in the files. Skipping them keeps
        # a rollback working even when no git-lfs can be found at all.
        empty = Path(tempfile.mkdtemp(prefix="amadeus-no-hooks-"))
        options = ("-c", f"core.hooksPath={empty}", *options)
    else:
        empty = None
    try:
        run = subprocess.run([executable, "-C", str(project), *options], env=environment,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS)
    finally:
        if empty is not None:
            shutil.rmtree(empty, ignore_errors=True)
    if run.returncode and not optional:
        name = options[2] if options[0] == "-c" else options[0]
        raise ValueError(f"Git could not {name} in {project}")
    return run.stdout.decode("utf-8", errors="replace").strip() if run.returncode == 0 else ""


def repair_git(executable, project, *options, data=None):
    """Use the installer's Git and PATH, with the normal checkout filters."""
    run = subprocess.run([executable, "-C", str(project), "--literal-pathspecs", *options], input=data,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS,
                         env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0"))
    if run.returncode:
        raise ValueError(f"Git could not {options[0]} while checking the update")
    return run.stdout


def file_snapshot(path):
    def signature(meta):
        return meta.st_mode, meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns

    ordinary(path)
    before = path.lstat()
    if link(before) or not stat.S_ISREG(before.st_mode):
        raise ValueError("the working file is not a regular file")
    with path.open("rb") as stream:
        if signature(os.fstat(stream.fileno())) != signature(before):
            raise ValueError("the working file changed")
        contents = stream.read()
    if signature(path.lstat()) != signature(before):
        raise ValueError("the working file changed")
    return contents, signature(before)


def repair_candidate(run, project, head, target, status, name):
    relative = Path(name)
    if (status != b" M" or relative.anchor or ".." in relative.parts or
            any(part.lower() == ".git" for part in relative.parts)):
        return None
    old_entry = run("ls-tree", "-z", head, "--", name)
    if not old_entry:
        return None
    old_mode, _, old_blob = old_entry.partition(b"\t")[0].split()
    if old_mode not in REGULAR_GIT_MODES:
        return None
    index = run("ls-files", "--stage", "-z", "--", name)
    if index != old_mode + b" " + old_blob + b" 0\t" + os.fsencode(name) + b"\0":
        return None
    for options in ((), ("--cached",)):
        attr = run("check-attr", *options, "-z", "filter", "--", name)
        if attr.split(b"\0")[2] == b"lfs":
            return None
    try:
        snapshot = file_snapshot(project / relative)
    except (OSError, ValueError):
        return None
    contents = snapshot[0]
    original = run("cat-file", "blob", old_blob.decode("ascii"))
    if contents == original:
        return snapshot
    if b"\0" not in contents and contents.replace(b"\r\n", b"\n") == original.replace(b"\r\n", b"\n"):
        return snapshot
    entry = run("ls-tree", "-z", target, "--", name)
    if entry.split(b" ", 1)[0] in REGULAR_GIT_MODES:
        target_blob = run("rev-parse", "--verify", f"{target}:{name}").strip()
        if run("hash-object", f"--path={name}", "--stdin", data=contents).strip() == target_blob:
            return snapshot
    return None


def classify_dirty(executable, project, head, target):
    def run(*options, data=None):
        return repair_git(executable, project, *options, data=data)

    head = run("rev-parse", "--verify", "--end-of-options", f"{head}^{{commit}}").strip().decode("ascii")
    target = run("rev-parse", "--verify", "--end-of-options", f"{target}^{{commit}}").strip().decode("ascii")
    if run("rev-parse", "--verify", "HEAD").strip() != head.encode("ascii"):
        raise RepairBlocked("The installed revision changed during the update check.")
    status = run("status", "--porcelain", "-z", "--untracked-files=no", "--ignore-submodules=none")
    safe, unsafe = {}, []
    records = iter(filter(None, status.split(b"\0")))
    for record in records:
        flags, name = record[:2], os.fsdecode(record[3:])
        if any(flag in b"RC" for flag in flags):
            unsafe.extend((name, os.fsdecode(next(records))))
            continue
        if (flags not in (b"AA", b"DD") and all(flag in b" MADT" for flag in flags) and
                PERSONAL_PATH.fullmatch(name.rsplit("/", 1)[-1])):
            continue
        snapshot = repair_candidate(run, project, head, target, flags, name)
        if snapshot is None:
            unsafe.append(name)
        else:
            safe[name] = snapshot
    return safe, unsafe


def report_unsafe(project, unsafe):
    print("Files with local changes that need your attention:")
    for name in unsafe:
        print(f"  {ascii(name)}")
    print("Back up the listed files and any staged changes first. To restore them from the installed revision, run:")
    if os.name == "nt":
        def quote(value):
            return "'" + value.replace("'", "''") + "'"

        command = r'& "$HOME\.amadeus-tools\git\cmd\git.exe"'
    else:
        quote = shlex.quote
        command = '"$HOME/.amadeus-tools/git/bin/git"'
    paths = " ".join(quote(name) for name in unsafe)
    print(f"  {command} -C {quote(str(project))} --literal-pathspecs restore --source=HEAD --staged --worktree -- {paths}")


def check_dirty(executable, project, head, target):
    safe, unsafe = classify_dirty(executable, project, head, target)
    if unsafe:
        report_unsafe(project, unsafe)
        raise RepairBlocked("This folder has unsaved local changes.")
    return safe


def repair_checkout(executable, project, head, target, folder, saved, activate):
    candidates = check_dirty(executable, project, head, target)
    for name, (contents, signature) in candidates.items():
        backup = folder / "checkout-repair" / name
        ordinary(backup)
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open("xb") as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        backup.chmod(stat.S_IMODE(signature[0]))
    saved["repaired_paths"] = list(candidates)
    activate()
    try:
        latest = check_dirty(executable, project, head, target)
    except RepairBlocked:
        raise
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise RepairBlocked(f"Could not confirm the files were unchanged during repair: {exc}") from exc
    if latest != candidates:
        changed = sorted(name for name in candidates.keys() | latest.keys() if candidates.get(name) != latest.get(name))
        raise RepairBlocked("Files changed during repair: " + ", ".join(map(ascii, changed)))
    if candidates:
        repair_git(executable, project, "checkout", "--", *candidates)
        for name in candidates:
            print(f"Restored {ascii(name)} before updating Amadeus.")


def checkout_state(executable, project, target=None):
    ordinary(project / ".git")
    if not (project / ".git").is_dir():
        return None
    commit = git(executable, project, "rev-parse", "--verify", "HEAD^{commit}")
    branch = git(executable, project, "symbolic-ref", "-q", "HEAD", optional=True)
    worktree = git(executable, project, "stash", "create", "Amadeus before installer update")
    saved = {"commit": commit, "branch": branch, "worktree": worktree}
    if target:
        saved.update(arrivals(executable, project, commit, target))
    return saved


def arrivals(executable, project, commit, target):
    """Files the new version adds that are not on disk yet, and the folders they would create. A failed update can
    leave them behind as untracked files (WSL v3.4.0 test: one missing Git LFS download), and Git then refuses every
    later update ("untracked working tree files would be overwritten"); restore_checkout removes exactly these."""
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", target):
        raise ValueError("the update target commit is invalid")
    added = git(executable, project, "diff", "--name-only", "--no-renames", "-z", "--diff-filter=A", commit, target,
                optional=True)
    files, folders = [], set()
    for name in filter(None, added.split("\0")):
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or relative.parts[:1] == (".git",):
            continue
        if info(project / relative) is None:
            files.append(relative.as_posix())
            folders.update(parent.as_posix() for parent in relative.parents
                           if parent != Path(".") and info(project / parent) is None)
    return {"arrivals": files, "arrival_folders": sorted(folders)}


def remove_arrivals(project, saved):
    """Best effort: a leftover that cannot be removed must not stop the rest of the rollback."""
    for name in saved.get("arrivals", ()):
        path = project / name
        try:
            ordinary(path, leaf=True)
            meta = info(path)
            if meta and not stat.S_ISDIR(meta.st_mode):
                path.unlink()
        except (OSError, ValueError) as exc:
            print(f"Could not remove {name} from the failed update: {exc}", file=sys.stderr)
    for name in sorted(saved.get("arrival_folders", ()), key=lambda name: len(Path(name).parts), reverse=True):
        path = project / name
        try:
            ordinary(path)
            meta = info(path)
            if meta and stat.S_ISDIR(meta.st_mode) and not any(path.iterdir()):
                path.rmdir()
        except (OSError, ValueError) as exc:
            print(f"Could not remove the folder {name} from the failed update: {exc}", file=sys.stderr)


def prepare_recovery_python(install):
    """Keep the recovery interpreter outside any directory it may need to restore."""
    if os.name != "nt":
        return
    folder = install / RECOVERY_PYTHON
    ordinary(folder)
    interpreter = folder / "python.exe"
    if interpreter.is_file():
        ordinary(interpreter)
        probe = subprocess.run([str(interpreter), "-I", "-S", "-B", "-c", "import argparse, ctypes, shutil, subprocess"],
                               capture_output=True, timeout=GIT_TIMEOUT_SECONDS)
        if probe.returncode == 0:
            return
    stage = folder.with_name(folder.name + ".new")
    ordinary(stage)
    if stage.is_dir():
        shutil.rmtree(stage)
    stage.mkdir()
    prefix = Path(sys.base_prefix)
    dependencies = ("vcruntime*.dll", "msvcp*.dll", "ffi*.dll", "libffi*.dll", "zlib*.dll",
                    "libcrypto*.dll", "libssl*.dll", "libbz2*.dll", "liblzma*.dll", "sqlite3.dll")
    libraries = [source for directory in (prefix, prefix / "Library/bin")
                 for pattern in dependencies for source in directory.glob(pattern)]
    for source in (prefix / "python.exe", *prefix.glob("python*.dll"), prefix / "DLLs", *libraries):
        if source.exists():
            ordinary(source)
            destination = stage / source.name
            if not destination.exists():
                copy_snapshot(source, destination)
    lib = stage / "Lib"
    lib.mkdir()
    for source in (prefix / "Lib").iterdir():
        if source.name not in {"site-packages", "__pycache__", "test", "idlelib", "tkinter", "ensurepip", "turtledemo"}:
            copy_snapshot(source, lib / source.name)
    if sum(path.stat().st_size for path in stage.rglob("*") if path.is_file()) >= RECOVERY_PYTHON_LIMIT_BYTES:
        shutil.rmtree(stage)
        raise ValueError("the independent recovery interpreter exceeds its size limit")
    if folder.is_dir():
        shutil.rmtree(folder)
    stage.rename(folder)


def begin(install, owner, executable, target=None, repair=False):
    folder = install / JOURNAL
    ordinary(folder)
    folder.mkdir(parents=True)
    TOOL_PATH[:] = tool_path(executable)
    state = {"install": str(install), "owner": owner, "phase": "preparing",
             "git": executable, "tool_path": TOOL_PATH[:], "checkouts": [], "snapshots": [], "moves": []}
    save(folder, state)
    for rel in PROJECTS:
        saved = checkout_state(executable, install / rel, target if rel == PROJECTS[0] else None)
        state["checkouts"].append(saved)
        save(folder, state)
        if saved and saved["worktree"]:
            git(executable, install / rel, "update-ref", "refs/amadeus/installer-rollback", saved["worktree"])
    if state["checkouts"][0] is None:
        raise ValueError("the original Amadeus checkout could not be recorded")
    targets = list(SNAPSHOTS)
    for rel, saved in zip(PROJECTS, state["checkouts"]):
        if saved:
            targets.extend(rel / ".git" / name for name in ("config", "index"))
    library = folder / "original"
    library.mkdir()
    for rel in targets:
        source = install / rel
        backup = library / rel
        ordinary(source)
        if source.exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            copy_snapshot(source, backup, SNAPSHOT_SKIP.get(rel, frozenset()))
        state["snapshots"].append({"path": rel.as_posix(), "backup": identity(backup)})

    def activate():
        state["phase"] = "active"
        save(folder, state)

    if repair:
        saved = state["checkouts"][0]
        try:
            repair_checkout(executable, install / PROJECTS[0], saved["commit"], target, folder, saved, activate)
        except RepairBlocked:
            # No checkout was run. Leaving recovery active here would discard the newly detected edit.
            state["phase"] = "preparing"
            save(folder, state)
            raise
    else:
        activate()


def record_move(install, role, source, target, mode):
    folder = install / JOURNAL
    state = read(folder)
    if not state or state["phase"] != "active":
        raise ValueError("the update journal is not active")
    ordinary(target)
    if mode not in {"copy", "shared", "swap"} or not managed_move_target(install, target):
        raise ValueError("the update move must preserve its source and use a managed destination")
    index = len(state["moves"])
    stage = target.with_name(target.name + (REBUILD_SUFFIX if mode == "swap" else ".amadeus-moving"))
    previous = (folder / "moves" / f"{index}-previous" if mode == "swap"
                else target.with_name(target.name + ".amadeus-previous"))
    for path in (stage, previous):
        ordinary(path)
        if info(path):
            raise ValueError(f"a staging path already exists: {path}")
    state["moves"].append({"part": role, "source": str(source), "target": str(target), "mode": mode,
                           "original": identity(target)})
    save(folder, state)


def swap_part(install, target):
    folder = install / JOURNAL
    state = read(folder)
    if not state or state["phase"] != "active" or not managed_move_target(install, target):
        raise ValueError("the update has no active replacement for this path")
    for index, move in reversed(list(enumerate(state["moves"]))):
        if move["mode"] == "swap" and Path(move["target"]) == target:
            break
    else:
        raise ValueError("the replacement was not journaled")
    stage = target.with_name(target.name + REBUILD_SUFFIX)
    previous = folder / "moves" / f"{index}-previous"
    for path in (target, stage, previous):
        ordinary(path)
    if not stage.is_dir() or identity(target) != move["original"] or info(previous):
        raise ValueError(f"the original or replacement changed before the swap: {target}")
    previous.parent.mkdir(exist_ok=True)
    if move["original"]:
        target.rename(previous)
    try:
        stage.rename(target)
    except OSError:
        if move["original"] and not info(target):
            previous.rename(target)
        raise


def alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        open_process = kernel.OpenProcess
        open_process.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        open_process.restype = wintypes.HANDLE
        handle = open_process(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() == 5       # access denied, assume active
        try:
            return kernel.WaitForSingleObject(wintypes.HANDLE(handle), 0) != 0
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def managed_move_target(install, path):
    relative = path.relative_to(install) if path.is_relative_to(install) else None
    if relative in PARTS:
        return True
    return (relative is not None and ".." not in relative.parts
            and any(relative != root and relative.is_relative_to(root) for root in PART_ROOTS))


def undo_moves(install, folder, state):
    discarded = folder / "moves"
    ordinary(discarded)
    discarded.mkdir(exist_ok=True)
    for i, move in reversed(list(enumerate(state["moves"]))):
        if move.get("restored"):
            continue
        target = Path(move["target"])
        if not managed_move_target(install, target):
            raise ValueError("the update journal contains an unexpected move destination")
        swap = move["mode"] == "swap"
        stage = target.with_name(target.name + (REBUILD_SUFFIX if swap else ".amadeus-moving"))
        previous = (discarded / f"{i}-previous" if swap else target.with_name(target.name + ".amadeus-previous"))
        ordinary(previous)
        original = move["original"]
        if original and identity(target) != original and identity(previous) != original:
            raise ValueError(f"the original update part is missing: {target}")
        for kind, source in (("target", target), ("stage", stage)):
            displaced = discarded / f"{i}-{kind}"
            ordinary(source)
            ordinary(displaced)
            if info(source) and (source != target or identity(target) != original):
                if info(displaced):
                    raise ValueError(f"a move destination changed during recovery: {source}")
                source.rename(displaced)
        if original and identity(target) != original:
            previous.rename(target)
        move["restored"] = True
        save(folder, state)


def restore_snapshots(install, folder, state, *, git_files=False):
    allowed = set(SNAPSHOTS)
    allowed.update(rel / ".git" / name for rel in PROJECTS for name in ("config", "index"))
    discarded = folder / "discard"
    ordinary(discarded)
    discarded.mkdir(exist_ok=True)
    for i, entry in reversed(list(enumerate(state["snapshots"]))):
        rel = Path(entry["path"])
        if rel not in allowed:
            raise ValueError("the update journal contains an unexpected snapshot path")
        if git_files != (".git" in rel.parts) or entry.get("restored"):
            continue
        destination = install / rel
        source = folder / "original" / rel
        previous = discarded / str(i)
        for path in (destination, source, previous):
            ordinary(path)
        expected = entry["backup"]
        if rel in SNAPSHOT_SKIP:
            restore_folder_around(destination, source, previous, expected, SNAPSHOT_SKIP[rel], entry, folder, state)
        elif expected and not source.exists():
            if identity(destination) != expected:
                raise ValueError(f"the original snapshot is missing: {destination}")
        else:
            if info(destination):
                if info(previous):
                    raise ValueError(f"the update path changed during recovery: {destination}")
                destination.rename(previous)
            if expected:
                if identity(source) != expected:
                    raise ValueError(f"the update snapshot changed: {destination}")
                destination.parent.mkdir(parents=True, exist_ok=True)
                source.rename(destination)
        entry["restored"] = True
        save(folder, state)


def restore_folder_around(destination, source, previous, expected, keep, entry, folder, state):
    """Restore a snapshot folder child by child, leaving the `keep` children (never snapshotted) in place: the folder
    itself cannot be renamed while a browser holds files in it. Safe to re-run after an interruption."""
    if not entry.get("cleared"):
        if expected and identity(source) != expected:
            raise ValueError(f"the update snapshot changed: {destination}")
        previous.mkdir(exist_ok=True)
        if info(destination):
            for child in list(destination.iterdir()):
                if child.name not in keep:
                    ordinary(child, leaf=True)
                    if info(previous / child.name):
                        raise ValueError(f"the update path changed during recovery: {child}")
                    child.rename(previous / child.name)
        entry["cleared"] = True
        save(folder, state)
    if expected:
        destination.mkdir(parents=True, exist_ok=True)
        for child in list(source.iterdir()):
            ordinary(child, leaf=True)
            child.rename(destination / child.name)


def restore_checkout(executable, project, saved):
    if not saved:
        return
    ordinary(project / ".git")
    commit, branch, worktree = (saved[key] for key in ("commit", "branch", "worktree"))
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit):
        raise ValueError("the original checkout commit is invalid")
    git(executable, project, "checkout", "--detach", "--force", commit)
    if branch:
        if not branch.startswith("refs/heads/"):
            raise ValueError("the original checkout branch is invalid")
        git(executable, project, "update-ref", branch, commit)
        git(executable, project, "symbolic-ref", "HEAD", branch)
    git(executable, project, "lfs", "checkout", optional=True)
    if worktree:
        if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", worktree):
            raise ValueError("the original worktree receipt is invalid")
        git(executable, project, "stash", "apply", "--index", worktree)
    remove_arrivals(project, saved)


def discard_journal(folder):
    finished = folder.with_name(f"{folder.name}.finished")
    ordinary(finished)
    if info(finished):
        shutil.rmtree(finished)
    folder.rename(finished)
    try:
        shutil.rmtree(finished)
    except OSError as exc:
        print(f"Could not clear the completed update backup: {exc}", file=sys.stderr)


def drop_rollback_refs(install, state):
    for rel, saved in zip(PROJECTS, state["checkouts"]):
        if saved and saved["worktree"]:
            try:
                git(state["git"], install / rel, "update-ref", "-d", "refs/amadeus/installer-rollback",
                    saved["worktree"], optional=True)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f"Could not clear the temporary checkout reference: {exc}", file=sys.stderr)


def finish_commit(install, folder, state):
    discarded = folder / "moves"
    ordinary(discarded)
    discarded.mkdir(exist_ok=True)
    for index, move in enumerate(state["moves"]):
        target = Path(move["target"])
        if not managed_move_target(install, target):
            raise ValueError("the update journal contains an unexpected move destination")
        if move["mode"] == "swap":
            stage = target.with_name(target.name + REBUILD_SUFFIX)
            ordinary(stage)
            if info(stage):
                stage.rename(discarded / f"{index}-unused-stage")
            continue
        if not move["original"]:
            continue
        previous = target.with_name(target.name + ".amadeus-previous")
        ordinary(previous)
        if info(previous):
            if identity(previous) != move["original"]:
                raise ValueError(f"the previous update part changed: {previous}")
            previous.rename(discarded / f"{index}-retired")


def recover(install, owner=None):
    folder = install / JOURNAL
    ordinary(folder)
    if not folder.is_dir():
        return False
    state = read(folder)
    if state and state["install"] != str(install):
        raise ValueError("this unfinished update belongs to a different folder")
    if state and state["owner"] != owner and alive(state["owner"]):
        raise ValueError("an installer is still updating this folder")
    if state:
        TOOL_PATH[:] = [*state.get("tool_path", ()), *tool_path(state.get("git"))]
    if state and state["phase"] == "active":
        undo_moves(install, folder, state)
        restore_snapshots(install, folder, state)
        for rel, saved in reversed(list(zip(PROJECTS, state["checkouts"]))):
            if saved and not saved.get("restored"):
                restore_checkout(state["git"], install / rel, saved)
                for name in saved.get("repaired_paths", ()):
                    backup = folder / "checkout-repair" / name
                    destination = install / rel / name
                    ordinary(backup)
                    ordinary(destination)
                    shutil.copy2(backup, destination)
                saved["restored"] = True
                save(folder, state)
        restore_snapshots(install, folder, state, git_files=True)
        print("The update did not finish. Restored Amadeus's previous checkout, records, and moved parts.")
    if state and state["phase"] == "committed":
        finish_commit(install, folder, state)
    if state:
        drop_rollback_refs(install, state)
    discard_journal(folder)
    return bool(state and state["phase"] == "active")


def commit(install):
    folder = install / JOURNAL
    state = read(folder)
    if not state or state["phase"] != "active":
        raise ValueError("the update has no active recovery journal")
    state["phase"] = "committed"
    save(folder, state)
    finish_commit(install, folder, state)
    drop_rollback_refs(install, state)
    discard_journal(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare-python", "check-dirty", "begin", "move", "stage", "swap", "commit", "recover"))
    parser.add_argument("install", type=Path)
    parser.add_argument("values", nargs="*")
    args = parser.parse_args()
    try:
        ordinary(args.install)
        if args.action == "check-dirty":
            executable, head, target = args.values
            check_dirty(executable, args.install / PROJECTS[0], head, target)
            return 0
        with recovery_lock(args.install):
            if args.action == "prepare-python":
                prepare_recovery_python(args.install)
            elif args.action == "begin":
                begin(args.install, int(args.values[0]), args.values[1], *args.values[2:3],
                      repair=args.values[3:] == ["repair"])
            elif args.action == "move":
                part, source, target, mode = args.values
                record_move(args.install, part, Path(source), Path(target), mode)
            elif args.action == "stage":
                target = Path(args.values[0])
                record_move(args.install, target.name, target.with_name(target.name + REBUILD_SUFFIX), target, "swap")
            elif args.action == "swap":
                swap_part(args.install, Path(args.values[0]))
            elif args.action == "commit":
                commit(args.install)
            else:
                recover(args.install, int(args.values[0]) if args.values else None)
    except RepairBlocked as exc:
        print(exc)
        return 1
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        print(f"Amadeus update recovery could not finish: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
