"""Offline local transport contracts, including custom main + built-in helper."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

import api
import builtin_llm
import chat
import context_window as window
import llm
import local_reasoning
import local_server_caps as caps
import memory

BASE = "http://127.0.0.1:8080/v1"
MUSE = "muse-glimmer-1.5-30b"
BASALT = {"build_info": "basalt 0.10.0", "model_alias": MUSE,
          "default_generation_settings": {"n_ctx": 262144},
          "chat_template_caps": {"supports_reasoning_effort": True}}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(window, "_metadata", {})
    monkeypatch.setattr(window, "_token_counts", window.OrderedDict())
    monkeypatch.setattr(memory, "load_sampling", memory.default_sampling)
    monkeypatch.setattr(llm.chatgpt_llm, "active", lambda: False)
    monkeypatch.setattr(window.requests, "get", Mock(side_effect=AssertionError("unexpected HTTP")))


def response(body, status=200):
    r = Mock(status_code=status)
    r.json.return_value = body
    return r


def client(level="off", name=MUSE):
    return llm.client_for(BASE, "fake", name, reasoning=level, timeout=5)


@pytest.mark.parametrize("level,strength,budget", [
    ("off", "low", 128), ("low", "low", 512), ("medium", "medium", 1024), ("high", "high", 2048)])
def test_muse_test_cap_and_budget(level, strength, budget):
    with patch.object(window, "local_server_properties", return_value=BASALT):
        c = client(level)
        for stream in (True, False):
            payload = c._get_request_payload("こんにちは", stream=stream)
            assert payload["extra_body"] == {"reasoning_effort": strength, "reasoning_budget_tokens": budget}
            assert payload.get("max_completion_tokens", payload.get("max_tokens")) == 200 + budget
        assert c.extra_body["chat_template_kwargs"]["enable_thinking"] == (level != "off")


def test_normal_reply_and_retry_keep_independent_budgets():
    with patch.object(window, "local_server_properties", return_value=BASALT):
        c = llm.get_llm_for(BASE, "fake", MUSE, reasoning="high")
        retry = chat._without_thinking(c)
        first = c._get_request_payload("hi")
        second = c._get_request_payload("hi", **retry.kwargs)
        assert second["extra_body"] == {"reasoning_effort": "low", "reasoning_budget_tokens": 128}
        assert c._get_request_payload("hi") == first
        assert first["extra_body"]["reasoning_effort"] == "high"
        assert window.reply_allowance(*window.client_options(c)) == 4096 + 2048


@pytest.mark.parametrize("build", ["Strata 0.2.36", "Strata legacy", "basalt 0.10.0"])
def test_explicit_effort_and_real_off(build):
    with patch.object(window, "local_server_properties", return_value={"build_info": build}):
        assert client("medium", "qwen")._get_request_payload("hi")["extra_body"] == {
            "reasoning_effort": "medium", "reasoning_budget_tokens": 1024}
        assert client("off", "qwen")._get_request_payload("hi")["extra_body"] == {
            "chat_template_kwargs": {"enable_thinking": False}}


def test_preserve_sampling_and_unsupported_effort():
    params = {"chat_template_kwargs": {"enable_thinking": True}, "thinking_budget_tokens": 512,
              "top_k": 64, "repetition_penalty": 1.05}
    for engine in ("unknown", "llama.cpp"):
        assert local_reasoning.adapt(params, "low", {"engine": engine}) is params
    props = {"build_info": "basalt 0.10", "chat_template_caps": {"supports_reasoning_effort": False}}
    wire = local_reasoning.adapt(params, "low", caps.profile("gemma", props))
    assert wire["top_k"] == 64 and wire["repetition_penalty"] == 1.05
    assert "reasoning_effort" not in wire and wire["reasoning_budget_tokens"] == 512


def test_builtin_keeps_its_own_tuning_even_with_external_main():
    # Other suites reload the launcher. Patch the same runtime import as the client.
    import builtin_server
    state = dict(state="loaded", file="sample.gguf", since=18, context_window=8192, pictures=True)
    with patch.object(builtin_server, "status", return_value=state), patch.object(
            window, "local_server_properties", side_effect=AssertionError("no probes")):
        c = llm.get_llm_for("http://127.0.0.1:8091/v1", "fake", MUSE, builtin=True, reasoning="medium")
        assert llm.context_limits(c).total == 8192
        assert window.encoding_for(c).model[-2:] == ("sample.gguf", 18)
        assert caps.builtin_capabilities(state)["media"] == ["image"]
        assert c.max_tokens == 1536 + 1024
        assert c._get_request_payload("hi")["extra_body"] == {
            "chat_template_kwargs": {"enable_thinking": True}, "thinking_budget_tokens": 1024}
        assert caps.builtin_capabilities(dict(state, state="failed"))["context"] is None


def test_discovery_excludes_image_generator_and_preserves_aliases():
    rows = [{"owned_by": "strata", "id": "main", "limit": {"output": 1024}, "context_length": 8192,
             "status": {"value": "unloaded"}, "architecture": {"input_modalities": ["image", "text"]}},
            {"owned_by": "strata", "id": "alias", "alias_of": "main"},
            {"owned_by": "strata", "id": "paint", "architecture": {"output_modalities": ["image"]}}]
    with patch.object(window.requests, "get", return_value=response({"data": rows})):
        probe = llm.test_server(BASE)
    assert probe["models"] == ["main", "alias"]
    fact = probe["local_models"]["main"]
    assert (fact["state"], fact["context"], fact["output"], fact["media"]) == ("unloaded", 8192, 1024, ["image"])


def test_explicit_url_cannot_switch_to_a_different_server(tmp_path):
    f = tmp_path / "server.txt"
    f.write_text(BASE, encoding="utf8")
    with patch.object(llm, "_SERVER_FILE", f), patch.object(builtin_llm, "active", return_value=False), \
            patch.object(llm, "_port_alive", side_effect=lambda h, p, timeout=1.5: p == 8000):
        assert llm._server_url() == BASE


def test_auto_8080_requires_engine_metadata(monkeypatch):
    monkeypatch.setattr(llm, "_engine_on_8080", False)
    with patch.object(llm, "_port_alive", side_effect=lambda h, p, timeout=1.5: p == 8080), \
            patch.object(window.requests, "get", side_effect=[response({"data": [{"id": "other"}]}),
                         response({"data": [{"id": MUSE, "owned_by": "basalt"}]})]) as get:
        assert llm.autodetect_url() == llm.DEFAULT_SERVER_URL
        assert llm.autodetect_url() == BASE
        assert "headers" not in get.call_args.kwargs and not get.call_args.kwargs["allow_redirects"]


def test_model_specific_context_tokenizer_and_concurrent_refresh():
    c = SimpleNamespace(model_name="ModelCase", openai_api_base=BASE)
    replies = [response(BASALT), response(dict(BASALT, model_alias=c.model_name,
                                                default_generation_settings={"n_ctx": 4096})),
               response({}, 401)]
    def resolve(_):
        return window.resolve_limits(BASE, c.model_name, local=True, wait=True).total
    with patch.object(window.requests, "get", side_effect=replies) as get, ThreadPoolExecutor(6) as pool:
        assert list(pool.map(resolve, range(8))) == [4096] * 8
        assert get.call_count == 3
        assert get.call_args_list[1].kwargs["params"] == {"model": "ModelCase"}
        assert "headers" not in get.call_args.kwargs   # the listing is asked for without a key
    with patch.object(window.requests, "post", return_value=response({"tokens": [1]})) as post:
        assert window.encoding_for(c).count("hello") == 1
        assert post.call_args.kwargs["json"] == {"content": "hello", "model": "ModelCase", "parse_special": False}


def test_wrong_model_on_single_model_server():
    with patch.object(window.requests, "get", side_effect=[response(BASALT), response({}, 404)]):
        with pytest.raises(llm.LocalModelMismatch):
            client(name="old")._get_request_payload("hello")
    with patch.object(window, "local_server_properties", return_value={"build_info": "Strata 0.2.36"}):
        with pytest.raises(llm.LocalModelMismatch):
            client(name="old")._verify_test_model("actual")


def test_strata_skips_absent_tokenizer():
    props = dict(BASALT, build_info="Strata 0.2.36")
    with patch.object(window.requests, "get", return_value=response(props)):
        window.local_server_properties(BASE, "qwen", wait=True)
    with patch.object(window.requests, "post") as post:
        encoding = window.encoding_for(SimpleNamespace(model_name="qwen", openai_api_base=BASE))
        assert window.count_text("今天好嗎", encoding) > 0
        post.assert_not_called()


@pytest.mark.parametrize("text", ["Use to=self or to=user in the example.", "to=commentary は宛先です。",
                                  "我说的是 to=self。", "Selamat pagi!", "வணக்கம்!", "नमस्ते!"])
def test_prose_survives(text):
    assert chat._strip_thinking(text) == text


def test_reasoning_and_tool_frames_are_never_answers_or_actions():
    hidden = "<|start|>assistant to=self<|message|>private<|eom|>"
    interim = "<|start|>assistant to=commentary<|message|>working<|eom|>"
    visible = "<|start|>assistant to=user<|message|>おはよう。<|eot|>"
    call = '<atem:function_calls>{"name":"web_search","arguments":{"query":"example"}}'
    def answer(text):
        with patch.object(window, "local_server_properties", return_value=BASALT):
            return client()._create_chat_result({"model": MUSE, "choices": [{
                "index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}]}
            ).generations[0].message.content
    assert answer(hidden + interim + visible) == "おはよう。"
    textual = "<tool_call>{}</tool_call>"
    for text in (call, call + "</atem:function_calls>", hidden + call, hidden + interim,
                 hidden.replace("private", textual)):
        assert not answer(text)
        assert not chat._parse_textual_tool_calls(answer(text))
    for i in range(1, len(hidden)):
        assert "private" not in caps.visible_text(hidden[:i])
    assert caps.visible_text("Hello<|eo") == "Hello"


def test_completed_result_preserves_reasoning_separately():
    window.remember_local_models(BASE, caps.catalog([{"owned_by": "basalt", "id": MUSE}]))
    reply = client()._create_chat_result({"model": MUSE, "choices": [{"index": 0, "finish_reason": "stop",
        "message": {"role": "assistant", "content": "to=self<|message|>secret<|eom|>to=user<|message|>你好",
                    "reasoning_content": "separate"}}]})
    message = reply.generations[0].message
    assert message.content == "你好"
    assert message.additional_kwargs["reasoning"] == "separate"


def test_authenticated_catalog_can_supply_context_without_unverified_tokenization():
    facts = caps.catalog([{"owned_by": "basalt", "id": MUSE, "context_length": 32768}])
    window.remember_local_models(BASE, facts)
    with patch.object(window.requests, "get", return_value=response({}, 401)):
        assert window.resolve_limits(BASE, MUSE, local=True, wait=True).total == 32768
        c = client()
        assert c._get_request_payload("hi")["extra_body"]["reasoning_effort"] == "low"
        assert not isinstance(window.encoding_for(c), window._LocalTokenizer)


def test_refresh_after_server_swap_and_no_stale_effort():
    with patch.object(window.requests, "get", return_value=response(BASALT)):
        c = client()
        assert c._get_request_payload("hi")["extra_body"]["reasoning_effort"] == "low"
    window.remember_local_models(BASE, caps.catalog([{"owned_by": "strata", "id": MUSE}]))
    with patch.object(window.requests, "get", return_value=response({"build_info": "Strata 0.2.36"})):
        assert c._get_request_payload("hi")["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


def test_quoted_standalone_control_in_prose():
    for marker in ("<|start|>", "<|message|>", "<|eom|>", "<|eot|>"):
        line = f"タグ {marker} を表示。"
        assert caps.visible_text(line) == line
    assert caps.visible_text("to=self<|message|>") == ""
    assert caps.visible_text("ok<|start|>assistant to=self<|mess") == "ok"


def test_settings_refresh_clears_previous_engine_and_inflight_props():
    from threading import Event
    key = window._local_metadata_key(BASE, MUSE)
    pending = Event()
    window._metadata[key] = 0, None, pending
    facts = caps.catalog([{"owned_by": "basalt", "id": MUSE}])
    window.remember_local_models(BASE, facts)
    assert pending.is_set() and key not in window._metadata
    assert window.listed_local_model(BASE, MUSE)["minimum"]
    with patch.object(window.requests, "get", return_value=response({"data": [{"id": "generic"}]})):
        assert llm.test_server(BASE)["models"] == ["generic"]
    assert window.listed_local_model(BASE, MUSE) is None


def test_history_planning_keeps_the_chosen_model():
    tokenizer = window._LocalTokenizer("http://127.0.0.1:8080", ("ModelCase", 1), "ModelCase")
    with patch.object(window.requests, "post", return_value=response({"tokens": [1]})) as post:
        assert window.fresh_encoding(window.fresh_encoding(tokenizer)).count("hello") == 1
    assert post.call_args.kwargs["json"] == {"content": "hello", "model": "ModelCase", "parse_special": False}
    assert window.fresh_encoding(window._LocalTokenizer("http://x", "m")).request_model is None


def _expire(key):
    window._metadata[key] = (0, *window._metadata[key][1:])


def test_expired_details_stay_usable_while_refreshing_and_after_a_failure():
    from threading import Event
    release = Event()
    key = window._local_metadata_key(BASE, MUSE)
    c = SimpleNamespace(model_name=MUSE, openai_api_base=BASE)

    def limits(wait=False):
        return window.resolve_limits(BASE, MUSE, local=True, wait=wait).total

    def slow(*args, **kwargs):
        assert release.wait(5)
        return response(dict(BASALT, default_generation_settings={"n_ctx": 4096}))

    window.remember_local_models(BASE, caps.catalog([{"owned_by": "basalt", "id": MUSE}]))
    with patch.object(window.requests, "get", return_value=response(BASALT)):
        assert limits(wait=True) == 262144
    _expire(key)
    with patch.object(window.requests, "get", side_effect=slow) as get:
        assert [limits() for _ in range(5)] == [262144] * 5
        assert isinstance(window.encoding_for(c), window._LocalTokenizer)
        release.set()
        assert limits(wait=True) == 4096
        assert get.call_count == 1
    _expire(key)
    with patch.object(window.requests, "get", side_effect=window.requests.ConnectionError) as get:
        assert limits(wait=True) == 4096
        assert limits(wait=True) == 4096
        assert get.call_count == 1   # asks again only after the short pause


def test_waiter_woken_by_a_new_listing_asks_the_new_server():
    from threading import Event
    started, release = Event(), Event()

    def fetch(*args, **kwargs):
        if not started.is_set():
            started.set()
            release.wait(5)
            return response(BASALT)
        return response({"build_info": "Strata 0.2.36"})

    with patch.object(window.requests, "get", side_effect=fetch), ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(window.local_server_properties, BASE, MUSE, wait=True)
        assert started.wait(5)
        window.remember_local_models(BASE, caps.catalog([{"owned_by": "strata", "id": MUSE}]))
        assert waiting.result(5) == {"build_info": "Strata 0.2.36"}
        release.set()


def test_missing_model_is_asked_again_soon():
    now = window.time.monotonic()
    with patch.object(window.requests, "get", side_effect=[response(BASALT), response({}, 404)]):
        assert window.local_server_properties(BASE, "old", wait=True)["model_missing"]
    expiry = window._metadata[window._local_metadata_key(BASE, "old")][0]
    assert expiry - now < 30


def test_listing_outlives_the_properties_but_not_another_program():
    window.remember_local_models(BASE, caps.catalog([{"owned_by": "basalt", "id": MUSE}]))
    with patch.object(window.time, "monotonic", return_value=window.time.monotonic() + 7200):
        listed = window.listed_local_model(BASE, MUSE)
    assert listed["minimum"]
    for props in (None, {"locked": True}):
        assert caps.profile(MUSE, props, listed=listed)["engine"] == "basalt"
    for props in ({}, {"build_info": "b11400"}):
        assert caps.profile(MUSE, props, listed=listed)["engine"] == ""


@pytest.mark.parametrize("line", ["Hello, how are you?", "おはよう、元気？", "早上好，你好吗？"])
def test_cut_or_broken_framing_never_leaks(line):
    head = "to=user<|message|>" + line
    for tail in ("<|eom|>assistant to=self<|mess", "<|eot|>private", "<|eot|> private",
                 "<|eom|>assis", "<|start|>to=self", "<|start|>assistan",
                 '<atem:function_calls id="1"', '<atem:function_calls id="1">{"name":"x"}'):
        assert caps.visible_text(head + tail) == line, tail
        assert caps.visible_text(line + tail) == (line + tail if tail.endswith("private") else line), tail
    for tail in ("<|eot|>\n", " <|eot|> ", "<|eot|><|eot|>", "<|eom|>\n<|eot|>"):
        assert caps.visible_text(line + tail) == caps.visible_text(head + tail) == line
    assert caps.visible_text(f"<|start|>assistant<|message|>{line}<|eot|>") == line
    # Every place a stream can be cut.
    full = head + "<|eom|><|start|>assistant to=self<|message|>private<|eom|>assistant to=user<|message|>!"
    for i in range(1, len(full) + 1):
        shown = caps.visible_text(full[:i])
        assert "private" not in shown and "self" not in shown
        if i > len(head):
            assert shown in (line, line + "!"), full[:i]
    assert caps.visible_text(full) == line + "!"
    for cut in ("to=self<|mess", "assistant to=self<|", "<|start|>assistant to=self<|message|"):
        assert caps.visible_text(cut) == ""


def test_only_listed_efforts_are_sent():
    params = {"chat_template_kwargs": {"enable_thinking": True}, "thinking_budget_tokens": 2048}

    def effort(level, levels, minimum=True):
        return local_reasoning.adapt(params, level, {
            "engine": "basalt", "minimum": minimum, "effort": True, "levels": levels}).get("reasoning_effort")

    assert effort("high", ["low", "medium"]) == "medium"
    assert effort("high", ["low", "medium"], minimum=False) == "medium"
    assert effort("low", ["medium", "xhigh"]) == "medium"
    assert effort("high", []) == "high"
    assert effort("high", ["none"]) is None


def sent_cap(c, cap, **options):
    payload = c._get_request_payload("hi", max_tokens=cap, **options)
    return payload.get("max_completion_tokens", payload.get("max_tokens"))


def test_short_calls_have_room_for_minimum_thinking():
    with patch.object(window, "local_server_properties", return_value=BASALT):
        # A summary, the hold-on line, page notes. A long reply shares its own allowance.
        for cap in (64, chat.ASIDE_MAX_TOKENS, chat.READER_MAX_TOKENS):
            assert sent_cap(llm.get_llm_for(BASE, "fake", MUSE), cap) == cap + 128
        assert sent_cap(llm.get_llm_for(BASE, "fake", MUSE), 4096) == 4096
        assert sent_cap(llm.get_llm_for(BASE, "fake", MUSE, reasoning="low"), 64) == 64
        thinking = llm.get_llm_for(BASE, "fake", MUSE, reasoning="high")
        assert sent_cap(thinking, 160, **chat._without_thinking(thinking).kwargs) == 160 + 128
    with patch.object(window, "local_server_properties", return_value={"build_info": "basalt"}):
        assert sent_cap(llm.get_llm_for(BASE, "fake", "qwen"), 64) == 64
    with patch.object(window, "local_server_properties", side_effect=AssertionError("no probes")):
        assert sent_cap(llm.get_llm_for("http://127.0.0.1:8091/v1", "fake", MUSE, builtin=True), 64) == 64


def test_missing_model_is_reported_at_once():
    import api
    with patch.object(chat, "_plain_jps", side_effect=llm.LocalModelMismatch(llm.LOCAL_MODEL_MISSING)) as call:
        with pytest.raises(llm.LocalModelMismatch) as caught:
            chat._plain_reply(None, [], "Test")
    assert call.call_count == 1
    message = api._llm_error_message(caught.value)
    assert message == llm.LOCAL_MODEL_MISSING and message.key == "error.local_model_missing"


def test_missing_model_answer_is_dropped_when_the_server_goes_away():
    key = window._local_metadata_key(BASE, "old")
    with patch.object(window.requests, "get", side_effect=[response(BASALT), response({}, 404)]):
        assert window.local_server_properties(BASE, "old", wait=True)["model_missing"]
    _expire(key)
    with patch.object(window.requests, "get", side_effect=window.requests.ConnectionError):
        assert window.local_server_properties(BASE, "old", wait=True) is None


def test_unloading_a_model_keeps_its_details():
    def listing(state, context=8192):
        return caps.catalog([{"owned_by": "basalt", "id": MUSE, "context_length": context,
                              "status": {"value": state}}])
    window.remember_local_models(BASE, listing("loaded"))
    with patch.object(window.requests, "get", return_value=response(BASALT)):
        window.local_server_properties(BASE, MUSE, wait=True)
    key = window._local_metadata_key(BASE, MUSE)
    window.remember_local_models(BASE, listing("unloaded"))
    assert key in window._metadata and window.listed_local_model(BASE, MUSE)["state"] == "unloaded"
    window.remember_local_models(BASE, listing("unloaded", 4096))
    assert key not in window._metadata


ROUTER = {"role": "router", "model_alias": "llama-server", "build_info": "b13171-88405c1af",
          "default_generation_settings": {"params": None, "n_ctx": 0}}


def router(sizes, loaded, args=(), calls=None):
    """A llama.cpp server with several models, answering like build 13171."""
    def get(url, params=None, **_):
        if calls is not None:
            calls.append((url, params))
        if url.endswith("/v1/models"):
            return response({"data": [{"id": name, "owned_by": "llamacpp", "context_length": 262144, "status": {
                "value": "loaded" if name in loaded else "unloaded",
                "args": ["--alias", name, "--ctx-size", str(size), *args]}} for name, size in sizes.items()]})
        if not params:
            return response(ROUTER)
        assert params["autoload"] == "false"   # asking never loads a model
        if params["model"] not in loaded:
            return response({"error": {"message": "model is not loaded"}}, 400)
        return response({"build_info": ROUTER["build_info"], "model_alias": params["model"],
                         "modalities": {"vision": params["model"] == "Qwen-B"},
                         "default_generation_settings": {"n_ctx": sizes[params["model"]]}})
    return get


def test_each_model_of_a_router_has_its_own_size_and_counter():
    sizes = {"Qwen-A": 16384, "Qwen-B": 32768, "qwen-b": 65536}
    with patch.object(window.requests, "get", side_effect=router(sizes, set(sizes))), patch.object(
            window.requests, "post", return_value=response({"tokens": [1, 2, 3]})) as post:
        for name, size in sizes.items():
            assert window.resolve_limits(BASE, name, local=True, wait=True) == window.ModelLimits(size)
            encoding = window.encoding_for(SimpleNamespace(model_name=name, openai_api_base=BASE))
            for counter in (encoding, window.fresh_encoding(encoding)):
                assert window.count_text(name + " text", counter) == 3
            assert post.call_args.kwargs["json"]["model"] == name
    assert post.call_count == 3


@pytest.mark.parametrize("args,size", [((), 24576), (("--parallel", "1"), 24576), (("--parallel", "2"), None),
                                       (("--parallel", "2", "--kv-unified"), 24576)])
def test_a_router_model_that_is_not_loaded_uses_its_configured_size(args, size):
    with patch.object(window.requests, "get", side_effect=router({"Qwen-A": 24576}, set(), args)):
        assert window.resolve_limits(BASE, "Qwen-A", local=True, wait=True).total == size
    # Counting would load it.
    assert not isinstance(window.encoding_for(SimpleNamespace(model_name="Qwen-A", openai_api_base=BASE)),
                          window._LocalTokenizer)
    # Its first reply loads it: the real size is asked for again soon.
    expiry = window._metadata[window._local_metadata_key(BASE, "Qwen-A")][0]
    assert expiry - window.time.monotonic() <= window.LOCAL_METADATA_RETRY


def test_pictures_are_checked_for_the_chosen_model_of_a_router():
    import attachments
    with patch.object(attachments.requests, "get", side_effect=router({"Qwen-A": 1, "Qwen-B": 1}, {"Qwen-A", "Qwen-B"})):
        assert attachments._probe(BASE, "Qwen-A") is False
        assert attachments._probe(BASE, "Qwen-B") is True
    with patch.object(attachments.requests, "get", side_effect=router({"Qwen-A": 1}, set())):
        assert attachments._probe(BASE, "Qwen-A") is None


@pytest.mark.parametrize("size,cap,key", [
    (8192, None, "error.modelContextTooSmall"), (8192, 60000, "error.modelContextTooSmall"),
    (32768, 16384, "error.contextTooLarge"), (None, None, "error.contextTooLarge")])
def test_too_large_message_names_what_really_helps(size, cap, key):
    limits = window.ModelLimits(size, estimated=size is None)
    with patch.object(api.chat, "_reply_llm", return_value=SimpleNamespace(
            max_tokens=4096, openai_api_base=BASE)), patch.object(api.llm, "context_budget_info", return_value=(cap, window.automatic_cap(limits, local=True), limits)):
        message = api._llm_error_message(window.PromptTooLarge())
    assert message.key == key
    assert key == "error.contextTooLarge" or "8,192" in message and "16,384" in message


def test_a_cloud_models_size_is_not_the_users_to_change():
    cloud = SimpleNamespace(max_tokens=4096, openai_api_base="https://api.example.com/v1")
    with patch.object(api.chat, "_reply_llm", return_value=cloud), patch.object(
            api.llm, "context_budget_info", return_value=(200000, 65536, window.ModelLimits(128000))):
        assert api._llm_error_message(window.PromptTooLarge()).key == "error.contextTooLarge"


@pytest.mark.parametrize("base,waits", [(BASE, True), ("https://api.example.com/v1", False)])
def test_the_first_message_is_planned_with_the_servers_size(base, waits):
    class Stop(Exception):
        pass
    core = SimpleNamespace(openai_api_base=base, model_name="qwen")
    with patch.object(window, "prompt_owner", return_value="chat"), patch.object(
            llm, "context_limits", side_effect=Stop) as asked, pytest.raises(Stop):
        chat._invoke_prompt(core, [{"role": "user", "content": "hi"}])
    assert asked.call_args.kwargs == {"wait": waits}


REFUSED = ("Error code: 400 - {'error': {'code': 400, 'message': 'the request exceeds the available context size, "
           "try increasing it', 'type': 'exceed_context_size_error', 'n_prompt_tokens': 12101, 'n_ctx': 8192}}")


def ask_with_guessed_counts(size, cap, instructions, *, env="", error=None, refresh=None):
    """One real plan on a local server that has no usable token counter."""
    core = SimpleNamespace(openai_api_base=BASE, model_name="qwen", max_tokens=4096)
    owner = SimpleNamespace(summary=None, conversation_id=1)
    messages = [{"role": "system", "content": "x" * (2 * instructions)},
                *({"role": role, "content": "old " * 400, "_window_exchange": n, "_window_ids": (2 * n + (role == "user"),)}
                  for n in range(1, 30) for role in ("user", "assistant")),
                {"role": "user", "content": "こんにちは"}]
    sent = []

    def send(_client, wire, **_kw):
        sent.append(wire)
        if error:
            raise error
        return SimpleNamespace(content="うん")
    limits = window.ModelLimits(size, estimated=size is None)
    with patch.dict(window.os.environ, {"AMADEUS_LLAMA_N_CTX": env}), patch.object(
            window, "prompt_owner", return_value=owner), patch.object(
            llm, "context_limits", return_value=limits), patch.object(
            chat.store, "load_context_budget", return_value=cap), patch.object(
            window, "encoding_for", return_value=None), patch.object(
            window, "learn_from_reports"), patch.object(chat, "_invoke_reply_model", side_effect=send):
        chat._invoke_prompt(core, messages, refresh=refresh)
    return sum(window.message_cost(m) for m in sent[0]), sent[0]


@pytest.mark.parametrize("size,env", [(None, ""), (16384, "16384")])
def test_a_guess_does_not_stop_a_message_the_server_may_hold(size, env):
    cost, wire = ask_with_guessed_counts(size, None, 14000, env=env)
    assert wire[-1]["content"] == "こんにちは" and len(wire) > 2   # with some recent chat
    assert cost <= 14100 + window.GUESS_STRETCH_ROOM
    # What fits the normal allowance is planned as before.
    assert ask_with_guessed_counts(size, None, 6000, env=env)[0] <= 11673


@pytest.mark.parametrize("instructions", [9000, 9600, 10500, 11500, 11700, 13000])
def test_recent_chat_is_kept_on_both_sides_of_the_allowance(instructions):
    cost, wire = ask_with_guessed_counts(None, None, instructions)
    assert len(wire) >= 4 and wire[1]["role"] == "user"
    assert cost <= max(11673, instructions + 100 + window.GUESS_STRETCH_ROOM)
    # A typed cap keeps its own limit even without room for chat.
    if 9700 < instructions < 11600:
        assert ask_with_guessed_counts(None, 16384, instructions)[0] <= 11673


def test_a_prompt_that_shrinks_before_sending_gets_the_normal_allowance_back():
    small = [{"role": "system", "content": "x" * 2000}, {"role": "user", "content": "hi"}]
    updates = iter([small, None])
    ceilings, real = [], window.plan_history

    def plan(messages, owner, ceiling, **kw):
        ceilings.append(ceiling)
        return real(messages, owner, ceiling, **kw)
    with patch.object(window, "plan_history", side_effect=plan):
        _, wire = ask_with_guessed_counts(None, None, 14000, refresh=lambda: next(updates))
    assert wire == small and ceilings[0] == ceilings[-1] == 11673 < ceilings[1]


@pytest.mark.parametrize("size,cap,instructions", [
    (None, 16384, 14000),      # a cap the user typed
    (16384, None, 14000),      # the server named its size
    (None, None, 70000)])      # nothing could hold this
def test_a_known_limit_still_stops_it_before_sending(size, cap, instructions):
    with pytest.raises(window.PromptTooLarge):
        ask_with_guessed_counts(size, cap, instructions)


def test_an_exact_count_is_never_overruled():
    exact = window._LocalTokenizer("http://127.0.0.1:8080", "qwen")
    assert not window.counts_are_a_guess(window.ModelLimits(None, estimated=True), exact)


def test_the_servers_refusal_names_its_size():
    with pytest.raises(window.PromptTooLarge) as refused:
        ask_with_guessed_counts(None, None, 14000, error=RuntimeError(REFUSED))
    message = api._llm_error_message(refused.value)
    assert message.key == "error.modelContextTooSmall"
    assert message.vars == {"size": "8,192", "least": "16,384"}
    # Also when it names no size, and when nothing had to be stretched.
    for words in ("the request exceeds the available context size, try increasing it",
                  "This model's maximum context length is 32768 tokens"):
        with pytest.raises(window.PromptTooLarge) as refused:
            ask_with_guessed_counts(None, 32768, 2000, error=RuntimeError(words))
        with patch.object(api, "_model_size_in_the_way", return_value=0):
            assert api._llm_error_message(refused.value).key == "error.modelContextFull"
    # Any other failure keeps its own message.
    with pytest.raises(RuntimeError, match="busy"):
        ask_with_guessed_counts(None, None, 14000, error=RuntimeError("busy"))


@pytest.mark.parametrize("text,size", [
    (REFUSED, 8192), ("This model's maximum context length is 16384 tokens. However, you requested 18000", 16384),
    ("request (12101 tokens) exceeds the available context size (8192 tokens), try increasing it", 8192),
    ("maximum context length is 16,384 tokens", 16384), ("exceed context window of 8192", 8192),
    ("the prompt is longer than the model's context length (8192 tokens)", 8192),
    ("tokens to keep is greater than the context length. Try to load the model with a larger context length", 0),
    ("the request exceeds the available context size", 0), ("connection refused 8080", None),
    ("invalid context_length_policy value", None)])
def test_size_in_a_refusal(text, size):
    assert window.size_in_rejection(RuntimeError(text)) == size


@pytest.mark.parametrize("size,least", [(8192, 16384), (16384, 24576), (24576, 0), (262144, 0)])
def test_a_minimum_is_only_named_to_small_models(size, least):
    assert window.suggested_size(size) == least


QUOTES = ["The marker <|eot|> assistant follows", "He typed <|eom|> a", "目印は <|eot|> assistant の前です。",
          "标记 <|start|>assistant 出现在开头。", "line <atem:function_calls> is a tag, he said. 続き",
          '{"facts": ["asked what <|start|>assistant means", "likes to=user<|message|> tags"]}']


@pytest.mark.parametrize("text", QUOTES)
def test_quoted_markers_survive_even_on_muse(text):
    assert caps.visible_text(text) == text
    assert chat._strip_thinking(text) == text


@pytest.mark.parametrize("base,name,builtin", [
    ("http://127.0.0.1:8091/v1", MUSE, True), ("https://api.example.com/v1", MUSE, False), (BASE, "qwen", False)])
def test_other_models_are_never_filtered(base, name, builtin):
    text = "In that format a reply is to=self<|message|>like this<|eot|>"
    with patch.object(window, "local_server_properties", return_value={"build_info": "basalt"}):
        c = llm.get_llm_for(base, "fake", name, builtin=builtin)
        reply = c._create_chat_result({"model": name, "choices": [{
            "index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}]})
    assert reply.generations[0].message.content == text


def test_another_program_never_inherits_the_listing():
    facts = caps.catalog([{"owned_by": "basalt", "id": MUSE, "context_length": 262144}])

    def seen(*answers):
        window._metadata.clear()
        window.remember_local_models(BASE, facts)
        with patch.object(window.requests, "get", side_effect=list(answers)):
            limit = window.resolve_limits(BASE, MUSE, local=True, wait=True).total
            return limit, "reasoning_effort" in client("medium")._get_request_payload("hi")["extra_body"]

    generic = response({"data": [{"id": MUSE, "owned_by": "someone"}]})
    assert seen(response({}, 404), generic) == (None, False)
    assert seen(response({"build_info": "b11400"})) == (None, False)
    # An older engine without /props still names itself, or wants a key.
    assert seen(response({}, 404), response({"data": [
        {"id": MUSE, "owned_by": "strata", "context_length": 4096}]})) == (4096, True)
    assert seen(response({}, 404), response({}, 401)) == (262144, True)
    assert seen(response({}, 401)) == (262144, True)


def test_unlisted_address_learns_the_supported_levels():
    rows = {"data": [{"owned_by": "basalt", "id": MUSE, "reasoning": {"supported_efforts": ["low", "medium"]}}]}
    with patch.object(window.requests, "get", side_effect=[response(BASALT), response(rows)]):
        body = client("high")._get_request_payload("hi")["extra_body"]
    assert body == {"reasoning_effort": "medium", "reasoning_budget_tokens": 2048}


def test_slow_details_hardly_delay_a_reply():
    from threading import Event
    release = Event()
    window.remember_local_models(BASE, caps.catalog([{"owned_by": "basalt", "id": MUSE}]))
    window._metadata[window._local_metadata_key(BASE, MUSE)] = 0, BASALT, None
    started = window.time.monotonic()
    with patch.object(window.requests, "get", side_effect=lambda *a, **k: release.wait(5) and response(BASALT)):
        assert client()._get_request_payload("hi")["extra_body"]["reasoning_effort"] == "low"
        assert window.time.monotonic() - started < 2
        release.set()


def test_auto_keeps_a_busy_engine_on_8080(monkeypatch):
    monkeypatch.setattr(llm, "AUTO_RECHECK_S", 0)
    monkeypatch.setattr(llm, "_engine_on_8080", False)
    alive = {8080}
    named = response({"data": [{"id": MUSE, "owned_by": "basalt"}]})
    busy = window.requests.Timeout()
    with patch.object(llm, "_port_alive", side_effect=lambda h, p, timeout=1.5: p in alive), \
            patch.object(window.requests, "get", side_effect=[busy, named, busy, response({"data": []}), busy]):
        assert [llm.autodetect_url() for _ in range(5)] == [
            llm.DEFAULT_SERVER_URL, BASE, BASE, llm.DEFAULT_SERVER_URL, llm.DEFAULT_SERVER_URL]
        llm._engine_on_8080 = True
        alive.clear()
        assert llm.autodetect_url() == llm.DEFAULT_SERVER_URL and not llm._engine_on_8080


def test_auto_checks_the_known_engine_first(monkeypatch):
    monkeypatch.setattr(llm, "_engine_on_8080", False)
    asked = []

    def alive(host, port, timeout=1.5):
        asked.append((port, timeout))
        return port == 8080

    named = response({"data": [{"id": MUSE, "owned_by": "basalt"}]})
    with patch.object(llm, "_port_alive", side_effect=alive), \
            patch.object(window.requests, "get", return_value=named) as get:
        assert llm.autodetect_url() == BASE
        assert [p for p, _ in asked] == [8888, 8000, 8080]
        assert all(t <= 0.5 for _, t in asked)
        asked.clear()
        assert [llm.autodetect_url() for _ in range(5)] == [BASE] * 5
        assert {p for p, _ in asked} == {8080} and get.call_count == 1


@pytest.mark.parametrize("answer", [429, 503, window.requests.ConnectionError()])
def test_auto_keeps_a_loading_engine_on_8080(monkeypatch, answer):
    monkeypatch.setattr(llm, "AUTO_RECHECK_S", 0)
    reply = answer if isinstance(answer, Exception) else response({}, answer)
    for known, url in ((True, BASE), (False, llm.DEFAULT_SERVER_URL)):
        monkeypatch.setattr(llm, "_engine_on_8080", known)
        with patch.object(llm, "_port_alive", side_effect=lambda h, p, timeout: p == 8080), \
                patch.object(window.requests, "get", side_effect=[reply]):
            assert llm.autodetect_url() == url


def test_counts_outlive_a_refresh_but_not_another_model():
    c = SimpleNamespace(model_name=MUSE, openai_api_base=BASE)
    key = window._local_metadata_key(BASE, MUSE)
    window.remember_local_models(BASE, caps.catalog([{"owned_by": "basalt", "id": MUSE}]))

    def count(props):
        with patch.object(window.requests, "get", return_value=response(props)):
            window.local_server_properties(BASE, MUSE, wait=True)
        window.encoding_for(c).count("おはよう")
        _expire(key)

    with patch.object(window.requests, "post", return_value=response({"tokens": [1]})) as post:
        count(BASALT)
        count(dict(BASALT))
        assert post.call_count == 1
        count(dict(BASALT, model_path="other.gguf"))
        assert post.call_count == 2
        count(dict(BASALT, model_path="other.gguf", build_info="basalt 0.11.0"))
        assert post.call_count == 3


@pytest.mark.parametrize("line", ["Hello", "おはよう", "你好"])
def test_unclosed_call_never_swallows_the_answer(line):
    call = '<atem:function_calls>{"name":"a"}'
    answer = f"to=user<|message|>{line}<|eot|>"
    for text in (f"to=self<|message|>x {call}<|eom|><|start|>assistant {answer}",
                 f"to=self<|message|>about <atem:function_calls><|eom|>{answer}",
                 f"<|start|>assistant to=tool<|message|>{call}<|start|>assistant {answer}",
                 f"{call}{answer}",
                 f"{call}<|eom|>{answer[:-7]}<|eom|>to=tool<|message|>{call}</atem:function_calls><|eot|>"):
        assert caps.visible_text(text) == line, text
    # A closed call keeps the markers in its arguments to itself.
    assert caps.visible_text(f'{line}<atem:function_calls>{{"q":"<|start|>assistant<|message|>x"}}</atem:function_calls>') == line


@pytest.mark.parametrize("data", [
    '{"facts": ["likes to=user<|message|> tags", "wrote <atem:function_calls>{}"]}',
    '["说了 <|start|>assistant 是什么", "目印 <|eot|> です"]'])
def test_framed_data_is_left_intact(data):
    for body in (data, "```json\n" + data + "\n```"):
        for head in ("", "to=user<|message|>", "<|start|>assistant<|message|>",
                     "to=self<|message|>private<|eom|><|start|>assistant to=user<|message|>"):
            for tail in ("", "<|eot|>", "<|eom|>\n<|eot|>"):
                assert caps.visible_text(head + body + tail) == body


def server(props=None, rows=(), key=None, props_status=200):
    """A fake local server; `key` locks every route."""
    def get(url, headers=None, params=None, **_):
        assert url.startswith("http://127.0.0.1:8080/")
        if key and (headers or {}).get("Authorization") != "Bearer " + key:
            return response({}, 401)
        if url.endswith("/v1/models"):
            return response({"data": list(rows)})
        return response(props or {}, props_status)
    return patch.object(window.requests, "get", side_effect=get)


ROW = {"owned_by": "basalt", "id": MUSE, "context_length": 65536,
       "reasoning": {"supported_efforts": ["low", "medium"]}}


@pytest.mark.parametrize("kind", ["no properties", "locked"])
def test_unlisted_server_is_recognised(kind):
    fake = server(rows=[ROW], props_status=404) if kind == "no properties" else server(BASALT, [ROW], key="fake")
    with fake:
        # A caller without the key comes first and must not spoil the answer.
        window.local_server_properties(BASE, MUSE, wait=True)
        assert client()._get_request_payload("hi")["extra_body"] == {
            "reasoning_effort": "low", "reasoning_budget_tokens": 128}
        assert client("high")._get_request_payload("hi")["extra_body"]["reasoning_effort"] == "medium"
        assert llm.context_limits(client(), wait=True).total == (65536 if kind == "no properties" else 262144)
    assert "fake" not in repr(window._metadata)


def test_wrong_key_is_not_repeated():
    with server(BASALT, [ROW], key="other") as get:
        for _ in range(3):
            client()._get_request_payload("hi")
        assert get.call_count == 2


def test_levels_follow_a_new_engine_on_the_same_address():
    window.remember_local_models(BASE, caps.catalog([dict(ROW, reasoning={"supported_efforts": ["high"]})]))
    with server({"build_info": "Strata 0.2.36"}, [dict(ROW, owned_by="strata")]):
        assert client("high")._get_request_payload("hi")["extra_body"]["reasoning_effort"] == "medium"


def test_cancelled_check_never_overwrites_a_newer_listing():
    from threading import Event
    started, release, done = Event(), Event(), Event()

    def slow(url, **_):
        if url.endswith("/props"):
            return response(BASALT)
        started.set()
        release.wait(5)
        done.set()
        return response({"data": [ROW]})

    newer = caps.catalog([{"owned_by": "strata", "id": MUSE, "context_length": 2222}])
    with patch.object(window.requests, "get", side_effect=slow):
        window.local_server_properties(BASE, MUSE)
        assert started.wait(5)
        window.remember_local_models(BASE, newer)
        release.set()
        assert done.wait(5)
        window.time.sleep(0.1)
    assert window.listed_local_model(BASE, MUSE) == newer[MUSE]
    assert window._local_metadata_key(BASE, MUSE) not in window._metadata


def test_filter_is_chosen_before_the_reply():
    # Only the file name says Muse, and the details vanish while it writes.
    props = dict(BASALT, model_alias="main", model_path="C:/m/muse-glimmer-30b.gguf")
    c = client(name="main")
    with server(props):
        c._get_request_payload("hi")
    window._metadata.clear()
    text = "to=self<|message|>private<|eom|>to=user<|message|>Hi<|eot|>"

    def reply(one):
        with patch.object(window, "local_server_properties", return_value={"build_info": "basalt"}):
            return one._create_chat_result({"model": one.model_name, "choices": [{
                "index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}]}
            ).generations[0].message.content
    assert reply(c) == "Hi"
    assert reply(client(name="qwen")) == text


def test_caller_without_a_key_never_erases_details_read_with_one():
    props = dict(BASALT, model_alias="main", model_path="C:/m/muse-glimmer-30b.gguf")
    key = window._local_metadata_key(BASE, "main")
    busy = window.requests.ConnectionError()

    def seen():
        c = client(name="main")
        return llm.context_limits(c, wait=True).total, c._local_profile(wait=True)[1]["frames"]

    with server(props, [dict(ROW, id="main")], key="fake"):
        assert seen() == (262144, True)
    _expire(key)
    with server(props, key="fake") as get:
        for wait in (False, True):
            assert window.local_server_properties(BASE, "main", wait=wait)["model_path"]
        get.assert_not_called()
    with patch.object(window.requests, "get", side_effect=lambda *a, headers=None, **k: (
            response({}, 401) if headers is None else (_ for _ in ()).throw(busy))):
        assert seen() == (262144, True)
    # The callers with a key still notice a new server, also one without a lock.
    _expire(key)
    with server({"build_info": "b1", "default_generation_settings": {"n_ctx": 4096}}):
        assert seen() == (4096, False)
        _expire(key)
        assert window.local_server_properties(BASE, "main", wait=True)["build_info"] == "b1"
    assert "_keyed" not in window._metadata[key][1]


def test_settings_refresh_after_a_swap_forgets_an_engine_it_never_listed():
    with server(BASALT, [ROW]):
        assert window.resolve_limits(BASE, MUSE, local=True, wait=True).total == 262144
    window.remember_local_models(BASE, {})
    with server({"build_info": "b1", "default_generation_settings": {"n_ctx": 4096}}) as get:
        assert window.resolve_limits(BASE, MUSE, local=True, wait=True).total == 4096
        window.remember_local_models(BASE, {})   # nothing to forget for other programs
        window.resolve_limits(BASE, MUSE, local=True, wait=True)
        assert get.call_count == 1
