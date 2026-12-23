"""Provider memory: each connection keeps its model, helper and prompt cap.
Offline; every file is in a temp folder."""
import ast
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import builtin_llm
import builtin_server
import chat
import chatgpt_llm
import connection_memory
import context_window as window
import helper_llm
import llm
import memory
import providers

VERTEX = "https://aiplatform.googleapis.com/v1/projects/p/locations/global/endpoints/openapi"
ROUTER = "https://openrouter.ai/api/v1"
BASALT = "http://127.0.0.1:8080/v1"
SIDECAR = Path(__file__).resolve().parents[2] / "memory_sidecar" / "cm_sidecar.py"


@pytest.fixture
def app(monkeypatch, tmp_path):
    # Other test files leave their own copies in sys.modules, and the code under
    # test imports late: it must meet the modules patched here.
    for module in (builtin_llm, builtin_server, chat, chatgpt_llm, connection_memory, window,
                   helper_llm, llm, memory, providers):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(memory, "DATA_DIR", str(tmp_path))
    for name, file in (("PATH_TO_MEMORY", "memory.db"), ("PATH_TO_LLM_SERVER", "llm_server.txt"),
                       ("PATH_TO_LLM_MODEL", "llm_model.txt"), ("PATH_TO_API_KEY", "api_key.txt"),
                       ("PATH_TO_CONTEXT_BUDGET", "context_budget.txt")):
        monkeypatch.setattr(memory, name, str(tmp_path / file))
    monkeypatch.setattr(llm, "_SERVER_FILE", tmp_path / "llm_server.txt")
    state = SimpleNamespace(chatgpt=False, builtin=False, props=None, tmp=tmp_path)
    monkeypatch.setattr(chatgpt_llm, "active", lambda: state.chatgpt)
    monkeypatch.setattr(builtin_llm, "active", lambda: state.builtin)
    monkeypatch.setattr(helper_llm, "builtin_available", lambda: True)
    monkeypatch.setattr(window, "local_server_properties", lambda *a, **k: state.props)
    server = SimpleNamespace(state="unloaded", load=Mock(), unload=Mock())
    monkeypatch.setattr(builtin_server, "status", lambda: {"state": server.state})
    monkeypatch.setattr(builtin_server, "load", server.load)
    monkeypatch.setattr(builtin_server, "unload", server.unload)
    state.server = server
    return state


def use(address, model=None):
    """Switch like Settings does; `model` is what the user picked there."""
    remembered = providers.switch_server(address)
    if model or remembered:
        memory.save_llm_model(model or remembered)
    return remembered


def test_going_back_restores_model_helper_and_cap(app):
    use(VERTEX, "google/gemini-main")
    helper_llm.save(mode="provider_model", model="gemini-flash")
    memory.save_context_budget(153600)

    assert use(BASALT, "muse") == ""
    assert helper_llm.effective_mode() == "same"
    assert memory.load_context_budget() == 153600   # first visit keeps the cap in use
    memory.save_context_budget(None)

    assert use(ROUTER, "maker/model") == ""
    assert helper_llm.load_raw()["mode"] == "same"
    helper_llm.save(mode="provider_model", model="maker/small")

    assert use(VERTEX) == "google/gemini-main"
    assert helper_llm.load_raw()["model"] == "gemini-flash"
    assert memory.load_context_budget() == 153600
    assert use(BASALT) == "muse"
    assert helper_llm.effective_mode() == "same"
    assert memory.load_context_budget() is None
    use(ROUTER)
    assert helper_llm.load_raw()["model"] == "maker/small"


def test_custom_addresses_and_vertex_regions(app):
    name = connection_memory.connection_id
    assert name("http://127.0.0.1:8080/v1/") == name(BASALT) != name("http://127.0.0.1:8001/v1")
    assert name(VERTEX) == name(VERTEX.replace("global", "us-central1")) == "vertex"
    assert name("") == "auto"
    use(VERTEX, "google/a")
    assert use(VERTEX.replace("global", "us-central1")) == ""   # same connection: nothing to restore


def test_older_helper_file_belongs_to_the_connection_in_use(app):
    use(VERTEX, "google/a")
    (app.tmp / "helper_llm.json").write_text(json.dumps(
        {"mode": "provider_model", "model": "gemini-flash", "server_url": "", "api_key": ""}))
    assert helper_llm.effective_mode() == "provider_model"
    use(BASALT, "muse")
    assert helper_llm.load_raw()["mode"] == "same"
    use(VERTEX)
    assert helper_llm.load_raw()["model"] == "gemini-flash"


def test_independent_helper_stays_but_is_not_a_choice(app):
    use(VERTEX, "google/a")
    helper_llm.save(mode="provider_model", model="gemini-flash")
    use(ROUTER, "m/a")
    helper_llm.save(mode="custom_server", server_url="http://127.0.0.1:9/v1", model="small", api_key="k")
    use(BASALT, "muse")
    assert helper_llm.load_raw()["mode"] == "custom_server"
    use(VERTEX)
    assert helper_llm.load_raw()["mode"] == "provider_model"
    use(BASALT)
    assert helper_llm.load_raw()["mode"] == "same"   # it was only carried over


def test_an_untouched_same_as_main_comes_back(app):
    use(VERTEX, "google/a")                          # no helper ever chosen
    use(ROUTER, "m/a")
    helper_llm.save(mode="custom_server", server_url="http://127.0.0.1:9/v1", model="small")
    use(BASALT, "muse")
    assert helper_llm.load_raw()["mode"] == "custom_server"   # first visit: stays
    use(VERTEX)
    assert helper_llm.load_raw()["mode"] == "same"


def test_builtin_helper_starts_and_stops_with_its_connection(app):
    use(VERTEX, "google/a")
    helper_llm.save(mode="provider_model", model="gemini-flash")
    use(ROUTER, "m/a")
    helper_llm.save(mode="builtin")
    app.server.load.reset_mock()
    use(VERTEX)
    app.server.unload.assert_called_once()
    use(ROUTER)
    app.server.load.assert_called_once_with(allow_helper=True)


def test_a_cleared_or_replaced_key_does_not_come_back(app):
    helper = "http://127.0.0.1:9/v1"
    for address in (VERTEX, ROUTER):
        use(address, "m")
        helper_llm.save(mode="custom_server", server_url=helper, model="small", api_key="old")
    helper_llm.save(clear_key=True)
    use(VERTEX)
    assert helper_llm.load_raw()["api_key"] == ""
    assert "old" not in (app.tmp / "helper_llm.json").read_text()


def test_chatgpt_has_its_own_choice(app):
    use(VERTEX, "google/a")
    helper_llm.save(mode="provider_model", model="gemini-flash")
    connection_memory.leave()
    was = helper_llm.before_switch()
    app.chatgpt = True
    connection_memory.enter()
    helper_llm.after_switch(was)
    assert helper_llm.load_raw()["mode"] == "same"
    helper_llm.save(mode="provider_model", model="gpt-mini")
    app.chatgpt = False
    assert helper_llm.load_raw()["model"] == "gemini-flash"


def test_broken_memory_file_never_stops_a_switch(app):
    (app.tmp / "connection_memory.json").write_text("{broken")
    use(VERTEX, "google/a")
    use(BASALT, "muse")
    assert memory.load_llm_server() == BASALT
    assert use(VERTEX) == "google/a"


class ServerSays(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status_code = status


def test_missing_helper_uses_the_main_model_until_it_is_back(app, monkeypatch):
    use(BASALT, "muse")
    helper_llm.save(mode="provider_model", model="small")
    made = Mock(side_effect=lambda key, model, **k: model)
    monkeypatch.setattr(llm, "get_llm", made)
    client = lambda: helper_llm.client_for_job("summary", main_model="muse")
    app.props = {"model_missing": True}
    assert client() == "muse" and helper_llm.effective_mode() == "same"
    assert helper_llm.load_public()["missing"] is True
    assert helper_llm.load_raw()["model"] == "small"
    app.props = {}
    assert client() == "small" and helper_llm.load_public()["missing"] is False


@pytest.mark.parametrize("error, missing", [
    (ServerSays(404, "The model `small` does not exist"), True),
    (ServerSays(400, "maker/small is not a valid model ID"), True),
    (llm.LocalModelMismatch("no"), True),
    (ServerSays(404, "No endpoints found for maker/small."), True),
    (ServerSays(404, "No endpoints found that support image input"), False),
    (ServerSays(404, "page not found"), False),
    (ServerSays(429, "model not found"), False),
    (ServerSays(400, "context too long for this model"), False),
])
def test_only_a_missing_model_counts(app, error, missing):
    use(ROUTER, "maker/big")
    helper_llm.save(mode="provider_model", model="maker/small")
    helper_llm.note_failure(ROUTER, "maker/big", error)
    assert helper_llm.effective_mode() == "provider_model"
    helper_llm.note_failure(ROUTER, "maker/small", error)
    assert (helper_llm.effective_mode() == "same") is missing
    helper_llm._missing.update({key: time.monotonic() - 1 for key in helper_llm._missing})
    assert helper_llm.effective_mode() == "provider_model"   # tried again later


def test_a_failed_call_reports_the_helper(app, monkeypatch):
    use(ROUTER, "maker/big")
    helper_llm.save(mode="provider_model", model="maker/small")
    call = llm._notes_missing_helper(Mock(__name__="call", side_effect=ServerSays(404, "no such model")))
    with pytest.raises(ServerSays):
        call(SimpleNamespace(openai_api_base=ROUTER, model_name="maker/small", _amadeus_connection_test=False))
    assert helper_llm.effective_mode() == "same"


def test_translation_falls_back_then_keeps_her_line(app, monkeypatch):
    use(ROUTER, "maker/big")
    helper_llm.save(mode="provider_model", model="maker/small")
    monkeypatch.setattr(chat, "_translation_llm", lambda *a, **k: "helper")
    monkeypatch.setattr(chat, "get_llm", lambda *a, **k: "main")
    monkeypatch.setattr(chat, "_display_is_japanese", lambda: False)
    line = "うん、ちゃんと聞こえてるよ。"
    asked = []

    def translate(client, jps, lines):
        asked.append(client)
        if client == "helper" or fail:
            raise RuntimeError("down")
        return "Yes, I can hear you."

    monkeypatch.setattr(chat, "_translate_reply_en", translate)
    fail = False
    assert chat._plain_display_pack(line, []).assistant_reply_ENG == "Yes, I can hear you."
    assert asked == ["helper", "main"]
    fail = True
    pack = chat._plain_display_pack(line, [])
    assert pack.assistant_reply_JPS == pack.assistant_reply_ENG == line   # the page offers "Translate again"


def test_automatic_cap_follows_the_reported_window():
    cap = window.automatic_cap
    assert cap(window.ModelLimits(131072), local=True) == 65536
    assert cap(window.ModelLimits(32768), local=True) == 32768
    assert cap(window.ModelLimits(8192), local=True) == 8192
    assert cap(window.LOCAL_UNKNOWN_LIMITS, local=True) == 16384
    assert cap(window.UNKNOWN_LIMITS, local=False) == 65536


def sidecar(app, **scope):
    names = {"_connection_id", "_choice_for_connection", "_read_helper_llm", "_learning_mode",
             "_learning_provider", "_read_app_llm", "_helper_is_missing", "_says_model_missing",
             "_is_auth_rejection", "_extract_with_current_llm", "_extract_with", "_is_local_host"}
    tree = ast.parse(SIDECAR.read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == names

    class LearningUnavailable(Exception):
        pass

    found = {"os": os, "json": json, "time": time, "log": lambda *_: None, "_missing_helper": {},
             "HELPER_RECHECK_S": 600, "HELPER_RECHECK_LOCAL_S": 60, "LearningUnavailable": LearningUnavailable,
             "SERVER_FILE": str(app.tmp / "llm_server.txt"), "MODEL_FILE": str(app.tmp / "llm_model.txt"),
             "KEY_FILE": str(app.tmp / "api_key.txt"), "LLM_MODE_FILE": str(app.tmp / "local_llm.json"), **scope}
    exec(compile(ast.Module(nodes, []), str(SIDECAR), "exec"), found)
    return found


def test_sidecar_reads_the_same_helper_as_the_app(app):
    use(VERTEX, "google/a")
    memory.save_api_key("k")
    helper_llm.save(mode="provider_model", model="gemini-flash")
    engine = sidecar(app)
    for address, model in ((VERTEX, None), (BASALT, "muse"), ("", "auto-model"), (ROUTER, "m/a"), (VERTEX, None)):
        use(address, model)
        assert engine["_connection_id"]() == connection_memory.current()
        assert engine["_read_helper_llm"]()["mode"] == helper_llm.load_raw()["mode"]
    assert engine["_learning_provider"]()[1] == "google/gemini-flash"
    use(BASALT)
    assert engine["_learning_provider"]()[1] == "muse"
    (app.tmp / "local_llm.json").write_text('{"mode": "chatgpt"}')
    assert engine["_connection_id"]() == "chatgpt"


def test_the_new_key_is_in_use_before_the_helper_starts_or_stops(app, monkeypatch):
    use(VERTEX, "google/a")
    helper_llm.save(mode="builtin")
    use(ROUTER, "m/a")
    helper_llm.save(mode="provider_model", model="m/small")
    use(VERTEX)
    memory.save_api_key("old")
    (app.tmp / "api_keys.json").write_text(json.dumps({"openrouter": "new"}))
    monkeypatch.setattr(providers, "set_key_hook", memory.save_api_key)
    seen = []
    app.server.unload.side_effect = lambda: seen.append(
        (memory.load_llm_server(), memory.load_api_key(), providers.active_id()))
    assert providers.activate("openrouter")["model"] == "m/a"
    assert seen == [(ROUTER, "new", "openrouter")]


def test_auto_detect_checks_the_server_really_in_use(app, monkeypatch):
    monkeypatch.setattr(llm, "_last_found", ("", ""))
    monkeypatch.setattr(llm, "autodetect_url", lambda: BASALT)
    asked = []
    monkeypatch.setattr(window, "local_server_properties",
                        lambda server, *a, **k: asked.append(server) or app.props)
    use("", "muse")
    helper_llm.save(mode="provider_model", model="small")
    asked.clear()
    monkeypatch.setattr(llm, "_last_found", ("", ""))
    assert helper_llm.effective_mode() == "provider_model" and asked == []   # nothing found yet: no guess
    app.props = {"model_missing": True}
    made = Mock(side_effect=lambda key, model, **k: model)
    monkeypatch.setattr(llm, "get_llm", made)
    assert helper_llm.client_for_job("summary", main_model="muse") == "muse"
    assert helper_llm.effective_mode() == "same" and set(asked) == {BASALT}
    app.props = None
    helper_llm.note_failure(BASALT, "small", ServerSays(404, "no such model"))
    assert helper_llm.effective_mode() == "same"


def test_a_carried_over_model_is_not_remembered(app):
    use(VERTEX, "google/a")
    assert use(BASALT) == ""                         # its list could not be read
    connection_memory.note_model("google/a")         # Settings sends back the name it shows
    use(VERTEX)
    assert "google/a" not in {v for k, v in connection_memory.models().items() if k != "vertex"}
    use(BASALT)
    connection_memory.note_model("google/a", confirmed=True)   # this server does list it
    use(VERTEX, "google/b")
    assert use(BASALT) == "google/a"
    use(ROUTER)
    chat.connection_memory.note_model("m/picked")
    memory.save_llm_model("m/picked")
    use(VERTEX)
    assert use(ROUTER) == "m/picked"


def test_the_last_custom_address_is_offered_again(app, monkeypatch):
    monkeypatch.setattr(providers.vertex_auth, "info", lambda: {"configured": False, "address": ""})
    use(BASALT, "muse")
    assert providers.listing()["custom_address"] == BASALT
    use(ROUTER, "m/a")
    listing = providers.listing()
    assert (listing["active"], listing["custom_address"]) == ("openrouter", BASALT)
    assert set(listing["remembered_models"]) == {BASALT}   # only connections, never the address row


def test_local_helper_is_tried_again_soon(app):
    for address, wait in ((BASALT, helper_llm.MISSING_RECHECK_LOCAL_S), (ROUTER, helper_llm.MISSING_RECHECK_S)):
        use(address, "big")
        helper_llm.save(mode="provider_model", model="small")
        helper_llm.note_failure(address, "small", ServerSays(404, "No endpoints found for small."))
        left = helper_llm._missing[(address, "small")] - time.monotonic()
        assert wait - 5 < left <= wait


def test_routes_restore_the_setup(app, monkeypatch):
    import api
    monkeypatch.setitem(sys.modules, "api", api)
    for name, module in (("providers", providers), ("memory", memory), ("helper_llm", helper_llm),
                         ("connection_memory", connection_memory), ("chat", chat), ("llm", llm),
                         ("builtin_llm", builtin_llm), ("builtin_server", builtin_server),
                         ("chatgpt_llm", chatgpt_llm)):
        monkeypatch.setattr(api, name, module)
    monkeypatch.setattr(api, "setLLMModel", chat.setLLMModel)
    monkeypatch.setattr(chat, "LLM_Model", "")
    monkeypatch.setattr(providers, "set_key_hook", memory.save_api_key)
    monkeypatch.setattr(providers, "clear_key_hook", None)
    monkeypatch.setattr(api.gemini_cache, "clear_all", Mock())
    offline = {"reachable": False, "models": [], "loading": False, "error": "x", "has_key": False}
    monkeypatch.setattr(providers, "probe", lambda *a: dict(offline))
    client = api.application.test_client()

    def post(path, body):
        answer = client.post(path, json=body)
        assert answer.status_code == 200, answer.get_json()
        return answer.get_json()

    post("/llm/provider", {"id": "openrouter", "model": "m/a"})
    helper_llm.save(mode="provider_model", model="m/small")
    # A server whose list cannot be read, then Save again with the name on screen.
    shown = post("/llm/key", {"provider": "custom", "key": "", "address": BASALT})["model"]
    assert shown == "m/a"
    post("/llm/provider", {"id": "custom", "address": BASALT, "model": shown})
    assert helper_llm.effective_mode() == "same"
    assert post("/llm/key", {"provider": "openrouter", "key": ""})["model"] == "m/a"
    assert helper_llm.load_raw()["model"] == "m/small"
    assert connection_memory.connection_id(BASALT) not in connection_memory.models()
    post("/llm/key", {"provider": "custom", "key": "", "address": BASALT, "model": "muse"})
    post("/llm/provider", {"id": "openrouter"})
    assert post("/llm/provider", {"id": "custom", "address": BASALT})["model"] == "muse"

    # The same name as on the provider before, but picked while switching.
    post("/llm/provider", {"id": "openai", "model": "same-name"})
    post("/llm/provider", {"id": "groq", "model": "same-name"})
    post("/llm/provider", {"id": "openai", "model": "other"})
    assert post("/llm/provider", {"id": "groq"})["model"] == "same-name"
    post("/llm/provider", {"id": "custom", "address": BASALT})

    monkeypatch.setattr(builtin_llm, "describe", lambda: {})
    monkeypatch.setattr(providers, "refresh_vertex_if_due", Mock())
    monkeypatch.setattr(api, "_chatgpt_user_device", lambda: True)
    monkeypatch.setattr(api.chatgpt_auth, "status", lambda: {"signed_in": True})
    monkeypatch.setattr(builtin_llm, "save_mode", lambda mode: setattr(app, "chatgpt", mode == "chatgpt"))
    memory.save_context_budget(40000)
    helper_llm.save(mode="provider_model", model="muse-small")
    post("/setBrainMode", {"mode": "chatgpt"})
    assert helper_llm.load_raw()["mode"] == "same"
    memory.save_context_budget(90000)
    post("/setBrainMode", {"mode": "custom"})
    assert helper_llm.load_raw()["model"] == "muse-small"
    assert memory.load_context_budget() == 40000


@pytest.mark.parametrize("address", [BASALT, ROUTER])
def test_memory_learning_falls_back_to_the_main_model(app, address):
    use(address, "big")
    memory.save_api_key("k")
    helper_llm.save(mode="provider_model", model="small")
    used = []

    def collect(settings):
        used.append(settings[1])
        if settings[1] == "small":
            raise ServerSays(404, "no such model: small")
        return "learned"

    engine = sidecar(app, get_llm=lambda settings: settings,
                     llm_ready=lambda server, model, key, raise_auth=False: (model == "big", ["big"]))
    assert engine["_extract_with_current_llm"](collect) == "learned"
    assert used == (["big"] if address == BASALT else ["small", "big"])
    assert engine["_learning_provider"]()[1] == "big"


def test_memory_learning_still_waits_for_a_missing_main_model(app):
    use(BASALT, "big")
    engine = sidecar(app, get_llm=Mock(), llm_ready=lambda *a, **k: (False, ["other"]))
    with pytest.raises(engine["LearningUnavailable"]):
        engine["_extract_with_current_llm"](Mock())
