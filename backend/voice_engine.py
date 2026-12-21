"""Voice engine (GPT-SoVITS) on/off preference and live launcher control.

Users who want to save CPU/GPU/VRAM/RAM can turn her voice engine off in
Settings -> Preferences. The preference is saved in
backend/data/voice_engine_enabled.txt (default: on).

When Amadeus is started by scripts/launcher.py (AMADEUS_LAUNCHER_DIR +
AMADEUS_LAUNCHER_VOICE_CONTROL=1), toggling the setting writes a request file
in the launcher's runtime folder; the launcher stops or starts GPT-SoVITS in
place without restarting her brain or memory, and keeps
voice_engine_status.json up to date.
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path

# ---- TUNABLES ---------------------------------------------------------------
VOICE_PORT = 9880
PORT_PROBE_TIMEOUT_S = 0.3
REQUEST_NAME = "voice_engine.request"
STATUS_NAME = "voice_engine_status.json"
ENABLED_FILE_NAME = "voice_engine_enabled.txt"
# A transition still "starting"/"stopping" this long after it began is treated
# as stale (e.g. launcher died mid-transition) so it stops blocking new toggles.
STALE_TRANSITION_SECONDS = 4 * 60
# -----------------------------------------------------------------------------

_BACKEND_DIR = Path(__file__).resolve().parent
_DEFAULT_DATA_DIR = _BACKEND_DIR / "data"
_FALSE_VALUES = {"0", "false", "off", "no"}
_action_lock = threading.Lock()


def _enabled_file(data_dir: Path | None = None) -> Path:
    base = data_dir if data_dir is not None else _DEFAULT_DATA_DIR
    return Path(base) / ENABLED_FILE_NAME


def is_enabled(data_dir: Path | None = None) -> bool:
    folder = launcher_dir()
    if data_dir is None and folder:
        try:
            return (folder / "voice.session").read_text(encoding="utf8") == "1"
        except OSError:
            pass
    return startup_enabled(data_dir)


def _session(enabled):
    folder = launcher_dir()
    if folder:
        tmp = folder / "voice.session.tmp"
        tmp.write_text("1" if enabled else "0", encoding="utf8")
        os.replace(tmp, folder / "voice.session")


def startup_enabled(data_dir: Path | None = None) -> bool:
    """True when the voice engine is enabled (default when file is absent)."""
    path = _enabled_file(data_dir)
    try:
        raw = path.read_text(encoding="utf-8-sig").strip().lower()
    except OSError:
        return True
    if not raw:
        return True
    return raw not in _FALSE_VALUES


def set_enabled(enabled: bool, data_dir: Path | None = None) -> bool:
    """Persist the voice engine on/off preference atomically."""
    path = _enabled_file(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("1\n" if enabled else "0\n", encoding="utf-8")
    os.replace(tmp, path)
    return bool(enabled)


def launcher_dir() -> Path | None:
    raw = os.environ.get("AMADEUS_LAUNCHER_DIR", "").strip()
    return Path(raw) if raw else None


def control_supported(folder: Path | None = None) -> bool:
    """True when a launcher that supports live voice start/stop is managing us."""
    if folder is not None:
        return True
    return (
        launcher_dir() is not None
        and os.environ.get("AMADEUS_LAUNCHER_VOICE_CONTROL") == "1"
    )


def port_open(port: int = VOICE_PORT, timeout: float = PORT_PROBE_TIMEOUT_S) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def load_transition_status(folder: Path | None = None) -> dict | None:
    """Latest voice engine transition status written by the launcher, or None."""
    target = folder if folder is not None else launcher_dir()
    if target is None:
        return None
    try:
        data = json.loads((Path(target) / STATUS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def transition_in_progress(status: dict | None, now: float | None = None) -> bool:
    if not status or status.get("state") not in ("requested", "starting", "stopping"):
        return False
    started = status.get("started")
    if not isinstance(started, (int, float)):
        return True
    return ((now or time.time()) - started) < STALE_TRANSITION_SECONDS


def get_status(
    folder: Path | None = None,
    data_dir: Path | None = None,
    probe=None,
    now: float | None = None,
) -> dict:
    """Live voice engine status for Settings -> Preferences and System."""
    target = folder if folder is not None else launcher_dir()
    supported = control_supported(folder)
    enabled = is_enabled(data_dir)
    running = bool((probe or port_open)(VOICE_PORT))
    trans = load_transition_status(target)
    message = ""

    if transition_in_progress(trans, now):
        t_state = trans.get("state")
        if t_state == "requested":
            state = "starting" if trans.get("action") == "start" else "stopping"
        else:
            state = str(t_state)
        message = str(trans.get("message") or "")
    elif running:
        state = "running"
    elif trans and trans.get("state") == "failed" and enabled:
        state = "failed"
        message = str(trans.get("message") or "")
    elif not enabled:
        state = "off"
    else:
        state = "offline"

    return {
        "enabled": enabled,
        "running": running,
        "state": state,
        "launcher": supported,
        "message": message,
    }


def request_action(
    action: str,
    folder: Path | None = None,
    data_dir: Path | None = None,
    probe=None,
    now: float | None = None,
    temporary: bool = False,
) -> dict:
    """Ask the launcher to start or stop GPT-SoVITS and save the preference.

    post: {"ok": True, "status": ...} or
          {"ok": False, "reason": "invalid-action" | "no-launcher" | "busy", ...}
    """
    if action not in ("start", "stop"):
        return {"ok": False, "reason": "invalid-action"}
    if not control_supported(folder):
        return {"ok": False, "reason": "no-launcher"}
    target = Path(folder) if folder is not None else launcher_dir()
    assert target is not None
    with _action_lock:
        stamp = now if now is not None else time.time()
        if transition_in_progress(load_transition_status(target), stamp):
            return {
                "ok": False,
                "reason": "busy",
                "status": get_status(target, data_dir, probe=probe, now=stamp),
            }

        status_doc = {
            "state": "requested",
            "action": action,
            "started": stamp,
            "finished": None,
            "message": "",
        }
        target.mkdir(parents=True, exist_ok=True)
        tmp_status = target / (STATUS_NAME + ".tmp")
        tmp_status.write_text(json.dumps(status_doc), encoding="utf-8")
        os.replace(tmp_status, target / STATUS_NAME)

        tmp_req = target / (REQUEST_NAME + ".tmp")
        tmp_req.write_text(json.dumps({"action": action, "at": stamp}), encoding="utf-8")
        os.replace(tmp_req, target / REQUEST_NAME)

        # Persist preference only after the launcher command is queued atomically.
        if data_dir is None and folder is None:
            _session(action == "start")
        if not temporary:
            set_enabled(action == "start", data_dir=data_dir)

        return {
            "ok": True,
            "status": get_status(target, data_dir, probe=probe, now=stamp),
        }
