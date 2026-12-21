"""The decision model's server (llama-server with d1-2B), run by the app.

The decision model answers typed questions ("which of these files is the
user's message about?") with probabilities; decision_engine.py is its
client. This module starts and stops its llama-server, on the graphics card
(shared runtime) or on the processor (GPU layers disabled), while Amadeus keeps
running: Settings -> Preferences -> "File recall check" switches it on Save,
with no backend restart. Whenever it is not "ready" (loading, switching,
failed, off), the client answers None and recall uses the embedder alone.

Files: the installed chat runtime or a verified fallback in decision_model/runtime/
and decision_model/model/d1-2B-Q8_0.gguf (AMADEUS_DECISION_HOME
points elsewhere for development). Missing files = "not_installed".

States: "not_installed" / "off" / "loading" / "ready" / "failed", plus the
device ("card" | "processor"), a note (why, in words) and since.

Her built-in model comes first: a judge on the card waits while her model
loads, checks the free card memory, and stops while her model is unloaded
(Settings "unload" frees the card for a game); it starts again when her
model loads. A judge on the processor stays.
"""
from __future__ import annotations

import atexit
import json
import os
import signal
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import timing
import decision_install

# ---- TUNABLES ----------------------------------------------------------------
PORT_START = 8092          # the first port tried (her model is on 8091)
PORT_TRIES = 40            # ports tried after it
CTX = 4096                 # -c
CARD_NEED_GB = 2.9         # the judge on the card (model + working space, measured)
CARD_MARGIN_GB = 0.5       # extra free card memory required on top
RAM_FLOOR_GB = 16          # under this much memory, auto = off (Embedder only)
RAM_FLOOR_REPORTED_GB = 13.5   # what a "16 GB" PC may report (about 13.9 GB with 2 GB kept for
                               # built-in graphics); a real 12 GB PC reports about 11.8 GB
CARD_MIN_TOTAL_GB = 16     # auto puts the judge on the card from this card size up
CARD_TOTAL_SLACK_GB = 0.5  # a "16 GB" card reports 15.99 GB
CARD_TIERS = ("16-23", "24-plus")   # built-in model tiers that mean a 16 GB+ card
THREADS = None             # processor threads; None = max(2, cores // 2)
LOAD_TIMEOUT_S = 180       # start -> /health 200
HER_MODEL_WAIT_S = None    # the longest wait while her built-in model loads; None = her own
                           # load limit (builtin_server.LOAD_TIMEOUT_S)
HER_MODEL_WAIT_FALLBACK_S = 900   # used when her limit cannot be read
WARMUP_TIMEOUT_S = 60      # the first answer is slow (2-9 s on the card)
HEALTH_TIMEOUT_S = 2.0     # one /health check
POLL_S = 0.5               # loading checks
WATCH_POLL_S = 2.0         # how often a ready server is checked for a crash
MODEL_FILE = "d1-2B-Q8_0.gguf"
ALIAS = "decision"
SETTING_FILE = "decision_device.txt"   # next to memory.db, like the other Preferences
CHOICES = ("auto", "card", "processor", "off")
DEFAULT_CHOICE = "auto"
# ------------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_FILE = PROJECT_ROOT / "logs" / "decision.log"

PAUSED_NOTE = "paused while her model is unloaded"

_lock = threading.RLock()
_state = {"state": "off", "device": "", "note": "", "since": 0.0, "log": "", "port": 0}
_proc: subprocess.Popen | None = None
_session_choice = None
_gen = 0              # bumped by every apply / pause / stop; an older worker quits
_paused = False       # a card judge stopped while her model is unloaded
_started = False      # start_at_launch ran (her model's events count from then on)
_recommended: str | None = None   # the auto rule, worked out once per run
_shutting_down = False  # the app is exiting: nothing starts any more
_exit_registered = False
# Every llama-server started and not yet stopped, and the starts that are
# between their check and Popen's return: the exit handler waits for those
# and stops them all, so quitting mid-start or right after a Save leaves
# no server behind.
_spawned: set = set()
_starting = 0
_start_settled = threading.Condition(_lock)
EXIT_START_WAIT_S = 5.0     # how long the exit waits for a start in progress


# ---------- files and setting ----------

def home() -> Path:
    raw = os.environ.get("AMADEUS_DECISION_HOME", "").strip()
    return Path(raw) if raw else PROJECT_ROOT / "decision_model"


def _exe_name() -> str:
    return "llama-server.exe" if os.name == "nt" else "llama-server"


def exe_path(device: str) -> Path:
    if not os.environ.get("AMADEUS_DECISION_HOME", "").strip():
        shared = decision_install.shared_exe(_builtin_config())
        return shared or decision_install.local_exe(home())
    local = decision_install.local_exe(home())
    if local.is_file():
        return local
    return home() / ("vulkan" if device == "card" else "cpu") / _exe_name()


def model_path() -> Path:
    return home() / "model" / MODEL_FILE


def installed() -> bool:
    """The model and at least one llama-server build are in place."""
    return model_path().is_file() and (exe_path("processor").is_file()
                                       or exe_path("card").is_file())


def setting_path() -> str:
    """decision_device.txt next to memory.db (the youtube.py pattern)."""
    import memory as store
    return os.path.join(os.path.dirname(os.path.abspath(store.PATH_TO_MEMORY)), SETTING_FILE)


def load_choice() -> str:
    try:
        with open(setting_path(), "r", encoding="utf-8") as fh:
            value = fh.read().strip().lower()
    except OSError:
        return DEFAULT_CHOICE
    return value if value in CHOICES else DEFAULT_CHOICE


def save_choice(choice) -> str:
    cleaned = str(choice or "").strip().lower()
    if cleaned not in CHOICES:
        raise ValueError(f"choice must be one of: {', '.join(CHOICES)}")
    path = setting_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(cleaned)
    return cleaned


# ---------- the auto rule ----------

def _ram_gb() -> float | None:
    """Total memory of this PC in GB, or None."""
    try:
        import psutil
        return psutil.virtual_memory().total / 1024 ** 3
    except Exception:
        pass
    try:
        if os.name == "nt":
            import ctypes

            class _Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = _Status()
            st.dwLength = ctypes.sizeof(_Status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return st.ullTotalPhys / 1024 ** 3
            return None
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except Exception:
        return None


def _builtin_config() -> dict:
    """Her built-in model's settings (the test option's pretend card first)."""
    try:
        import builtin_llm
        import builtin_server
        return builtin_server.override_config() or builtin_llm.load_config() or {}
    except Exception:
        return {}


def recommended(memory=None, ram_gb=None, cfg=None) -> str:
    """What "auto" means on this PC: "card", "processor" or "off".
    memory = (used GB, total GB) of the card (default: measured)."""
    ram = ram_gb if ram_gb is not None else _ram_gb()
    if ram is not None and ram < RAM_FLOOR_REPORTED_GB:
        return "off"
    cfg = cfg if cfg is not None else _builtin_config()
    tier = str(cfg.get("tier") or "")
    try:
        import builtin_server
        pretend = builtin_server.override_config() is not None
    except Exception:
        pretend = False
    if pretend and tier:
        # The launcher's --simulate-vram-gb: the pretend card's tier wins.
        return "card" if tier in CARD_TIERS else "processor"
    mem = memory if memory is not None else timing.gpu_memory()
    if mem is not None:
        total = float(mem[1])
        return "card" if total + CARD_TOTAL_SLACK_GB >= CARD_MIN_TOTAL_GB else "processor"
    return "card" if tier in CARD_TIERS else "processor"


def _recommended_once() -> str:
    global _recommended
    if _recommended is None:
        _recommended = recommended()
    return _recommended


def threads() -> int:
    if THREADS:
        return int(THREADS)
    return max(2, (os.cpu_count() or 4) // 2)


def server_command(device: str, port: int) -> list[str]:
    cmd = [str(exe_path(device)), "-m", str(model_path()),
           "--host", "127.0.0.1", "--port", str(port), "--alias", ALIAS,
           "-c", str(CTX), "-np", "1",
           # System One evaluates the entire input in a single physical batch.
           "-b", str(CTX), "-ub", str(CTX)]
    if device == "card":
        cmd += ["-ngl", "99"]
    else:
        n = str(threads())
        # Zero layers alone still reserves GPU buffers in a shared GPU build.
        cmd += ["-ngl", "0", "--device", "none", "--no-op-offload",
                "--no-kv-offload", "-t", n, "-tb", n]
    return cmd


# ---------- status ----------

def status() -> dict:
    with _lock:
        out = dict(_state)
    out["choice"] = load_choice()
    out["installed"] = installed()
    out["recommended"] = _recommended_once()
    if not out["installed"] and out["state"] not in ("loading", "ready"):
        out["state"] = "not_installed"
    return out


def url() -> str | None:
    """The server's address while it is ready, else None."""
    with _lock:
        if _state["state"] == "ready" and _state["port"]:
            return f"http://127.0.0.1:{_state['port']}"
    return None


def device() -> str:
    with _lock:
        return _state["device"]


def state() -> str:
    """The state alone (cheap: no file or card checks)."""
    with _lock:
        return _state["state"]


def _set(state: str, device: str | None = None, note: str | None = None, **extra) -> None:
    _state["state"] = state
    if device is not None:
        _state["device"] = device
    if note is not None:
        _state["note"] = note
    if state != "ready":
        _state["port"] = 0
    if state != "failed":
        _state["log"] = ""
    _state.update(extra)
    _state["since"] = time.time()


def _set_if(gen: int, state: str, device: str | None = None, note: str | None = None,
            **extra) -> bool:
    with _lock:
        if gen != _gen:
            return False
        _set(state, device, note, **extra)
        return True


# ---------- switching ----------

def set_choice(choice) -> dict:
    """Save the choice (ValueError for an unknown one) and apply it in the
    background. Messages keep working meanwhile (the client sees "not
    ready"). Saving and applying are one step, so two quick Saves leave
    the file and the running choice the same."""
    with _lock:
        cleaned = save_choice(choice)
        apply(cleaned)
    return status()


def apply(choice: str | None = None) -> None:
    """Stop the running server and start the chosen one, in the background."""
    global _gen, _proc, _paused, _started, _session_choice
    choice = choice if choice in CHOICES else load_choice()
    with _lock:
        if _shutting_down:
            return
        _started = True
        _session_choice = choice
        _gen += 1
        gen = _gen
        old, _proc = _proc, None
        _paused = False
        _set("loading", "", "")
    threading.Thread(target=_run, args=(gen, choice, old), daemon=True,
                     name="decision-model").start()


def start_at_launch() -> None:
    """Called once when the backend starts, after her model's load began
    (the worker waits while she loads). The exit handler is registered
    here, after her model's, so it runs before hers (atexit runs the last
    one registered first): her unload must not hand the judge to a thread
    that the exit never waits for."""
    global _exit_registered
    if not _exit_registered:
        atexit.register(_at_exit)
        _exit_registered = True
    apply(load_choice())


def _at_exit() -> None:
    global _shutting_down
    with _lock:
        _shutting_down = True
        _start_settled.wait_for(lambda: _starting == 0, timeout=EXIT_START_WAIT_S)
        left = list(_spawned)
    stop()
    for proc in left:
        _stop(proc)


def stop() -> None:
    """Stop the server (exit handler)."""
    global _gen, _proc, _started
    _started = False
    with _lock:
        _gen += 1
        proc, _proc = _proc, None
        _set("off")
    if proc is not None:
        _stop(proc)


# ---------- her built-in model ----------

def _her_state() -> str:
    try:
        import builtin_server
        return str(builtin_server.status().get("state") or "")
    except Exception:
        return ""


def _her_model_in_use() -> bool:
    """She (or the Helper role) runs on the built-in model."""
    try:
        import builtin_llm
        import builtin_server
        import helper_llm
        return bool(builtin_server.override_config() or builtin_llm.active()
                    or helper_llm.uses_builtin())
    except Exception:
        return False


def her_model_changed(event: str) -> None:
    """builtin_server calls this when her model is "unloaded" or starts
    "loading". A judge on the card pauses while she is unloaded and comes
    back with her. Never blocks, never raises."""
    global _gen, _proc, _paused
    try:
        if not _started or _shutting_down:
            return
        in_use = _her_model_in_use() if event == "unloaded" else True
        resume = False
        old = None
        with _lock:
            if event == "unloaded" and in_use:
                if _state["state"] in ("loading", "ready") and _state["device"] == "card":
                    _gen += 1
                    old, _proc = _proc, None
                    _paused = True
                    _set("off", "card", PAUSED_NOTE)
            elif _paused:
                # Her model loads again, her load failed before it started,
                # or she moved off the built-in model.
                resume = True
        if old is not None:
            # Stopped here and now (bounded like her own _stop): her load()
            # measures the free card memory right after, and at exit nothing
            # waits for a thread.
            _stop(old)
            print("[Amadeus] File recall check: the decision model on the graphics card "
                  "paused while her model is unloaded.")
        if resume:
            with _lock:
                if _paused:
                    apply(_session_choice or load_choice())
    except Exception:
        pass


# ---------- the worker ----------

def _run(gen: int, choice: str, old) -> None:
    try:
        if old is not None:
            _stop(old)
        picked = _decide(gen, choice)
        if picked is None:
            return
        dev, note = picked
        restarts = 0
        append = False
        while True:
            proc = _start(gen, dev, note, append)
            append = True
            if proc is None:
                return            # superseded
            if proc is False:
                if dev == "card" and exe_path("processor").is_file():
                    dev, note = "processor", "moved to the processor: the graphics card start failed"
                    print(f"[Amadeus] File recall check: {note}.")
                    continue
                return
            if not _watch(gen, proc):
                return            # superseded
            if restarts >= 1:
                _set_if(gen, "failed", dev, "the decision model stopped twice",
                        log=_log_tail())
                print("[Amadeus] File recall check: the decision model stopped again - "
                      "recall uses the embedder.")
                return
            restarts += 1
            print("[Amadeus] File recall check: the decision model stopped - restarting it once.")
    except Exception as e:   # noqa: BLE001 - the app keeps running without the judge
        _set_if(gen, "failed", None, f"could not start: {e}")


def _decide(gen: int, choice: str):
    """(device, note) to start on, or None (the state is already set)."""
    global _paused
    if not installed():
        _set_if(gen, "not_installed", "", "")
        return None
    if choice == "off":
        _set_if(gen, "off", "", "")
        return None
    dev = choice
    if choice == "auto":
        dev = _recommended_once()
        if dev == "off":
            _set_if(gen, "off", "", f"this PC has less than {RAM_FLOOR_GB} GB of memory")
            return None
    if not _set_if(gen, "loading", dev, ""):
        return None
    # Her model first: wait while it loads (with a cap).
    deadline = time.monotonic() + _her_model_wait_s()
    while _her_state() == "loading" and time.monotonic() < deadline:
        with _lock:
            if gen != _gen:
                return None
        time.sleep(POLL_S)
    note = ""
    if dev == "card":
        if _her_model_in_use() and _her_state() == "unloaded":
            with _lock:
                if gen != _gen:
                    return None
                _paused = True
                _set("off", "card", PAUSED_NOTE)
            return None
        if not exe_path("card").is_file():
            dev, note = "processor", "moved to the processor: the graphics card build is missing"
        else:
            mem = timing.gpu_memory()
            need = CARD_NEED_GB + CARD_MARGIN_GB
            if mem is not None:
                free = float(mem[1]) - float(mem[0])
                if free < need:
                    dev = "processor"
                    note = (f"moved to the processor: {free:.1f} GB free on the graphics card, "
                            f"it needs about {need:.1f} GB")
    if not exe_path(dev).is_file():
        _set_if(gen, "failed", dev, "the processor build of llama-server is missing")
        return None
    if note:
        print(f"[Amadeus] File recall check: {note}.")
    return dev, note


def _her_model_wait_s() -> float:
    if HER_MODEL_WAIT_S is not None:
        return float(HER_MODEL_WAIT_S)
    try:
        import builtin_server
        return float(builtin_server.LOAD_TIMEOUT_S)
    except Exception:
        return float(HER_MODEL_WAIT_FALLBACK_S)


def _free_port() -> int:
    for port in range(PORT_START, PORT_START + PORT_TRIES):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise OSError(f"no free port from {PORT_START}")


def _start(gen: int, dev: str, note: str, append: bool):
    """Start once and wait until ready. The process when ready, False when
    it failed (state set unless the caller falls back), None when a newer
    choice took over."""
    global _proc, _starting
    with _lock:
        if gen != _gen or _shutting_down:
            return None
    # The port, the log and the start happen outside the lock (status and
    # url() stay quick); a newer choice that won meanwhile stops this one.
    port = _free_port()
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    log = open(LOG_FILE, "a" if append else "w", encoding="utf-8")
    if append:
        log.write(f"\n[Amadeus] starting again on the {dev}\n")
        log.flush()
    kwargs: dict = {"stdout": log, "stderr": subprocess.STDOUT, "cwd": str(home())}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    with _lock:
        if gen != _gen or _shutting_down:
            log.close()
            return None
        _starting += 1    # the exit waits until this start is registered
    try:
        proc = subprocess.Popen(server_command(dev, port), **kwargs)
    except OSError as e:
        with _lock:
            _starting -= 1
            _start_settled.notify_all()
        log.close()
        if dev != "card" or not exe_path("processor").is_file():
            _set_if(gen, "failed", dev, f"couldn't start llama-server: {e}")
        return False
    log.close()   # the server keeps its own copy
    with _lock:
        _starting -= 1
        _spawned.add(proc)
        _start_settled.notify_all()
        superseded = gen != _gen or _shutting_down
        if not superseded:
            _proc = proc
            _set("loading", dev, note)
    if superseded:
        _stop(proc)
        return None
    where = "graphics card" if dev == "card" else "processor"
    print(f"[Amadeus] File recall check: loading the decision model on the {where}...")
    deadline = time.monotonic() + LOAD_TIMEOUT_S
    while True:
        with _lock:
            if gen != _gen:
                return None
        if proc.poll() is not None:
            return _start_failed(gen, proc, dev, f"it stopped while loading (exit {proc.returncode})")
        if _health(port) == 200:
            break
        if time.monotonic() >= deadline:
            return _start_failed(gen, proc, dev, f"it did not load in {LOAD_TIMEOUT_S} s")
        time.sleep(POLL_S)
    if not _warm_up(port):
        return _start_failed(gen, proc, dev, "it did not answer its first question")
    with _lock:
        if gen != _gen:
            return None
        _set("ready", dev, note, port=port)
    print(f"[Amadeus] File recall check: decision model ready on the {where}.")
    return proc


def _start_failed(gen: int, proc, dev: str, why: str):
    global _proc
    _stop(proc)
    with _lock:
        if gen != _gen:
            return None
        if _proc is proc:
            _proc = None
        if dev == "card" and exe_path("processor").is_file():
            return False      # the caller moves to the processor
        _set("failed", dev, f"couldn't start: {why}", log=_log_tail())
    print(f"[Amadeus] File recall check: the decision model couldn't start ({why}) - "
          f"recall uses the embedder. Details: {LOG_FILE}")
    return False


def _watch(gen: int, proc) -> bool:
    """Wait while the ready server runs. True = it stopped on its own,
    False = a newer choice took over."""
    global _proc
    while True:
        time.sleep(WATCH_POLL_S)
        with _lock:
            if gen != _gen:
                return False
            if proc.poll() is None:
                continue
            if _proc is proc:
                _proc = None
            _set("loading")
            return True


def _health(port: int) -> int:
    """/health: 200 = ready, 503 = loading, 0 = not answering."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health",
                                    timeout=HEALTH_TIMEOUT_S) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def _warm_up(port: int) -> bool:
    """Exercise a realistic input above the default 512-token batch."""
    body = json.dumps({"state": "Earlier: " + "a file " * 300 + "\nUser: hello",
                       "questions": {"q": {"type": "noul",
                                           "instructions": "Is the user greeting someone?"}}}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/systemone", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=WARMUP_TIMEOUT_S) as r:
            data = json.loads(r.read())
        return isinstance(data.get("answers", {}).get("q", {}).get("noul"), (int, float))
    except Exception:
        return False


def _log_tail(lines: int = 6) -> str:
    try:
        text = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(t for t in text[-lines:] if t.strip())


def _kill_tree(proc) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        proc.send_signal(signal.SIGTERM)


def _stop(proc) -> None:
    """The same rule as her model's server: end the process tree."""
    try:
        if proc.poll() is not None:
            return
        _kill_tree(proc)
        proc.wait(timeout=10)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    finally:
        with _lock:
            _spawned.discard(proc)


atexit.register(_at_exit)   # (also registered again by start_at_launch, to run first)
