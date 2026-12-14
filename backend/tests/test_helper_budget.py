"""Offline helper window regression tests."""
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import attachments
import chat
import context_window as window
import helper_budget as hb
import llm
import memory as store
import summary_policy
import webreader


def test_bound_output_schema_and_helper_limits(monkeypatch):
    core = SimpleNamespace(openai_api_base="http://localhost:9999", max_tokens=4096)
    schema = [{"fn": "probe"}]
    client = SimpleNamespace(bound=core, kwargs={"max_tokens": 300, "tools": schema})
    limits = window.ModelLimits(4096)
    monkeypatch.setattr(llm, "context_budget_info", lambda _: (None, 65536, limits))
    monkeypatch.setattr(window, "encoding_for", lambda _: None)
    budget = hb.for_client(client)
    assert 3000 < budget.ceiling < window.input_ceiling(limits, 65536, 300) - window.REQUEST_FRAMING
    assert budget.ceiling == hb.for_client(core, output_tokens=300, schema=schema).ceiling


@pytest.mark.parametrize("source", ["english", "テスト", "测试", "ujian", "சோதனை", "परीक्षण"])
def test_splitting_keeps_source(source):
    text = (source + "\n") * 1000
    budget = hb.Budget(640)
    chunks = list(budget.pieces(text, 200))
    assert "".join(chunks) == text
    assert all(budget.count(chunk) <= 200 for chunk in chunks)
    request = budget.text_request("Rules\n", text + "last", tail=True)
    assert budget.fits(request)
    assert request[0]["content"].startswith("Rules\n")
    assert request[0]["content"].endswith("last")


def test_web_triage_excludes_insertions_before_slicing(monkeypatch):
    budget = hb.Budget(3000)
    monkeypatch.setattr(chat, "_is_local", lambda _: True)
    monkeypatch.setattr(chat.store, "load_town", lambda: "")
    monkeypatch.setattr(chat, "reply_timeout", lambda: 120)
    monkeypatch.setattr(hb, "for_client", lambda *a, **k: budget)
    request = Mock(return_value=SimpleNamespace(content="wants_weather: no\nwants_search: yes\nwants_web_check: no"))
    monkeypatch.setattr(chat, "_invoke_prompt", request)
    messages = [{"role": "user", "content": "old" + "文" * 500, "_window_ids": (n,)} for n in range(14)]
    messages += [{"role": "user", "content": "document"}] * 12
    messages += [{"role": "user", "content": "latest", "_window_ids": (30,)}]
    chat._web_triage_impl(Mock(), messages)
    sent = request.call_args.args[1]
    assert budget.fits(sent) and sent[-1]["content"] == "latest"
    assert all(m["content"] != "document" for m in sent)


def test_web_reader_reselects_smaller_passages_with_data_boundaries():
    seen = []
    budget = hb.Budget(2500)

    def reader(messages, timeout):
        seen.append(messages)
        return "- fact"

    reader.input_budget = lambda: budget
    pages = [{"url": "https://example.invalid", "text": "テスト文。" * 2600, "rank": 1}]
    webreader.read_pages("test", "test", pages, reader, time.monotonic() + 10, "today", 10000)
    assert len(seen) == 1 and budget.fits(seen[0])
    assert seen[0][1]["content"].endswith(webreader.WEB_DATA_CLOSE)


def test_summary_helper_replans_after_each_piece(monkeypatch):
    client = SimpleNamespace(openai_api_base="http://localhost:9999")
    monkeypatch.setattr(chat, "_helper_llm", lambda job: client)
    monkeypatch.setattr(chat.helper_llm, "background_allowed", lambda: True)
    monkeypatch.setattr(chat.store, "pronoun_sentence", lambda: "")
    monkeypatch.setattr(llm, "context_budget_info", lambda _: (None, 65536, window.ModelLimits(2048)))
    monkeypatch.setattr(window, "encoding_for", lambda _: None)
    seed = ""
    source = "あ" * 3200
    seen = []

    def send(core, msgs, output):
        assert hb.for_client(client, output_tokens=output).fits(msgs)
        return "記録。" * 100, "stop"

    monkeypatch.setattr(llm, "invoke_local_summary", send)
    for mid, offset, chunk in summary_policy.iter_pieces(
            [(1, source)], 4000, piece_budget=lambda: chat._summary_piece_budget(seed, 4096)):
        seen.append(chunk)
        seed = chat._merge_summary_llm(seed, chunk, 4096)
    assert len(seen) > 1 and "".join(seen) == source and offset == 0
    with pytest.raises(window.PromptTooLarge):
        chat._summary_piece_budget(source, 4096)


def test_unfit_summary_does_not_retry_or_pause_other_chats(monkeypatch):
    key = (store.PATH_TO_MEMORY, 77)
    job = SimpleNamespace(needs_cleaning=False)
    worker = Mock(side_effect=window.PromptTooLarge)
    monkeypatch.setattr(store, "_roll_queue", {key: (job, 0, False)})
    monkeypatch.setattr(store, "_roll_latest", {key: job})
    monkeypatch.setattr(store, "_job_is_current", lambda *a: True)
    monkeypatch.setattr(store, "_local_summary_quiet", lambda: True)
    monkeypatch.setattr(store, "_summary_merger", SimpleNamespace(_amadeus_live_merger=True))
    monkeypatch.setattr(store, "_run_summary_burst", worker)
    monkeypatch.setattr(summary_policy, "current_provider_key", lambda: ("builtin:test", "test"))
    monkeypatch.setattr(summary_policy, "debounce_seconds", lambda *_: 0)
    monkeypatch.setattr(summary_policy, "_pause_state", {})
    store._drain_roll_queue()
    assert worker.call_count == 1
    assert not store._roll_queue and not summary_policy._pause_state


def test_document_notes_resume_after_interrupted_piece(monkeypatch):
    budget = hb.Budget(500)
    row = {"id": 19}
    data = {"sections": []}
    source = "文" * 600
    consumed = []

    def invoke(messages):
        assert budget.fits(messages)
        consumed.append(messages[0]["content"].count("文"))
        return SimpleNamespace(content="Short note.")

    client = Mock()
    client.invoke.side_effect = [SimpleNamespace(content="Beginning."), RuntimeError("offline")]
    monkeypatch.setattr(hb, "short_call", lambda _: (client, budget))
    monkeypatch.setattr(attachments, "get", lambda _: row)
    monkeypatch.setattr(attachments, "_save_notes", lambda *a: None)
    with pytest.raises(RuntimeError):
        attachments._document_note(client, row, "Summarize", source, checkpoint=data)
    saved = data["partial"]["offset"]
    client.invoke.side_effect = invoke
    attachments._document_note(client, row, "Summarize", source, checkpoint=data)
    assert saved + sum(consumed) == len(source) and "partial" not in data
