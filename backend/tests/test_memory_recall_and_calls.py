# -*- coding: utf-8 -*-
"""Comprehensive tests for Track A (summary & call policies) and Track B (recall)."""
import ast
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
SIDECAR_LIB = REPO / "memory_sidecar" / "lib" / "character_memory"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import call_log
import chat
import cm_bridge
import context_window as window
import cross_tab
import llm
import memory as store
import moment_recall as moment
import recall_policy
import resend_policy
import summary_policy
import transcript_vector_index as vectors
import voice_gate


def _load_sidecar_recall_modules():
    """Load memory/recall_policy.py and rag/fusion.py without importing faiss."""
    spec_rp = importlib.util.spec_from_file_location(
        "_cm_recall_policy_standalone",
        str(SIDECAR_LIB / "memory" / "recall_policy.py"),
    )
    rp_mod = importlib.util.module_from_spec(spec_rp)
    spec_rp.loader.exec_module(rp_mod)

    @dataclass
    class _Hit:
        text: str
        score: float
        source: str = ""
        metadata: dict[str, Any] = field(default_factory=dict)

    # Load fusion.py in an isolated synthetic package so relative imports resolve
    # cleanly without executing character_memory/__init__.py (which imports faiss).
    pkg = types.ModuleType("_cm_stub")
    pkg.__path__ = []
    mem_pkg = types.ModuleType("_cm_stub.memory")
    mem_pkg.__path__ = []
    mem_pkg.recall_policy = rp_mod
    rag_pkg = types.ModuleType("_cm_stub.rag")
    rag_pkg.__path__ = []
    rag_base = types.ModuleType("_cm_stub.rag.base")
    rag_base.Hit = _Hit
    saved = {}
    injected = {
        "_cm_stub": pkg,
        "_cm_stub.memory": mem_pkg,
        "_cm_stub.memory.recall_policy": rp_mod,
        "_cm_stub.rag": rag_pkg,
        "_cm_stub.rag.base": rag_base,
    }
    try:
        for k, v in injected.items():
            saved[k] = sys.modules.get(k)
            sys.modules[k] = v
        spec_f = importlib.util.spec_from_file_location(
            "_cm_stub.rag.fusion",
            str(SIDECAR_LIB / "rag" / "fusion.py"),
        )
        f_mod = importlib.util.module_from_spec(spec_f)
        spec_f.loader.exec_module(f_mod)
    finally:
        for k, old in saved.items():
            if old is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = old
    return rp_mod, f_mod.fuse


cm_recall_policy, fuse = _load_sidecar_recall_modules()


class _FakeSemantic:
    def __init__(self, scores_by_id, embedded=None):
        self._scores = dict(scores_by_id)
        self.embedded = embedded
        self.status = "ok"

    def hits(self, masked):
        out = {}
        for mid, (h, cos) in self._scores.items():
            if mid not in masked:
                out[mid] = (h, cos)
        return out


class TrackBChatSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "memory.db")
        self.data_dir = str(Path(self.tmp.name) / "data")
        os.makedirs(self.data_dir, exist_ok=True)
        for p in (
            patch.object(store, "PATH_TO_MEMORY", self.db),
            patch.object(store, "DATA_DIR", self.data_dir),
            patch.object(moment, "sensitive", return_value=False),
            patch.object(vectors, "scene_vectors", return_value={}),
        ):
            p.start()
            self.addCleanup(p.stop)

    def _add_exchange(self, conv, user_text, assistant_text, *, created_at):
        u = store.append_message("user", user_text, conversation_id=conv, created_at=created_at)
        a = store.append_message("assistant", assistant_text, conversation_id=conv, created_at=created_at)
        return u, a

    def _seed_bridget_history(self):
        # 60 filler exchanges so everyday words ("what", "her", "old", "conversations", "remember") are common.
        for i in range(60):
            day = 1 + (i // 3)
            self._add_exchange(
                1,
                f"Hey what do you know about her from our old conversations on daily lunch item {i}?",
                f"Sure, from our old conversations I remember item {i}.",
                created_at=f"2026-11-{day:02d} 10:{i % 60:02d}",
            )
        # Meta-chatter distractor matching "old conversations / yesterday / forgot"
        self.meta_u, self.meta_a = self._add_exchange(
            1,
            "Hmm? What did I say yesterday from our old conversations? I forgot.",
            "You were talking about yesterday's weather.",
            created_at="2026-11-22 12:00",
        )
        # Nov 27 intro: user says cousin's 2yo daughter; assistant names Bridget next turn.
        self.intro_u, self.intro_a = self._add_exchange(
            1,
            "This evening my cousin sis and her 2 year old daughter is coming to visit!",
            "That sounds fun, cooking dinner for your cousin and her toddler!",
            created_at="2026-11-27 11:50",
        )
        self.bridget_u, self.bridget_a = self._add_exchange(
            1,
            "I sliced chicken breast into chicken fingers for dinner.",
            "Chicken fingers are a brilliant idea for two-year-old little Bridget!",
            created_at="2026-11-27 11:57",
        )
        # 5 more Bridget mentions (total > SEARCH_UNIQUE_HITS=2, still rare < 3% once filler present).
        for j in range(5):
            self._add_exchange(
                1,
                f"Bridget liked dish number {j} at dinner.",
                f"Glad little Bridget enjoyed dish {j}!",
                created_at=f"2026-11-28 1{j}:00",
            )
        # Distractor with "bridge" (must NOT match "bridget" via stem chopping!)
        self._add_exchange(
            1,
            "I bought a smart door lock with a Wi-Fi bridge earlier.",
            "Nice, a smart lock bridge is super convenient!",
            created_at="2026-11-30 14:00",
        )
        # Dec 1 separate scene mentioning Bridget + waffles.
        self.dec1_u, self.dec1_a = self._add_exchange(
            1,
            "Remember when Bridget visited us? My sis made waffles with yogurt.",
            "Yes, the yogurt waffles from when Bridget visited!",
            created_at="2026-12-01 12:47",
        )

    def test_lowercase_single_name_direct_ask_beats_meta_distractor_and_pulls_two_scenes(self):
        self._seed_bridget_history()
        rows = {r["id"]: r for r in cross_tab._candidates()}
        meta_hash = vectors.content_hash(rows[self.meta_u])
        # Simulate semantic search being fooled by "from our old conversations" (cos=0.59)
        fake_sem = _FakeSemantic({self.meta_u: (meta_hash, 0.59)})

        search = cross_tab.ReplySearch(
            "Tell me who bridget is, from our old conversations not from today.",
            conversation_id=1,
            answering_id=99999,
        )
        search.semantic = fake_sem
        block = search.block(verbatim_message_ids=(), direct=True)
        self.assertIsNotNone(block)
        content = block["content"]
        self.assertIn("Bridget", content)
        self.assertNotIn("What did I say yesterday", content)
        self.assertNotIn("smart door lock", content)
        self.assertTrue(search.last_diag["keyword"])
        # Multi-scene direct recall surfaces BOTH Dec 1 and Nov 27 (including cousin's 2yo daughter!)
        self.assertEqual(search.last_diag.get("scenes"), 2)
        self.assertIn("waffles", content.lower())
        self.assertIn("cousin", content.lower())

    def test_non_direct_turn_with_single_rare_word_does_not_fire_unprompted(self):
        self._seed_bridget_history()
        search = cross_tab.ReplySearch("bridget", conversation_id=1, answering_id=99999)
        search.semantic = _FakeSemantic({})
        block = search.block(verbatim_message_ids=(), direct=False)
        self.assertIsNone(block)

    def test_followup_pronoun_carries_subject_and_drops_on_topic_change(self):
        self._seed_bridget_history()
        # Pronoun follow-up: "what do you know about her from our old conversations?"
        fu = cross_tab.ReplySearch(
            "what do you know about her from our old conversations?",
            conversation_id=1,
            answering_id=99999,
            prior_user_texts=("who's bridget?",),
        )
        fu.semantic = _FakeSemantic({})
        self.assertEqual(fu.followup_subject(()), "who's bridget?")
        block = fu.block(verbatim_message_ids=(), direct=True)
        self.assertIsNotNone(block)
        self.assertIn("Bridget", block["content"])

        # Brand-new unseen topic word ("photosynthesis") drops carry-over cleanly!
        topic_change = cross_tab.ReplySearch(
            "Can you explain photosynthesis from our old conversations?",
            conversation_id=1,
            answering_id=99999,
            prior_user_texts=("who's bridget?",),
        )
        topic_change.semantic = _FakeSemantic({})
        self.assertIsNone(topic_change.followup_subject(()))

    def test_multilingual_single_entity_and_indic_combining_marks(self):
        # Tamil & Hindi words contain Unicode combining marks (Mn/Mc); verify intact tokenization.
        tamil = "பிரியாவுக்கு நேற்று விருந்து கொடுத்தோம்"
        hindi = "ब्रिजेट मेरी चचेरी बहन की बेटी है"
        ja = "ブリジットって誰だっけ？"
        zh = "布丽姬是谁啊？"
        t_terms = cross_tab.query_terms(tamil)
        h_terms = cross_tab.query_terms(hindi)
        self.assertIn("பிரியாவுக்கு", t_terms)
        self.assertIn("ब्रिजेट", h_terms)
        self.assertTrue(any("ブリ" in t for t in cross_tab.query_terms(ja)))
        self.assertTrue(any("布丽" in t for t in cross_tab.query_terms(zh)))

        # Verify Tamil & Hindi direct recall finds exact exchange in history.
        for i in range(15):
            self._add_exchange(1, f"normal chat message {i}", f"reply {i}", created_at=f"2026-11-01 10:{i:02d}")
        self._add_exchange(1, hindi, "हाँ, मुझे याद है!", created_at="2026-11-27 12:00")
        self._add_exchange(1, tamil, "நினைவிருக்கிறது!", created_at="2026-11-27 13:00")

        s_hi = cross_tab.ReplySearch("ब्रिजेट कौन है?", conversation_id=1, answering_id=99999)
        s_hi.semantic = _FakeSemantic({})
        b_hi = s_hi.block(verbatim_message_ids=(), direct=True)
        self.assertIsNotNone(b_hi)
        self.assertIn("ब्रिजेट", b_hi["content"])

        s_ta = cross_tab.ReplySearch("பிரியாவுக்கு என்ன நடந்தது?", conversation_id=1, answering_id=99999)
        s_ta.semantic = _FakeSemantic({})
        b_ta = s_ta.block(verbatim_message_ids=(), direct=True)
        self.assertIsNotNone(b_ta)
        self.assertIn("பிரியாவுக்கு", b_ta["content"])


class TrackBSidecarFusionAndRankingTests(unittest.TestCase):
    def test_fusion_dense_floor_bm25_guard_and_multi_query_max(self):
        docs = {
            0: ("unrelated reddit launch post", "episodic", {"id": 53}),
            1: ("planned dinner for visiting cousin and two-year-old Bridget", "episodic", {"id": 187}),
        }
        # Query 1: exact Bridget BM25 + dense 0.68; unrelated has noisy cosine 0.36 & tiny BM25 0.2.
        # Query 2 (follow-up): both have noisy cosine 0.38.
        queries = [("who is bridget", 1.0), ("tell me from our old conversations", 0.65)]
        candidates = [
            ([(1, 0, 4.2), (0, 1, 0.2)], [(1, 0, 0.68), (0, 1, 0.36)]),
            ([(0, 0, 0.3)], [(0, 0, 0.38), (1, 1, 0.36)]),
        ]
        hits = fuse(queries, candidates, k=5, rrf_k=60, min_dense_similarity=None,
                    result_key=lambda p: p, document=lambda p: docs[p])
        by_id = {h.metadata["id"]: h.metadata["normalized_relevance"] for h in hits}
        self.assertGreater(by_id[187], 0.9)
        # Unrelated memory does NOT saturate near 1.0 despite 2 queries + weak BM25 + 0.38 cosine!
        self.assertLess(by_id[53], 0.25)

    def test_relevance_first_ranking_lets_bridget_episode_beat_loud_unrelated_episode(self):
        # EP 187: importance=0.4, joy=0.6, relevance=0.95
        # EP 53:  importance=0.8, neutral=0.8, recall_count=197, relevance=0.05
        bridget_score = cm_recall_policy.rank_score(relevance=0.95, salience=0.45, max_salience=1.4)
        reddit_score = cm_recall_policy.rank_score(relevance=0.05, salience=1.4, max_salience=1.4)
        self.assertGreater(bridget_score, reddit_score * 50)
        # Episodic disables sticky reservation; StructuredMemory keeps it True for UserFactMemory.
        self.assertFalse(cm_recall_policy.EPISODIC_STICKY_RESERVE)
        ep_src = (SIDECAR_LIB / "memory" / "episodic.py").read_text(encoding="utf-8")
        st_src = (SIDECAR_LIB / "memory" / "structured.py").read_text(encoding="utf-8")
        self.assertIn("reserve_sticky_slot: bool = recall_policy.EPISODIC_STICKY_RESERVE", ep_src)
        self.assertIn("reserve_sticky_slot: bool = True", st_src)

    def test_rare_entity_relevance_handles_english_and_mixed_script_queries(self):
        rows = {
            i: {"summary": f"the user and Amadeus tested memory for conversations item {i}"}
            for i in range(1, 35)
        }
        rows[187] = {"summary": "The user planned a family dinner for his visiting cousin and two-year-old Bridget."}
        rows[190] = {"summary": "Two-year-old Bridget loved his crispy air-fried salmon."}
        # Long English prompt with meta-chatter + lowercase bridget
        rel_en = cm_recall_policy.rare_entity_relevance(
            [("Ok, just one more try for your test. Tell me who bridget is, from our old conversations.", 1.0)],
            rows,
            lambda r: r["summary"],
        )
        self.assertGreater(rel_en.get(187, 0.0), 0.9)
        self.assertGreater(rel_en.get(190, 0.0), 0.9)
        self.assertEqual(rel_en.get(5, 0.0), 0.0)

        # Mixed Chinese+Latin query with no spaces around Bridget
        rel_zh = cm_recall_policy.rare_entity_relevance(
            [("你还记得以前聊过的Bridget是谁吗？", 1.0)],
            rows,
            lambda r: r["summary"],
        )
        self.assertGreater(rel_zh.get(187, 0.0), 0.9)
        self.assertGreater(rel_zh.get(190, 0.0), 0.9)

    def test_cm_bridge_sends_followup_query_to_context_post(self):
        captured = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                captured["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                resp = json.dumps({"context_text": "Bridget memory", "sections": {"episodic": "Bridget"}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(resp)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            with patch.object(cm_bridge, "CM_SIDECAR_URL", f"http://127.0.0.1:{server.server_port}"):
                block = cm_bridge.fetch_memory_block(
                    16,
                    query="what do you know about her?",
                    followup_query="who's bridget?",
                    followup_weight=0.65,
                )
        finally:
            server.shutdown()
            server.server_close()
        self.assertIsNotNone(block)
        self.assertEqual(captured["body"]["followup_query"], "who's bridget?")
        self.assertAlmostEqual(captured["body"]["followup_weight"], 0.65, places=3)


class TrackASummaryAndCallsTests(unittest.TestCase):
    def setUp(self):
        summary_policy.clear_pause()
        summary_policy.clear_progress()
        resend_policy.reset_state()
        chat.clear_forced_tool_cache()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "history.sqlite")
        for p in (
            patch.object(store, "PATH_TO_MEMORY", self.db),
            patch.object(store, "_summary_merger", None),
            patch.object(voice_gate, "wait_quiet"),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._join_worker)

    def _join_worker(self):
        w = store._roll_worker
        if w is not None:
            w.join(3)
            self.assertFalse(w.is_alive())

    def test_permanent_summary_error_stops_after_one_call_and_pauses_until_reset(self):
        class OpenAIModelNotFoundError(Exception):
            status_code = 404

        calls = []

        def broken_merger(seed, chunk, cap):
            calls.append(chunk)
            raise OpenAIModelNotFoundError("model not found")

        store.set_summary_merger(broken_merger)
        for i in range(6):
            store.append_message("user", f"msg {i} " + ("x" * 2200), conversation_id=1)
            store.append_message("assistant", f"rep {i} " + ("y" * 2200), conversation_id=1)
        cur = store.append_message("user", "now", conversation_id=1)

        draft = store.build_prompt_messages(conversation_id=1, answering_id=cur)
        window.plan_history([{"role": "system", "content": "Id", "_window_owner": draft}, *draft], draft, 1600)
        self._join_worker()

        # Stopped after EXACTLY 1 failed call (not 6+!) and did NOT publish clipped garbage.
        self.assertEqual(len(calls), 1)
        self.assertEqual(store._rolling_summary_state(1), ("", 0))
        self.assertTrue(summary_policy.is_paused())

        # Scheduling again stays paused (still 1 call total).
        draft2 = store.build_prompt_messages(conversation_id=1, answering_id=cur)
        window.plan_history([{"role": "system", "content": "Id", "_window_owner": draft2}, *draft2], draft2, 1600)
        self._join_worker()
        self.assertEqual(len(calls), 1)

        # Settings change (llm.reset_llm) clears the pause!
        llm.reset_llm()
        self.assertFalse(summary_policy.is_paused())

    def test_shrink_on_cap_change_does_one_call_instead_of_full_rebuild(self):
        calls = []

        def shrink_merger(seed, chunk, cap, shrink=False):
            calls.append((shrink, bool(seed), bool(chunk)))
            return "tight summary."

        store.set_summary_merger(shrink_merger)
        u1 = store.append_message("user", "old message " + ("a" * 3000), conversation_id=1)
        a1 = store.append_message("assistant", "old reply " + ("b" * 3000), conversation_id=1)
        cur = store.append_message("user", "hi", conversation_id=1)

        # Seed a valid summary covering a1 that is larger than the upcoming smaller cap.
        conn = store._connect_db()
        conn.execute(
            "UPDATE conversations SET rolling_summary = ?, summary_covers = ?, summary_budget = ? WHERE id = 1",
            ("verbose summary " * 180, a1, 5000),
        )
        conn.commit()
        conn.close()

        draft = store.build_prompt_messages(conversation_id=1, answering_id=cur)
        window.plan_history([{"role": "system", "content": "Id", "_window_owner": draft}, *draft], draft, 1500)
        self._join_worker()

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], (True, True, False))
        self.assertEqual(store._rolling_summary_state(1), ("tight summary.", a1))

    def test_chunk_exchanges_uses_estimated_tokens_fairly_for_japanese(self):
        ja_exchanges = [(i, "日本語のテスト会話です。" * 25) for i in range(1, 5)]
        chunks = summary_policy.chunk_exchanges(ja_exchanges, max_tokens=4000)
        # Old 2048-byte limit would split ~4200 UTF-8 bytes into 3+ chunks; estimated tokens pack into 1!
        self.assertEqual(len(chunks), 1)

    def test_resend_policy_blocks_background_jobs_adapts_and_enforces_budget(self):
        for bg in ("summary", "trust_feelings", "caption", "sidecar_extract", "web_triage"):
            self.assertEqual(
                resend_policy.patience_for(job=bg, prompt_chars=2000, effort="low", provider="vertex", model="m"),
                0.0,
            )
        # Large reply defaults to 45s.
        self.assertEqual(
            resend_policy.patience_for(job="reply", prompt_chars=12000, effort="low", provider="vertex", model="m"),
            45.0,
        )
        # Adaptive floor raises patience when recent p90 * 1.5 > 45s.
        for secs in (30.0, 35.0, 42.0, 44.0):
            resend_policy.record_success("vertex", "m", "reply", secs)
        self.assertGreater(
            resend_policy.patience_for(job="reply", prompt_chars=12000, effort="low", provider="vertex", model="m"),
            60.0,
        )
        # Budget allows 3 resends per 10 min, then refuses the 4th.
        now = 1000.0
        self.assertTrue(resend_policy.consume_resend_budget("vertex", now=now))
        self.assertTrue(resend_policy.consume_resend_budget("vertex", now=now + 1))
        self.assertTrue(resend_policy.consume_resend_budget("vertex", now=now + 2))
        self.assertFalse(resend_policy.consume_resend_budget("vertex", now=now + 3))
        self.assertTrue(resend_policy.consume_resend_budget("vertex", now=now + 605))

    def test_thinking_client_disables_sdk_retries_and_call_log_prints_sends(self):
        client, _ = llm._build_client(
            "https://aiplatform.googleapis.com/v1/projects/p/locations/global/endpoints/openapi",
            "fake-key",
            "google/gemini-3.8-flash",
            "low",
            builtin=False,
            reply_cap=1024,
        )
        self.assertEqual(client.max_retries, 0)
        line = call_log.format_line(job="reply", provider="vertex", resent=True, sends=2, elapsed_s=50.0)
        self.assertIn("resent=1", line)
        self.assertIn("sends=2", line)

    def test_forced_tool_choice_refusal_is_cached_per_model_and_thinking(self):
        class _FakeCore:
            def __init__(self, base, model, thinking_on):
                self.openai_api_base = base
                self.model_name = model
                self.extra_body = {"chat_template_kwargs": {"enable_thinking": thinking_on}}

        class _FakeBound:
            def __init__(self, core, choice="required", log=None):
                self.bound = core
                self.kwargs = {"tool_choice": choice}
                self.log = log if log is not None else []

            def bind(self, **kw):
                return _FakeBound(self.bound, choice=kw.get("tool_choice", "auto"), log=self.log)

        class _RejectErr(Exception):
            status_code = 400

            def __str__(self):
                return "tool_choice='required' is not supported by this server"

        calls = []

        def fake_invoke(bound, convo):
            calls.append(bound.kwargs["tool_choice"])
            if bound.kwargs["tool_choice"] == "required":
                raise _RejectErr()
            return "ok"

        core_on = _FakeCore("http://127.0.0.1:8081/v1", "gemma4-31b", True)
        core_off = _FakeCore("http://127.0.0.1:8081/v1", "gemma4-31b", False)

        with patch.object(chat, "_invoke_prompt", side_effect=fake_invoke):
            # 1st call with thinking=True tries required -> fails -> retries auto.
            self.assertEqual(chat._invoke_forced(_FakeBound(core_on), []), "ok")
            self.assertEqual(calls, ["required", "auto"])
            # 2nd call with thinking=True skips required completely!
            self.assertEqual(chat._invoke_forced(_FakeBound(core_on), []), "ok")
            self.assertEqual(calls, ["required", "auto", "auto"])
            # Separate cache entry for thinking=False still checks once.
            self.assertEqual(chat._invoke_forced(_FakeBound(core_off), []), "ok")
            self.assertEqual(calls, ["required", "auto", "auto", "required", "auto"])
            # reset_llm clears cache.
            llm.reset_llm()
            self.assertEqual(chat._invoke_forced(_FakeBound(core_on), []), "ok")
            self.assertEqual(calls[-2:], ["required", "auto"])


if __name__ == "__main__":
    unittest.main()
