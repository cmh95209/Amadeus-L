"""Her built-in model's server (llama-server on port 8091), run by the app.

The backend - not the launcher - starts and stops it, so Settings can
unload her model (to free graphics memory for a game), load it again, or
switch to another GGUF file in the models folder while Amadeus keeps
running. The launcher only says whether to load it at start
(AMADEUS_LOAD_MODEL=0 = "start without her model"). The server dies with the
backend: the launcher ends the backend's whole process tree on exit, and an
exit handler here stops it too.

States: "unloaded" -> "loading" -> "loaded", or "failed" (with a reason and
the end of logs/llm.log).
"""
from __future__ import annotations

import atexit
import json
import os
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import builtin_llm
import local_server_caps
import timing

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_FILE = PROJECT_ROOT / "logs" / "llm.log"
LOAD_TIMEOUT_S = 900   # a 14 GB model from a slow disk; the server says "loading" meanwhile
LOAD_POLL_S = 1.0      # how often a loading model is checked (tests make it short)
HEALTH_TIMEOUT_S = 2.0  # one /health check (tests make it short: Windows needs ~2 s
                        # to refuse a port nobody listens on yet)

# The Amadeus help channel (one constant per language/script: the same
# value lives once in the launcher and the installers): every failure
# message ends with a line built from it + the exact folder to send.
DISCORD_URL = "https://discord.gg/YxYkZPSVf3"

_lock = threading.RLock()
# pictures: she runs with her vision file; pictures_file: which one (the
# name, for Settings); pictures_note: why not (Settings).
_state = {"state": "unloaded", "file": "", "error": "", "since": 0.0,
          "pictures": False, "pictures_where": "", "pictures_note": "",
          "pictures_file": "",
          # the size she runs with, and why it is not the one picked in Settings
          "context_window": 0, "context_note": "", "context_asked": 0,
          # her model has thinking levels but can't switch thinking off
          "always_reasons": False}
_template: dict = {}   # what the loaded model's chat template understands
_proc: subprocess.Popen | None = None


def override_config() -> dict | None:
    """The launcher's test option --simulate-vram-gb hands over the settings
    of the pretend card's tier (AMADEUS_BUILTIN_OVERRIDE, JSON)."""
    raw = os.environ.get("AMADEUS_BUILTIN_OVERRIDE", "")
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


# 6-7 GB cards (tiers v5, MH 2026-10-21: offered after a NOTICE): the 12B
# Q3_K_M (~6.4 GB) does not fit, so no "-ngl 999" - llama-server's own fit
# puts the layers that do not fit in normal memory (slow, but it starts).
SMALL_CARD_TIER = "6-7"
# Pictures (attachments Phase 3): the vision part goes on the graphics card
# when it fits (MH 2026-10-26: 8 GB and 12 GB cards too), else on the
# processor (--no-mmproj-offload: no card memory, about the same speed on an
# 8-core processor - Phase 0). llama.cpp does NOT fall back by itself: on
# Windows the driver quietly pushes part of her model into normal memory
# instead (Phase 0, pretend 8 GB card: 120 -> 65 pieces/s). So the free card
# memory is measured right before her model starts (vision_on_card). 6-7 GB
# cards: part of her model is already on the processor - the vision part too.
VISION_ON_PROCESSOR_TIERS = ("6-7",)
VISION_CARD_GB = 0.6      # the vision part on the card (0.3-0.45 GB measured) + a margin
VOICE_CARD_GB = 2.0       # her voice on the card (part of vram_need_gb on those tiers)
VOICE_PORT = 9880


def _voice_running() -> bool:
    import socket
    try:
        with socket.create_connection(("127.0.0.1", VOICE_PORT), timeout=0.3):
            return True
    except OSError:
        return False


TIER_TABLE = PROJECT_ROOT / "scripts" / "local_llm_tiers.json"


def model_need_gb(cfg: dict, model_file=None) -> float:
    """Graphics memory her model needs: the tier's estimate (her voice
    included when it runs on the card), adjusted by how much bigger or
    smaller the file she loads is than the tier's own model (a GGUF picked
    in Settings) - the same rule as the launcher's check."""
    need = float(cfg.get("vram_need_gb") or 0)
    try:
        size = os.path.getsize(str(model_file or cfg.get("model_file") or ""))
    except OSError:
        return need
    if size <= 0:
        return need       # an empty / unfinished file says nothing about her model
    own = None
    try:
        table = json.loads(TIER_TABLE.read_text(encoding="utf-8"))
        tier = next(t for t in table["tiers"] if t["id"] == cfg.get("tier"))
        own = int(table["models"][tier["model"]]["bytes"])
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        try:
            own = os.path.getsize(str(cfg.get("model_file") or ""))
        except OSError:
            own = None
    return need + (size - own) / 1024 ** 3 if own else need


def vision_on_card(cfg: dict, memory=None, model_file=None) -> tuple[bool, str]:
    """(on the card?, why) for her vision part, from the free card memory
    right now. memory = (used GB, total GB) (default: measured)."""
    tier = str(cfg.get("tier") or "")
    if builtin_llm.shared_memory(cfg):
        # A Mac's Apple chip: one memory for processor and graphics - the
        # graphics side reads pictures, nothing to measure.
        return True, "Apple chip (shared memory)"
    # b13368 Vulkan misreads solid blue as black on NVIDIA. The same
    # runtime decodes correctly when the projector runs on the CPU.
    if cfg.get("build") == "vulkan" and cfg.get("llama_release") == "b13368":
        return False, "Vulkan image processing compatibility"
    if cfg.get("fit_layers"):
        return False, "the card's memory goes to her larger context"
    if tier in VISION_ON_PROCESSOR_TIERS:
        return False, "part of her model already runs on the processor"
    mem = memory if memory is not None else timing.gpu_memory()
    if mem is None:
        # Not an NVIDIA card (or no nvidia-smi): nothing to measure - the
        # card only on 16 GB+ tiers, where there is plenty of room.
        on = tier in ("16-23", "24-plus")
        return on, "card memory could not be measured"
    used, total = mem
    need = model_need_gb(cfg, model_file)
    if cfg.get("voice_device") == "cuda" and _voice_running():
        need = max(0.0, need - VOICE_CARD_GB)   # her voice already counts in "used"
    free = total - used
    on = free >= need + VISION_CARD_GB
    return on, (f"{free:.1f} GB free on the card, her model needs about {need:.1f} GB "
                f"+ {VISION_CARD_GB} GB for pictures")


def _place(cfg: dict, on_card: bool) -> str:
    """Where her pictures are read, in words."""
    if not on_card:
        return "processor"
    return "Apple chip" if builtin_llm.shared_memory(cfg) else "graphics card"


def server_command(cfg: dict, model_file: str, safe: bool = False,
                   vision: bool = True, vision_on_card: bool | None = None,
                   vision_path: str | None = None) -> list[str]:
    """llama-server with the tier's settings; sampling = Unsloth's
    recommendation for Gemma 4 (the Model Sampling panel can override).
    Thinking is NOT set server-wide: every request already says it (the
    backend's normal client "off", Deep thinking "on", the memory sidecar
    "off"), and b11400 deprecates --chat-template-kwargs for this while its
    replacement (--reasoning off) might also refuse Deep thinking's per-
    request "on". The backend's thought filter catches any leak. The model
    is always served under one fixed name (builtin_llm.ALIAS), so switching
    files never confuses the backend or the memory sidecar. vision: load
    the model's vision file when there is one (builtin_llm.vision_file) -
    False = the retry without it. vision_path: an explicit vision file to
    use (the one picked in Settings); None = auto-detect. vision_on_card:
    where the vision part runs (None = by tier: the processor only on 6-7 GB
    cards; load() measures)."""
    if vision_path is None:
        vision_path = builtin_llm.vision_file(model_file) if vision else ""
    else:
        vision_path = vision_path if vision else ""
    if vision_on_card is None:
        vision_on_card = cfg.get("tier") not in VISION_ON_PROCESSOR_TIERS
    cmd = [
        str(cfg["server_exe"]),
        "-m", str(model_file),
        "--host", "127.0.0.1",
        "--port", str(cfg.get("port") or builtin_llm.PORT),
        "--alias", builtin_llm.ALIAS,
        "-c", str(int(cfg.get("context") or builtin_llm.DEFAULT_CONTEXT)),
        "--jinja",
        "--temp", "1.0", "--top-p", "0.95", "--top-k", "64",
        # Thoughts (Settings -> Reasoning above Off) come back in their own
        # field, never inside her reply text (tested 2026-10-20: 24/24 clean).
        "--reasoning-format", "deepseek",
    ]
    # A context bigger than this card was given: llama-server's own fit moves
    # layers that no longer fit to normal memory (slower, but it runs). With
    # "-ngl 999" the driver would spill, or the start would fail.
    if cfg.get("tier") != SMALL_CARD_TIER and not cfg.get("fit_layers"):
        cmd += ["-ngl", str(int(cfg.get("gpu_layers") if cfg.get("gpu_layers") is not None else 999))]
    # Two reply slots sharing ONE context (her reply + the memory helper or
    # the display line at the same time); the default 4 slots cost card
    # memory (the short-window cache is kept per slot) and -np without -kvu
    # would split her context in halves (measured 2026-10-20).
    cmd += ["-np", "2", "-kvu"]
    if vision_path:
        cmd += ["--mmproj", vision_path]
        if not vision_on_card:
            cmd += ["--no-mmproj-offload"]
    if safe:
        # The retry after a failed start (an older AMD/Intel card whose
        # driver lacks flash attention / compressed memory): llama.cpp's own
        # defaults - full-size conversation memory, flash attention "auto".
        return cmd
    context = int(cfg.get("context") or 16384)
    # Smaller working space on the smaller-card tiers (16K / 24K context) -
    # but with pictures 512 everywhere: 256 caps a picture at ~250 pieces and
    # screenshot text was misread (Phase 0); 512 costs ~0.09 GB.
    cmd += ["-ub", "256" if context <= 24576 and not vision_path else "512", "-fa", "on"]
    kv = cfg.get("kv_cache")
    if kv in ("q8_0", "q4_0"):
        # A compressed conversation memory (needs flash attention on).
        cmd += ["-ctk", kv, "-ctv", kv]
    return cmd


def status() -> dict:
    with _lock:
        _poll()
        return dict(_state)


def _set(state: str, file: str = "", error: str = "") -> None:
    _state.update({"state": state, "file": file, "error": error, "since": time.time()})


def _poll() -> None:
    """Notice a LOADED server that stopped on its own (crash, out of
    memory). While her model is loading, the loading watcher decides (it may
    still retry: safe defaults, then without the vision file) - a status
    request in between must not call it failed first (2026-10-26)."""
    global _proc
    if _state["state"] == "loaded" and _proc is not None and _proc.poll() is not None:
        code = _proc.returncode
        _proc = None
        if _state["state"] in ("loading", "loaded"):
            if _driver_error_in_log():
                _set("failed", _state["file"], driver_error_message())
            else:
                _set("failed", _state["file"],
                     f"her model stopped (exit {code}){_memory_shortage()}. "
                     f"Details: {LOG_FILE}\n" + _log_tail() + _help_footer())


def _log_tail(lines: int = 6) -> str:
    try:
        text = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(t for t in text[-lines:] if t.strip())


# A CUDA build the driver cannot run (the driver is too old for the build's
# CUDA version) dies at first GPU use with one of these lines. No amount of
# retrying helps.
DRIVER_ERROR_LINES = (
    "PTX was compiled with an unsupported toolchain",
    "CUDA driver version is insufficient",
)


def _driver_error_in_log() -> bool:
    """Did her log report a driver that is too old for the CUDA build?"""
    try:
        low = LOG_FILE.read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False
    return any(line.lower() in low for line in DRIVER_ERROR_LINES)


def _help_footer() -> str:
    """The help line every failure message ends with: the Discord, and the
    exact folder to send - her logs folder, which since 4192a33 also holds
    install_log.txt and the PC block in launcher.log."""
    return (f"\nNeed help? Ask on our Discord: {DISCORD_URL} - and send "
            f"your logs folder: {LOG_FILE.parent}.")


# The "often not enough ... memory" words are only for a SHOWN cause: her
# log has to report a memory shortage (2026-11-10: the old wording guessed
# on every crash - on a card whose memory even cannot be read, that guess
# is a lie).
OOM_HINTS = ("out of memory", "out of graphics memory", "not enough memory",
             "cannot allocate memory", "std::bad_alloc")


def _log_says_out_of_memory() -> bool:
    """Did her log report a memory shortage (so we may say so)?"""
    try:
        low = LOG_FILE.read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False
    return any(hint in low for hint in OOM_HINTS)


def _memory_shortage() -> str:
    if not _log_says_out_of_memory():
        return ""
    what = "memory" if builtin_llm.shared_memory() else "graphics memory"
    return f" - often not enough {what}"


def _no_pictures_note(cfg: dict) -> str:
    """Settings says why she runs without pictures."""
    if str(cfg.get("selected_vision_file") or "") == "none":
        return ("you turned pictures off (Vision file: None) - she can't see "
                "pictures with it")
    return "no vision file found next to her model - choose one under Vision file"


def driver_error_message() -> str:
    """Plain words for that failure (Settings and the launcher window):
    the fix, not the PTX line - and where to get help."""
    return ("her helper program (llama.cpp, the NVIDIA version) needs a newer "
            "NVIDIA graphics driver. Update the driver (the NVIDIA app or "
            f"nvidia.com) and press Load again - or run the installer again, "
            f"which picks a version your driver can run. Details: {LOG_FILE}"
            + _help_footer())


def _port_taken(port: int, wait_s: float = 3.0) -> bool:
    """Is something listening on the port? Waits a moment first, so a
    server we just stopped has time to let go of it."""
    import socket
    deadline = time.monotonic() + wait_s
    while True:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.4):
                taken = True
        except OSError:
            taken = False
        if not taken or time.monotonic() >= deadline:
            return taken
        time.sleep(0.25)


def _health(port: int, timeout: float | None = None) -> int:
    """llama-server's /health: 200 = model loaded, 503 = still loading,
    0 = not answering."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health",
                                    timeout=HEALTH_TIMEOUT_S if timeout is None else timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def _read_template(port: int) -> dict:
    """The loaded model's chat template and its reported levels, {} if unread."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/props", timeout=HEALTH_TIMEOUT_S) as r:
            props = json.load(r)
    except (OSError, ValueError):
        return {}
    if not isinstance(props, dict):
        return {}
    return {key: props[key] for key in ("chat_template", "chat_template_caps") if key in props}


def _read_context(port: int) -> int:
    """The size the loaded model really runs with, 0 if unread."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/props", timeout=HEALTH_TIMEOUT_S) as r:
            return int(json.load(r)["default_generation_settings"]["n_ctx"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def template_props() -> dict:
    with _lock:
        return dict(_template)


def _set_template(props: dict) -> None:
    global _template
    _template = props
    _state["always_reasons"] = local_server_caps.always_thinks("", props)


def load(file: str | None = None, *, allow_helper: bool = False) -> dict:
    """Start her model (stopping any running one first). file = a GGUF in
    the models folder (default: the saved choice). Returns at once - the
    model loads in the background (state "loading"). ValueError for a file
    that is not in the models folder; LookupError when built-in mode is off
    (unless `allow_helper=True` for Built-in Helper mode) or its helper
    program is missing."""
    import helper_llm
    cfg = override_config() or builtin_llm.load_config()
    helper_ok = bool(allow_helper and helper_llm.uses_builtin())
    if not cfg or (not override_config() and not builtin_llm.active() and not helper_ok):
        raise LookupError("Her built-in model is switched off (Settings -> Connection).")
    exe = str(cfg.get("server_exe") or "")
    if not cfg.get("server_ok") or not os.path.isfile(exe):
        raise LookupError("Her model's helper program (llama.cpp) is not installed - "
                          "run the installer again.")
    if file:
        target = builtin_llm.resolve_model_file(file)
        if target is None:
            raise ValueError(f"'{file}' is not a model file in her models folder.")
    else:
        target = (cfg.get("model_file") if override_config() else builtin_llm.selected_file())
        if not target or not os.path.isfile(str(target)):
            raise LookupError("No model file yet: put a GGUF file in her models folder and press "
                              "Refresh list (or run the installer again and choose A to download hers).")
    target = str(target)
    tier_cfg = {**cfg, "context": builtin_llm.tier_context(cfg)}
    if not override_config():
        size = builtin_llm.context_for(target, cfg)
        cfg = {**cfg, "context": size, "fit_layers": size > tier_cfg["context"]}
    own_context = cfg["context"] != tier_cfg["context"] if cfg.get("context") else False
    port = int(cfg.get("port") or builtin_llm.PORT)
    with _lock:
        unload()
        if _port_taken(port):
            # Another program answers on her port (e.g. the user's own
            # llama-server): starting ours would fail to bind, and the
            # readiness check would see THEIR server as hers.
            _set("failed", target, f"port {port} is used by another program - close it "
                                   "(or restart Amadeus, which frees the port), then load again."
                                   + _help_footer())
            _tell_decision_model("failed")
            return dict(_state)
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        log = open(LOG_FILE, "w", encoding="utf-8")
        kwargs: dict = {"stdout": log, "stderr": subprocess.STDOUT, "cwd": str(PROJECT_ROOT)}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        global _proc
        started, memory_before = timing.now(), timing.gpu_memory()
        # The vision file picked in Settings (Automatic / a file / "none"),
        # else the one found next to her model.
        vision_path = builtin_llm.vision_for(target, cfg)
        on_card, why = vision_on_card(cfg, memory_before, target) if vision_path else (False, "")
        if vision_path:
            print(f"[Amadeus] her pictures are read on the {_place(cfg, on_card)} "
                  f"({why}).")
        # The tier's size may have room for them on the card again.
        tier_card = (vision_on_card(tier_cfg, memory_before, target)[0]
                     if vision_path and own_context else on_card)
        print(f"[Amadeus] her context size: {cfg.get('context') or builtin_llm.DEFAULT_CONTEXT} "
              f"({'picked in Settings' if own_context else 'for this PC'}).")
        try:
            _proc = subprocess.Popen(
                server_command(cfg, target, vision_on_card=on_card, vision_path=vision_path),
                **kwargs)
        except OSError as e:
            log.close()
            _set("failed", target, f"could not start llama-server: {e}" + _help_footer())
            _tell_decision_model("failed")
            return dict(_state)
        _set("loading", target)
        _tell_decision_model("loading")
        _state.update({"context_window": int(cfg.get("context") or builtin_llm.DEFAULT_CONTEXT),
                       "context_note": "", "context_asked": builtin_llm.chosen_context(),
                       "pictures": bool(vision_path),
                       "pictures_where": ("card" if on_card else "processor") if vision_path else "",
                       "pictures_file": os.path.basename(vision_path) if vision_path else "",
                       "pictures_note": "" if vision_path else _no_pictures_note(cfg)})
        proc = _proc

    def _start(note: str, safe: bool, vision: bool, card: bool = False, cfg=tier_cfg):
        def again():
            print(f"[Amadeus] her model did not start - retrying {note}.")
            try:
                log.write(f"\n[Amadeus] retrying {note}\n")
                log.flush()
                new = subprocess.Popen(server_command(cfg, target, safe=safe, vision=vision,
                                                      vision_on_card=card, vision_path=vision_path),
                                       **kwargs)
            except Exception:   # noqa: BLE001 - a retry that can't start just ends the chain
                return None
            if own_context:
                _state.update({"context_window": cfg["context"],
                               "context_note": "too_big" if cfg is tier_cfg else ""})
            if vision:
                _state.update({"pictures": True,
                               "pictures_where": "card" if card else "processor",
                               "pictures_file": os.path.basename(vision_path)})
            else:
                # She runs without pictures now - Settings says why (V1 a).
                _state.update({"pictures": False, "pictures_where": "",
                               "pictures_file": "", "pictures_note":
                               "her model would not start with its vision file "
                               f"({os.path.basename(vision_path)}), so it runs without it - "
                               "she can't see pictures"})
            return new
        again.tier = own_context and cfg is tier_cfg
        return again

    # A failed start: llama.cpp's safe defaults (older AMD/Intel drivers);
    # pictures on the card -> the same with them on the processor; then
    # without the vision file at all (a wrong or broken vision file, or a
    # card too full, must never keep her from starting).
    retries = [_start("once with llama.cpp's safe defaults", True, True, tier_card)]
    if vision_path and tier_card:
        retries += [_start("with her pictures read on the processor", False, True, False)]
    if vision_path:
        retries += [_start("without her vision file", False, False),
                    _start("without her vision file, safe defaults", True, False)]
    if own_context:
        # The picked size with safe defaults (an older card), then the
        # installer's size. When that fails too, the size was not the reason:
        # the picked one is tried again without the vision file.
        pictures = bool(vision_path)
        retries.insert(0, _start("with the context size for this PC", False, pictures, tier_card))
        retries.insert(0, _start("once with llama.cpp's safe defaults", True, pictures, on_card, cfg))
        if pictures:
            retries.insert(-2, _start("with her context size, without her vision file", False, False,
                                      False, cfg))
            retries.insert(-2, _start("with her context size, without her vision file, safe defaults",
                                      True, False, False, cfg))
    threading.Thread(target=_watch_loading, args=(proc, target, port, log, started, memory_before,
                                                  retries),
                     daemon=True, name="builtin-model-load").start()
    return status()


def _watch_loading(proc, target, port, log, started=None, memory_before=None,
                   retry=None) -> None:
    """Background: wait until the model answers, or report why it did not.
    A start that fails gets the retries in `retry` (one callable or a list,
    tried in order; each returns the new process). A newer load/unload
    replaces `proc`; then this watcher just ends."""
    global _proc
    deadline = time.monotonic() + LOAD_TIMEOUT_S
    on_tier = False
    retries = list(retry) if isinstance(retry, (list, tuple)) else ([retry] if retry else [])
    try:
        while True:
            if time.monotonic() >= deadline:
                # Too slow with the size picked in Settings (it does not fit
                # the memory): this PC's own size gets its own time.
                left = [] if on_tier else [s for s in retries if getattr(s, "tier", False)]
                if not left:
                    break
                with _lock:
                    if _proc is not proc:
                        return
                    _stop(proc)
                retries, deadline = left, time.monotonic() + LOAD_TIMEOUT_S
            if proc.poll() is not None:
                if _driver_error_in_log():
                    # The driver is too old for the CUDA build: no retry can
                    # help, so the chain ends here with the driver message.
                    with _lock:
                        if _proc is proc:
                            _proc = None
                            _set("failed", target, driver_error_message())
                    return
                again = None
                while retries and again is None:
                    step = retries.pop(0)
                    with _lock:
                        if _proc is not proc:
                            return
                        again = step()
                        if again is not None:
                            _proc = again
                            on_tier = getattr(step, "tier", False)
                if again is not None:
                    proc = again
                    continue
                with _lock:
                    if _proc is proc:
                        _proc = None
                        _set("failed", target,
                             f"her model could not load (exit {proc.returncode})"
                             f"{_memory_shortage()}. "
                             f"Details: {LOG_FILE}\n" + _log_tail() + _help_footer())
                return
            if _health(port) == 200:
                template, running = _read_template(port), _read_context(port)
                with _lock:
                    current = _proc is proc
                    if current:
                        if running:
                            _state["context_window"] = running
                        if _state["context_note"] == "too_big":
                            _forget_context(_state["context_asked"])
                        _set_template(template)
                        _set("loaded", target)
                        _remember(target)
                        _forget_picture_check()
                if current and started is not None:
                    timing.model_loaded(started, memory_before)
                return
            time.sleep(LOAD_POLL_S)
        with _lock:
            if _proc is proc:
                _set("failed", target, f"her model did not finish loading in {LOAD_TIMEOUT_S // 60} "
                                       f"minutes. Details: {LOG_FILE}" + _help_footer())
                _stop(proc)
    finally:
        # The server keeps its own copy of the log handle.
        try:
            log.close()
        except OSError:
            pass


def _forget_context(asked: int) -> None:
    """The picked size could not start: the next start uses Automatic at once,
    unless another size was picked meanwhile."""
    try:
        if builtin_llm.chosen_context() == asked:
            builtin_llm.save_chosen_context(0)
            _state["context_asked"] = 0   # she runs on Automatic now
    except (LookupError, OSError):
        pass


def _remember(target: str) -> None:
    """A file that loaded fine becomes the one she starts with next time
    (never saved for a test-option run)."""
    if override_config():
        return
    try:
        builtin_llm.save_selected_file(target)
    except (LookupError, OSError):
        pass


def _stop(proc) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        else:
            proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        try:
            proc.kill()
        except OSError:
            pass


def unload() -> dict:
    """Stop her model and free its graphics memory."""
    global _proc
    with _lock:
        proc, _proc = _proc, None
        if proc is not None:
            _stop(proc)
        _set("unloaded")
        _set_template({})
        _state.update({"pictures": False, "pictures_where": "", "pictures_note": "",
                       "pictures_file": "", "context_window": 0, "context_note": ""})
        _forget_picture_check()
        _tell_decision_model("unloaded")
        return dict(_state)


def _tell_decision_model(event: str) -> None:
    """The decision model (decision_server.py) on the graphics card pauses
    while her model is unloaded and starts again when she loads (or when
    her load failed before it started: "failed")."""
    try:
        import decision_server   # late import: keeps this module light
        decision_server.her_model_changed(event)
    except Exception:
        pass


def _forget_picture_check() -> None:
    """Her server changed: "can she see pictures?" is asked again."""
    try:
        import attachments   # late import: keeps this module light
        attachments.reset_capabilities()
    except Exception:
        pass


def start_at_launch() -> None:
    """Called once when the backend starts: load her model unless the
    launcher said not to (AMADEUS_LOAD_MODEL=0) or neither built-in main mode
    nor built-in Helper mode is active."""
    import helper_llm
    as_helper = helper_llm.uses_builtin()
    if not (builtin_llm.active() or override_config() or as_helper):
        return   # custom model: nothing to load (and nothing to report)
    if os.environ.get("AMADEUS_LOAD_MODEL", "1") == "0":
        print("[Amadeus] her built-in model was not loaded (started without it).")
        return
    try:
        load(allow_helper=as_helper)
        print("[Amadeus] loading her built-in model"
              + (" (helper)..." if as_helper and not builtin_llm.active() else "..."))
    except (LookupError, ValueError) as e:
        print(f"[Amadeus] her built-in model was not started: {e}")


atexit.register(unload)
