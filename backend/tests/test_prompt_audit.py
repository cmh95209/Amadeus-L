"""Offline integration regressions for sizing, retry and historical translation."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

import chat
import context_window as window
import helper_budget
import live_lookup
import memory as store


def message(text, **options):
    return {"role": "user", "content": text, **options}


def test_expired_plan_does_not_double_charge_the_lead(monkeypatch):
    monkeypatch.setattr(window, "_token_counts", window.OrderedDict())
    calls = []

    def tokenize(url, json, **kwargs):
        calls.append(json["content"])
        response = Mock()
        response.json.return_value = {"tokens": [0] * len(json["content"])}
        return response

    monkeypatch.setattr(window.requests, "post", tokenize)
    summary = SimpleNamespace(visible=True, batch_cutoff=lambda *a: 0, select=lambda *a, **k: "s" * 100)
    owner = window.HistoryDraft(1, [], summary)
    messages = [{"role": "system", "content": "あ" * 3000}]
    messages += [message("x" * 750, _window_exchange=i, _window_ids=(i,)) for i in range(12)]
    messages.append(message("hello", _window_incoming=True))
    counter = window._LocalTokenizer("http://example.invalid", "mock")
    first = window.plan_history(messages, owner, 15000, encoding=counter)
    counter.deadline = 0
    second = window.plan_history(messages, owner, 15000, encoding=counter, base=first, extra=100)
    assert len(second.verbatim_message_ids) == len(first.verbatim_message_ids) == 12
    assert "\n\n" + "s" * 100 in calls


def test_desk_yields_before_newest_exchange_and_preserves_upload():
    owner = window.HistoryDraft(1, [], None)
    messages = [message("lead"), message("recent" * 100, _window_exchange=1, _window_ids=(1,)),
                message("desk" * 420 + "upload", _window_has_desk=True, _window_required_content="upload"),
                message("now", _window_incoming=True)]
    result = window.plan_history(messages, owner, 1000)
    assert result.verbatim_message_ids == (1,)
    assert result.messages[-2]["content"] == "upload"


def test_mixed_turn_pressure_excludes_recurring_content_and_counts_once():
    temp = message("video", _window_turn_only=True, _window_turn_only_content="video")
    mixed = message("desk\n\nrecall", _window_turn_only_content="recall")
    note = message("now\nmemo", _window_turn_only_notes=("memo",), _window_incoming=True)
    # The join can change rounding. Compare the same message before and after insertion.
    added = window.message_cost(note) - window.message_cost(message("now"))
    expected = window.message_cost(temp) + window.count_text("recall") + added
    assert window._turn_only_history_pressure([temp, mixed, note], None) == expected


def test_lookup_and_attachment_keep_required_language_tail():
    note = {"role": "system", "content": "NOW optional\n\ntail",
            "_window_bases": ("NOW optional\n\ntail", "NOW\n\ntail")}
    first = live_lookup.add_note_text(note, "image", "tail")
    final = live_lookup.add_turn_note([first], "NOW", "search", "tail")[0]
    assert window._without_optional(final)["content"] == "NOW\n\nimage\n\nsearch\n\ntail"
    for offset in (0, 2, 4):
        content, distance = window._splice_at("abcd", offset, "note")
        assert content[offset + distance:] == "abcd"[offset:]


def test_small_result_does_not_waste_space():
    short = message("ok", _window_result=True)
    long = message("a" * 400, _window_result=True)
    removed = window.count_text(long["content"]) - window.count_text(window.RESULT_TRUNCATED) - 4
    a, b = window._shorten_results([short, long], removed, None)
    assert a == short
    assert b["content"].endswith(window.RESULT_TRUNCATED)


def test_openai_unknown_uses_learning_and_known_prefers_exact():
    client = SimpleNamespace(openai_api_base="https://api.openai.com/v1", model_name=" GPT-New ")
    with patch.object(window, "warm_tokenizer") as warm, patch.object(window, "_calibrated", return_value="learned"):
        assert window.encoding_for(client) == "learned"
        warm.assert_called_once_with("gpt-new")
        with patch.dict(window._encodings, {"gpt-new": "exact"}):
            assert window.encoding_for(client) == "exact"
    model = next(iter(window._VERTEX_LIMITS))
    for prefix in ("models/", "publishers/google/models/", "google/"):
        assert window.resolve_limits("https://aiplatform.googleapis.com", prefix + model) == window._VERTEX_LIMITS[model]


def test_retranslation_ignores_active_tab_and_future_turns(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PATH_TO_MEMORY", str(tmp_path / "example.db"))
    store.append_message("user", "before", conversation_id=1)
    mid = store.append_message("assistant", "translate", conversation_id=1)
    store.append_message("user", "later", conversation_id=1)
    with patch.object(store, "load_active_conversation", return_value=2):
        ctx = store.translation_context(mid)
    assert ctx.conversation_id == 1
    assert [m["content"] for m in ctx] == ["before"]
    snap = chat._snapshot_aside_context(ctx)
    assert snap.summary is not ctx.summary and not snap.summary.schedule


def test_translation_sections_keep_the_end_and_check_each_request():
    for line in ("sentence ", "文です。", "测试。", "ayat ", "வணக்கம் ", "नमस्ते "):
        source = line * 550 + "END"
        budget = helper_budget.Budget(500)
        seen = []
        def echo(client, messages):
            assert budget.fits(messages)
            seen.append(messages[0]["content"])
            return SimpleNamespace(content="translated")
        with patch.object(helper_budget, "for_client", return_value=budget), \
                patch.object(chat, "_invoke_reply_model", side_effect=echo):
            chat._translate_sections(SimpleNamespace(), source, lambda part: [message(part)])
        assert "".join(seen) == source


def test_rejected_retry_keeps_original_lease():
    original = SimpleNamespace(token="reserved", text="news")
    req = SimpleNamespace(note=original, resolve=lambda ceiling: original)
    with patch.object(chat.self_awareness, "fitting_options", return_value=[original]), \
            patch.object(window, "plan_history", side_effect=window.PromptTooLarge), \
            patch.object(chat.self_awareness, "release_note") as release:
        prior = object()
        result = chat._fit_awareness(prior, [], None, 1000, None, None, False, None, req, {})
        assert result is prior and req.note is original
        release.assert_not_called()


def test_displaced_desk_has_provenance_or_yields():
    import attachments
    import source_tags

    owner = window.HistoryDraft(7, [], None)
    messages = [{"role": "system", "content": "lead", "_window_owner": owner},
                message("x" * 4000, _window_ids=(1,), _window_exchange=1),
                message("recent", _window_ids=(2,), _window_exchange=2),
                message("now", _window_incoming=True)]
    attachments._insert_documents(messages, {1: [attachments._DeskBlock("document")]})
    for ceiling in (100, 900):
        plan = window.plan_history(messages, owner, ceiling)
        assert plan.verbatim_message_ids == (2,)
        assert window.REQUEST_FRAMING + sum(map(window.message_cost, plan.messages)) <= ceiling
        shown = [m["content"] for m in plan.messages if "document" in m["content"]]
        if ceiling == 900:
            assert len(shown) == 1 and source_tags.DESK_NOTE.strip() in shown[0]
        else:
            assert not shown


def test_memory_does_not_spend_transcript_reservation():
    def memory(ids, since, wire, *, fits, **kwargs):
        for length in range(2000, 0, -1):
            if fits("m" * length):
                return message("m" * length)

    def recall(ids, wire, *, fits, **kwargs):
        return message("search") if fits("search") else None

    owner = window.HistoryDraft(4, [], None)
    messages = [message("lead"), message("a" * 1200, _window_exchange=1, _window_ids=(1,)),
                message("recent", _window_ids=(2,), _window_exchange=2),
                message("now", _window_incoming=True),
                message("tail", _window_memory=(0, memory), _window_recall=(0, recall))]
    plan = window.plan_history(messages, owner, 800)
    assert "search" in plan.messages[-1]["content"]
    assert window.REQUEST_FRAMING + sum(map(window.message_cost, plan.messages)) <= 800


def test_tray_does_not_scan_local_ports(monkeypatch):
    import attachments
    import llm
    monkeypatch.setattr(llm.chatgpt_llm, "active", lambda: False)
    monkeypatch.setattr(llm.builtin_llm, "active", lambda: False)
    monkeypatch.setattr(llm, "_configured_server_url", lambda: "http://localhost:8888/v1")
    monkeypatch.setattr(llm, "_server_url", Mock(side_effect=AssertionError("unexpected probe")))
    monkeypatch.setattr(llm, "get_llm_for", lambda *a, **kw: SimpleNamespace(max_tokens=1536))
    assert store.effective_context_budget() > 0
    attachments.prompt_encoding()
