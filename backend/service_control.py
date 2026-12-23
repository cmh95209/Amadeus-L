"""Session controls for optional local services. The launcher owns its children."""
import json
import os
import threading
import time

import builtin_llm
import builtin_server
import decision_server
import helper_llm
import recall_activity
import restart_control
import voice_engine

PARTS = ("decision", "voice", "memory", "builtin")
ACTIONS = ("load", "unload")
_lock = threading.Lock()


def supported():
    return bool(restart_control.launcher_dir() and os.getenv("AMADEUS_SERVICE_CONTROL") == "1")


def memory_state(folder, state):
    if not supported():
        return state
    try:
        pending = json.loads((folder / "memory.action").read_text(encoding="utf8"))
        if time.time() - pending["at"] < 660:
            return "starting" if pending["action"] == "load" else "stopping"
    except (OSError, KeyError, ValueError, TypeError):
        pass
    if (folder / "memory.failed").exists() and state != "ready":
        return "failed"
    if state == "offline" and (folder / "memory.unloaded").exists():
        return "disabled"
    return state


def status(report):
    folder = restart_control.launcher_dir()
    parts = report["parts"]
    parts["memory"] = memory_state(folder, parts["memory"])
    device = decision_server.status()
    builtin = builtin_server.status()
    decision = {k: device.get(k) for k in ("state", "device")}
    decision["check"] = recall_activity.health(device.get("since") or 0)
    return {"control": supported(), "decision": decision,
            "builtin": builtin["state"], "inUse": bool(builtin_llm.active() or helper_llm.uses_builtin()),
            "memoryInstalled": supported() and (folder / "memory.available").exists()}


def restart():
    with _lock:
        folder = restart_control.launcher_dir()
        if supported() and ((folder / "memory.action").exists() or
                            voice_engine.transition_in_progress(voice_engine.load_transition_status(folder))):
            return {"ok": False, "reason": "busy"}
        return restart_control.request_restart()


def request(part, action):
    if part not in PARTS or action not in ACTIONS:
        raise ValueError("invalid service action")
    folder = restart_control.launcher_dir()
    if not supported():
        return False
    with _lock:
        if restart_control.restart_in_progress(restart_control.load_status(folder)):
            return False
        load = action == "load"
        if part == "voice":
            return voice_engine.request_action("start" if load else "stop", temporary=True)["ok"]
        if part == "decision":
            if load and not decision_server.installed():
                return False
            choice = decision_server.load_choice()
            decision_server.apply(("auto" if choice == "off" else choice) if load else "off")
        elif part == "builtin":
            if load:
                builtin_server.load(allow_helper=True)
            else:
                builtin_server.unload()
        else:
            if not (folder / "memory.available").exists():
                return False
            path = folder / "memory.action"
            if path.exists():
                return False
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"action": action, "at": time.time()}), encoding="utf8")
            os.replace(tmp, path)
        return True
