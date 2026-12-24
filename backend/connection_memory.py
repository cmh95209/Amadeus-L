"""What each connection was last set to (provider memory, 2026-12-22).

Every connection keeps its own main model and total prompt cap, so going back
to a provider brings back the setup used there. The background helper keeps
its choice per connection in helper_llm.json (helper_llm.py), under the same
names; the memory sidecar reads that file and mirrors connection_id().

A connection is a server address: every custom address is its own, "" is the
auto-detected local server, all Vertex endpoints are one, and ChatGPT sign-in
is one. Her built-in model keeps its own cap (builtin_llm.py).

leave() notes the setup in use just before a switch, enter() brings back the
new connection's cap right after it. A connection used for the first time
keeps the cap in use. A model name that only rode along to a new connection
is "carried": it is not remembered there until its server lists it or the user
picks another one. "#custom" is the last custom address. Never holds a key. A file that cannot be read or
written only costs the memory, never the switch.
"""
import json
import os
import threading

FILE_NAME = "connection_memory.json"
AUTO = "auto"
VERTEX = "vertex"
CHATGPT = "chatgpt"
CUSTOM = "#custom"

_lock = threading.RLock()


def setting_path() -> str:
    import memory as store
    return os.path.join(os.path.dirname(os.path.abspath(store.PATH_TO_MEMORY)), FILE_NAME)


def connection_id(address: str) -> str:
    """The name one server address is remembered under."""
    clean = (address or "").strip().lower().rstrip("/")
    if not clean:
        return AUTO
    return VERTEX if "aiplatform.googleapis.com" in clean else clean


def server_id() -> str:
    """The saved Custom Model connection, whatever she runs on now."""
    import memory as store
    return connection_id(store.load_llm_server())


def current() -> str:
    import chatgpt_llm
    return CHATGPT if chatgpt_llm.active() else server_id()


def _load() -> dict:
    try:
        with open(setting_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)}


def _write(data: dict) -> None:
    path = setting_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def model_for(connection: str) -> str:
    """The main model last used there ("" = none yet)."""
    model = _load().get(connection, {}).get("model")
    return model if isinstance(model, str) else ""


def models() -> dict:
    """{connection: model} for Settings."""
    return {name: row["model"] for name, row in _load().items()
            if isinstance(row.get("model"), str) and row["model"]}


def custom_address() -> str:
    """The custom address last left for another provider."""
    address = _load().get(CUSTOM, {}).get("address")
    return address if isinstance(address, str) else ""


def note_model(model: str, *, confirmed: bool = False) -> None:
    """The saved connection's model was saved, or its server lists it
    (`confirmed`). Saving a carried name again proves nothing: Settings
    sends back the name it shows."""
    model = (model or "").strip()
    if not model:
        return
    try:
        with _lock:
            data = _load()
            row = data.setdefault(server_id(), {})
            if row.get("carried") == model and not confirmed:
                return
            if row.get("model") == model and "carried" not in row:
                return
            row.pop("carried", None)
            row["model"] = model
            _write(data)
    except Exception as exc:
        print(f"[Amadeus] Connection model was not remembered: {exc!r}")


def recall_model() -> str:
    """After a switch: the main model last used on this connection. With none,
    the name still in use is marked as carried over and "" is returned."""
    import memory as store
    try:
        with _lock:
            data = _load()
            row = data.setdefault(server_id(), {})
            if isinstance(row.get("model"), str) and row["model"]:
                return row["model"]
            model = store.load_llm_model(default_model="").strip()
            if model:
                row["carried"] = model
                _write(data)
    except Exception as exc:
        print(f"[Amadeus] The remembered model was not restored: {exc!r}")
    return ""


def leave(custom: str = "") -> None:
    """Note the setup in use. Call before the connection or brain changes.
    `custom` is the address in use when it is a custom one."""
    import builtin_llm
    import memory as store
    try:
        with _lock:
            data = _load()
            model = store.load_llm_model(default_model="").strip()
            row = data.setdefault(server_id(), {})
            # An emptied Model box does not forget the last one.
            if model and row.get("carried") != model:
                row.pop("carried", None)
                row["model"] = model
            if custom:
                data[CUSTOM] = {"address": custom}
            if not builtin_llm.active():
                data.setdefault(current(), {})["cap"] = store.load_context_budget()
            _write(data)
    except Exception as exc:
        print(f"[Amadeus] Connection setup was not remembered: {exc!r}")


def enter() -> None:
    """Bring back the cap of the connection now in use."""
    import builtin_llm
    import memory as store
    try:
        with _lock:
            row = _load().get(current(), {})
            if "cap" in row and not builtin_llm.active():
                store.save_context_budget(row["cap"])
    except Exception as exc:
        print(f"[Amadeus] The remembered prompt cap was not restored: {exc!r}")
