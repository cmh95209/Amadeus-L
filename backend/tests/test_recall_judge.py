# -*- coding: utf-8 -*-
"""File recall checked by the decision model (backend/recall_judge.py).

A temp memory.db holds the chats and files; the embedder's checks are fixed
numbers; a fake /v1/systemone (urlopen) plays the decision model, so the
real client (decision_engine.py) validates, caches and logs. Covers: a pick
accepted at PICK_P and refused below it, "none", look again -> the real file,
word-rule matches verified or dropped, hints (HINT_P), follow-ups, one call
per turn, no message text in the logs - and, for every place that asks, that
no answer (judge off, not ready, a bad answer, a timeout) gives exactly
today's result. Also: other turns never wait for a slow one, the same turn
waits and shares the answer, the turn's time budget, and all word-rule
matches checked in one call.
"""
import ast
import contextlib
import io
import json
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import attachments  # noqa: E402
import cross_files  # noqa: E402
import decision_engine  # noqa: E402
import meaning  # noqa: E402
import memory as store  # noqa: E402
import recall_judge  # noqa: E402

NOW_S = datetime.now().strftime("%Y-%m-%d %H:%M")
TEXT = "SECRETWORDS do you still like mochi from that time"
URL = "http://127.0.0.1:9"


class _Resp:
    def __init__(self, data):
        self._data = data

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class JudgeBase(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self._dir.name, "memory.db")
        self.url = None             # None = the judge is not ready
        self.mode = "good"          # good | bad | timeout
        self.pick = {}              # choice probabilities by option key (the rest share what is left)
        self.pick_by_q = {}         # the same for one question id (else self.pick)
        self.before = None          # called with each request body before it is answered
        self.noul = {}              # noul answers by question id
        self.calls = []
        self.fit_of = lambda d: 0.7 if "cat" in d.lower() else 0.1   # embedder fit per description
        self.fit = 0.7              # meaning.fit (word-rule misfit)
        self.talk = "picture"       # meaning.shared_file_kind
        self.other = False          # meaning.other_media
        self.look = False           # meaning.asks_to_look_again
        patches = [
            patch.object(store, "PATH_TO_MEMORY", self.db),
            patch.object(store, "PATH_TO_ACTIVE_CONV", os.path.join(self._dir.name, "active.txt")),
            patch.object(store, "load_active_conversation", return_value=1),
            patch.object(store, "effective_context_budget", return_value=16000),
            patch.object(cross_files.cross_tab, "search_on", lambda: True),
            patch.object(attachments, "document_text", lambda row: ""),
            patch.object(meaning, "fits", lambda t, descs, **k: [self.fit_of(d) for d in descs]),
            patch.object(meaning, "fit", lambda t, d, **k: self.fit),
            patch.object(meaning, "shared_file_kind", lambda t: self.talk),
            patch.object(meaning, "other_media", lambda t: self.other),
            patch.object(meaning, "asks_to_look_again", lambda t: self.look),
            patch.object(decision_engine.decision_server, "url", lambda: self.url),
            patch.object(decision_engine.decision_server, "device", lambda: "card"),
            patch.object(decision_engine.decision_server, "state",
                         lambda: "ready" if self.url else "off"),
            patch.object(decision_engine.urllib.request, "urlopen", self._urlopen),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._dir.cleanup)
        self.reset()
        store.attachments_where("1 = 0", ())          # makes the tables
        # Chat 7 (another chat): the cat picture. Chat 1: the talk now.
        self.other_msg = store.append_message("user", "here", conversation_id=7)
        self.cat = self.add_file(7, self.other_msg, caption="A cat sleeping on a sofa.", name="mochi.png")
        store.append_message("user", "[Picture 1] hi there", conversation_id=1)
        store.append_message("assistant", "hello", conversation_id=1)

    def reset(self):
        recall_judge.reset()
        decision_engine.clear_cache()
        attachments._picks.clear()
        attachments._recalled_last.clear()
        cross_files._hinted.clear()

    def judge_on(self, **answers):
        self.url = URL
        self.pick = answers.get("pick", {})
        self.noul = answers.get("noul", {})

    def add_file(self, conv, message_id, kind="picture", chat_no=1, caption="", name="", tokens=0,
                 on_desk=0):
        conn = sqlite3.connect(self.db)
        try:
            cur = conn.execute(
                "INSERT INTO attachments (conversation_id, message_id, kind, name, caption, created_at, "
                "chat_no, tokens, on_desk) VALUES (?,?,?,?,?,?,?,?,?)",
                (conv, message_id, kind, name, caption, NOW_S, chat_no, tokens, on_desk))
            conn.commit()
            fid = cur.lastrowid
        finally:
            conn.close()
        return store.attachments_where("id = ?", (fid,))[0]

    def user(self, text=TEXT, conv=1):
        return store.append_message("user", text, conversation_id=conv)

    def _urlopen(self, req, timeout=None):
        body = json.loads(req.data)
        self.calls.append(body)
        if self.before:
            self.before(body)
        if self.mode == "timeout":
            raise socket.timeout("timed out")
        answers = {}
        for qid, q in body["questions"].items():
            if q["type"] == "choice":
                keys = list(q["criteria"])
                given = {k: v for k, v in self.pick_by_q.get(qid, self.pick).items() if k in keys}
                rest = [k for k in keys if k not in given]
                left = max(0.0, 1.0 - sum(given.values()))
                probs = {**given, **{k: left / len(rest) for k in rest}} if rest else given
                answers[qid] = {"type": "choice", "choice": max(probs, key=probs.get),
                                "probabilities": probs}
            else:
                answers[qid] = {"type": "noul", "noul": self.noul.get(qid, 0.0)}
        if self.mode == "bad":
            answers = {"pick": {"type": "choice"}}
        return _Resp(json.dumps({"answers": answers}).encode())

    def pick_other(self, text=TEXT, newest=None):
        newest = self.user(text) if newest is None else newest
        return cross_files.pick(text, 1, newest_id=newest)


class OffByDefaultTests(unittest.TestCase):
    def test_no_server_means_no_judge(self):
        """Existing tests run with no decision server: the judge is off."""
        self.assertFalse(decision_engine.available())
        self.assertIsNone(recall_judge.decide(1, 5, "anything"))


class SearchBudgetTests(JudgeBase):
    def test_long_turn_and_ambiguous_follow_up(self):
        for topic, request, follow in [
            ("black kitten", "show the photo", "Where was it?"),
            ("黒い子猫", "写真を見せて", "どこにいたの？"),
            ("黑色小猫", "给我看照片", "它在哪里？"),
        ]:
            with self.subTest(topic=topic):
                seen = []
                def scores(text, descs, **kwargs):
                    seen.append(text)
                    return [0.8 if topic in text else 0.1 for _ in descs]
                budget = recall_judge._Budget()
                before = ["x" * 800, "y" * 500 + topic]
                turn = dict(before=before, text=topic + "z" * 900 + request)
                with patch.object(meaning, "fits", scores), patch.object(meaning, "available", return_value=False):
                    short = recall_judge.shortlist(turn, 1, 999, datetime.now(), budget)
                    self.assertEqual(short[0][0]["id"], self.cat["id"])
                    self.assertEqual(len(seen), 1)
                    self.assertLessEqual(len(seen[0]), recall_judge.QUERY_CHARS)
                    self.assertTrue(seen[0].endswith(request))
                    turn["text"] = follow
                    short = recall_judge.shortlist(turn, 1, 999, datetime.now(), budget)
                    self.assertEqual(short[0][0]["id"], self.cat["id"])
                    self.assertEqual(seen[1], follow)
                    self.assertLessEqual(len(seen[2]), recall_judge.CONTEXT_CHARS)
                    self.assertTrue(seen[2].endswith(follow))

    def test_context_timeout_preserves_direct_candidate_and_judge_time(self):
        for device in ("card", "processor"):
            with patch.object(decision_engine.decision_server, "device", return_value=device):
                budget = recall_judge._Budget()
            def prime(texts, timeout, **kwargs):
                self.assertLessEqual(timeout, budget.left() - budget.reserve)
                if kwargs["stage"] == "context":
                    budget.spent += timeout
                    return False
                return True
            with patch.object(meaning, "prime_queries", prime):
                short = recall_judge.shortlist(dict(before=["earlier"], text="it"), 1,
                                               999, datetime.now(), budget)
            self.assertEqual(short[0][0]["id"], self.cat["id"])
            self.assertAlmostEqual(budget.left(), budget.reserve)

    def test_latest_failure_does_not_retry_or_veto(self):
        with patch.object(meaning, "prime_queries", return_value=False), patch.object(meaning, "fits") as fits:
            self.assertIsNone(recall_judge.shortlist(dict(before=[], text=TEXT), 1,
                                                     999, datetime.now(), recall_judge._Budget()))
            fits.assert_not_called()


class QueryCacheTests(unittest.TestCase):
    def test_sidecar_trace_only_reports_numbers_and_status(self):
        # Load just the endpoint. No engine, live service or sidecar data.
        source = Path(__file__).resolve().parents[2] / "memory_sidecar" / "cm_sidecar.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name == "embed_endpoint"]
        tree.body[0].decorator_list.clear()
        messages = []
        emb = SimpleNamespace(get_cached=lambda texts: None, wire_fingerprint="test")
        admission = SimpleNamespace(encode=lambda wait: contextlib.nullcontext(True))
        env = dict(time=time, EmbedIn=object, EMBED_MAX_TEXTS=2, EMBED_MAX_CHARS=2000,
                   EMBED_ADMISSION_MAX_SECONDS=2, _engine_state={"ready": True},
                   _emb=emb, _embed_admission=admission, log=messages.append,
                   _encode_wire=lambda texts: {"vectors": [[1]]})
        exec(compile(tree, str(source), "exec"), env)
        req = SimpleNamespace(texts=[TEXT], background=False, wait_seconds=1, recall_turn=7)
        endpoint = env["embed_endpoint"]
        self.assertTrue(endpoint(req)["ok"])
        admission.encode = lambda wait: contextlib.nullcontext(False)
        self.assertFalse(endpoint(req)["ok"])
        emb.get_cached = lambda texts: [[1]]
        self.assertTrue(endpoint(req)["ok"])
        for line, status in zip(messages, ["ok", "busy", "hit"], strict=True):
            self.assertIn("status=" + status, line)
            self.assertIn("queue_ms=", line)
            self.assertIn("process_ms=", line)
            self.assertNotIn("SECRETWORDS", line)
        req.recall_turn = None
        self.assertTrue(endpoint(req)["ok"])
        self.assertEqual(len(messages), 3)

    def test_exact_cache_and_private_timing(self):
        output = io.StringIO()
        with patch.object(meaning, "_recent_vecs", {}), patch.object(meaning, "_embed_fn", None), \
                patch.object(meaning, "available", return_value=True), \
                patch.object(meaning, "_http_embed", return_value=[[1]]) as http, \
                contextlib.redirect_stdout(output):
            for _ in range(2):
                self.assertTrue(meaning.prime_queries([TEXT], 0.2, turn=9))
            http.assert_called_once_with([TEXT], 0.2, recall_turn=9)
            self.assertIsNone(meaning.fits("evicted", ["x"], cached_only=True))
            self.assertEqual(http.call_count, 1)
        self.assertIn("hits=1", output.getvalue())
        self.assertNotIn("SECRETWORDS", output.getvalue())


class PickTests(JudgeBase):
    def test_accepted_at_pick_p(self):
        self.judge_on(pick={"file_1": recall_judge.PICK_P})
        row, mode = self.pick_other()
        self.assertEqual((row["id"], mode), (self.cat["id"], "note"))
        self.assertTrue(row["_other_chat"])
        self.assertIn("RECALLED FROM ANOTHER CHAT", row["_note"])

    def test_refused_below_pick_p(self):
        self.judge_on(pick={"file_1": recall_judge.PICK_P - 0.01})
        self.assertEqual(self.pick_other(), (None, None))

    def test_none_means_no_recall(self):
        self.judge_on(pick={"none": 0.9})
        newest = self.user()
        self.assertEqual(self.pick_other(newest=newest), (None, None))
        # (today's embedder would have recalled the cat: file talk, fit 0.70)
        recall_judge.ENABLED = False
        try:
            self.assertEqual(cross_files.pick(TEXT, 1, newest_id=newest)[0]["id"], self.cat["id"])
        finally:
            recall_judge.ENABLED = True

    def test_look_again_gives_the_real_file(self):
        self.judge_on(pick={"file_1": 0.9}, noul={"look": recall_judge.LOOK_P})
        self.assertEqual(self.pick_other()[1], "file")

    def test_no_look_gives_the_note(self):
        self.judge_on(pick={"file_1": 0.9}, noul={"look": recall_judge.LOOK_P - 0.01})
        self.assertEqual(self.pick_other()[1], "note")

    def test_in_chat_pick_comes_back_through_the_meaning_add(self):
        mine = self.add_file(1, 1, caption="A cat on a windowsill.", name="window.png")
        self.fit_of = lambda d: 0.8 if "windowsill" in d else 0.5
        newest = self.user()
        self.judge_on(pick={"file_1": 0.8})
        got = attachments.referenced(TEXT, 1, newest)
        self.assertEqual([r["id"] for r in got], [mine["id"]])
        self.assertEqual(attachments.referenced_documents(TEXT, 1, newest), [])
        # this turn is decided: nothing from another chat, no follow-up
        self.assertEqual(cross_files.pick(TEXT, 1, newest_id=newest), (None, None))
        self.assertEqual(len(self.calls), 1)

    def test_state_is_the_prototype_format(self):
        self.judge_on(pick={"none": 0.9})
        self.pick_other()
        state = self.calls[0]["state"]
        self.assertEqual(state, f"User: hi there\nAmadeus: hello\nUser (newest message): {TEXT}")
        q = self.calls[0]["questions"]
        self.assertEqual(set(q), {"pick", "look"})
        self.assertEqual(q["pick"]["instructions"], recall_judge.Q_PICK)
        self.assertTrue(q["pick"]["criteria"]["file_1"].startswith(
            f"Picture sent in another chat on {NOW_S[:10]}: mochi png - A cat sleeping"))

    def test_one_call_per_turn(self):
        self.fit_of = lambda d: 0.5          # in the shortlist, below a hint
        self.judge_on(pick={"none": 0.9})
        newest = self.user()
        for _ in range(3):      # room checks and the prompt ask again
            attachments.referenced_documents(TEXT, 1, newest)
            attachments.referenced_videos(TEXT, 1, newest)
            cross_files.pick(TEXT, 1, newest_id=newest)
        self.assertEqual(len(self.calls), 1)

    def test_no_call_for_a_message_with_its_own_files(self):
        self.judge_on(pick={"file_1": 0.9})
        newest = self.user()
        self.add_file(1, newest, caption="A new cat photo.")
        self.assertEqual(cross_files.pick(TEXT, 1, newest_id=newest), (None, None))
        self.assertEqual(self.calls, [])

    def test_no_call_without_a_shortlist(self):
        self.judge_on(pick={"file_1": 0.9})
        self.fit_of = lambda d: recall_judge.SHORTLIST_MIN - 0.01
        self.assertEqual(self.pick_other(), (None, None))
        self.assertEqual(self.calls, [])

    def test_other_chats_only_while_cross_chat_search_is_on(self):
        self.judge_on(pick={"file_1": 0.9})
        newest = self.user()
        with patch.object(cross_files.cross_tab, "search_on", lambda: False):
            self.assertEqual(cross_files.pick(TEXT, 1, newest_id=newest), (None, None))
            self.assertIsNotNone(recall_judge.decide(1, newest, TEXT))
        self.assertEqual(self.calls, [])


class WordRuleTests(JudgeBase):
    def setUp(self):
        super().setUp()
        self.pic2 = self.add_file(1, 1, chat_no=2, caption="A bar chart of steps.", name="steps.png")
        self.text = "what was in picture 2?"

    def test_verified(self):
        self.judge_on(pick={"none": recall_judge.VERIFY_P - 0.01})
        newest = self.user(self.text)
        self.assertEqual([r["id"] for r in attachments.referenced(self.text, 1, newest)], [self.pic2["id"]])
        q = self.calls[0]["questions"]
        self.assertEqual(set(q["verify_1"]["criteria"]), {"file_1", "none"})
        self.assertEqual(q["verify_1"]["criteria"]["none"], recall_judge.NONE_ONE)

    def test_dropped(self):
        self.judge_on(pick={"none": recall_judge.VERIFY_P})
        newest = self.user(self.text)
        self.assertEqual(attachments.referenced(self.text, 1, newest), [])
        # a dropped word match ends the turn: no shortlist, no other chat
        self.assertEqual(cross_files.pick(self.text, 1, newest_id=newest), (None, None))
        self.assertEqual(len(self.calls), 1)

    def test_the_judge_replaces_the_embedder_checks(self):
        """A word match the embedder would drop (other media / misfit) is
        kept when the judge says it is about the file."""
        self.other = True
        self.judge_on(pick={"none": 0.1})
        newest = self.user(self.text)
        self.assertEqual(len(attachments.referenced(self.text, 1, newest)), 1)


    def test_several_matches_in_one_call(self):
        """Every word-rule match is checked in one call, each question
        worded exactly as when it was asked alone."""
        pic3 = self.add_file(1, 1, chat_no=3, caption="A dog.", name="dog.png")
        doc = self.add_file(1, 1, kind="document", caption="A budget.", name="budget.pdf")
        words = {"picture": [self.pic2, pic3], "document": [doc], "video": []}
        self.judge_on(pick={"none": 0.1})
        self.pick_by_q = {"verify_2": {"none": 0.9}}          # the dog: not about it
        newest = self.user(self.text)
        with patch.object(recall_judge, "_word_rules", lambda *a: words):
            d = recall_judge.decide(1, newest, self.text)
        self.assertEqual(len(self.calls), 1)
        q = self.calls[0]["questions"]
        self.assertEqual(list(q), ["verify_1", "verify_2", "verify_3"])
        for qid, row in zip(q, (self.pic2, pic3, doc)):
            self.assertEqual(q[qid], {"type": "choice", "instructions": recall_judge.Q_PICK,
                                      "criteria": {"file_1": recall_judge.file_label(row, 1),
                                                   "none": recall_judge.NONE_ONE}})
        self.assertEqual(d["kind"], "words")
        self.assertEqual({k: [r["id"] for r in v] for k, v in d["kept"].items()},
                         {"picture": [self.pic2["id"]], "document": [doc["id"]], "video": []})


class ConcurrencyAndBudgetTests(JudgeBase):
    """The lock covers the lookups only: a slow turn never holds up another
    one; the same turn waits for its first asker; a turn over its time
    budget runs today's path."""

    def gate_on(self, word):
        self.entered, self.gate = threading.Event(), threading.Event()

        def before(body):
            if f"(newest message): {word}" in body["state"]:
                self.entered.set()
                self.gate.wait(5)
        self.before = before

    def test_another_turn_is_not_blocked_by_a_slow_one(self):
        self.judge_on(pick={"none": 0.9})
        self.gate_on("SLOWTURN")
        slow = self.user("SLOWTURN about the cat")
        fast = self.user("FASTTURN about the cat")
        out = {}
        with patch.object(recall_judge, "TURN_BUDGET_CARD_S", 10):
            t = threading.Thread(target=lambda: out.setdefault("slow", recall_judge.decide(1, slow, "x")))
            t.start()
            self.assertTrue(self.entered.wait(5))
            start = time.monotonic()
            d = recall_judge.decide(1, fast, "x")
            self.assertLess(time.monotonic() - start, 1.0)
            self.assertEqual(d["kind"], "none")
            self.assertTrue(t.is_alive())                  # the slow one is still asking
            self.gate.set()
            t.join(5)
        self.assertEqual(out["slow"]["kind"], "none")

    def test_the_same_turn_waits_then_gets_the_same_verdict(self):
        self.judge_on(pick={"file_1": 0.9})
        self.gate_on("SLOWTURN")
        newest = self.user("SLOWTURN about the cat")
        out = {}
        with patch.object(recall_judge, "TURN_BUDGET_CARD_S", 10):
            first = threading.Thread(target=lambda: out.setdefault("a", recall_judge.decide(1, newest, "x")))
            first.start()
            self.assertTrue(self.entered.wait(5))
            second = threading.Thread(target=lambda: out.setdefault("b", recall_judge.decide(1, newest, "x")))
            second.start()
            time.sleep(0.2)
            self.assertTrue(second.is_alive())             # it waits for the first asker
            self.gate.set()
            first.join(5)
            second.join(5)
        self.assertEqual(out["a"]["kind"], "pick")
        self.assertIs(out["a"], out["b"])
        self.assertEqual(len(self.calls), 1)

    def test_a_decided_turn_stays_decided_when_the_judge_stops(self):
        self.judge_on(pick={"file_1": 0.9})
        newest = self.user()
        self.assertEqual(recall_judge.decide(1, newest, TEXT)["kind"], "pick")
        self.url = None
        self.assertEqual(recall_judge.decide(1, newest, TEXT)["kind"], "pick")
        self.assertIsNone(recall_judge.decide(1, self.user("a new turn"), "a new turn"))

    def test_a_failure_is_remembered_for_the_turn(self):
        self.judge_on(pick={"file_1": 0.9})
        self.mode = "timeout"
        newest = self.user()
        for _ in range(3):
            self.assertIsNone(recall_judge.decide(1, newest, TEXT))
        self.assertEqual(len(self.calls), 1)

    def test_over_the_turn_budget_is_todays_path(self):
        newest = self.user()
        recall_judge.ENABLED = False
        try:
            today = cross_files.pick(TEXT, 1, newest_id=newest)
        finally:
            recall_judge.ENABLED = True
        self.assertEqual(today[0]["id"], self.cat["id"])
        self.reset()
        self.judge_on(pick={"none": 0.99})              # in time, the judge would say "none"
        self.before = lambda body: time.sleep(0.15)
        with patch.object(recall_judge, "TURN_BUDGET_CARD_S", 0.05):
            self.assertEqual(cross_files.pick(TEXT, 1, newest_id=newest), today)
            self.assertIsNone(recall_judge.decide(1, newest, TEXT))
        self.assertEqual(len(self.calls), 1)            # not asked again in the same turn

    def test_the_budget_caps_each_call(self):
        timeouts = []
        real = decision_engine.ask
        self.judge_on(pick={"none": 0.9})
        with patch.object(recall_judge, "TURN_BUDGET_CARD_S", 0.3), \
                patch.object(decision_engine, "ask",
                             lambda s, q, timeout=None, **k: timeouts.append(timeout) or real(s, q, timeout, **k)):
            recall_judge.decide(1, self.user(), TEXT)
        self.assertEqual(len(timeouts), 2)              # the pick, then the hint
        for t in timeouts:                              # the time left, under the engine's own
            self.assertTrue(0 < t <= 0.3, t)
        self.assertLessEqual(timeouts[1], timeouts[0])


class HintTests(JudgeBase):
    def setUp(self):
        super().setUp()
        self.fit_of = lambda d: cross_files.HINT_MIN + 0.05 if "cat" in d.lower() else 0.1

    def test_needs_hint_p(self):
        self.judge_on(pick={"none": 0.9}, noul={"hint": recall_judge.HINT_P - 0.01})
        self.assertEqual(self.pick_other(), (None, None))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[1]["questions"]["hint"]["instructions"],
                         recall_judge.Q_HINT.format(f=recall_judge.file_label(self.cat, 1)))

    def test_hint_once_per_chat(self):
        self.judge_on(pick={"none": 0.9}, noul={"hint": recall_judge.HINT_P})
        row, mode = self.pick_other()
        self.assertEqual((row["id"], mode), (self.cat["id"], "hint"))
        self.assertEqual(self.pick_other("mochi again"), (None, None))

    def test_no_hint_below_hint_min(self):
        self.fit_of = lambda d: cross_files.HINT_MIN - 0.01 if "cat" in d.lower() else 0.1
        self.judge_on(pick={"none": 0.9}, noul={"hint": 0.99})
        self.assertEqual(self.pick_other(), (None, None))
        self.assertEqual(len(self.calls), 1)


class FollowUpTests(JudgeBase):
    def setUp(self):
        super().setUp()
        self.fit_of = lambda d: 0.1          # no shortlist: only the follow-up asks
        row = {**self.cat, "_other_chat": True}
        attachments._remember_recall(1, 2, row)

    def follow(self, text="and what about her ears?"):
        newest = self.user(text)
        return attachments._follow_up(1, newest, text)

    def test_stays_on_topic(self):
        self.judge_on(noul={"follow": recall_judge.FOLLOW_P})
        row, mode = self.follow()
        self.assertEqual((row["id"], mode), (self.cat["id"], "note"))
        self.assertEqual(self.calls[0]["questions"]["follow"]["instructions"],
                         recall_judge.Q_FOLLOW.format(f=recall_judge.file_label(self.cat, 1)))

    def test_look_again_brings_the_file(self):
        self.judge_on(noul={"follow": 0.9, "look": 0.9})
        self.assertEqual(self.follow()[1], "file")

    def test_follow_up_shares_the_turn_budget(self):
        self.judge_on(noul={"follow": 0.9})
        self.before = lambda body: time.sleep(0.15) if "follow" in body["questions"] else None
        newest = self.user("and what about her ears?")
        with patch.object(recall_judge, "TURN_BUDGET_CARD_S", 0.05):
            self.assertIsNone(recall_judge.follow_up(1, newest, "and what about her ears?",
                                                     attachments._recalled_last[1]))

    def test_off_topic_and_let_go(self):
        self.judge_on(noul={"follow": recall_judge.FOLLOW_P - 0.01})
        with patch.object(meaning, "RECALL_OFF_TOPIC_LIMIT", 2):
            self.assertEqual(self.follow(), (None, None))
            self.assertEqual(attachments._recalled_last[1]["off_topic"], 1)
            self.assertEqual(self.follow("something else"), (None, None))
        self.assertNotIn(1, attachments._recalled_last)


class NoAnswerIsTodayTests(JudgeBase):
    """For every place that asks: the judge off, a bad answer or a timeout
    gives exactly what the code gives with the judge switched off."""
    WAYS = ("not ready", "bad", "timeout")

    def run_way(self, way, fn):
        self.reset()
        self.calls = []
        if way == "today":
            recall_judge.ENABLED = False
            try:
                return fn()
            finally:
                recall_judge.ENABLED = True
        self.url = None if way == "not ready" else URL
        self.mode = way if way in ("bad", "timeout") else "good"
        self.pick = {"file_1": 0.99}
        self.noul = {"follow": 0.99, "look": 0.99, "hint": 0.99}
        return fn()

    def same_as_today(self, fn, state=lambda: None):
        today = (self.run_way("today", fn), state())
        for way in self.WAYS:
            with self.subTest(way=way):
                self.assertEqual((self.run_way(way, fn), state()), today)

    def test_other_chat_pick(self):
        newest = self.user()
        self.same_as_today(lambda: cross_files.pick(TEXT, 1, newest_id=newest),
                           lambda: {k: set(v) for k, v in cross_files._hinted.items()})

    def test_other_chat_hint(self):
        self.talk = ""
        self.fit_of = lambda d: 0.7 if "cat" in d.lower() else 0.1
        newest = self.user()
        self.same_as_today(lambda: cross_files.pick(TEXT, 1, newest_id=newest),
                           lambda: {k: set(v) for k, v in cross_files._hinted.items()})

    def test_in_chat_meaning_add(self):
        self.add_file(1, 1, caption="A cat on a windowsill.", name="window.png")
        newest = self.user()
        self.same_as_today(lambda: attachments.referenced(TEXT, 1, newest))

    def test_word_rule_with_misfit(self):
        self.add_file(1, 1, caption="A cat on a windowsill.", name="window.png")
        self.fit = 0.1                       # the embedder: does not fit -> dropped
        text = "the cat photo from before"
        newest = self.user(text)
        self.same_as_today(lambda: attachments.referenced(text, 1, newest))
        self.fit = 0.7
        self.same_as_today(lambda: attachments.referenced(text, 1, newest))

    def test_word_rule_other_media(self):
        self.add_file(1, 1, chat_no=2, caption="A bar chart.", name="steps.png")
        self.other = True
        newest = self.user("what was in picture 2?")
        self.same_as_today(lambda: attachments.referenced("what was in picture 2?", 1, newest))

    def test_documents_and_videos(self):
        self.talk = "document"
        self.add_file(1, 1, kind="document", caption="A cat food budget.", name="budget.pdf")
        self.add_file(1, 1, kind="video", caption="A cat video.", name="mall.mp4")
        newest = self.user()
        self.same_as_today(lambda: attachments.referenced_documents(TEXT, 1, newest))
        self.talk = "video"
        self.same_as_today(lambda: attachments.referenced_videos(TEXT, 1, newest))
        self.same_as_today(lambda: attachments.referenced_videos("the last video", 1, newest))

    def test_follow_up(self):
        self.fit_of = lambda d: 0.1
        newest = self.user("and her ears?")

        def run():
            attachments._remember_recall(1, 2, {**self.cat, "_other_chat": True})
            return attachments._follow_up(1, newest, "and her ears?")
        self.same_as_today(run, lambda: json.dumps(attachments._recalled_last, sort_keys=True, default=str))

    def test_whole_prompt(self):
        msgs = [{"role": "user", "content": "hi there"}, {"role": "assistant", "content": "hello"},
                {"role": "user", "content": TEXT}]
        self.user()
        with patch.object(cross_files.store, "list_conversations", lambda: [{"id": 7, "title": "Cats"}]):
            self.same_as_today(lambda: attachments.with_pictures(msgs, 1, see=True))
            today = self.run_way("today", lambda: attachments.with_pictures(msgs, 1, see=True))
        self.assertIn("RECALLED FROM ANOTHER CHAT", str(today))


class WholePromptTests(JudgeBase):
    def test_the_judge_keeps_an_unrelated_file_out(self):
        msgs = [{"role": "user", "content": "hi there"}, {"role": "assistant", "content": "hello"},
                {"role": "user", "content": TEXT}]
        self.user()
        self.judge_on(pick={"none": 0.95})
        self.assertIs(attachments.with_pictures(msgs, 1, see=True), msgs)
        # the pick, then the hint question (the fit 0.70 is over cross_files.HINT_MIN)
        self.assertEqual([set(c["questions"]) for c in self.calls], [{"pick", "look"}, {"hint"}])

    def test_the_judge_brings_the_note(self):
        msgs = [{"role": "user", "content": "hi there"}, {"role": "assistant", "content": "hello"},
                {"role": "user", "content": TEXT}]
        self.user()
        self.judge_on(pick={"file_1": 0.9})
        with patch.object(cross_files.store, "list_conversations", lambda: [{"id": 7, "title": "Cats"}]):
            out = attachments.with_pictures(msgs, 1, see=True)
        self.assertIn('RECALLED FROM ANOTHER CHAT: Picture 1 from another chat from your chat "Cats"', str(out))
        self.assertEqual(attachments._recalled_last[1]["row"]["id"], self.cat["id"])


class LogTests(JudgeBase):
    def test_no_message_text_in_the_logs(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.judge_on(pick={"file_1": 0.9})
            self.pick_other()
            self.reset()
            self.judge_on(pick={"none": 0.9})
            self.pick_other(TEXT + " again")
            self.reset()
            self.mode = "timeout"
            self.pick_other(TEXT + " once more")
        log = out.getvalue()
        self.assertIn("[Amadeus] Recall judge: file_1 p=0.90", log)
        self.assertIn("[Amadeus] Recall judge: skipped (timeout)", log)
        self.assertNotIn("SECRETWORDS", log)
        self.assertNotIn("sleeping on a sofa", log)


if __name__ == "__main__":
    unittest.main()
