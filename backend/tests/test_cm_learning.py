"""Offline tests for the sidecar's SQLite learning and replay paths."""

import ast
from copy import deepcopy
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import pytest


SIDECAR = Path(__file__).resolve().parents[2] / "memory_sidecar"
NOW = datetime(2026, 11, 23, tzinfo=timezone.utc).timestamp()
DAY = 86400


@pytest.fixture(scope="module")
def cm():
    # Import the real learning code without running the package initializers
    # that load dependencies exclusive to the sidecar Python environment.
    packages = {}
    for suffix in ("", ".llm", ".memory", ".rag", ".temporal"):
        name = "character_memory" + suffix
        package = ModuleType(name)
        package.__path__ = [str(SIDECAR.joinpath("lib", *name.split(".")))]
        packages[name] = package
    with patch.dict(sys.modules, packages):
        packages["character_memory.temporal"].TemporalResolution = import_module(
            "character_memory.temporal.base"
        ).TemporalResolution
        yield SimpleNamespace(
            store=import_module("character_memory.memory.store").SQLiteStore,
            chats=import_module("character_memory.chat")._ChatBackend,
            character=import_module("character_memory.character").Character,
            facts=import_module("character_memory.memory.user_facts").UserFactMemory,
            summary=import_module("character_memory.memory.user_summary").UserSummaryMemory,
            directives=import_module("character_memory.memory.user_directives").UserDirectiveMemory,
            episodes=import_module("character_memory.memory.episodic").EpisodicMemory,
            emotion=import_module("character_memory.memory.emotion").EmotionStatus,
            jobs=import_module("character_memory.memory.learning_jobs"),
        )


class FakeIndex:
    def add_documents(self, chunks):
        pass

    def delete_documents(self, ids):
        pass


class AuthRejected(Exception):
    status_code = 401


class FakeLLM:
    def __init__(self, error=None, **values):
        self.error = error
        self.values = values
        self.calls = []

    def chat_structured(self, messages, schema):
        self.calls.append(messages)
        if self.error is not None:
            raise self.error
        properties = schema["properties"]
        empty = {field: [] for field, spec in properties.items() if spec["type"] == "array"}
        mood = properties["emotion_deltas"]["properties"]["current_mood"]
        empty["emotion_deltas"] = {
            "current_mood": {axis: 0.0 for axis in mood["required"]},
            "users": [],
        }
        return {**empty, **deepcopy(self.values)}


class Harness:
    def __init__(self, cm, path):
        self.cm = cm
        self.path = path
        self.now = NOW
        self.logs = []
        self.llm = FakeLLM()
        self.persist_structured = lambda: None
        self.open()

    def open(self):
        self.store = self.cm.store(str(self.path))
        self.chats = self.cm.chats(self.store)
        memories = [
            self.cm.facts(self.store, FakeIndex()),
            self.cm.summary(self.store, FakeIndex(), clock=lambda: self.now),
            self.cm.directives(self.store, FakeIndex(), clock=lambda: self.now),
            self.cm.episodes(self.store, FakeIndex()),
            self.cm.emotion(self.store),
        ]
        self.memories = {memory.name: memory for memory in memories}
        self.character = self.cm.character("Test", memories=memories, llm=self.llm)
        self.jobs = self.cm.jobs.LearningJobs(self.store, clock=lambda: self.now)

    def restart(self):
        self.store.close()
        self.open()

    def load_chat(self, chat_id):
        return self.chats.load_chat(chat_id)

    def message(self, chat, *, when=NOW, extracted=False, content="Synthetic test turn"):
        chat.add_message("user", content, occurred_at=when, extracted=extracted)
        return self.store.select("messages", order_by="id DESC", limit=1)[0]["id"]

    def processed(self, message_id):
        return self.store.select("messages", {"id": message_id})[0]["extracted"] == 1

    def run_due(self, client=None, *, extract=None):
        job = self.jobs.next_due()
        assert job is not None
        if extract is None:
            extract = lambda collect: collect(client)
        self.jobs.run(job, self, extract, self.logs.append)
        return self.store.select("learning_jobs", {"id": job["id"]})[0]


@pytest.fixture
def db(cm, tmp_path):
    harness = Harness(cm, tmp_path / "learning.sqlite3")
    try:
        yield harness
    finally:
        harness.store.close()


def sidecar_functions(names, **scope):
    """Load production worker entry points without starting the service."""
    path = SIDECAR / "cm_sidecar.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    funcs = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in funcs} == set(names)
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(path), "exec"), scope)
    return scope


def test_live_client_and_rotated_credential_reach_the_extractor(db):
    chat = db.chats.create_chat("Ada")
    first_id = db.message(chat)
    db.jobs.enqueue_chat(chat.id)
    rejected = FakeLLM(AuthRejected("synthetic rejection"))
    fresh = FakeLLM()
    switched = FakeLLM()
    startup = ("https://startup.invalid/v1", "startup-model", "startup-test-credential")
    active = ("https://first.invalid/v1", "first-model", "old-test-credential")
    rotated = (*active[:2], "rotated-test-credential")
    later = ("https://later.invalid/v1", "later-model", rotated[2])
    settings = iter((startup, active, rotated, later))
    clients = {startup: db.llm, active: rejected, rotated: fresh, later: switched}
    scope = sidecar_functions(
        ("get_llm", "_is_auth_rejection", "_says_model_missing", "_extract_with", "_extract_with_current_llm"),
        _llm=None, _llm_sig=None, _read_app_llm=lambda: next(settings),
        _learning_provider=lambda: next(settings),
        _is_local_host=lambda _server: False, LLMConfig=SimpleNamespace,
        NonThinkingLLM=lambda cfg: clients[(cfg.base_url, cfg.model, cfg.api_key)],
    )
    assert scope["get_llm"]() is db.llm
    first = db.run_due(extract=scope["_extract_with_current_llm"])
    assert first["status"] == "done"
    assert first["attempts"] == 1
    assert db.processed(first_id)
    assert rejected.calls == fresh.calls
    assert len(fresh.calls) == 1

    second_id = db.message(chat)
    db.jobs.enqueue_chat(chat.id)
    assert db.run_due(extract=scope["_extract_with_current_llm"])["status"] == "done"
    assert db.processed(second_id)
    assert len(switched.calls) == 1
    assert not db.llm.calls


def test_valid_empty_result_marks_processed(db):
    chat = db.chats.create_chat("Ada")
    message_id = db.message(chat)
    db.jobs.enqueue_chat(chat.id)
    job = db.run_due(FakeLLM())
    assert job["status"] == "done"
    assert db.processed(message_id)
    assert not db.memories["user_facts"].all_rows()


def test_auth_rejection_with_unchanged_credentials_uses_backoff(db):
    chat = db.chats.create_chat("Ada")
    message_id = db.message(chat)
    db.jobs.enqueue_chat(chat.id)
    client = FakeLLM(AuthRejected())
    settings = ("https://example.invalid/v1", "test-model", "test-credential")
    scope = sidecar_functions(
        ("_is_auth_rejection", "_says_model_missing", "_extract_with", "_extract_with_current_llm"),
        _learning_provider=lambda: settings, _is_local_host=lambda _server: False,
        get_llm=lambda _settings: client,
    )
    job = db.run_due(extract=scope["_extract_with_current_llm"])
    assert job["status"] == "pending"
    assert job["last_error_class"] == "AuthRejected"
    assert len(client.calls) == 1
    assert not db.processed(message_id)


@pytest.mark.parametrize("malformed", [{"facts": {}}, {"facts": [None]}])
def test_malformed_response_keeps_source_unprocessed(db, malformed):
    chat = db.chats.create_chat("Ada")
    message_id = db.message(chat)
    db.jobs.enqueue_chat(chat.id)
    job = db.run_due(FakeLLM(**malformed))
    assert job["last_error_class"] == "MalformedExtraction"
    assert job["status"] == "pending"
    assert not db.processed(message_id)


def test_failures_back_off_then_park_across_restart(db):
    chat = db.chats.create_chat("Ada")
    message_id = db.message(chat, content="private synthetic turn")
    original = db.jobs.enqueue_chat(chat.id)
    failed = FakeLLM(ConnectionError("private synthetic provider detail"))
    for attempt, delay in enumerate((30, 120, 600), start=1):
        pending = db.run_due(failed)
        assert pending["id"] == original["id"]
        assert pending["status"] == "pending"
        assert pending["attempts"] == attempt
        assert pending["last_error_class"] == "ConnectionError"
        assert pending["next_eligible_at"] == db.now + delay
        assert not db.processed(message_id)
        assert db.jobs.next_due() is None
        db.now += delay

    parked = db.run_due(failed)
    assert (parked["status"], parked["attempts"]) == ("parked", 4)
    db.restart()
    assert db.store.select("learning_jobs", {"id": parked["id"]}) == [parked]
    assert db.jobs.next_due() is None
    assert db.jobs.enqueue_chat(chat.id) is None
    assert not db.processed(message_id)
    assert all("private synthetic" not in line for line in db.logs)


def test_startup_worker_resumes_due_pending_jobs(db):
    chat = db.chats.create_chat("Ada")
    message_id = db.message(chat)
    db.jobs.enqueue_chat(chat.id)
    failed = FakeLLM(TimeoutError())
    pending = db.run_due(failed)
    db.now = pending["next_eligible_at"]
    db.restart()
    fresh = FakeLLM()

    class WorkerIdle(BaseException):
        pass

    class RunUntilIdle:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def wait(self, timeout):
            assert timeout is None
            raise WorkerIdle()

    scope = sidecar_functions(
        ("_run_learning_worker", "_start_background_extract"),
        _learning_jobs=db.jobs, _extract_requests={}, _extracting_chats=set(),
        _extract_condition=RunUntilIdle(), agent=db, log=db.logs.append,
        _extract_for_learning_job=lambda collect: collect(fresh),
    )
    with pytest.raises(WorkerIdle):
        scope["_run_learning_worker"]()
    assert db.processed(message_id)
    assert len(fresh.calls) == 1
    assert db.store.select("learning_jobs", {"id": pending["id"]})[0]["attempts"] == 2


def test_catchup_runs_once_checks_order_and_preserves_existing_memories(db):
    chat = db.chats.create_chat("Ada")
    other = db.chats.create_chat("Bea")
    newer_id = db.message(other, when=NOW - DAY, extracted=True)
    older_id = db.message(chat, when=NOW - 2 * DAY, extracted=True)
    outside_id = db.message(chat, when=NOW - 24 * DAY, extracted=True)
    current_id = db.message(chat)
    fact_memory = db.memories["user_facts"]
    fact_memory.add_fact("Ada", "Ada likes orchids.", source_message_ids=[older_id])
    db.memories["user_summary"].add_or_update("Ada", "Ada", [], "A newer profile.")
    db.memories["user_directives"].add_directive(
        "Ada", "Ada wants concise replies.", source_message_ids=[current_id]
    )

    db.jobs.enqueue_catchup()
    assert db.processed(outside_id)
    assert not db.processed(older_id)
    assert not db.processed(newer_id)
    assert db.jobs.unassigned_count(chat.id) == 1
    assert db.jobs.next_due()["chat_id"] == chat.id

    orchid = {"type": "preference", "content": "Ada likes orchids.",
              "importance": 0.6, "confidence": 1, "source_message_ids": [older_id]}
    novel = {**orchid, "content": "Ada grows herbs."}
    client = FakeLLM(
        facts=[orchid, novel, novel],
        user_summaries=[{"name": "Ada", "aliases": [], "summary": "An older profile."}],
        directives=[{"content": "Ada wants long replies.", "importance": 0.5,
                     "keywords": [], "source_message_ids": [older_id]}],
    )
    db.run_due(client)
    assert db.jobs.next_due()["chat_id"] == other.id
    db.run_due(FakeLLM())
    assert db.processed(older_id) and db.processed(newer_id)
    assert [row["content"] for row in fact_memory.all_rows()] == [
        "Ada likes orchids.", "Ada grows herbs.",
    ]
    assert db.memories["user_summary"].get_summary("Ada")["summary"] == "A newer profile."
    assert [row["content"] for row in db.memories["user_directives"].all_rows()] == [
        "Ada wants concise replies."
    ]

    db.restart()
    another = db.message(db.load_chat(chat.id), when=NOW - DAY, extracted=True)
    db.jobs.enqueue_catchup()
    assert db.jobs.next_due() is None
    assert db.processed(another)
    assert len(db.store.select("learning_jobs")) == 2


def test_catchup_respects_rolling_window_row_and_batch_caps(db, monkeypatch):
    monkeypatch.setattr(db.cm.jobs, "CATCHUP_MAX_ROWS", 3)
    monkeypatch.setattr(db.cm.jobs, "BATCH_SIZE", 2)
    db.now += 20 * DAY
    chat = db.chats.create_chat("Ada")
    too_old = db.message(chat, when=db.now - 31 * DAY, extracted=True)
    eligible = [
        db.message(chat, when=db.now - age * DAY, extracted=True)
        for age in (4, 3, 2, 1)
    ]
    db.jobs.enqueue_catchup()
    assert db.processed(too_old)
    assert [db.processed(message_id) for message_id in eligible] == [False, False, False, True]
    assert len(db.store.select("learning_jobs")) == 2
    first = db.jobs.next_due()
    assert len(db.store.select("learning_job_sources", {"job_id": first["id"]})) == 2


def test_checkpoint_survives_write_and_index_failures(db, monkeypatch):
    chat = db.chats.create_chat("Ada")
    message_id = db.message(chat)
    db.jobs.enqueue_chat(chat.id)
    fact = {"type": "preference", "content": "Ada likes orchids.",
            "importance": 0.6, "confidence": 1, "source_message_ids": [message_id]}
    client = FakeLLM(
        facts=[fact], user_summaries=[{"name": "Ada", "aliases": [], "summary": "Ada grows orchids."}]
    )

    def fail(*args, **kwargs):
        raise RuntimeError()

    monkeypatch.setattr(db.memories["user_summary"], "apply_extraction", fail)
    failed = db.run_due(client)
    assert failed["extracted_json"] is not None
    assert failed["index_changes_json"] is None
    assert not db.processed(message_id)
    assert not db.memories["user_facts"].all_rows()

    db.now = failed["next_eligible_at"]
    db.restart()
    db.persist_structured = fail
    unpublished = db.run_due(client)
    assert unpublished["index_changes_json"] is not None
    assert not db.processed(message_id)
    assert len(db.memories["user_facts"].all_rows()) == 1

    db.now = unpublished["next_eligible_at"]
    db.restart()
    db.persist_structured = lambda: None
    assert db.run_due(client)["status"] == "done"
    assert db.processed(message_id)
    assert len(client.calls) == 1
    assert len(db.memories["user_facts"].all_rows()) == 1


class _SearchFakeIndex(FakeIndex):
    """Minimal hybrid index stub that records allowed_ids and returns scored hits."""

    def __init__(self, scores_by_id, embedder=None):
        self.scores_by_id = dict(scores_by_id)
        self.embedder = embedder
        self.last_allowed_ids = None

    def search(self, query, k=5, where=None, allowed_ids=None):
        self.last_allowed_ids = None if allowed_ids is None else set(allowed_ids)
        out = []
        for rid, score in sorted(self.scores_by_id.items(), key=lambda kv: kv[1], reverse=True):
            if allowed_ids is not None and rid not in allowed_ids:
                continue
            out.append(SimpleNamespace(score=score, metadata={"id": rid, "normalized_relevance": score}))
            if len(out) >= k:
                break
        return out


class _ProfileFakeLLM:
    """Stub LLM supporting both full extraction schemas and profile-only refresh schemas."""

    def __init__(self, **values):
        self.values = values
        self.calls = []

    def chat_structured(self, messages, schema):
        self.calls.append(messages)
        props = schema["properties"]
        out = {}
        for field, spec in props.items():
            if field in self.values:
                out[field] = deepcopy(self.values[field])
            elif spec.get("type") == "array":
                out[field] = []
            elif field == "emotion_deltas":
                mood = spec["properties"]["current_mood"]
                out[field] = {
                    "current_mood": {axis: 0.0 for axis in mood["required"]},
                    "users": [],
                }
        return out


def test_pre_limit_filter_preserves_top_slots_and_skips_recall_bump(cm, tmp_path):
    store = cm.store(str(tmp_path / "filter.sqlite3"))
    try:
        cm.chats(store)
        index = _SearchFakeIndex({})
        facts = cm.facts(store, index)
        old_id = facts.add_fact("Ada", "Ada's birthday is October 9.", importance=0.9, chat_id="16")
        recent_ids = [
            facts.add_fact("Ada", f"Recent verbatim fact {i}.", importance=0.9, chat_id="16")
            for i in range(4)
        ]
        index.scores_by_id = {old_id: 0.70, **{rid: 0.99 - i * 0.01 for i, rid in enumerate(recent_ids)}}

        structured_mod = import_module("character_memory.memory.structured")
        with structured_mod.recall_row_filter(lambda _name, row: int(row["id"]) == old_id):
            items = facts.recall("birthday", "Ada", limit=2, state_changing=True)

        assert [item.metadata["id"] for item in items] == [old_id]
        assert index.last_allowed_ids == {old_id}
        assert facts.get_row(old_id)["recall_count"] == 1
        for rid in recent_ids:
            assert facts.get_row(rid)["recall_count"] == 0
    finally:
        store.close()


def test_active_tab_filter_time_id_cutoff_and_legacy_exclude(db):
    import json
    from typing import Optional
    chat = db.chats.create_chat("Ada")
    old_legacy_mid = db.message(chat, when=NOW - 3600, content="Birthday is October 9")
    new_legacy_mid = db.message(chat, when=NOW - 30, content="Just said something")
    chat.add_message("user", "Scrolled out exact", occurred_at=NOW - 10, backend_message_id=10)
    scrolled_mid = db.store.select("messages", order_by="id DESC", limit=1)[0]["id"]
    chat.add_message("user", "Still visible exact", occurred_at=NOW - 5000, backend_message_id=20)
    visible_mid = db.store.select("messages", order_by="id DESC", limit=1)[0]["id"]

    scope = sidecar_functions(
        ("_parse_source_ids", "_make_active_tab_filter"),
        json=json, Optional=Optional, VERBATIM_MARGIN_SECONDS=120.0,
    )
    filt = scope["_make_active_tab_filter"](
        db.store,
        active_chat_id=chat.id,
        verbatim_since=NOW - 60,
        visible_message_ids=[20, 21],
        margin_seconds=120.0,
    )
    # Legacy row older than verbatim_since - margin -> kept.
    assert filt("user_facts", {"chat_id": chat.id, "source_message_ids": json.dumps([old_legacy_mid])})
    # Legacy row within verbatim_since - margin -> hidden.
    assert not filt("user_facts", {"chat_id": chat.id, "source_message_ids": json.dumps([new_legacy_mid])})
    # New mirror with backend_message_id NOT in visible -> kept even if timestamp is recent.
    assert filt("user_facts", {"chat_id": chat.id, "source_message_ids": json.dumps([scrolled_mid])})
    # New mirror with backend_message_id IN visible -> hidden even if timestamp is old.
    assert not filt("user_facts", {"chat_id": chat.id, "source_message_ids": json.dumps([visible_mid])})
    # Multi-source item with one scrolled + one visible -> hidden.
    assert not filt("user_facts", {"chat_id": chat.id, "source_message_ids": json.dumps([scrolled_mid, visible_mid])})
    # Other tab and global items -> always kept.
    assert filt("user_facts", {"chat_id": "other-tab", "source_message_ids": json.dumps([visible_mid])})
    assert filt("user_summary", {"chat_id": None})

    # Legacy GET exclude_chat_id without verbatim_since/visible_message_ids hides whole tab.
    legacy = scope["_make_active_tab_filter"](db.store, exclude_chat_id=chat.id)
    assert not legacy("user_facts", {"chat_id": chat.id})
    assert legacy("user_facts", {"chat_id": "other-tab"})
    assert legacy("user_summary", {"chat_id": None})


def test_profile_grounding_dedups_by_meaning_and_preserves_distinct_dates(cm, tmp_path):
    store = cm.store(str(tmp_path / "grounding.sqlite3"))
    try:
        # Fake embedder: birthday sentences share almost identical vectors, work is orthogonal.
        def fake_embed(texts):
            out = []
            for t in texts:
                if "birthday" in t.lower():
                    out.append([1.0, 0.0, 0.0])
                elif "kyoto" in t.lower():
                    out.append([0.0, 1.0, 0.0])
                else:
                    out.append([0.0, 0.0, 1.0])
            return out

        embedder = SimpleNamespace(embed=fake_embed)
        facts = cm.facts(store, _SearchFakeIndex({}, embedder=embedder))
        facts.add_fact("Ada", "Ada's birthday is October 9.", importance=0.95)
        facts.add_fact("Ada", "Ada celebrates her birthday on October 9.", importance=0.90)
        facts.add_fact("Ada", "Ada's sister's birthday is May 14.", importance=0.88)
        facts.add_fact("Ada", "Ada lives in Kyoto.", importance=0.85)

        summary_mod = import_module("character_memory.memory.user_summary")
        selected = summary_mod.select_grounding_facts(facts, "Ada", max_facts=8)
        # Paraphrase with same date is deduped; distinct date (May 14) and Kyoto are preserved.
        assert len(selected) == 3
        assert any("October 9" in s for s in selected)
        assert any("May 14" in s for s in selected)
        assert any("Kyoto" in s for s in selected)
    finally:
        store.close()


def test_profile_backfill_marker_runs_once_and_respects_corrections(db):
    db.memories["user_facts"].add_fact("Ada", "Ada's birthday is October 9.", importance=0.95)
    db.memories["user_summary"].add_or_update("Ada", "Ada", [], "Ada enjoys tea.")

    created = db.jobs.enqueue_profile_refresh()
    assert len(created) == 1
    # Running again (and after restart) is a no-op because learning_migrations recorded the marker.
    assert db.jobs.enqueue_profile_refresh() == []
    db.restart()
    assert db.jobs.enqueue_profile_refresh() == []

    # Verify the backfill feeds known lasting facts into the profile extractor and updates user_summary.
    client = _ProfileFakeLLM(user_summaries=[{
        "name": "Ada",
        "aliases": [],
        "summary": "Ada enjoys tea. Ada's birthday is October 9.",
    }])
    job = db.run_due(client)
    assert job["status"] == "done"
    assert len(client.calls) == 1
    assert "October 9" in db.memories["user_summary"].get_summary("Ada")["summary"]

    # Corrections on a later normal learning batch replace the profile.
    chat = db.chats.create_chat("Ada")
    db.now += 60
    mid = db.message(chat, when=db.now, content="Actually my birthday is October 10, forget October 9.")
    db.jobs.enqueue_chat(chat.id)
    correction_client = _ProfileFakeLLM(user_summaries=[{
        "name": "Ada",
        "aliases": [],
        "summary": "Ada enjoys tea. Ada's birthday is October 10.",
    }])
    assert db.run_due(correction_client)["status"] == "done"
    updated = db.memories["user_summary"].get_summary("Ada")["summary"]
    assert "October 10" in updated
    assert "October 9" not in updated
    assert db.processed(mid)


def test_profile_backfill_stale_guard_preserves_newer_correction(db):
    db.memories["user_facts"].add_fact("Ada", "Ada's birthday is October 9.", importance=0.95)
    db.memories["user_summary"].add_or_update("Ada", "Ada", [], "Old summary.")
    db.jobs.enqueue_profile_refresh()

    # Simulate a concurrent newer correction committing while the backfill LLM call is in flight.
    def concurrent_extract(collect):
        result = collect(_ProfileFakeLLM(user_summaries=[{
            "name": "Ada", "aliases": [], "summary": "Stale backfill summary.",
        }]))
        db.now += 30
        db.memories["user_summary"].add_or_update("Ada", "Ada", [], "Fresher corrected summary.")
        return result

    job = db.run_due(extract=concurrent_extract)
    assert job["status"] == "done"
    assert db.memories["user_summary"].get_summary("Ada")["summary"] == "Fresher corrected summary."


def test_st_embedder_lru_cache_reuses_query_vector():
    import threading
    from collections import OrderedDict

    path = SIDECAR / "cm_sidecar.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "STEmbedder"]
    assert len(cls) == 1

    calls = []

    class _FakeBatch(list):
        def astype(self, _dtype):
            return self

    class _FakeModel:
        max_seq_length = 512

        def __getitem__(self, idx):
            return SimpleNamespace(auto_model=SimpleNamespace(config=SimpleNamespace(_commit_hash="rev1")))

        def get_embedding_dimension(self):
            return 2

        def encode(self, texts, **_kwargs):
            calls.append(list(texts))
            return _FakeBatch([[float(len(t)), 1.0] for t in texts])

    class _NoopAdmission:
        def encode(self):
            import contextlib
            return contextlib.nullcontext()

    scope = {
        "EmbeddingProvider": object,
        "EMBED_MODEL": "Qwen/Qwen3-Embedding-0.6B",
        "EMBED_FORMAT": 1,
        "EMBED_CACHE_SIZE": 2,
        "EMBED_CACHE_MAX_BATCH": 4,
        "EMBED_MAX_CHARS": 2000,
        "OrderedDict": OrderedDict,
        "threading": threading,
        "time": __import__("time"),
        "_embed_clock": threading.local(),
        "_embed_admission": _NoopAdmission(),
    }
    exec(compile(ast.Module(body=cls, type_ignores=[]), str(path), "exec"), scope)
    emb = scope["STEmbedder"](_FakeModel(), 32)
    v1 = [[float(x) for x in row] for row in emb.embed(["when is my birthday?"])]
    v2 = [[float(x) for x in row] for row in emb.embed(["when is my birthday?"])]
    v3 = [[float(x) for x in row] for row in emb.embed(["when is my birthday?"])]
    assert len(calls) == 1
    assert v1 == v2 == v3
    assert emb.get_cached(["when is my birthday?"]) is not None
    # LRU eviction when cache exceeds size 2.
    emb.embed(["second query"])
    emb.embed(["third query"])
    assert emb.get_cached(["when is my birthday?"]) is None
    assert emb.get_cached(["second query"]) is not None
    assert emb.get_cached(["third query"]) is not None


def test_run_context_serves_profile_on_new_tab_and_returns_query_vector(cm, tmp_path):
    import json
    import time as _time
    import contextlib
    from typing import Optional

    store = cm.store(str(tmp_path / "ctx.sqlite3"))
    try:
        chats = cm.chats(store)
        summary_mem = cm.summary(store, _SearchFakeIndex({}))
        summary_mem.add_or_update("the user", "MH", [], "MH's birthday is October 9.")
        facts_mem = cm.facts(store, _SearchFakeIndex({}))
        prompt_cfg = import_module("character_memory.prompts").PromptConfig(
            section_order=["user_summary", "user_facts"]
        )
        character = cm.character("Amadeus", memories=[facts_mem, summary_mem], prompts=prompt_cfg)

        class _FakeAgent:
            def __init__(self):
                self.store = store
                self.memories = {"user_summary": summary_mem, "user_facts": facts_mem}

            def load_chat(self, cid):
                return chats.load_chat(cid)

            def build_context_snapshot(self, target, user_id="the user", **opts):
                query = target[-1]["content"] if isinstance(target, list) and target else ""
                return character.build_context_snapshot(
                    query, user_id, limits={"user_summary": 1, "user_facts": 5}, **opts
                )

        class _FakeEmb:
            wire_fingerprint = "fp-test-1"

            def embed(self, texts):
                return [[0.6, 0.8] for _ in texts]

        class _FakeAdmission:
            def foreground(self):
                return contextlib.nullcontext()

            def wait_for_background(self, _timeout):
                return True

        scope = sidecar_functions(
            ("_parse_source_ids", "_make_active_tab_filter", "_run_context"),
            json=json, time=_time, Optional=Optional, USER_ID="the user",
            EMBED_MAX_CHARS=2000, REPLY_BACKGROUND_WAIT_SECONDS=2.0,
            VERBATIM_MARGIN_SECONDS=120.0,
            _engine_state={"ready": True},
            agent=_FakeAgent(),
            _emb=_FakeEmb(),
            _extracting_chats=set(),
            _embed_clock=__import__("threading").local(),
            _embed_admission=_FakeAdmission(),
            log=lambda _m: None,
        )
        # Brand-new tab with GET-style empty query still serves user_summary.
        get_resp = scope["_run_context"]("brand-new-tab", exclude_chat_id="brand-new-tab")
        assert "October 9" in get_resp["context_text"]
        assert get_resp["context_order"][0] == "user_summary"
        # Brand-new tab with POST-style current query serves profile + query_vector + privacy-safe meta.
        post_resp = scope["_run_context"](
            "brand-new-tab", query="when is my birthday?", active_chat_id="brand-new-tab",
            verbatim_since=NOW, visible_message_ids=[999],
        )
        assert "October 9" in post_resp["context_text"]
        assert post_resp["embedding_fingerprint"] == "fp-test-1"
        assert post_resp["query_vector"] == [0.6, 0.8]
        assert "October 9" not in json.dumps(post_resp["meta"])
    finally:
        store.close()


def test_sidecar_unload_waits_for_queued_saves(tmp_path):
    import os
    import threading
    from types import SimpleNamespace
    server = SimpleNamespace(should_exit=False)
    state = {"ready": False, "status": "loading"}
    queue = ["pending"]
    signal = tmp_path / f"memory.stop.{os.getpid()}"
    signal.touch()

    def drained(_):
        assert not server.should_exit
        queue.clear()
        state.update(ready=True, status="ready")

    scope = sidecar_functions(("watch_unload",), os=os, time=SimpleNamespace(sleep=drained),
                              _engine_state=state, _queue_lock=threading.Lock(), _pending_saves=queue)
    scope["watch_unload"](server, tmp_path)
    assert server.should_exit and not queue
    server.should_exit = False
    queue.append("pending")
    state.update(ready=False, status="failed")
    scope["watch_unload"](server, tmp_path)
    assert not server.should_exit and queue
