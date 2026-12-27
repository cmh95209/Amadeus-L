# -*- coding: utf-8 -*-
"""Stored exchange coverage and the bridge's same-chat exclusion."""
import asyncio
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cloud_retry
import cm_bridge
import context_window as window
import memory as store
import summary_policy
import voice_gate
import reply_jobs


class RollingSummaryTests(unittest.TestCase):
    def setUp(self):
        summary_policy.clear_pause()
        self.addCleanup(summary_policy.clear_pause)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db = str(Path(temporary.name) / "history.sqlite")
        self.stack = [
            patch.object(store, "PATH_TO_MEMORY", self.db),
            patch.object(store, "_summary_merger", None),
            patch.object(voice_gate, "wait_quiet"),
            # A 429 from an earlier test must not hold back the summary worker.
            patch.object(cloud_retry, "last_busy_at", 0.0),
        ]
        for fixture in self.stack:
            fixture.start()
            self.addCleanup(fixture.stop)
        self.release = threading.Event()
        self.addCleanup(self._stop_worker)

    def _stop_worker(self):
        with store._roll_lock:
            keys = set(store._roll_queue) | set(store._roll_latest)
            if store._roll_running is not None:
                keys.add(store._roll_running[0])
            for key in keys:
                if key[0] == self.db:
                    store._cancel_roll(key)
        self.release.set()
        self._join_worker()

    def _join_worker(self):
        worker = store._roll_worker
        if worker is not None:
            worker.join(15)  # generous: the full suite runs on 4 busy cores
            self.assertFalse(worker.is_alive())

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            yield conn

    def _append(self, role, text, **kwargs):
        return store.append_message(role, text, conversation_id=1, **kwargs)

    def _exchange(self, text, reply):
        return self._append("user", text), self._append("assistant", reply)

    def _plan(self, ceiling, *, current=None, excluded=None):
        draft = store.build_prompt_messages(conversation_id=1, answering_id=current,
                                            exclude_ids=excluded)
        messages = [{"role": "system", "content": "Identity", "_window_owner": draft}, *draft]
        return window.plan_history(messages, draft, ceiling)

    def _wait_for_cutoff(self, cutoff):
        deadline = time.monotonic() + 3
        state = store._rolling_summary_state(1)
        while state[1] != cutoff and time.monotonic() < deadline:
            time.sleep(0.01)
            state = store._rolling_summary_state(1)
        self.assertEqual(state[1], cutoff)
        return state[0]

    def test_budget_growth_keeps_birthday_in_the_same_summary_without_more_calls(self):
        calls = []

        def merge(seed, chunk, cap):
            calls.append(chunk)
            if "October 14" in seed + chunk:
                return "Earlier detail. Birthday October 14."
            return "Earlier detail."

        store.set_summary_merger(merge)
        self._exchange("older fact " + "x" * 3200, "Older answer.")
        birthday = self._exchange("My birthday is October 14.", "I will remember.")
        recent = self._exchange("newer note " + "z" * 2500, "Newer answer.")
        current = self._append("user", "What did I tell you?")
        low = self._plan(1520, current=current)
        self.assertEqual(low.verbatim_message_ids, (*recent, current))
        self.assertIn("October 14", self._wait_for_cutoff(birthday[-1]))
        small = self._plan(1520, current=current)
        self.assertEqual(small.verbatim_message_ids, (*recent, current))
        self.assertIn("October 14", small.messages[0]["content"])

        count = len(calls)
        with patch.object(store, "_enqueue_roll") as enqueue:
            grown = self._plan(2300, current=current)
            self.assertEqual(grown.verbatim_message_ids, (*recent, current))
            self.assertEqual(grown.messages[0], small.messages[0])
            reply = self._append("assistant", "I remember.")
            next_user = self._append("user", "Thanks.")
            next_plan = self._plan(2300, current=next_user)
            self.assertEqual(next_plan.verbatim_message_ids, (*recent, current, reply, next_user))
            self.assertEqual(next_plan.messages[0], small.messages[0])
            self.assertEqual(sum("October 14" in m["content"] for m in next_plan.messages), 1)
            self.assertIn("Earlier detail.", next_plan.messages[0]["content"])
            enqueue.assert_not_called()
        self.assertEqual(len(calls), count)
        self.assertEqual(store._rolling_summary_state(1), ("Earlier detail. Birthday October 14.", birthday[-1]))

    def test_migration_creates_only_the_single_summary_and_checkpoint(self):
        self._exchange("Fact.", "Answer.")
        with self._db() as conn:
            fields = {column[1] for column in conn.execute("PRAGMA table_info(conversations)")
                      if "summary" in column[1]}
            tables = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'summary%'")
            self.assertEqual(fields, {"rolling_summary", "summary_covers", "summary_budget", "summary_needs_cleaning"})
            self.assertEqual(tables.fetchall(), [("summary_progress",)])

    def test_real_ordered_prompt_schedules_every_dropped_exchange(self):
        with patch.object(store, "load_api_key", return_value=""), \
             patch.object(store, "load_llm_model", return_value="fake"):
            import chat

        exchanges = [self._exchange(f"Fact {n}. " + "x" * 2100, "Answer.") for n in range(3)]
        current = self._append("user", "What did I tell you?")
        draft = store.build_prompt_messages(conversation_id=1, answering_id=current)
        catch_up = {"role": "system", "content": "Catch-up " + "x" * 850}
        closeness = {"role": "system", "content": "Closeness " + "x" * 650}
        memory_slot = {"_window_memory": Mock(return_value=None)}
        schema = {"description": "x" * 700}
        with patch.object(chat.store, "load_default_personality_messages", return_value=[
                {"role": "system", "content": "Identity."}]), \
             patch.object(chat.ja_voice, "build_voice_rules", return_value={"role": "system", "content": "Voice."}), \
             patch.object(chat.ja_voice, "build_closeness_context", return_value=closeness), \
             patch.object(chat.stats, "load_stat", return_value=10), \
             patch.object(chat.stats, "record_trust_peak", return_value=10), \
             patch.object(chat.feelings, "feelings_line", return_value=""), \
             patch.object(chat.concerns, "prompt_line", return_value=""), \
             patch.object(chat.cross_tab, "catch_up_block", return_value=catch_up), \
             patch.object(chat, "_append_only_server", return_value=False), \
             patch.object(store, "_enqueue_roll") as enqueue:
            messages = chat._ordered_prompt(chat._PLAIN_RULES_JA, chat.NO_WEB_BLOCK, [memory_slot],
                                            draft, right_now=True, conversation_id=1)
            overhead = (window.REQUEST_FRAMING + window.MESSAGE_FRAMING + window.count_text(json.dumps(schema))
                        + sum(window.message_cost(m) for m in messages if "_window_exchange" not in m))
            history = window.plan_history(messages, draft, overhead + 3050, schema=schema, builtin=True)
        self.assertIn(chat.NO_WEB_BLOCK["content"], history.messages[0]["content"])
        self.assertIn(catch_up["content"], history.messages[0]["content"])
        self.assertIn(closeness["content"], history.messages[-1]["content"])
        memory_slot["_window_memory"].assert_called_once()
        dropped = {assistant for _, assistant in exchanges if assistant not in history.verbatim_message_ids}
        self.assertTrue(dropped)
        self.assertTrue(set(history.verbatim_message_ids) - {current})
        enqueue.assert_called_once()
        scheduled = {mid for mid, _ in enqueue.call_args.args[1].exchanges}
        self.assertEqual(dropped, scheduled)

    def test_ja_cap_uses_plan_encoding_and_whole_sentences(self):
        class CharacterEncoding:
            def encode_ordinary(self, text):
                return list(text)

        encoding = CharacterEncoding()
        sentence = "大切な出来事を覚えている。"
        text = sentence * 10
        self.assertEqual(store._clip_summary(text, len(text), encoding=encoding), text)
        self.assertEqual(store._clip_summary(text, len(text) - 2, encoding=encoding), sentence * 9)

        _, cutoff = self._exchange("大切な話。", "覚えている。")
        merger = Mock(return_value=text)
        merger._amadeus_live_merger = False
        store.set_summary_merger(merger)
        snapshot = store.build_prompt_messages(conversation_id=1, proactive=True).summary
        cap = len(store._SUMMARY_HEADER) + 2 + len(text)
        snapshot._schedule(cutoff, cap, encoding, 1200)
        self._join_worker()
        self.assertEqual(merger.call_args.args[2], len(text))
        self.assertEqual(store._rolling_summary_state(1), (text, cutoff))

    def test_chunk_iterator_refreshes_the_tokenizer_between_pieces(self):
        leases = []

        class Encoding:
            expired = False

            def encode_ordinary(self, text):
                if self.expired:
                    raise AssertionError("Used the previous piece's expired tokenizer")
                return list(text)

        def fresh(_):
            lease = Encoding()
            leases.append(lease)
            return lease

        chunks = []
        with patch.object(window, "fresh_encoding", side_effect=fresh):
            for _, _, piece in summary_policy.iter_pieces([(1, "あ" * 230), (2, "い" * 80)], 100):
                chunks.append(piece)
                leases[-1].expired = True
        self.assertEqual([len(piece) for piece in chunks], [100, 100, 30, 80])
        self.assertEqual("".join(chunks), "あ" * 230 + "い" * 80)

    def test_one_turn_picture_and_long_message_leave_the_steady_target_unchanged(self):
        _, covered = self._exchange("first " + "a" * 4800, "First answer.")
        second = self._exchange("second " + "b" * 4200, "Second answer.")
        current = self._append("user", "Question.")
        draft = store.build_prompt_messages(conversation_id=1, answering_id=current)
        fixed = {"role": "system", "content": "Identity", "_window_owner": draft}
        picture = {"type": "image_url", "image_url": {"url": "fake"}}
        with_picture = {**draft[-1], "content": [{"type": "text", "text": "Question."}, picture],
                        "_window_turn_picture_parts": [picture]}
        long_text = "long " * 370
        with_long_text = {**draft[-1], "content": long_text, "_window_steady_content": long_text}
        with patch.object(store, "_enqueue_roll") as enqueue:
            window.plan_history([fixed, *draft], draft, 3500)
            first = enqueue.call_args.args[1]
            for message in (with_picture, with_long_text):
                enqueue.reset_mock()
                pressured = window.plan_history([fixed, *draft[:-1], message], draft, 3500)
                # A pending summary uses no wire space. The extra text still fits
                # beside the second exchange, while the picture displaces it.
                expected = (current,) if message is with_picture else (*second, current)
                self.assertEqual(pressured.verbatim_message_ids, expected)
                self.assertLessEqual(window.REQUEST_FRAMING + sum(
                    window.message_cost(m) for m in pressured.messages), 3500)
                displaced = enqueue.call_args.args[1]
                self.assertEqual((first.cutoff, first.cap), (displaced.cutoff, displaced.cap))
        with patch.dict(store._roll_latest, {draft.summary.key: first}), \
             patch.object(store, "_enqueue_roll") as enqueue:
            window.plan_history([fixed, *draft], draft, 3503)
            enqueue.assert_not_called()

        store.set_summary_merger(lambda seed, chunk, cap: "First detail.")
        self._plan(3500, current=current)
        self._join_worker()
        self.assertEqual(store._rolling_summary_state(1), ("First detail.", covered))
        draft = store.build_prompt_messages(conversation_id=1, answering_id=current)
        fixed = {**fixed, "_window_owner": draft}
        with patch.object(store, "_enqueue_roll") as enqueue:
            for message in (with_picture, with_long_text):
                pressured = window.plan_history([fixed, *draft[:-1], message], draft, 3500)
                self.assertIn("First detail.", pressured.messages[0]["content"])
            short_plan = self._plan(3500, current=current)
            self.assertEqual(short_plan.verbatim_message_ids, (*second, current))
            self.assertIn("First detail.", short_plan.messages[0]["content"])
            enqueue.assert_not_called()
        self.assertEqual(store._rolling_summary_state(1), ("First detail.", covered))

        # A still-pinned picture stays in subsequent prompts. Its omissions
        # must be scheduled to avoid a permanent gap.
        persistent = {k: v for k, v in with_picture.items() if k != "_window_turn_picture_parts"}
        with patch.object(store, "_enqueue_roll") as enqueue:
            window.plan_history([fixed, *draft[:-1], persistent], draft, 3500)
            self.assertEqual(enqueue.call_args.args[1].cutoff, second[-1])

    def test_extending_the_target_keeps_the_fold_already_in_flight(self):
        coverages = [self._exchange(f"Piece {n}. " + "x" * 160, "Yes.")[1] for n in range(3)]
        started = threading.Event()
        calls = []

        def fold(seed, chunk, cap):
            calls.append(chunk)
            if len(calls) == 1:
                started.set()
                self.release.wait(2)
            return seed + f" Folded {len(calls)}."

        store.set_summary_merger(fold)
        with patch.object(summary_policy, "INPUT_CHUNK_TOKENS", 120), \
             patch.object(summary_policy, "current_provider_key", return_value=("chatgpt", "fake")):
            self._schedule_through(coverages[1])
            self.assertTrue(started.wait(2))
            self._schedule_through(coverages[2])
            self.release.set()
            self._join_worker()
        self.assertEqual([int(chunk.split("Piece ")[1][0]) for chunk in calls], [0, 1, 2])
        self.assertEqual(self._wait_for_cutoff(coverages[-1]), "Folded 1. Folded 2. Folded 3.")

    def test_local_provider_identity_uses_active_connection(self):
        import builtin_llm
        import chatgpt_llm
        import llm

        with patch.object(builtin_llm, "active", return_value=True), \
             patch.object(chatgpt_llm, "active", return_value=False), \
             patch.object(builtin_llm, "server_url", return_value="http://127.0.0.1:1234/v1"), \
             patch.object(builtin_llm, "model_name", return_value="builtin-test"):
            self.assertTrue(summary_policy.is_local_provider())
            self.assertEqual(summary_policy.current_provider_key()[1], "builtin-test")
        with patch.object(builtin_llm, "active", return_value=False), \
             patch.object(chatgpt_llm, "active", return_value=True), \
             patch.object(chatgpt_llm, "selected_model", return_value="account-test"):
            self.assertFalse(summary_policy.is_local_provider())
            self.assertEqual(summary_policy.current_provider_key(), ("chatgpt", "account-test"))
        with patch.object(builtin_llm, "active", return_value=False), \
             patch.object(chatgpt_llm, "active", return_value=False), \
             patch.object(llm, "_configured_server_url", return_value="http://192.168.1.9/v1"), \
             patch.object(store, "load_llm_model", return_value="custom-test"):
            self.assertTrue(summary_policy.is_local_provider())

    def test_touch_delete_keeps_covered_summary(self):
        touch, _ = store.append_touch_reaction(1, "head", "Touch event.", "Reaction.", "反応。")
        _, covered = self._exchange("Real story.", "Real answer.")
        with self._db() as conn:
            conn.execute("UPDATE conversations SET rolling_summary = ?, summary_covers = ?",
                         ("Story.", covered))
        store.delete_message(touch)
        self.assertEqual(store._rolling_summary_state(1), ("Story.", covered))

    def test_policy_change_marks_cleaning_without_wiping_summary(self):
        import action_lines
        import cross_tab

        _, covered = self._exchange("Real story.", "Real answer.")
        with self._db() as conn:
            conn.execute("UPDATE conversations SET rolling_summary = ?, summary_covers = ?",
                         ("Story and incidental touch.", covered))
        calls = []

        def cleaner(seed, chunk, cap, *, clean):
            calls.append((seed, chunk, clean))
            return "Story."

        store.set_summary_merger(cleaner)
        with patch.object(action_lines, "ACTION_RULE", "any_span"), \
             patch.object(cross_tab, "store", store), \
             patch.object(cross_tab, "catch_up_on", return_value=True):
            self.assertEqual(store._rolling_summary_state(1), ("Story and incidental touch.", covered))
            self.assertIn("Story and incidental touch.", cross_tab.catch_up_block(2, budget=1000)["content"])
            with self._db() as conn:
                self.assertEqual(conn.execute("SELECT summary_needs_cleaning FROM conversations").fetchone(), (1,))
            store.resume_summaries()
            self._join_worker()
            self.assertEqual(store._rolling_summary_state(1), ("Story.", covered))
        self.assertEqual(calls, [("Story and incidental touch.", "", True)])

    def _schedule_through(self, mid, *, cap=900):
        snapshot = store.build_prompt_messages(conversation_id=1, proactive=True).summary
        snapshot._schedule(mid, cap, None, 1200)

    def _progress(self):
        with self._db() as conn:
            return conn.execute("SELECT covered_mid, pending_mid, offset, text FROM summary_progress").fetchone()

    def test_larger_window_cancels_obsolete_queue_and_deletes_its_checkpoint(self):
        _, covered = self._exchange("First fact.", "Reply.")
        _, target = self._exchange("Second fact.", "Reply.")
        current = self._append("user", "Now?")
        with self._db() as conn:
            conn.execute("UPDATE conversations SET rolling_summary = 'First fact.', summary_covers = ?",
                         (covered,))
            fingerprint = store._covered_db_fingerprint(conn, 1, covered)
            conn.execute("INSERT INTO summary_progress VALUES (1, ?, 800, 1200, ?, 0, 0, ?, 'First fact.', 0, 0)",
                         (target, covered, fingerprint))
        waiting = threading.Event()

        def debounce(_):
            waiting.set()
            return 10.0

        merger = Mock(return_value="Obsolete output.")
        merger._amadeus_live_merger = True
        store.set_summary_merger(merger)
        with patch.object(summary_policy, "debounce_seconds", side_effect=debounce), \
             patch.object(summary_policy, "current_provider_key", return_value=("chatgpt", "fake")):
            self._schedule_through(target)
            self.assertTrue(waiting.wait(2))
            history = self._plan(8000, current=current)
            self._join_worker()
        self.assertEqual(history.verbatim_message_ids[-2:], (target, current))
        self.assertIn("First fact.", history.messages[0]["content"])
        self.assertIsNone(self._progress())
        merger.assert_not_called()

    def test_larger_window_stops_an_obsolete_fold_already_in_flight(self):
        _, target = self._exchange("First fact.", "Reply.")
        current = self._append("user", "Now?")
        started, cancelled = threading.Event(), threading.Event()

        def interrupt():
            cancelled.set()
            self.release.set()

        def fold(seed, chunk, cap):
            cancellation = reply_jobs.background_cancellation()
            with cancellation.watch(interrupt):
                started.set()
                self.release.wait()
                cancellation.check()
            return "Obsolete output."

        store.set_summary_merger(fold)
        with patch.object(summary_policy, "current_provider_key", return_value=("chatgpt", "fake")):
            self._schedule_through(target)
            self.assertTrue(started.wait(2))
            self.assertIsNotNone(self._progress())
            history = self._plan(8000, current=current)
            self._join_worker()
        self.assertTrue(cancelled.is_set())
        self.assertEqual(history.verbatim_message_ids[-2:], (target, current))
        self.assertIsNone(self._progress())
        self.assertEqual(store._rolling_summary_state(1), ("", 0))

    def test_larger_window_discards_a_checkpoint_with_no_queued_worker(self):
        _, target = self._exchange("Fact.", "Reply.")
        current = self._append("user", "Now?")
        with self._db() as conn:
            conn.execute("INSERT INTO summary_progress VALUES (1, ?, 800, 1200, 0, 0, 0, '', '', 0, 1)",
                         (target,))
        with patch.object(store, "_enqueue_roll") as enqueue:
            self._plan(8000, current=current)
            store.resume_summaries()
            enqueue.assert_not_called()
        self.assertIsNone(self._progress())

    def test_smaller_required_target_keeps_only_reusable_checkpoint_progress(self):
        _, first = self._exchange("First fact.", "Reply.")
        _, required = self._exchange("Second fact.", "Reply.")
        _, old_target = self._exchange("Third fact.", "Reply.")
        with self._db() as conn:
            fingerprint = store._covered_db_fingerprint(conn, 1, first)
            conn.execute("INSERT INTO summary_progress VALUES (1, ?, 800, 1200, ?, 0, 0, ?, 'First fact.', 1, 1)",
                         (old_target, first, fingerprint))
        with patch.object(store, "_enqueue_roll") as enqueue:
            self._schedule_through(required)
            self.assertEqual(enqueue.call_args.args[1].cutoff, required)
        with self._db() as conn:
            self.assertEqual(conn.execute("SELECT target, covered_mid, text FROM summary_progress").fetchone(),
                             (required, first, "First fact."))
            conn.execute("UPDATE summary_progress SET target = ?, pending_mid = ?, offset = 1",
                         (old_target, old_target))
        with patch.object(store, "_enqueue_roll") as enqueue:
            self._schedule_through(required)
            self.assertEqual(enqueue.call_args.args[1].cutoff, required)
        self.assertIsNone(self._progress())

    def test_worker_recovers_after_provider_lookup_failure(self):
        _, cutoff = self._exchange("Fact.", "Answer.")
        merger = Mock(return_value="Story.")
        merger._amadeus_live_merger = False
        store.set_summary_merger(merger)
        with patch.object(summary_policy, "current_provider_key", side_effect=OSError):
            self._schedule_through(cutoff)
            self._join_worker()
        self.assertIsNone(store._roll_worker)
        merger.assert_not_called()
        with patch.object(summary_policy, "current_provider_key", return_value=("chatgpt", "fake")):
            self._schedule_through(cutoff)
            self._join_worker()
        self.assertEqual(self._wait_for_cutoff(cutoff), "Story.")

    def test_worker_finally_releases_failed_thread_and_enqueue_replaces_dead_thread(self):
        _, cutoff = self._exchange("Fact.", "Answer.")
        with patch.object(store, "_drain_roll_queue", side_effect=OSError):
            with store._roll_lock:
                store._start_roll_worker()
                failed = store._roll_worker
            failed.join(3)
            self.assertFalse(failed.is_alive())
            self.assertIsNone(store._roll_worker)
        with patch.object(store, "_roll_worker", failed):
            self._schedule_through(cutoff)
            self._join_worker()
        self.assertEqual(self._wait_for_cutoff(cutoff), "user: Fact.\nAmadeus: Answer.")

    def test_worker_discards_a_queue_entry_for_an_old_database_path(self):
        _, cutoff = self._exchange("Fact.", "Answer.")
        with patch.object(store, "_enqueue_roll") as enqueue:
            self._schedule_through(cutoff)
            key, job = enqueue.call_args.args
        old_key = (str(Path(self.db).with_name("old.sqlite")), *key[1:])
        with patch.object(store.sqlite3, "connect", side_effect=AssertionError("Opened a stale database")) as connect:
            with store._roll_lock:
                store._enqueue_roll(old_key, job)
            self._join_worker()
            connect.assert_not_called()
        self.assertNotIn(old_key, store._roll_queue)
        self.assertNotIn(old_key, store._roll_latest)

    def test_worker_connections_use_the_module_busy_timeout(self):
        _, cutoff = self._exchange("Fact.", "Answer.")
        with patch.object(store.sqlite3, "connect", wraps=sqlite3.connect) as connect:
            self._schedule_through(cutoff)
            self._join_worker()
        self.assertGreaterEqual(connect.call_count, 3)
        self.assertTrue(all(call.kwargs.get("timeout") == store.DB_BUSY_TIMEOUT_S
                            for call in connect.call_args_list))

    def test_cloud_stops_on_failure_and_restart_resumes_inside_exchange(self):
        _, cutoff = self._exchange("Oldest detail. " + "a" * 8200 + " Closing detail.", "Answer.")
        calls = []

        def stop_on_second(seed, chunk, cap):
            calls.append(chunk)
            if len(calls) == 2:
                raise TimeoutError()
            return "Saved oldest detail."

        def resume(seed, chunk, cap, **options):
            calls.append(chunk)
            self.assertIn("Saved oldest detail.", seed)
            return "Saved oldest detail. Saved closing detail."

        # Constrain the actual helper to force a multi-burst restart.
        stop_on_second.piece_budget = resume.piece_budget = lambda seed, cap: (700, None)
        stop_on_second._amadeus_live_merger = True
        resume._amadeus_live_merger = True
        cloud = ("https://cloud.example/v1", "fake")
        with patch.object(summary_policy, "current_provider_key", return_value=cloud), \
             patch.object(summary_policy, "IDLE_DEBOUNCE_CLOUD_S", 0.01):
            store.set_summary_merger(stop_on_second)
            self._schedule_through(cutoff)
            self._join_worker()
            self.assertEqual(len(calls), 2)
            covered, pending, offset, _ = self._progress()
            self.assertEqual((covered, pending), (0, cutoff))
            self.assertGreater(offset, 0)
            self.assertEqual(store._rolling_summary_state(1), ("", 0))
            summary_policy.clear_pause()
            store.set_summary_merger(resume)
            store.resume_summaries()
            self._join_worker()
        self.assertEqual(calls[1], calls[2])
        self.assertGreater(len(calls) - 2, summary_policy.LOCAL_MAX_CHUNKS_PER_BURST)
        self.assertEqual(sum("Oldest detail." in chunk for chunk in calls), 1)
        self.assertEqual(self._wait_for_cutoff(cutoff), "Saved oldest detail. Saved closing detail.")
        self.assertIsNone(self._progress())

    def test_saved_progress_shrinks_without_replaying_completed_exchange(self):
        _, first = self._exchange("First detail. " + "x" * 160, "Yes.")
        _, last = self._exchange("Last detail. " + "y" * 160, "Yes.")
        calls = []

        def before(seed, chunk, cap):
            if seed:
                raise TimeoutError()
            return "First detail. " * 40

        def after(seed, chunk, cap, *, shrink=False):
            calls.append((shrink, chunk))
            return "First detail." if shrink else "First detail. Last detail."

        with patch.object(summary_policy, "INPUT_CHUNK_TOKENS", 120):
            store.set_summary_merger(before)
            self._schedule_through(last)
            self._join_worker()
            self.assertEqual(self._progress()[0], first)
            summary_policy.clear_pause()
            store.set_summary_merger(after)
            self._schedule_through(last, cap=130)
            self._join_worker()
        self.assertEqual([shrink for shrink, _ in calls], [True, False])
        self.assertNotIn("First detail.", calls[-1][1])
        self.assertEqual(self._wait_for_cutoff(last), "First detail. Last detail.")

    def test_fold_attempts_are_independent_by_conversation_and_bounded_across_wakes(self):
        self._exchange("Hello.", "Hi.")
        key = (self.db, 1)
        self.assertEqual(summary_policy.LOCAL_FOLD_CALLS, 6)
        self.assertEqual(summary_policy.CLOUD_FOLD_CALLS, 8)
        for remaining in range(5, -1, -1):
            self.assertEqual(store._claim_fold_call(key, True), remaining)
        with self.assertRaises(store._FoldPaused):
            store._claim_fold_call(key, True)
        with patch.object(store, "save_active_conversation"):
            other = store.create_conversation("Another chat")
        self.assertEqual(store._claim_fold_call((self.db, other), False), 7)
        self._append("user", "Hello again.")
        self.assertEqual(store._claim_fold_call(key, True), 5)

    def test_paused_fold_survives_resume_until_user_writes(self):
        mids = [self._exchange(f"Part {n}. " + "x" * 160, "Yes.")[1] for n in range(4)]
        seen = []

        def fold(seed, chunk, cap):
            seen.append(chunk)
            return seed + " Saved."

        fold._amadeus_live_merger = True
        store.set_summary_merger(fold)
        with patch.object(summary_policy, "current_provider_key", return_value=("https://example.invalid", "fake")), \
             patch.object(summary_policy, "INPUT_CHUNK_TOKENS", 120), \
             patch.object(summary_policy, "CLOUD_FOLD_CALLS", 2), \
             patch.object(summary_policy, "IDLE_DEBOUNCE_CLOUD_S", 0.01):
            self._schedule_through(mids[-1])
            self._join_worker()
            self.assertEqual(len(seen), 2)
            self.assertEqual(self._progress()[0], mids[1])
            self._append("assistant", "A greeting.", is_greeting=True)
            store.resume_summaries()
            self._join_worker()
            self.assertEqual(len(seen), 2)
            self._append("user", "Another turn.")
            self._schedule_through(mids[-1])
            self._join_worker()
        self.assertEqual(len(seen), 4, [text[:26] for text in seen])
        for n, piece in enumerate(seen):
            self.assertIn(f"Part {n}.", piece)
        self.assertIsNone(self._progress())

    def test_zero_verbatim_room_still_uses_helper_capacity(self):
        mids = [self._exchange(f"Line {n}. " + "x" * 160, "Yes.")[1] for n in range(7)]
        seen = []

        def fold(seed, chunk, cap):
            seen.append(chunk)
            return "Saved."

        fold._amadeus_live_merger = True
        fold.piece_budget = lambda seed, cap: (2000, None)
        store.set_summary_merger(fold)
        with patch.object(summary_policy, "current_provider_key", return_value=("https://example.invalid", "fake")), \
             patch.object(summary_policy, "IDLE_DEBOUNCE_CLOUD_S", 0.01):
            snapshot = store.build_prompt_messages(conversation_id=1, proactive=True).summary
            snapshot._schedule(mids[-1], 900, None, 0)
            self._join_worker()
        self.assertEqual(len(seen), 1)
        self.assertIn("Line 6.", seen[0])

    def test_idle_timer_folds_every_piece_in_order_and_publishes_partials(self):
        coverages = [self._exchange(f"Piece {n}. " + "x" * 160, "Yes.")[1] for n in range(6)]
        seen = []

        def fold(seed, chunk, cap):
            seen.append((chunk, store._rolling_summary_state(1)[1]))
            return seed + f" Folded {len(seen)}."

        fold._amadeus_live_merger = True
        store.set_summary_merger(fold)
        builtin = ("builtin:http://127.0.0.1:1234/v1", "fake")
        with patch.object(summary_policy, "current_provider_key", return_value=builtin), \
             patch.object(summary_policy, "INPUT_CHUNK_TOKENS", 120), \
             patch.object(summary_policy, "PUBLISH_EVERY_PIECES", 3), \
             patch.object(summary_policy, "IDLE_DEBOUNCE_LOCAL_S", 0.01), \
             patch.object(voice_gate, "busy", return_value=False):
            self._schedule_through(coverages[-1])
            self._join_worker()
        self.assertEqual([int(chunk.split("Piece ")[1][0]) for chunk, _ in seen], list(range(6)))
        self.assertEqual([covered for _, covered in seen], [0] * 3 + [coverages[2]] * 3)
        self.assertIn("Folded 1.", self._wait_for_cutoff(coverages[-1]))

    def test_foreground_reply_closes_http_stream_and_only_retries_that_piece(self):
        import llm

        first = self._exchange("First piece. " + "x" * 160, "Yes.")[1]
        last = self._exchange("Last piece. " + "y" * 160, "Yes.")[1]
        opened, closed = threading.Event(), threading.Event()
        calls = []

        class FakeStream:
            async def __aenter__(self):
                opened.set()
                return self

            async def __aexit__(self, *_):
                closed.set()

            def __aiter__(self):
                return self

            async def __anext__(self):
                await asyncio.Future()

        class FakeHTTP:
            async def __aenter__(self):
                return SimpleNamespace(chat=SimpleNamespace(completions=self))

            async def create(self, **payload):
                if payload.get("stream") is not True:
                    raise AssertionError("Expected a cancellable streaming request")
                return FakeStream()

            async def __aexit__(self, *_):
                pass

        def fold(seed, chunk, cap):
            calls.append(chunk)
            if len(calls) == 2:
                client = SimpleNamespace(
                    _get_request_payload=lambda messages, **options: options,
                    openai_api_base="http://127.0.0.1:1234/v1", default_headers={},
                    openai_api_key=SimpleNamespace(get_secret_value=lambda: ""),
                    request_timeout=llm.REPLY_TIMEOUT, _amadeus_builtin=True,
                )
                return llm.invoke_local_summary(client, [], cap)
            return seed + " Saved piece."

        fold._amadeus_live_merger = True
        store.set_summary_merger(fold)
        with patch.object(llm, "AsyncOpenAI", return_value=FakeHTTP()), \
             patch.object(summary_policy, "current_provider_key", return_value=("builtin:fake", "fake")), \
             patch.object(summary_policy, "IDLE_DEBOUNCE_LOCAL_S", 0.01), \
             patch.object(summary_policy, "INPUT_CHUNK_TOKENS", 120), \
             patch.object(voice_gate, "busy", return_value=False):
            self._schedule_through(last)
            self.assertTrue(opened.wait(2))
            foreground = reply_jobs.claim(1)
            self.assertIsNotNone(foreground)
            try:
                self.assertTrue(closed.wait(2))
                self.assertEqual(self._progress()[0], first)
                self.assertEqual(len(calls), 2)
            finally:
                reply_jobs.finish(foreground)
            self._join_worker()
        self.assertEqual(calls[1], calls[2])
        self.assertEqual(self._wait_for_cutoff(last), "Saved piece. Saved piece.")

    def test_edit_and_delete_during_debounce_cannot_publish_old_text(self):
        for mutate in (lambda mid: store.update_message_content(mid, "Corrected."), store.delete_message):
            with self.subTest(mutation=mutate):
                user, cutoff = self._exchange("Old detail.", "Answer.")
                waiting = threading.Event()

                def debounce(local):
                    waiting.set()
                    return 10.0

                fold = Mock(return_value="Stale detail.")
                fold._amadeus_live_merger = True
                store.set_summary_merger(fold)
                with patch.object(summary_policy, "debounce_seconds", side_effect=debounce), \
                     patch.object(summary_policy, "current_provider_key",
                                  return_value=("https://cloud.example/v1", "fake")):
                    self._schedule_through(cutoff)
                    self.assertTrue(waiting.wait(2))
                    mutate(user)
                    self._join_worker()
                fold.assert_not_called()
                self.assertEqual(store._rolling_summary_state(1), ("", 0))
                self.assertIsNone(self._progress())

    def test_undo_and_tab_delete_clear_saved_checkpoint(self):
        for mutate in (lambda: store.undo_last_assistant(1), lambda: store.delete_conversation(1)):
            _, cover = self._exchange("Fact.", "Answer.")
            with self._db() as conn:
                conn.execute("INSERT OR IGNORE INTO conversations (id, title) VALUES (2, 'Other')")
                conn.execute("INSERT INTO summary_progress VALUES (1, ?, 800, 1200, ?, 0, 0, '', 'Fact.', 1, 1)",
                             (cover, cover))
            with patch.object(store, "load_active_conversation_raw", return_value="2"):
                self.assertTrue(mutate())
            self.assertIsNone(self._progress())

    def test_edit_and_undo_newer_than_target_keep_and_resume_a_checkpoint(self):
        _, covered = self._exchange("First fact.", "First answer.")
        _, target = self._exchange("Second fact.", "Second answer.")
        newer, _ = self._exchange("Newer fact.", "Newer answer.")
        with self._db() as conn:
            fingerprint = store._covered_db_fingerprint(conn, 1, covered)
            conn.execute("INSERT INTO summary_progress VALUES (1, ?, 800, 1200, ?, 0, 0, ?, 'First fact.', 1, 1)",
                         (target, covered, fingerprint))
            revision = conn.execute("SELECT history_revision FROM conversations").fetchone()[0]
        before = self._progress()
        self.assertTrue(store.update_message_content(newer, "Edited newer fact."))
        self.assertEqual(self._progress(), before)
        self.assertTrue(store.undo_last_assistant(1))
        self.assertEqual(self._progress(), before)
        with self._db() as conn:
            self.assertGreaterEqual(conn.execute("SELECT history_revision FROM conversations").fetchone()[0],
                                    revision + 2)
        merger = Mock(return_value="First fact. Second fact.")
        merger._amadeus_live_merger = False
        store.set_summary_merger(merger)
        self._schedule_through(target)
        self._join_worker()
        merger.assert_called_once()
        seed, chunk, _ = merger.call_args.args
        self.assertEqual(seed, "First fact.")
        self.assertNotIn("First fact.", chunk)
        self.assertIn("Second fact.", chunk)
        self.assertEqual(self._wait_for_cutoff(target), "First fact. Second fact.")

    def test_local_startup_resumes_after_transient_model_load_failure(self):
        _, covered = self._exchange("First fact.", "Answer.")
        _, target = self._exchange("Second fact.", "Answer.")
        with self._db() as conn:
            fingerprint = store._covered_db_fingerprint(conn, 1, covered)
            conn.execute("INSERT INTO summary_progress VALUES (1, ?, 800, 1200, ?, 0, 0, ?, 'First fact.', 1, 1)",
                         (target, covered, fingerprint))
        fold = Mock(side_effect=(ConnectionError("Starting"), "First fact. Second fact."))
        fold._amadeus_live_merger = True
        store.set_summary_merger(fold)
        with patch.object(summary_policy, "current_provider_key", return_value=("builtin:fake", "fake")), \
             patch.object(summary_policy, "IDLE_DEBOUNCE_LOCAL_S", 0.01), \
             patch.object(summary_policy, "TRANSIENT_BACKOFF_BASE_S", 0.01), \
             patch.object(voice_gate, "busy", return_value=False), \
             patch.object(cm_bridge, "learning_requested", return_value=False):
            store.resume_summaries()
            self._join_worker()
        self.assertEqual(fold.call_count, 2)
        self.assertEqual(fold.call_args_list[0], fold.call_args_list[1])
        self.assertEqual(self._wait_for_cutoff(target), "First fact. Second fact.")

    def test_quiet_check_includes_voice_and_memory_learning(self):
        with patch.object(reply_jobs, "foreground_busy", return_value=False), \
             patch.object(voice_gate, "busy", return_value=False) as voice, \
             patch.object(cm_bridge, "learning_requested", return_value=False) as learning:
            self.assertTrue(store._local_summary_quiet())
            voice.return_value = True
            self.assertFalse(store._local_summary_quiet())
            voice.return_value = False
            learning.return_value = True
            self.assertFalse(store._local_summary_quiet())

    def test_vertex_summary_budget_includes_reasoning_and_keeps_plain_text(self):
        with patch.object(store, "load_api_key", return_value=""), \
             patch.object(store, "load_llm_model", return_value="fake"):
            import chat
        import llm

        reply = SimpleNamespace(content="Story.")
        bound = SimpleNamespace(invoke=Mock(return_value=reply))
        vertex = SimpleNamespace(
            openai_api_base="https://aiplatform.googleapis.com/v1/openapi",
            extra_body={"reasoning_effort": "low"}, bind=Mock(return_value=bound),
        )
        with patch.object(chat, "get_llm", return_value=vertex) as make_client, \
             patch.object(chat, "_reasoning_level", side_effect=AssertionError("Used reply reasoning")), \
             patch.object(chat.chatgpt_llm, "background_allowed", return_value=True), \
             patch.object(chat.store, "pronoun_sentence", return_value=""), \
             patch.object(llm, "context_limits", return_value=window.ModelLimits(16000)), \
             patch.object(window, "encoding_for", return_value=None):
            self.assertEqual(chat._merge_summary_llm("Seed.", "New fact.", 100), "Story.")
        make_client.assert_called_once_with(chat.API_KEY, chat.LLM_Model)
        vertex.bind.assert_called_once_with(max_tokens=100 + llm.THINKING_BUDGETS["low"])
        self.assertEqual(bound.invoke.call_args.args[0][0]["role"], "user")

    def test_local_fold_shrink_and_cleanup_use_neutral_plain_text_prompts(self):
        with patch.object(store, "load_api_key", return_value=""), \
             patch.object(store, "load_llm_model", return_value="fake"):
            import chat
        import llm

        local = SimpleNamespace(openai_api_base="http://127.0.0.1:1234/v1")
        with patch.object(chat, "get_llm", return_value=local), \
             patch.object(chat, "_identity_prompt_blocks", side_effect=AssertionError("Used typed-reply identity")), \
             patch.object(chat.chatgpt_llm, "background_allowed", return_value=True), \
             patch.object(chat.store, "pronoun_sentence", return_value=""), \
             patch.object(llm, "context_limits", return_value=window.ModelLimits(16000)), \
             patch.object(window, "encoding_for", return_value=None), \
             patch.object(llm, "invoke_local_summary", return_value=("Story. An unfinished", "length")) as send:
            self.assertEqual(chat._merge_summary_llm("Seed.", "New fact.", 100), "Story.")
            self.assertEqual(chat._merge_summary_llm("Seed.", "", 100, shrink=True), "Story.")
            self.assertEqual(chat._merge_summary_llm("Seed.", "", 100, clean=True), "Story.")
        self.assertEqual(send.call_count, 3)
        for call in send.call_args_list:
            _, messages, allowance = call.args
            self.assertEqual([message["role"] for message in messages], ["user"])
            self.assertIn("plain prose", messages[0]["content"])
            self.assertEqual(allowance, 100)

    def test_local_summary_strips_qwen_and_gemma_thought_bodies(self):
        import llm

        client = SimpleNamespace(_get_request_payload=lambda messages, **options: options,
                                 openai_api_base="http://127.0.0.1:1234/v1", _amadeus_builtin=True)
        bodies = ("<think>Private Qwen thought.\nTry again.</think>",
                  "<|channel>thought\nPrivate Gemma thought.<channel|>")
        for body in bodies:
            with self.subTest(body=body), patch.object(
                llm, "_stream_local_summary", AsyncMock(return_value=(body + "\nStory.", "stop")),
            ):
                self.assertEqual(llm.invoke_local_summary(client, [], 100), ("Story.", "stop"))

    def test_aside_ids_versions_greeting_and_mandatory_current_message(self):
        welcome = self._append("assistant", "Welcome!", is_greeting=True)
        user = self._append("user", "Please check.")
        aside = self._append("assistant", "Hold on.", japanese="待って。", aside=True)
        hidden = self._append("assistant", "Wrong", japanese="間違い。")
        store.set_message_active(hidden, False)
        shown = self._append("assistant", "Here it is.", japanese="これよ。")
        current = self._append("user", "Thanks.")
        history = self._plan(4000, current=current)
        self.assertEqual(history.conversation_id, 1)
        self.assertEqual(history.verbatim_message_ids, (welcome, user, aside, shown, current))
        self.assertEqual(history.messages[-2]["content"], "待って。これよ。")
        self.assertTrue(all(set(m) == {"role", "content"} for m in history.messages))

    def test_newer_cutoff_and_edits_invalidate_running_rebuild(self):
        first = self._exchange("Birthday September " + "old " * 1000, "First answer.")
        second = self._exchange("Second fact " + "next " * 510, "Second answer.")
        current = self._append("user", "Question.")
        started = threading.Event()
        inputs = []

        def merge(seed, chunk, cap):
            inputs.append(chunk)
            if len(inputs) == 1:
                started.set()
                self.release.wait(2)
            return "latest valid summary"

        store.set_summary_merger(merge)
        initial = self._plan(1250, current=current)
        self.assertEqual(initial.verbatim_message_ids, (current,))
        self.assertTrue(started.wait(2))
        store.update_message_content(first[0], "Corrected detail " + "new " * 1000)
        newer = self._plan(1900, current=current)
        self.assertEqual(newer.verbatim_message_ids, (*second, current))
        self.release.set()
        self.assertEqual(self._wait_for_cutoff(first[-1]), "latest valid summary")
        self.assertTrue(any("Corrected detail" in chunk for chunk in inputs))
        self.assertTrue(all(window._estimate_text(chunk) <= summary_policy.INPUT_CHUNK_TOKENS
                            for chunk in inputs))
        store.delete_message(first[-1])
        self.assertEqual(store._rolling_summary_state(1), ("", 0))

    def test_schema_migration_keeps_legacy_summary(self):
        with self._db() as conn:
            conn.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY, title TEXT, "
                         "created_at TEXT, updated_at TEXT, rolling_summary TEXT, summary_covers INTEGER)")
            conn.execute("INSERT INTO conversations VALUES (1, 'Chat', '', '', 'old summary', 99)")
        self.assertEqual(store._rolling_summary_state(1), ("old summary", 99))


class BridgeExclusionTests(unittest.TestCase):
    """Tier 2 on the bridge side: the label says 'other conversations' and
    the /context query always carries the active conversation id as
    exclude_chat_id (the sidecar drops memories learned from it)."""

    def test_label_names_the_scope_change(self):
        # Since the birthday-recall fix, same-tab memories return once their
        # turns are no longer in view, so the label names both scopes.
        self.assertIn("other conversations", cm_bridge._SECTION_LABEL)
        self.assertIn("earlier parts of this conversation no longer shown above",
                      cm_bridge._SECTION_LABEL)
        self.assertNotIn("NOT in this section", cm_bridge._SECTION_LABEL)

    def test_context_query_carries_exclude_chat_id(self):
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen["path"] = self.path
                body = json.dumps({"context_text": "RECALLED"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            with patch.object(cm_bridge, "CM_SIDECAR_URL",
                              f"http://127.0.0.1:{server.server_port}"):
                block = cm_bridge.fetch_memory_block(7)
        finally:
            server.shutdown()
            server.server_close()
        self.assertIsNotNone(block)
        self.assertIn("RECALLED", block["content"])
        self.assertIn("exclude_chat_id=7", seen.get("path", ""))
        self.assertIn("chat_id=7", seen.get("path", ""))


if __name__ == "__main__":
    unittest.main()
