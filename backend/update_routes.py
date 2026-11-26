"""Settings update endpoints, behind the same origin guard as System."""
import os
from uuid import uuid4

from flask import Blueprint, jsonify, request

import restart_control
from update_check import REQUEST_NAME, UPDATE_DOWNLOAD_FAILED_NAME, UPDATE_RESUME_NAME, UpdateCheck

routes = Blueprint("updates", __name__, url_prefix="/system/update")
updates = UpdateCheck()
SESSION = uuid4().hex


def _launcher_can_update() -> bool:
    return restart_control.shutdown_supported() and os.environ.get("AMADEUS_LAUNCHER_UPDATE") == "1"


def _response(status: dict):
    folder = restart_control.launcher_dir()
    response = jsonify({
        **status,
        "can_update": bool(status["release"]) and _launcher_can_update(),
        "update_session": SESSION,
        "update_restarting": folder is not None and (folder / UPDATE_RESUME_NAME).is_file(),
        "update_download_failed": folder is not None and (folder / UPDATE_DOWNLOAD_FAILED_NAME).is_file(),
    })
    response.cache_control.no_store = True
    return response


@routes.get("")
def status():
    return _response(updates.status())


@routes.post("/check")
def check():
    return _response(updates.check())


@routes.post("/seen")
def seen():
    data = request.get_json(silent=True)
    tag = data.get("tag") if isinstance(data, dict) else None
    if not isinstance(tag, str):
        return jsonify({"message": "Invalid update version."}), 400
    return _response(updates.mark_seen(tag))


@routes.post("/preferences")
def preferences():
    data = request.get_json(silent=True)
    enabled = data.get("check_at_start") if isinstance(data, dict) else None
    if not isinstance(enabled, bool):
        return jsonify({"message": "Invalid update preference."}), 400
    return _response(updates.set_check_at_start(enabled))


@routes.post("/start")
def start():
    if not _launcher_can_update() or not updates.status()["release"]:
        return jsonify({"message": "The update could not be started."}), 409
    try:
        folder = restart_control.launcher_dir()
        (folder / UPDATE_DOWNLOAD_FAILED_NAME).unlink(missing_ok=True)
        (folder / REQUEST_NAME).touch()
    except OSError:
        return jsonify({"message": "The update could not be started."}), 500
    return jsonify({"ok": True, "update_session": SESSION})
