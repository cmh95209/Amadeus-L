"""Optional, local-only download. Never write into the main model's installation."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

# ---- TUNABLES ---------------------------------------------------------------
REVISION = "4a181094d1b6addfaa3a0956f78e7ab2aa406a0c"
MODEL_BYTES = 1846240576
MODEL_SHA = "073313d92b53b0ac8193db6e906cb3c78a98183d244b15b7b8f5426115c6738c"
SOURCE = f"https://huggingface.co/LiquidAI/d1-2B-GGUF/resolve/{REVISION}/"
CHUNK = 1024 * 1024
TIMEOUT = 45
# -----------------------------------------------------------------------------
_TABLE = json.loads((Path(__file__).resolve().parents[1] / "scripts" /
                     "local_llm_tiers.json").read_text(encoding="utf-8"))
RELEASE = _TABLE["llama_cpp"]["release"]
_lock = threading.Lock()
_status = {"state": "idle", "percent": 0}


def package():
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine == "arm64":
        return _TABLE["llama_cpp"]["builds"]["metal-arm64"]["files"][0]
    if machine in ("amd64", "x86_64") and sys.platform in ("win32", "linux"):
        key = "linux" if sys.platform == "linux" else "llama_cpp"
        return _TABLE[key]["builds"]["vulkan"]["files"][0]
    return None


def shared_exe(cfg):
    if cfg.get("server_ok") and cfg.get("llama_release") == RELEASE:
        exe = Path(cfg.get("server_exe") or "")
        if exe.is_absolute() and exe.is_file() and exe.name in ("llama-server", "llama-server.exe"):
            return exe
    return None


def runtime_dir(home):
    return home / "runtime" / RELEASE


def local_exe(home):
    name = "llama-server.exe" if os.name == "nt" else "llama-server"
    folder = runtime_dir(home)
    nested = folder / ("llama-" + RELEASE) / name
    return nested if nested.is_file() else folder / name


def _progress(state, percent=0):
    with _lock:
        _status.update(state=state, percent=percent)


def status():
    with _lock:
        return dict(_status, supported=package() is not None)


def _fetch(url, path, size, sha, start, end):
    digest = hashlib.sha256()
    count = 0
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response, path.open("xb") as out:
        if not response.geturl().startswith("https://"):
            raise ValueError("insecure redirect")
        while chunk := response.read(CHUNK):
            count += len(chunk)
            if count > size:
                raise ValueError("oversize download")
            digest.update(chunk)
            out.write(chunk)
            _progress("downloading", start + (end - start) * count // size)
    if count != size or digest.hexdigest() != sha:
        raise ValueError("download verification failed")


def _runtime(home, temp, asset):
    name = asset["name"]
    archive = temp / name
    _fetch(f"https://github.com/ggml-org/llama.cpp/releases/download/{RELEASE}/{name}",
           archive, asset["bytes"], asset["sha256"], 0, 5)
    target = runtime_dir(home)
    unpacked = runtime_dir(temp)
    unpacked.mkdir(parents=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(unpacked)
    else:
        with tarfile.open(archive, "r:gz") as t:
            t.extractall(unpacked, filter="data")
    if not local_exe(temp).is_file() or not os.access(local_exe(temp), os.X_OK):
        raise ValueError("server missing")
    # Minimal Linux systems (including WSL) may lack OpenMP. Match
    # install_linux.sh, using the library from our own conda environment.
    if sys.platform == "linux":
        library = Path(sys.prefix) / "lib" / "libgomp.so.1"
        destination = local_exe(temp).parent / library.name
        if library.is_file() and not destination.exists():
            shutil.copyfile(library, destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    unpacked.rename(target)


def _install():
    import decision_server as server

    home = server.home()
    home.mkdir(parents=True, exist_ok=True)
    model = server.model_path()
    runtime = not (server.exe_path("card").is_file() or server.exe_path("processor").is_file())
    required = (0 if model.is_file() else MODEL_BYTES) + (512 if runtime else 16) * CHUNK
    if shutil.disk_usage(home).free < required:
        raise OSError("disk space")
    with tempfile.TemporaryDirectory(dir=home, prefix=".install-") as folder:
        temp = Path(folder)
        if runtime:
            _runtime(home, temp, package())
        if not model.is_file():
            part = temp / "model.part"
            _fetch(SOURCE + server.MODEL_FILE, part, MODEL_BYTES, MODEL_SHA, 5 if runtime else 0, 99)
            model.parent.mkdir(parents=True, exist_ok=True)
            part.replace(model)
    server.apply(server.load_choice())


def _worker():
    try:
        _install()
    except Exception as exc:
        print(f"[Amadeus] Decision download failed ({type(exc).__name__})")
        _progress("failed")
    else:
        _progress("done", 100)


def start():
    import decision_server as server

    with _lock:
        if _status["state"] == "downloading" or not package() or server.installed():
            return False
        _status.update(state="downloading", percent=0)
    try:
        threading.Thread(target=_worker, daemon=True, name="decision-download").start()
    except RuntimeError:
        _progress("failed")
        return False
    return True
