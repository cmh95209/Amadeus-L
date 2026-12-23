"""Models that can't switch thinking off are found by their template, not their name."""
import json
import time
from unittest.mock import Mock, patch

import pytest

import builtin_llm
import builtin_server
import chat
import context_window as window
import llm
import local_reasoning
import local_server_caps as caps
import memory
import reply_jobs

BASE = "http://127.0.0.1:8080/v1"
# The parts of real templates that decide it.
MUSE = ("{%- set reasoning_effort = reasoning_effort | default('xhigh', true) -%}"
        "{%- set reasoning_effort_map = {'low': 8, 'medium': 32, 'high': 256, 'xhigh': 512} -%}"
        "<atem:function_calls>")
GPT_OSS = "{%- if reasoning_effort is not defined %}{%- set reasoning_effort = \"medium\" %}{%- endif %}"
QWEN = "{%- if enable_thinking is undefined %}{%- set e = reasoning_effort|default('xhigh') %}{%- endif %}"
GEMMA = "{%- set enable_thinking = enable_thinking | default(false) -%}"
INKLING = "{%- set effort_map = {\"none\": 0.0, \"low\": 0.2} -%}{{ effort_map[reasoning_effort] }}"
HUNYUAN = "{%- if reasoning_effort not in ['high', 'low', 'no_think'] %}{%- endif %}"
SPARK = "{%- if not disable_reasoning and reasoning_effort in reasoning_effort_map %}{%- endif %}"
LLAMA_CAPS = {"supports_reasoning_effort": True, "reasoning_effort_levels": ["low", "medium", "high", "xhigh"],
              "reasoning_effort_rejected": ["minimal", "max"]}
LLAMA_MUSE = {"build_info": "b13368-7b923e60a", "chat_template": MUSE, "chat_template_caps": LLAMA_CAPS}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(window, "_metadata", {})
    monkeypatch.setattr(memory, "load_sampling", memory.default_sampling)
    monkeypatch.setattr(llm.chatgpt_llm, "active", lambda: False)
    monkeypatch.setattr(window.requests, "get", Mock(side_effect=AssertionError("unexpected HTTP")))
    monkeypatch.setattr(builtin_server, "_template", {})
    monkeypatch.setattr(builtin_server, "_state", dict(builtin_server._state))


def response(body, status=200):
    r = Mock(status_code=status, text="")
    r.json.return_value = body
    return r


def server(rows, props):
    """/v1/models answers `rows`, /props?model=x answers props[x]."""
    def get(url, params=None, **_options):
        if url.endswith("/models"):
            return response({"data": rows})
        found = props.get((params or {}).get("model"))
        return response(found or {}, 200 if found else 404)
    return patch.object(window.requests, "get", side_effect=get)


def body(props, level="off", name="amuse", cap=None, **options):
    with patch.object(window, "local_server_properties", return_value=props):
        c = llm.get_llm_for(BASE, "fake", name, reasoning=level, **options)
        payload = c._get_request_payload("hi", **({"max_tokens": cap} if cap else {}))
    return payload["extra_body"], payload.get("max_completion_tokens", payload.get("max_tokens"))


@pytest.mark.parametrize("template,always", [
    (MUSE, True), (GPT_OSS, True), (QWEN, False), (GEMMA, False), (INKLING, False), (HUNYUAN, False),
    (SPARK, False), ("{# enable_thinking is not supported #}" + MUSE, True),
    ("{# reasoning_effort: none #}{{ messages }}", False)])
def test_the_template_decides(template, always):
    for name in ("amuse", "muse-glimmer-1.5-30b"):
        props = {"chat_template": template}
        assert caps.always_thinks(name, props, engine="basalt") is always
        assert caps.profile(name, {"build_info": "b13368", **props})["minimum"] is always


def test_the_name_is_only_the_last_guess():
    assert caps.always_thinks("muse-glimmer", None, engine="basalt")
    assert not caps.always_thinks("muse-glimmer", None)            # an unknown server: as before
    assert not caps.always_thinks("amuse", None, engine="basalt")
    assert caps.always_thinks("amuse", None, engine="basalt", listed={"minimum": True})
    assert not caps.profile("x", {"build_info": "NInfer 1", "chat_template": MUSE})["minimum"]


@pytest.mark.parametrize("level,effort,budget", [
    ("off", "low", 128), ("low", "low", 512), ("medium", "medium", 1024), ("high", "high", 2048)])
def test_llama_cpp_gets_a_level_the_template_takes(level, effort, budget):
    sent, _ = body(LLAMA_MUSE, level)
    assert sent == {"chat_template_kwargs": {"reasoning_effort": effort}, "thinking_budget_tokens": budget}


def test_short_calls_keep_their_room_on_llama_cpp():
    assert body(LLAMA_MUSE, cap=64)[1] == 64 + local_reasoning.MINIMUM_BUDGET
    assert body({"build_info": "b13368", "chat_template": QWEN}, cap=64)[1] == 64


def test_refused_levels_are_never_sent():
    props = {**LLAMA_MUSE, "chat_template_caps": {**LLAMA_CAPS, "reasoning_effort_levels": ["low", "medium"],
                                                  "reasoning_effort_rejected": ["high", "xhigh"]}}
    assert body(props, "high")[0]["chat_template_kwargs"] == {"reasoning_effort": "medium"}
    # An alias is not listed, and not refused either.
    alias = {**LLAMA_CAPS, "reasoning_effort_levels": ["low", "medium", "xhigh"]}
    assert body({**LLAMA_MUSE, "chat_template_caps": alias}, "high")[0][
        "chat_template_kwargs"] == {"reasoning_effort": "high"}


@pytest.mark.parametrize("template", [QWEN, GEMMA, INKLING, None])
@pytest.mark.parametrize("level", ["off", "high"])
def test_models_with_a_real_switch_are_sent_what_they_were(template, level):
    props = {"build_info": "b13368", "chat_template_caps": LLAMA_CAPS, "chat_template": template}
    expected = {"chat_template_kwargs": {"enable_thinking": level != "off"}}
    if level != "off":
        expected["thinking_budget_tokens"] = 2048
    assert body(props, level, name="muse-glimmer")[0] == expected


def test_settings_label_follows_the_template_not_the_alias():
    rows = [{"id": name, "owned_by": "basalt"} for name in ("amuse", "muse-glimmer", "locked-muse-glimmer")]
    with server(rows, {"amuse": {"chat_template": MUSE}, "muse-glimmer": {"chat_template": QWEN}}) as get:
        facts = llm.test_server(BASE)["local_models"]
    assert {n: f["minimum"] for n, f in facts.items()} == {
        "amuse": True, "muse-glimmer": False, "locked-muse-glimmer": True}
    asked = [c.kwargs["params"] for c in get.call_args_list if c.args[0].endswith("/props")]
    assert len(asked) == 3 and all(p["autoload"] == "false" for p in asked)
    # Unreadable later: the saved listing remembers it, for Settings and for requests.
    with server(rows, {}):
        assert llm.test_server(BASE)["local_models"]["amuse"]["minimum"]
    listed = window.listed_local_model(BASE, "amuse")
    assert caps.profile("amuse", {"locked": True}, listed=listed)["minimum"]


def test_settings_label_on_llama_cpp():
    row = {"id": "any.gguf", "owned_by": "llamacpp"}
    with server([row], {"any.gguf": LLAMA_MUSE}):
        assert llm.test_server(BASE)["always_think"] == ["any.gguf"]
    with server([row], {"any.gguf": {"chat_template": GEMMA}}):
        assert "always_think" not in llm.test_server(BASE)
    # Other programs are not asked.
    with server([{**row, "owned_by": "library"}], {"any.gguf": LLAMA_MUSE}) as get:
        assert "always_think" not in llm.test_server(BASE)
        assert get.call_count == 1


def test_built_in_model_answers_from_what_it_loaded():
    off = {"chat_template_kwargs": {"enable_thinking": False}}
    options = dict(level="off", name=builtin_llm.ALIAS, builtin=True)
    assert body(None, **options)[0] == off
    builtin_server._set_template({"chat_template": GEMMA})
    assert body(None, **options)[0] == off and not builtin_server.status()["always_reasons"]
    builtin_server._set_template({"chat_template": MUSE, "chat_template_caps": LLAMA_CAPS})
    assert body(None, **options)[0] == {"chat_template_kwargs": {"reasoning_effort": "low"},
                                        "thinking_budget_tokens": 128}
    assert builtin_server.status()["always_reasons"]
    assert "chat_template" not in json.dumps(builtin_server.status())


def test_a_helper_that_hangs_leaves_the_main_model_a_turn():
    calls = []

    def translate(client, *_args, **_options):
        calls.append(client)
        if client == "helper":
            time.sleep(reply_jobs.remaining() + 0.02)   # the client's own time limit
            reply_jobs.remaining()
        assert reply_jobs.remaining() > 0.3
        return "Hello."

    with patch.object(chat, "_translate_reply_en", side_effect=translate), \
            patch.object(chat, "_translation_llm", return_value="helper"), \
            patch.object(chat, "get_llm", return_value="main"), \
            patch.object(chat.helper_llm, "effective_mode", return_value="custom_server"):
        with reply_jobs.work(reply_jobs.Job(0, None, time.monotonic() + 0.8)):
            assert chat._translate_with_fallback("やあ", [], main_model_s=0.5) == "Hello."
        assert calls == ["helper", "main"]
        # Without time set aside, the reply's own limit still ends it.
        with reply_jobs.work(reply_jobs.Job(0, None, time.monotonic() + 0.1)):
            with pytest.raises(reply_jobs.Deadline):
                chat._translate_with_fallback("やあ", [])


def test_backfill_uses_the_helper_state_its_client_was_made_with():
    turn = Mock(assistant_id=1)
    turn.pack.assistant_reply_JPS = "やあ"
    turn._set_en = Mock()
    answers = Mock(side_effect=[RuntimeError("helper offline"), "Hello."])
    with patch.object(chat, "_translate_reply_en", answers), patch.object(chat, "_reply_llm", return_value="main"), \
            patch.object(chat.store, "update_message_content"), patch.object(chat, "_save_thoughts"), \
            patch.object(chat.helper_llm, "effective_mode", return_value="same"):   # changed since
        chat._backfill_english(turn, "helper", [], helper=True)
    assert answers.call_args_list[1].args[0] == "main"
    assert turn._set_en.call_args.args[0] == "Hello."
