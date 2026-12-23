"""Hybrid Helper Model routing for background & routine tasks.

Lets Custom Model and ChatGPT Sign-In users offload routine/background LLM
calls (rolling summaries, trust/feelings, sidecar memory learning, document
notes, captions, web triage/reader, name readings, split translations) to a
faster/cheaper/local model while keeping the main model focused on replies.

Modes (persisted in git-ignored `backend/data/helper_llm.json`):
  * "same"           - default; all jobs use the main model (existing behaviour).
  * "provider_model" - another model on the same provider & key/login
                       (e.g. gemini-3.8-flash on Vertex, or a mini model on ChatGPT).
  * "builtin"        - Amadeus's bundled local llama-server (:8091) at $0 cloud cost
                       (only when a local GGUF + llama-server binary are installed).
  * "custom_server"  - a separate OpenAI-compatible server URL + optional API key + model.

Hidden and inactive when the main brain itself is in Built-in mode.

The choice belongs to the connection it was made on (connection_memory.py):
"by_connection" keeps the user's own choice for each, and "connection" says
which one the top-level choice was made on. On a connection without a choice,
a helper that does not depend on the provider ("builtin", "custom_server")
stays, and "provider_model" means "same". A provider helper the server does
not have is replaced by the main model until it is back; the saved choice is
kept. The memory sidecar mirrors these rules (_read_helper_llm).
"""
from __future__ import annotations

import json
import os
import threading
import time
from urllib.parse import urlsplit

# =============================================================================
#  TUNABLES - every knob of this feature lives in this one block
# =============================================================================

FILE_NAME = "helper_llm.json"
MODES = ("same", "provider_model", "builtin", "custom_server")
DEFAULT_MODE = "same"
# Helpers that do not run on the main provider stay when it is switched.
INDEPENDENT_MODES = ("builtin", "custom_server")
# How long the main model stands in before a missing helper is tried again.
MISSING_RECHECK_S = 600
MISSING_RECHECK_LOCAL_S = 60   # the user may load it at any moment, and asking is free

HELPER_JOBS = frozenset({
    "trust_feelings",
    "summary",
    "sidecar_extract",
    "sidecar_profile_refresh",
    "caption",
    "caption_now",
    "doc_summary",
    "video_watch_memory",
    "web_triage",
    "web_reader",
    "name_reading",
    "concerns_seed",
    "voice_backfill",
    "translation",
    "edit_rewrite",
})

# Background jobs raise HelperUnavailable when a configured helper is offline
# so they back off / stay queued instead of silently billing the main model.
BACKGROUND_JOBS = frozenset({
    "trust_feelings",
    "summary",
    "sidecar_extract",
    "sidecar_profile_refresh",
    "doc_summary",
    "video_watch_memory",
    "concerns_seed",
    "voice_backfill",
})

# User-waiting helper jobs fall back cleanly to the main model if the helper
# is unavailable or lacks vision (e.g. picture captions on a text-only helper).
INTERACTIVE_JOBS = frozenset({
    "caption",
    "caption_now",
    "web_triage",
    "web_reader",
    "name_reading",
    "translation",
    "edit_rewrite",
})
# =============================================================================


_lock = threading.RLock()
_missing = {}   # {(server, model): when to try it again}


class HelperUnavailable(RuntimeError):
    """Configured background helper is offline / not loaded (do not bill main)."""


def setting_path() -> str:
    import memory as store
    return os.path.join(os.path.dirname(os.path.abspath(store.PATH_TO_MEMORY)), FILE_NAME)


def builtin_available() -> bool:
    """True when the bundled llama-server binary and at least one GGUF exist."""
    import builtin_llm
    try:
        cfg = builtin_llm.load_config() or {}
        exe = str(cfg.get("server_exe") or "")
        if not cfg.get("server_ok") or not os.path.isfile(exe):
            return False
        selected = builtin_llm.selected_file()
        return bool(selected and os.path.isfile(str(selected)))
    except Exception:
        return False


def _connection() -> str:
    import connection_memory
    return connection_memory.current()


def _read_file() -> dict:
    try:
        with open(setting_path(), encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError, TypeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write_file(data: dict) -> None:
    path = setting_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def _saved_choices(data: dict) -> dict:
    saved = data.get("by_connection")
    return {k: v for k, v in saved.items() if isinstance(v, dict)} if isinstance(saved, dict) else {}


def _choice(raw: dict) -> dict:
    mode = str(raw.get("mode") or DEFAULT_MODE).strip().lower()
    if mode not in MODES:
        mode = DEFAULT_MODE
    return {
        "mode": mode,
        "model": str(raw.get("model") or "").strip(),
        "server_url": str(raw.get("server_url") or "").strip(),
        "api_key": str(raw.get("api_key") or "").strip(),
    }


def load_raw() -> dict:
    """The choice for the connection in use (includes api_key - never send raw to UI)."""
    data = _read_file()
    top = _choice(data)
    if not data:
        return top
    connection = _connection()
    own = _saved_choices(data).get(connection)
    if own is not None:
        return _choice(own)
    # A file from before connections were remembered belongs to the one in use.
    if data.get("connection") in (None, "", connection) or top["mode"] in INDEPENDENT_MODES:
        return top
    return {**top, "mode": DEFAULT_MODE, "model": ""}


def before_switch() -> bool:
    """Call before the connection changes: the helper used here is noted, also
    an untouched "Same as main" or an older file's choice, but not one that
    was only inherited. Returns whether the helper was Built-in, for
    after_switch()."""
    try:
        with _lock:
            data = _read_file()
            connection, saved = _connection(), _saved_choices(data)
            if connection not in saved and not data.get("inherited"):
                _write_file({**data, "connection": connection,
                             "by_connection": {**saved, connection: load_raw()}})
        return uses_builtin()
    except Exception as exc:
        print(f"[Amadeus] Helper choice was not remembered: {exc!r}")
        return False


def after_switch(was_builtin: bool) -> None:
    """The new connection's helper goes into use: start or stop the Built-in
    server when only one side of the switch uses it as the helper."""
    import builtin_llm
    import builtin_server
    _missing.clear()
    try:
        with _lock:
            data = _read_file()
            if data:
                # An inherited helper goes on from here, but is not a choice made here.
                raw, connection = load_raw(), _connection()
                _write_file({**data, **raw, "connection": connection,
                             "inherited": connection not in _saved_choices(data)
                             and raw["mode"] in INDEPENDENT_MODES})
        if builtin_llm.active() or uses_builtin() == was_builtin:
            return
        if was_builtin:
            builtin_server.unload()
        elif builtin_server.status().get("state") not in ("loading", "loaded"):
            builtin_server.load(allow_helper=True)
    except Exception as exc:
        print(f"[Amadeus] Helper for this connection could not be started: {exc!r}")


# ---------- a provider helper the server does not have -------------------------

def _provider_target(raw: dict, *, find: bool = False):
    """(server, model) of a helper on the main provider, else None. ChatGPT
    lists its own models and is not checked here. The server is the one really
    in use: with auto-detect it is unknown until a request (or `find`, which
    may probe the local ports) has looked for it."""
    import builtin_llm
    import chatgpt_llm
    import llm
    if (raw["mode"] != "provider_model" or not raw["model"]
            or builtin_llm.active() or chatgpt_llm.active()):
        return None
    look = getattr(llm, "_server_url" if find else "server_in_use", None)
    server = (look() if callable(look) else _main_configured_url(llm)).rstrip("/")
    return (server, _normalize_vertex_model(server, raw["model"])) if server else None


def _is_local(server: str) -> bool:
    import llm
    check = getattr(llm, "_is_local_host", None)
    return callable(check) and bool(check(server))


def is_missing(raw: dict = None, *, wait: bool = False) -> bool:
    """True while the main model stands in for a helper its server does not
    have. `wait` lets a local engine answer first (Basalt says so itself)."""
    target = _provider_target(load_raw() if raw is None else raw, find=wait)
    if target is None:
        return False
    if _missing.get(target, 0) > time.monotonic():
        return True
    import context_window
    import memory as store
    server, model = target
    if not _is_local(server):
        return False
    props = context_window.local_server_properties(
        server, model, wait=wait, api_key=store.load_api_key() or None)
    return bool((props or {}).get("model_missing"))


def note_failure(server: str, model: str, exc: BaseException) -> None:
    """A call to `model` failed: when that is the provider helper and the
    server says it has no such model, the main model takes over."""
    import llm
    import memory as store
    try:
        target = _provider_target(load_raw())
        if target != (str(server or "").rstrip("/"), model) or not llm.says_model_missing(exc):
            return
        if model == store.load_llm_model():
            return   # the main model itself is gone: nothing to fall back to
        _missing[target] = time.monotonic() + (
            MISSING_RECHECK_LOCAL_S if _is_local(target[0]) else MISSING_RECHECK_S)
        print("[Amadeus] Helper model is not on this server - using the main model for now.")
    except Exception as error:
        print(f"[Amadeus] Helper check failed: {error!r}")


def load_public() -> dict:
    """Safe settings payload for the Settings UI (never exposes api_key)."""
    import builtin_llm
    raw = load_raw()
    return {
        "mode": raw["mode"],
        "model": raw["model"],
        "server_url": raw["server_url"],
        "has_key": bool(raw["api_key"]),
        "modes": list(MODES),
        "builtin_available": builtin_available(),
        "active_for_main": not builtin_llm.active(),
        "missing": is_missing(raw, wait=True),
    }


def effective_mode() -> str:
    """Active helper mode; always 'same' while main brain is Built-in or
    stands in for a missing provider helper."""
    import builtin_llm
    if builtin_llm.active():
        return "same"
    raw = load_raw()
    return "same" if is_missing(raw) else raw["mode"]


def uses_builtin() -> bool:
    """True when the Built-in local server is owned by the Helper role."""
    import builtin_llm
    return not builtin_llm.active() and load_raw()["mode"] == "builtin"


def uses_chatgpt() -> bool:
    """True when background helper calls go through the ChatGPT plan."""
    import chatgpt_llm
    if not chatgpt_llm.active():
        return False
    return effective_mode() in ("same", "provider_model")


def background_allowed() -> bool:
    """Helper-aware consent gate: ChatGPT background consent applies ONLY when
    background tasks actually run on the ChatGPT plan."""
    import chatgpt_llm
    if not uses_chatgpt():
        return True
    return chatgpt_llm.background_allowed()


def chatgpt_memory_model() -> str | None:
    """Selected ChatGPT helper model for memory_plan_bridge, or None for default."""
    import chatgpt_llm
    if not chatgpt_llm.active():
        return None
    raw = load_raw()
    if raw["mode"] == "provider_model" and raw["model"]:
        return raw["model"]
    return None


def _normalize_vertex_model(base_url: str, model: str) -> str:
    m = (model or "").strip()
    if not m:
        return ""
    host = (urlsplit(str(base_url or "")).hostname or "").lower()
    if "aiplatform.googleapis.com" in host and "/" not in m:
        return "google/" + m
    return m


def effective_provider_key() -> tuple[str, str]:
    """(server, model) for the effective background helper (used by summary_policy)."""
    import builtin_llm
    import chatgpt_llm
    import llm
    import memory as store

    mode = effective_mode()
    raw = load_raw()
    if mode == "builtin":
        return ("builtin:" + builtin_llm.server_url(), builtin_llm.model_name())
    if mode == "custom_server" and raw["server_url"]:
        return (raw["server_url"].rstrip("/"), raw["model"])
    if mode == "provider_model" and raw["model"]:
        if chatgpt_llm.active():
            return ("chatgpt", raw["model"])
        server = _main_configured_url(llm)
        return (server, _normalize_vertex_model(server, raw["model"]))
    # Default: same as main
    if chatgpt_llm.active():
        return ("chatgpt", chatgpt_llm.selected_model() or chatgpt_llm.DEFAULT_MODEL)
    if builtin_llm.active():
        return ("builtin:" + builtin_llm.server_url(), builtin_llm.model_name())
    return (_main_configured_url(llm), store.load_llm_model())


def _main_configured_url(llm_mod) -> str:
    fn = getattr(llm_mod, "_configured_server_url", None)
    return fn() if callable(fn) else "http://localhost:8080/v1"


def save(*, mode=None, model=None, server_url=None, api_key=None, clear_key: bool = False) -> dict:
    """Validate and persist helper settings, syncing Built-in server ownership."""
    import builtin_llm
    import builtin_server
    import llm
    import summary_policy

    prev = load_raw()
    new_mode = prev["mode"] if mode is None else str(mode or "").strip().lower()
    if new_mode not in MODES:
        raise ValueError(f"Helper mode must be one of: {', '.join(MODES)}")
    new_model = prev["model"] if model is None else str(model or "").strip()
    new_url = prev["server_url"] if server_url is None else str(server_url or "").strip().rstrip("/")
    url_changed = new_url != prev["server_url"].rstrip("/")
    if clear_key:
        new_key = ""
    elif api_key is not None:
        new_key = str(api_key or "").strip()
    elif url_changed:
        # Never forward an old server's API key to a different server URL.
        new_key = ""
    else:
        new_key = prev["api_key"]

    if new_mode == "builtin" and not builtin_available():
        raise ValueError("No bundled local model is installed yet. Install one first to use it as a helper.")
    if new_mode == "custom_server":
        if new_url and not new_url.lower().startswith(("http://", "https://")):
            raise ValueError("Helper server address must start with http:// or https://")

    payload = {
        "mode": new_mode,
        "model": new_model,
        "server_url": new_url,
        "api_key": new_key,
    }
    with _lock:
        data = _read_file()
        connection = _connection()
        saved = _saved_choices(data)
        if clear_key or api_key is not None:
            # A replaced or cleared key must not come back with another connection.
            for row in saved.values():
                if str(row.get("server_url") or "").rstrip("/") == new_url:
                    row["api_key"] = new_key
        saved[connection] = payload
        _write_file({**payload, "connection": connection, "by_connection": saved})
    _missing.clear()

    # Sync Built-in server ownership when main brain is NOT Built-in.
    if not builtin_llm.active():
        if new_mode == "builtin" and prev["mode"] != "builtin":
            try:
                builtin_server.load(allow_helper=True)
            except Exception as exc:
                print(f"[Amadeus] Built-in helper start deferred: {exc}")
        elif prev["mode"] == "builtin" and new_mode != "builtin":
            try:
                builtin_server.unload()
            except Exception:
                pass

    llm.reset_llm()
    summary_policy.clear_pause()
    return load_public()


def _builtin_ready() -> bool:
    import builtin_server
    st = builtin_server.status()
    return st.get("state") == "loaded"


def _builtin_has_vision() -> bool:
    import builtin_server
    st = builtin_server.status()
    return bool(st.get("state") == "loaded" and st.get("pictures"))


def edit_rewrite_is_cloud(main_url: str) -> bool:
    """Whether the page can use its short deadline, without probing a model."""
    import llm

    mode = effective_mode()
    if mode == "builtin" and _builtin_ready():
        return False
    if mode == "custom_server":
        raw = load_raw()
        if raw["server_url"] and raw["model"]:
            return not llm._is_local_host(raw["server_url"])
    # HTTP main endpoints can fall back to a local auto-detected server.
    return main_url.lower().startswith("https://") and not llm._is_local_host(main_url)


def client_for_job(
    job: str,
    *,
    api_key: str = "",
    main_model: str = "",
    reasoning: str = "off",
    need_vision: bool = False,
    single_call_timeout=None,
):
    """Return the LLM client for `job` according to the Helper Model config.

    - Background jobs raise HelperUnavailable if a configured helper is offline
      (never silently billing the expensive main model).
    - A provider helper the server does not have is replaced by the main model.
    - Interactive helper jobs (web_triage, web_reader, caption, translation, ...)
      fall back cleanly to the main model if the helper is unavailable or lacks vision.
    """
    import builtin_llm
    import chatgpt_llm
    import llm

    def main_client():
        return llm.get_llm(
            api_key, main_model, reasoning=reasoning,
            single_call_timeout=single_call_timeout,
        )

    clean_job = str(job or "other").strip().lower()
    mode = effective_mode()
    if mode == "same" or clean_job not in HELPER_JOBS:
        return main_client()

    raw = load_raw()
    is_bg = clean_job in BACKGROUND_JOBS

    if mode == "provider_model":
        target_model = raw["model"]
        if not target_model:
            return main_client()
        if chatgpt_llm.active():
            return chatgpt_llm.client(
                model=target_model,
                use_saved_reasoning=False,
                timeout=single_call_timeout or chatgpt_llm.REPLY_TIMEOUT,
                single_call=single_call_timeout is not None,
            )
        if is_missing(raw, wait=True):
            return main_client()
        base_url = _main_configured_url(llm)
        norm_model = _normalize_vertex_model(base_url, target_model)
        return llm.get_llm(
            api_key, norm_model, reasoning=reasoning,
            single_call_timeout=single_call_timeout,
        )

    if mode == "builtin":
        if not _builtin_ready():
            if is_bg:
                raise HelperUnavailable("Built-in helper model is not loaded yet.")
            return main_client()
        if need_vision and not _builtin_has_vision():
            return main_client()
        return llm.get_llm_for(
            builtin_llm.server_url(), "", builtin_llm.model_name(),
            reasoning="off", builtin=True,
            single_call_timeout=single_call_timeout,
        )

    if mode == "custom_server":
        url = raw["server_url"].rstrip("/")
        model = raw["model"]
        if not url or not model:
            if is_bg:
                raise HelperUnavailable("Helper server address and model are not configured.")
            return main_client()
        return llm.get_llm_for(
            url, raw["api_key"], model,
            reasoning=reasoning, builtin=False,
            single_call_timeout=single_call_timeout,
        )

    return main_client()


def test_custom_server(server_url: str, api_key: str = "", model: str = "") -> dict:
    """Test connectivity (and optionally one tiny reply) for a custom helper server."""
    import llm

    url = (server_url or "").strip().rstrip("/")
    if not url or not url.lower().startswith(("http://", "https://")):
        return {"ok": False, "error": "Enter a server address starting with http:// or https://"}
    key = (api_key or "").strip()
    if not key:
        saved = load_raw()
        if saved["server_url"].rstrip("/") == url:
            key = saved["api_key"]
    probe = llm.test_server(url, key)
    models = [
        m for m in (probe.get("models") or [])
        if isinstance(m, str) and not (len(key) >= 6 and key in m)
    ]
    err = probe.get("error")
    if isinstance(err, str) and len(key) >= 6 and key in err:
        err = err.replace(key, "[redacted]")
    if not probe.get("reachable"):
        return {"ok": False, "models": [], "error": err or "Server not reachable"}
    if err:
        return {"ok": False, "models": models, "error": err}
    return {"ok": True, "models": models, "error": None}
