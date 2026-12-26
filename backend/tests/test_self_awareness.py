"""Offline checks using a temporary state file and SQLite metadata only."""
import ast
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from threading import Event
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from weakref import ref

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import self_awareness as awareness
import self_judge
import dev_highlights
from test_ceremony import _FreshAppTests

QUESTION_VECTOR = awareness.question_vector
REPLY_MENTIONS_MANY = self_judge.reply_mentions_many
START_JUDGMENT = awareness._start_judgment
SHA_A, SHA_B, SHA_C = "a" * 40, "b" * 40, "c" * 40
SYSTEM_NOTE = "Around 11 Dec at 12:00, your system received a small maintenance update."
BOUNDARY = re.compile(
    r"https?://|[A-Z]:[/\\]|\.gguf\b|\b(api[ _-]?key|endpoint|billing|pricing|flex|tier|"
    r"prompt cach\w*|trust score|installer|batch script|personality\.txt|"
    r"memory\.db|diary edit|edit(?:ing)? (?:her |past )?messages)\b", re.I)


class DefinitionTests(unittest.TestCase):
    def test_curated_release_schema_and_boundary(self):
        doc = BACKEND.parent / "docs" / "amadeus_changelog.json"
        releases = json.loads(doc.read_text(encoding="utf-8"))["releases"]
        backfill = next(r for r in releases if r["version"] == "3.5.0")
        self.assertEqual(len(backfill["highlights"]), 4)
        for release in releases:
            self.assertIsNotNone(awareness.update_check.version_key(release["version"]))
            for highlight in release["highlights"]:
                self.assertIsInstance(highlight, str)
                self.assertTrue(highlight.strip())
                self.assertIsNone(BOUNDARY.search(highlight))

    def test_module_stays_within_the_mind_boundary(self):
        source = Path(awareness.__file__).read_text(encoding="utf-8")
        self.assertNotIn("changelog.md", source)
        for node in ast.walk(ast.parse(source)):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module] if isinstance(node, ast.ImportFrom) else [])
            self.assertTrue({"stats", "feelings"}.isdisjoint(names))

    def test_self_card_is_a_fixed_identity_anchor(self):
        self.assertEqual(hashlib.sha256(awareness.SELF_CARD.encode()).hexdigest(),
                         "d30a37e75b2dc61e2f6e13f57b4bcf23cbb74e914dc91e9573391c81ae923aee")
        self.assertIsNone(re.search(r"\d|Gemini|Gemma|Claude|GPT|Qwen|Llama|offline|"
                                    r"January|February|December", awareness.SELF_CARD, re.I))
        # The notes now sit under the RIGHT NOW label at the end of the prompt.
        self.assertIn("Only say you performed an action if a tool result or your RIGHT NOW "
                      "notes show it.", awareness.SELF_CARD)
        # Trusted instructions declare the note the app adds after the user's
        # message (cloud sends it as a user turn; 2026-12-12 Vertex "leak" replies).
        self.assertIn("the user neither writes nor sees them", awareness.SELF_CARD)

    def test_capabilities_with_effects_have_receipts(self):
        ids = set()
        for cap in awareness.CAPABILITIES:
            self.assertNotIn(cap.id, ids)
            ids.add(cap.id)
            self.assertIn(cap.side_effect, ("none", "read", "write", "external"))
            self.assertIsInstance(cap.needs_consent, bool)
            if cap.side_effect != "none":
                self.assertTrue(cap.receipt.strip())

    def test_public_checkout_never_opens_private_record(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / ".runtime" / "dev_highlights.json"
            private.parent.mkdir()
            private.write_text('{"notes":[]}', encoding="utf-8")
            original = Path.open

            def guard(path, *args, **kwargs):
                self.assertNotEqual(path, private)
                return original(path, *args, **kwargs)

            with patch.object(Path, "open", guard):
                self.assertIsNone(dev_highlights.load(root, self.fail))
                (root / ".git").mkdir()
                for head in ("ref: refs/heads/main", "ref: refs/heads/feature/fresh/demo",
                             "ref: refs/heads/fresh", SHA_A):
                    (root / ".git" / "HEAD").write_text(head, encoding="utf-8")
                    self.assertIsNone(dev_highlights.load(root, self.fail))

    def test_linked_fresh_record_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".git").write_text("gitdir: linked metadata", encoding="utf-8")
            metadata = root / "linked metadata"
            metadata.mkdir()
            (metadata / "HEAD").write_text("ref: refs/heads/fresh/test", encoding="utf-8")
            private = root / ".runtime" / "dev_highlights.json"
            private.parent.mkdir()
            warnings = []
            self.assertIsNone(dev_highlights.load(root, warnings.append))
            self.assertIn("missing", warnings.pop())
            for raw in ("{", '{"notes":null}', '{"based_on":"bad","notes":[]}',
                        '{"notes":[{"id":"a","text":"item","from":"author"}]}',
                        '{"notes":[{"id":"a","text":"item","message":"private content"}]}',
                        '{"notes":[{"id":"a","text":"item"},{"id":"a","text":"again"}]}'):
                private.write_text(raw, encoding="utf-8")
                self.assertIsNone(dev_highlights.load(root, warnings.append))
                self.assertNotIn("private content", warnings.pop())
            private.write_text('{"notes":[]}', encoding="utf-8")
            self.assertEqual(dev_highlights.load(root, self.fail).notes, {})

    def test_head_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertIsNone(awareness.read_head(root))
            checkout = root / "checkout"
            git = checkout / ".git"
            heads = git / "refs" / "heads"
            heads.mkdir(parents=True)
            (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
            (heads / "main").write_text(SHA_A + "\n", encoding="utf-8")
            self.assertEqual(awareness.read_head(checkout), SHA_A)
            (git / "HEAD").write_text(SHA_B + "\n", encoding="utf-8")
            self.assertEqual(awareness.read_head(checkout), SHA_B)

            worktree = root / "worktree"
            worktree.mkdir()
            metadata = git / "worktrees" / "linked"
            metadata.mkdir(parents=True)
            (worktree / ".git").write_text("gitdir: ../checkout/.git/worktrees/linked\n",
                                          encoding="utf-8")
            (metadata / "commondir").write_text("../..\n", encoding="utf-8")
            (metadata / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
            self.assertEqual(awareness.read_head(worktree), SHA_A)
            (git / "packed-refs").write_text(
                f"# pack-refs with: peeled\n{SHA_A} refs/tags/example\n^{SHA_B}\n"
                f"{SHA_C} refs/heads/packed\n", encoding="utf-8")
            (metadata / "HEAD").write_text("ref: refs/heads/packed\n", encoding="utf-8")
            self.assertEqual(awareness.read_head(worktree), SHA_C)
            (metadata / "HEAD").write_text("ref: refs/heads/missing\n", encoding="utf-8")
            self.assertIsNone(awareness.read_head(worktree))

    def test_processor_whitelist(self):
        self.assertEqual(awareness.processor_family("publishers/google/models/gemini-3-flash"), "Gemini")
        self.assertEqual(awareness.processor_family("qwen/Qwen3-8B"), "Qwen")
        for value in ("C:/private/Llama.gguf", "mistral.gguf", "https://example.test/GPT",
                      "sk-test-example", "private/mycustom", "special billing flex tier"):
            self.assertEqual(awareness.processor_family(value), "a local/custom processor")

    def test_meaning_matches_and_soft_failure_use_supplied_vectors(self):
        meaning = awareness.meaning
        examples = meaning._all_examples()
        zero = [0.0] * 4
        card = meaning.SELF_AWARENESS_ASK[0]
        health = meaning.VITAL_SIGNS_ASK[0]
        files = meaning.CAPABILITY_REQUESTS["pc_files"][0]
        negative = meaning.NOT_SELF_AWARENESS[0]
        for item in (card, health, files, negative):
            self.assertIn(item, examples)
        vectors = dict.fromkeys(examples, zero)
        vectors.update({
            card: [1.0, 0.0, 0.0, 0.0], health: [0.0, 1.0, 0.0, 0.0],
            files: [0.0, 0.0, 1.0, 0.0], negative: [0.0, 0.0, 0.0, 1.0],
        })
        with patch.object(meaning, "_examples", vectors), patch.object(meaning, "_ready", True), \
                patch.object(meaning, "ENABLED", True), patch.object(meaning, "_embed") as embed:
            self.assertTrue(meaning.is_self_awareness_ask(card, vector=vectors[card]))
            self.assertFalse(meaning.is_self_awareness_ask(negative, vector=vectors[negative]))
            self.assertTrue(meaning.is_vital_signs_ask(health, vector=vectors[health]))
            self.assertFalse(meaning.is_vital_signs_ask(card, vector=vectors[card]))
            self.assertEqual(meaning.capability_request(files, vector=vectors[files]), "pc_files")
            self.assertIsNone(meaning.capability_request(negative, vector=vectors[negative]))
            with patch.object(meaning, "ENABLED", False):
                self.assertIsNone(meaning.is_self_awareness_ask(card, vector=vectors[card]))
                self.assertIsNone(meaning.capability_request(files, vector=vectors[files]))
            embed.assert_not_called()


class StateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "test.sqlite"
        self.override(awareness.store, "PATH_TO_MEMORY", new=str(self.db))
        self.path = awareness.setting_path()
        self.now = datetime(2026, 12, 11, 12, 0).astimezone()
        self.version = "3.4.0"
        self.commit = SHA_A
        self.vitals = {"primary": "Gemma", "background": None, "voice": "enabled",
                       "memory": "unknown", "web": False}
        self.override(awareness, "_now", new=lambda: self.now)
        self.override(awareness, "_STARTED", new=self.now - timedelta(hours=1))
        self.override(awareness, "_version_snapshot", new=lambda: (self.version, self.commit))
        self.override(awareness, "_CACHE", new={})
        self.override(awareness, "_SIGNALS", new={})
        self.override(awareness, "_FAILED_PATHS", new=set())
        self.override(awareness, "_UNSAVED_ACKS", new=set())
        self.override(awareness, "_SET_ASIDE", new={})
        self.override(awareness, "_vitals", new=self.current_vitals)
        # A delivered note is told only when the reply said it. Here the
        # stand-in judge answers at once with `self.said` (True = mentioned).
        self.said = True
        self.override(awareness, "_start_judgment", new=awareness._judge_offers)
        self.override(self_judge, "reply_mentions_many", new=lambda notes, *_, **__: [
            None if self.said is None else self_judge.Judgement(self.said, 1.0) for _ in notes])
        self.override(awareness.store, "PATH_TO_CEREMONY_STATE",
                      new=str(Path(directory.name) / "ceremony_state.txt"))
        self.override(awareness.update_check, "_on_main_or_packaged", return_value=True)
        self.override(awareness.meaning, "cached_vector", return_value=None)
        self.override(self_judge.moment_recall, "sensitive_vector", return_value=None)
        # No embedder here, so every turn is "unjudged": the lone version line
        # (UnjudgedVersionLineTests) would sit in every note these tests compare.
        self.override(awareness, "UNJUDGED_VERSION_LINE", new=False)
        self.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, role TEXT, created_at TEXT, "
                     "touch TEXT, conversation_id INTEGER, reply_outcome TEXT)")

    def override(self, module, name, **kwargs):
        p = patch.object(module, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def current_vitals(self, signals, web):
        return {**self.vitals, "memory": signals.sidecar,
                "voice": "offline" if signals.voice_failed else self.vitals["voice"]}

    def execute(self, sql, args=()):
        conn = sqlite3.connect(self.db)
        try:
            ident = conn.execute(sql, args).lastrowid
            conn.commit()
            return ident
        finally:
            conn.close()

    def row(self, when=None, *, role="user", touch=None, conv=1, outcome=None):
        return self.execute("INSERT INTO messages VALUES (NULL, ?, ?, ?, ?, ?)",
                            (role, (when or self.now).strftime("%Y-%m-%d %H:%M"), touch, conv, outcome))

    def prepare(self, *, group=None, text="", mode=None):
        return awareness.prepare_prompt(
            conversation=1, group=group or {}, timeout=400, web=False, user_text=text,
            greeting=mode)

    @awareness.delivery_turn
    def turn(self, group=None, *, delivered_on=None, text="", mode=None):
        note = self.prepare(group=group, text=text, mode=mode)
        if delivered_on:
            awareness.acknowledge(note.token, delivered_on)
        return note

    def state(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def fresh_record(self, notes, based_on="4.0.0"):
        record = dev_highlights.Record(based_on, {note["id"]: note for note in notes})
        self.override(dev_highlights, "load", return_value=record)
        return record

    @awareness.delivery_turn
    def sized(self, ceiling, *, deliver=False):
        group = {"greeting_group": 123}
        note = awareness.prepare_prompt(conversation=1, group=group, timeout=400,
                                        web=False, ceiling=ceiling)
        if deliver:
            awareness.acknowledge(note.token, group)
        return note

    def test_context_shares_unoffered_leftovers_and_restart(self):
        self.row()
        self.fresh_record([{"id": str(i), "text": str(i) + "x" * 248} for i in range(12)])
        self.assertEqual(len(self.sized(16000).event_ids), 1)
        self.assertEqual(len(self.sized(64000).event_ids), 5)
        self.assertEqual(len(self.sized(1000000).event_ids), awareness.MAX_NEWS_ITEMS)
        self.assertEqual(len(self.sized(None).event_ids), 1)
        self.assertEqual(len(self.state()["dev_pending"]), 12)
        awareness._CACHE.clear()
        awareness._SIGNALS.clear()
        self.override(awareness, "_card_questions", return_value=((None, "self"), True))
        self.override(awareness.update_check, "UpdateCheck", return_value=Mock(installed_version=lambda: None,
                                                                               _read=lambda: {}))
        self.assertEqual(len(self.sized(64000).event_ids), 12)
        card = self.sized(16000, deliver=True)
        self.assertEqual(len(card.event_ids), 3)
        self.assertTrue(card.card.startswith("You are running a development build based on version 4.0.0."))
        self.assertLessEqual(awareness.context_window.count_text(card.card), 480)
        self.assertEqual([entry["id"] for entry in self.state()["journal"]], list(card.event_ids))
        leftover = self.state()["dev_pending"]
        self.assertEqual(len(leftover), 9)
        self.assertFalse(any("offers" in item or item["text"] in card.text for item in leftover))

    def test_private_message_floor_version_rollback_and_status(self):
        self.row()
        message = "A personal note. " * 100
        item = {"id": "first", "text": "You gained a feature.", "from": "Author", "message": message}
        record = self.fresh_record([item], based_on=None)
        self.version = "3.5.0"
        self.override(awareness, "UNJUDGED_VERSION_LINE", new=True)
        self.override(awareness, "_card_questions", return_value=((None, None), False))
        self.override(awareness, "_releases", side_effect=AssertionError("public news"))
        note = self.sized(1, deliver=True)
        self.assertIn('You gained a feature. The developer Author left you a message with it: "'
                      + message + '"', note.text)
        line = "You are running a development build based on version 3.5.0."
        self.assertEqual(note.card, line)
        self.assertEqual(awareness.status()["version_line"], line)
        self.assertNotIn(message, json.dumps(awareness.status()))
        self.assertNotIn(message, self.path.read_text(encoding="utf-8"))
        self.assertEqual(self.state()["dev_outcomes"], {"first": "told"})
        record.notes.clear()
        self.commit = SHA_B
        self.assertEqual(self.turn().text, line)
        state = self.state()
        state["journal"] = []
        awareness._write(self.path, state)
        record.notes["first"] = item
        self.version = "3.6.0"
        self.assertFalse(self.turn().event_ids)
        self.assertEqual(self.state()["pending_deltas"], [])

    def test_first_activation_with_history_and_private_state_on_public_checkout(self):
        self.row()
        self.turn()
        self.assertTrue(self.state()["pending_deltas"])
        self.fresh_record([{"id": "feature", "text": "A private improvement."},
                           {"id": "another", "text": "Another private improvement."}])
        self.assertEqual(len(self.sized(64000).event_ids), 2)
        self.assertEqual(self.state()["pending_deltas"], [])
        self.assertEqual(len(self.sized(1, deliver=True).event_ids), 1)
        self.override(dev_highlights, "load", return_value=None)
        awareness._CACHE.clear()
        self.assertNotIn("private improvement", self.turn({"greeting_group": 123}).text)
        self.assertNotIn("private improvement", self.turn().text)
        self.assertNotIn("private improvement", json.dumps(awareness.status()))

    def test_dev_silent_new_install_and_exhaustion(self):
        record = self.fresh_record([{"id": "old", "text": "An older addition."}])
        self.assertFalse(self.turn({"reply_to": self.row()}).event_ids)
        record.notes["new"] = {"id": "new", "text": "A new addition."}
        self.said = False
        for index in range(awareness.MAX_OFFERS):
            self.assertIn("A new addition.", self.turn(delivered_on={"greeting_group": index}).text)
        awareness._CACHE.clear()
        self.assertFalse(self.turn().event_ids)
        self.assertEqual(self.state()["dev_outcomes"], {"old": "seeded", "new": "exhausted"})

    def test_note_with_message_is_delivered_once_even_unmentioned(self):
        record = self.fresh_record([{"id": "old", "text": "An older addition."}])
        self.assertFalse(self.turn({"reply_to": self.row()}).event_ids)
        record.notes["letter"] = {"id": "letter", "text": "A new addition.",
                                  "from": "Author", "message": "A personal note."}
        self.said = False
        self.assertIn("A personal note.", self.turn(delivered_on={"greeting_group": 1}).text)
        self.assertNotIn("A personal note.", self.turn(delivered_on={"greeting_group": 2}).text)
        self.assertEqual(self.state()["dev_outcomes"]["letter"], "told")

    def test_public_card_leases_pending_highlights_once(self):
        self.turn()
        self.version = "3.5.0"
        self.override(awareness, "_card_questions", return_value=((None, "self"), True))
        self.override(awareness.update_check, "UpdateCheck", return_value=Mock(installed_version=lambda: None,
                                                                               _read=lambda: {}))
        card = self.sized(64000, deliver=True)
        highlights = awareness._latest_release("3.5.0")["highlights"]
        for line in highlights:
            self.assertEqual(card.card.count(line[1:]), 1)
        self.assertEqual(len(card.event_ids), len(highlights))
        self.assertEqual(self.state()["pending_deltas"], [])

    def test_seed_fresh_and_migrate_existing_once(self):
        self.version = "3.5.0"
        first = self.row()
        self.assertEqual(self.turn({"reply_to": first}).text, "")
        self.assertEqual(self.state()["last_seen_version"], "3.5.0")
        self.path.unlink()
        awareness._CACHE.clear()
        self.override(awareness, "_releases", return_value=[
            {"version": "3.4.0", "highlights": []},
            {"version": "3.5.0", "highlights": ["Your system gained a Gallery."]},
        ])
        self.assertIn("Gallery", self.turn(delivered_on={"greeting_group": 7}).text)
        self.assertEqual(self.turn().text, "")
        self.assertEqual(len(self.state()["journal"]), 1)

    def test_incomplete_ceremony_seeds_silently(self):
        self.version = "3.5.0"
        self.override(awareness.store, "load_ceremony_state", return_value="connecting")
        self.assertEqual(self.turn(mode="wake").text, "")

    def test_migration_without_a_valid_installed_version_gets_no_upgrade_news(self):
        # Live run 4: a missing version file still announced "You gained ...".
        # Unknown version = health and milestones only.
        runtime = self.path.parent / ".runtime"
        runtime.mkdir()
        marker = runtime / "version.txt"
        checker = awareness.update_check.UpdateCheck(runtime)
        self.row(self.now - timedelta(days=2))
        self.override(awareness, "_version_snapshot", new=lambda: (checker.app_version(), self.commit))
        for label in ("missing", "", "not a version"):
            with self.subTest(marker=label):
                self.path.unlink(missing_ok=True)
                awareness._CACHE.clear()
                if label != "missing":
                    marker.write_text(label, encoding="utf-8")
                self.assertEqual(self.turn(delivered_on={"greeting_group": 41}).text, "")
                self.assertEqual(self.state()["pending_deltas"], [])
                self.assertEqual(self.state()["journal"], [])
                self.assertIsNone(self.state()["last_seen_version"])
        marker.write_text(awareness._releases()[-1]["version"], encoding="utf-8")
        self.assertEqual(self.turn().text, "")
        self.assertEqual(self.state()["journal"], [])

    def test_commit_change_without_a_version_gets_no_capability_or_maintenance_news(self):
        self.version = None
        self.turn()
        capability = awareness.Capability("new", "Read shared notes.")
        self.override(awareness, "CAPABILITIES", new=awareness.CAPABILITIES + (capability,))
        self.commit = SHA_B
        self.assertEqual(self.turn(delivered_on={"greeting_group": 1}).text, "")
        self.commit = SHA_C
        self.assertEqual(self.turn().text, "")
        self.assertEqual(self.state()["pending_deltas"], [])
        self.assertIn("new", self.state()["capabilities"])
        # Health news still works without a version.
        self.vitals["voice"] = "off"
        self.assertIn("voice was switched off", self.turn().text)

    def test_migration_at_known_version_older_than_changelog_uses_maintenance(self):
        self.version = "3.4.3"
        self.row(self.now - timedelta(days=2))
        self.assertIn("small maintenance update",
                      self.turn(delivered_on={"greeting_group": 41}).text)
        self.assertEqual(self.turn().text, "")
        self.assertIsNone(self.state()["seen_release"])

    def test_existing_user_history_counts_without_a_ceremony_marker(self):
        self.version = "3.5.0"
        self.row(self.now - timedelta(days=2))
        self.assertEqual(awareness.store.load_ceremony_state(), "")
        self.assertIn("shared Gallery", self.turn(delivered_on={"greeting_group": 41}).text)

    def test_hotfix_highlight_is_delivered_once_and_bare_b_is_a_later_hotfix(self):
        update = awareness.update_check.version_key
        tags = ("3.5.0-beta", "3.5.0-rc1", "3.5.0", "3.5.0a", "3.5.0b")
        self.assertEqual(sorted(reversed(tags), key=update), list(tags))
        base = {"version": "3.5.0", "highlights": ["You gained a Gallery."]}
        hotfix = {"version": "3.5.0a", "highlights": ["Your Gallery gained sorting."]}
        releases = [base]
        self.override(awareness, "_releases", new=lambda: releases)
        self.assertEqual(awareness._latest_release("3.5.0a"), base)
        self.assertIsNone(awareness._latest_release("3.5.0-rc1"))
        self.version = "3.5.0"
        self.turn()
        releases.append(hotfix)
        self.assertEqual(awareness._latest_release("3.5.0a"), hotfix)
        self.assertEqual(awareness._latest_release("3.5.0b"), hotfix)
        self.version = "3.5.0a"
        self.assertIn("Gallery gained sorting", self.turn(delivered_on={"greeting_group": 41}).text)
        self.assertEqual(self.turn().text, "")
        self.version = "3.5.0"
        self.assertEqual(self.turn().text, "")
        self.version = "3.5.0a"
        self.assertEqual(self.turn().text, "")
        self.assertEqual([e["text"] for e in self.state()["journal"]], hotfix["highlights"])

    def test_version_bump_highlights_then_hotfix_maintenance(self):
        self.turn()
        self.version = "3.5.0"
        first = self.turn(delivered_on={"greeting_group": 1})
        self.assertIn("Gallery", first.text)
        self.assertIn("search", first.text)
        self.assertLessEqual(awareness.context_window.count_text(first.text), awareness.LEGACY_NOTE_TOKENS)
        second = self.turn(delivered_on={"greeting_group": 2})
        self.assertIn("background processor", second.text)
        self.version = "3.5.0b"
        self.assertIn("maintenance update", self.turn(delivered_on={"greeting_group": 3}).text)
        self.version, self.commit = "3.5.0", SHA_C
        self.assertEqual(self.turn().text, "")
        self.version = "3.5.0b"
        self.assertEqual(self.turn().text, "")

    def test_commit_capability_maintenance_and_rollback(self):
        self.turn()
        capability = awareness.Capability("new", "Read shared notes.")
        self.override(awareness, "CAPABILITIES", new=awareness.CAPABILITIES + (capability,))
        self.commit = SHA_B
        self.assertIn("read shared notes", self.turn(delivered_on={"greeting_group": 1}).text)
        self.commit = SHA_A
        self.assertEqual(self.turn().text, "")
        self.commit = SHA_B
        self.assertEqual(self.turn().text, "")
        self.commit = SHA_C
        self.assertIn("maintenance update", self.turn().text)

    def test_development_maintenance_cooldown_and_seen_cap(self):
        self.override(awareness.update_check, "_on_main_or_packaged", return_value=False)
        self.turn()
        self.commit = SHA_B
        self.assertIn("maintenance", self.turn(delivered_on={"greeting_group": 1}).text)
        for number in range(awareness.MAX_SEEN_COMMITS + 1):
            self.commit = f"{number:040x}"
            self.assertEqual(self.turn().text, "")
        self.assertEqual(len(self.state()["seen_commits"]), awareness.MAX_SEEN_COMMITS)
        self.now += timedelta(days=awareness.DEV_MAINTENANCE_DAYS)
        self.commit = SHA_C
        self.assertIn("maintenance", self.turn().text)

    def test_sensitive_message_keeps_nonurgent_notes_pending(self):
        self.turn()
        self.commit = SHA_B
        self.override(self_judge.moment_recall, "sensitive_vector", side_effect=[True, None])
        self.assertEqual(self.turn(text="I feel awful").text, "")
        self.assertEqual(len(self.state()["pending_deltas"]), 1)
        self.assertIn("maintenance", self.turn(text="I'm back").text)

    def test_b08_copied_contexts_for_two_tabs_lease_once_and_keep_later_delta(self):
        self.turn()
        self.commit = SHA_B
        armed, allow_commit = Event(), Event()

        @awareness.delivery_turn
        def first():
            note = self.prepare(group={"reply_to": 1})
            armed.set()
            self.assertTrue(allow_commit.wait(5))
            awareness.acknowledge(note.token, {"reply_to": 1})
            return note

        @awareness.delivery_turn
        def second():
            return awareness.prepare_prompt(conversation=2, group={"reply_to": 2},
                                            timeout=400, web=False)

        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = pool.submit(copy_context().run, first)
            try:
                self.assertTrue(armed.wait(5))
                self.vitals["primary"] = "Qwen"
                self.assertEqual(pool.submit(copy_context().run, second).result(timeout=5).text, "")
                self.assertEqual(len(self.state()["pending_deltas"]), 2)
            finally:
                allow_commit.set()
            initial = pending.result()
        self.assertIn("maintenance", initial.text)
        self.assertEqual(len(self.state()["pending_deltas"]), 1)
        replay = self.turn({"reply_to": 1})
        self.assertEqual(replay.text, initial.text)
        self.assertIsNone(replay.token)
        self.assertIn("Gemma to Qwen", self.turn({"reply_to": 2}).text)

    def test_model_change_within_a_family_still_uses_only_the_family(self):
        self.vitals["_processor_ids"] = {"primary": "old-model", "background": None}
        self.turn()
        self.vitals["_processor_ids"] = {"primary": "new-model", "background": None}
        self.assertIn("another Gemma model", self.turn().text)
        for value in ("processor_ids", "old-model", "new-model"):
            self.assertNotIn(value, json.dumps(awareness.status()))

    def test_no_acknowledgement_on_fallback_and_regenerated_greeting_replays(self):
        self.turn()
        self.commit = SHA_B
        draft = self.turn(mode="startup")
        self.assertTrue(draft.token)
        self.assertEqual(self.state()["journal"], [])
        self.assertEqual(len(self.state()["pending_deltas"]), 1)
        generated = self.turn(delivered_on={"greeting_group": 4})
        self.assertIn("maintenance", generated.text)
        replay = self.turn({"greeting_group": 4})
        self.assertEqual(replay.text, generated.text)
        self.assertIsNone(replay.token)
        self.assertEqual(self.turn().text, "")

    def test_first_met_ignores_touch_and_does_not_move_when_deleted(self):
        self.row(self.now - timedelta(days=5), touch="head")
        first = self.row(self.now - timedelta(days=2))
        self.row(self.now - timedelta(days=1), conv=2)
        self.turn({"reply_to": first})
        met = self.state()["first_met"]
        self.assertEqual(datetime.fromisoformat(met).date(), (self.now - timedelta(days=2)).date())
        self.execute("DELETE FROM messages WHERE id = ?", (first,))
        awareness._CACHE.clear()
        self.turn()
        self.assertEqual(self.state()["first_met"], met)

    def test_milestones_each_delivered_once(self):
        start = datetime(2024, 1, 1, 12, 0).astimezone()
        self.now = start
        first = self.row()
        self.assertEqual(self.turn({"reply_to": first}).text, "")
        self.assertEqual(self.state()["pending_deltas"], [])
        self.assertEqual(self.state()["journal"], [])
        for index, (when, label) in enumerate((
            (start + timedelta(days=7), "7 days"), (start + timedelta(days=30), "30 days"),
            (start + timedelta(days=100), "100 days"), (start.replace(month=7), "six months"),
            (start.replace(year=2025), "a year"), (start.replace(year=2026), "2 years"),
        ), 1):
            self.now = when
            self.assertIn(label, self.turn(delivered_on={"greeting_group": index}).text)
            self.assertEqual(self.turn().text, "")
        journal = self.state()["journal"]
        self.assertEqual([item["kind"] for item in journal], ["milestone"] * 6)

    def test_strain_local_remote_and_cooldown(self):
        self.turn()
        awareness.note_line_ready(elapsed=40, local=True)
        self.assertIn("local language support", self.turn(delivered_on={"reply_to": 1}).text)
        awareness.note_line_ready(elapsed=45, local=False)
        self.assertEqual(self.turn().text, "")
        self.now += timedelta(seconds=awareness.STRAIN_COOLDOWN_S)
        awareness.note_line_ready(elapsed=45, local=False)
        self.assertIn("remote language support", self.turn().text)

    def test_glitch_requires_adjacent_recent_failed_typed_turn(self):
        self.turn()
        for outcome, age, expected in (("failed", 2, True), ("cancelled", 2, False),
                                       ("dismissed", 2, False), (None, 2, False),
                                       ("failed", 11, False)):
            with self.subTest(outcome=outcome, age=age):
                self.row(self.now - timedelta(minutes=age), outcome=outcome)
                self.row(touch="head", outcome="failed")
                answer = self.row()
                group = {"reply_to": answer}
                note = self.turn(group, delivered_on=group, text="My next question")
                self.assertEqual("technical hiccup" in note.text, expected)

    def test_glitch_uses_failure_time_for_a_slow_reply(self):
        self.turn()
        failed = self.row(self.now - timedelta(minutes=11), outcome="failed")
        awareness.note_reply_outcome(1, failed, "failed")
        self.assertIn("technical hiccup", self.turn({"reply_to": self.row()}).text)

    def test_sidecar_requires_two_failures_past_grace_and_can_recover(self):
        self.override(awareness, "_STARTED", new=self.now)
        awareness.note_sidecar_status("ok")
        self.turn()
        awareness.note_sidecar_status("down")
        awareness.note_sidecar_status("timeout")
        self.assertEqual(self.turn().text, "")
        self.now += timedelta(seconds=awareness.STARTUP_GRACE_S)
        awareness.note_sidecar_status("off")
        self.assertEqual(self.turn().text, "")
        awareness.note_sidecar_status("error")
        self.assertIn("recall became unavailable", self.turn(delivered_on={"reply_to": 1}).text)
        awareness.note_sidecar_status("ok")
        self.assertIn("recall became available again", self.turn().text)

    def test_b22_quick_reboot_is_once_and_expired_recovery_is_silent(self):
        self.turn()
        self.row(self.now - timedelta(minutes=1), role="assistant")
        self.override(awareness, "_STARTED", new=self.now)
        self.override(awareness.store, "load_ceremony_state", return_value="done")
        awareness._SIGNALS.clear()
        self.assertEqual(self.turn(mode="restart").text, "")
        awareness._SIGNALS.clear()
        self.commit = SHA_B
        note = self.turn(delivered_on={"greeting_group": 1})
        self.assertIn("maintenance update", note.text)
        self.assertNotIn("brief restart", note.text)
        awareness._SIGNALS.clear()
        self.assertIn("brief restart", self.turn(mode="startup").text)
        self.assertIn("brief restart", self.turn(mode="startup", delivered_on={"greeting_group": 2}).text)
        self.assertEqual(self.turn(mode="startup").text, "")
        self.assertEqual(sum(e["kind"] == "reboot" for e in self.state()["journal"]), 1)
        self.now += timedelta(hours=1)
        self.row(self.now - timedelta(minutes=1), role="assistant")
        self.override(awareness, "_STARTED", new=self.now)
        awareness._SIGNALS.clear()
        self.assertIn("brief restart", self.turn(mode="startup").text)
        self.now += timedelta(seconds=awareness.RECOVERY_TTL_S)
        self.assertEqual(self.turn(mode="startup").text, "")

    def test_second_quick_restart_replaces_an_untold_restart_note(self):
        # Live run 7: a second quick restart while the first restart note was
        # still untold put two identical restart notes in one prompt.
        self.turn()
        self.override(awareness.store, "load_ceremony_state", return_value="done")
        for _ in range(2):
            self.row(self.now - timedelta(minutes=1), role="assistant")
            self.override(awareness, "_STARTED", new=self.now)
            awareness._SIGNALS.clear()
            self.turn(text="hello", delivered_on=None)
            self.now += timedelta(seconds=30)
        reboots = [e for e in self.state()["pending_deltas"] if e["kind"] == "reboot"]
        self.assertEqual(len(reboots), 1)
        self.assertEqual(self.turn(mode="startup").text.count("brief restart"), 1)

    def test_b03_migration_uses_real_release_for_final_and_hotfix(self):
        # The 3.5.0 entry, not the newest one: a later release must not leak into older installs.
        expected = next(r for r in awareness._releases() if r["version"] == "3.5.0")["highlights"]
        for version in ("3.5.0", "3.5.0b"):
            with self.subTest(version=version):
                self.version = version
                self.execute("DELETE FROM messages")
                self.path.unlink(missing_ok=True)
                awareness._CACHE.clear()
                awareness._SIGNALS.clear()
                first = self.row(self.now - timedelta(days=55))
                self.assertEqual(self.turn({"reply_to": first}).text, "")
                self.assertEqual(self.state()["journal"], [])
                self.assertEqual(self.state()["seen_milestones"], ["7d", "30d"])
                self.path.unlink()
                awareness._CACHE.clear()
                for group in (21, 22):
                    self.turn(delivered_on={"greeting_group": group})
                self.assertEqual(self.turn().text, "")
                self.assertEqual([e["text"] for e in self.state()["journal"]], expected)
                self.assertEqual(self.state()["last_seen_version"], version)
                self.assertEqual(self.state()["seen_release"], "3.5.0")

    def test_b04_voice_recovery_needs_two_failures_and_a_reported_outage(self):
        self.override(awareness, "_STARTED", new=self.now)
        self.turn()
        for _ in range(awareness.SPEECH_FAILURES):
            awareness.note_speech_failure()
        self.assertEqual(self.turn().text, "")
        self.now += timedelta(seconds=awareness.STARTUP_GRACE_S)
        awareness.note_speech_failure()
        self.assertEqual(self.turn().text, "")
        awareness.note_speech_success()
        self.assertEqual(self.turn().text, "")
        for _ in range(awareness.SPEECH_FAILURES):
            awareness.note_speech_failure()
        self.assertIn("speech service became unavailable", self.turn().text)
        awareness.note_speech_success()
        self.assertEqual(self.turn().text, "")
        self.assertEqual(self.state()["pending_deltas"], [])
        for _ in range(awareness.SPEECH_FAILURES):
            awareness.note_speech_failure()
        self.assertIn("speech service became unavailable",
                      self.turn(delivered_on={"greeting_group": 31}).text)
        awareness._SIGNALS.clear()
        self.assertEqual(self.turn().text, "")
        awareness.note_speech_success()
        self.assertIn("voice became available again",
                      self.turn(delivered_on={"greeting_group": 32}).text)
        self.assertEqual(self.turn().text, "")
        self.assertEqual([e["kind"] for e in self.state()["journal"]], ["voice", "voice"])

    def test_user_switching_voice_off_is_held_during_sensitive_turn(self):
        self.turn()
        self.vitals["voice"] = "off"
        with patch.object(self_judge.moment_recall, "sensitive_vector", return_value=True):
            self.assertEqual(self.turn(text="A sensitive moment").text, "")
        pending, = self.state()["pending_deltas"]
        self.assertFalse(pending["urgent"])
        prior_state = self.state()
        prior_state["pending_deltas"][0]["urgent"] = True
        awareness._write(self.path, prior_state)
        with patch.object(self_judge.moment_recall, "sensitive_vector", return_value=True):
            self.assertEqual(self.turn(text="Another sensitive moment").text, "")
        self.assertFalse(self.state()["pending_deltas"][0]["urgent"])
        self.assertIn("voice was switched off",
                      self.turn(delivered_on={"greeting_group": 41}).text)

    def test_pending_eviction_uses_priority_then_event_age_for_ten_mixed_items(self):
        self.turn()
        state = self.state()
        specifications = (
            ("upgrade", "Old release highlight", 90, False, True),
            ("voice", "Old urgent outage", 80, True, False),
            ("upgrade", "New maintenance", 10, False, False),
            ("milestone", "Oldest ordinary event", 60, False, False),
            ("voice", "New voice preference", 5, False, False),
            ("processor", "New processor", 8, False, False),
            ("memory", "Urgent recall outage", 40, True, False),
            ("upgrade", "New release highlight", 25, False, True),
            ("processor", "Second-oldest ordinary event", 45, False, False),
            ("voice", "Recent voice recovery", 1, False, False),
        )
        for kind, label, minutes, urgent, curated in specifications:
            awareness._add(state, kind, label, self.now - timedelta(minutes=minutes),
                           urgent=urgent, release_highlight=curated)
        awareness._write(self.path, state)
        self.turn()
        expected = [spec[1] for index, spec in enumerate(specifications) if index not in (3, 8)]
        self.assertEqual([e["text"] for e in self.state()["pending_deltas"]], expected)

    def test_fast_tab_does_not_erase_another_tabs_strain_before_delivery(self):
        self.turn()
        slow = copy_context()
        fast = copy_context()
        slow.run(awareness.note_line_ready, elapsed=awareness.STRAIN_S + 1, local=True)
        fast.run(awareness.note_line_ready, elapsed=awareness.STRAIN_S, local=False)
        self.assertIn("felt your local language support struggle", self.turn().text)
        self.assertIsNotNone(awareness._signals(self.path).strain)
        fast.run(awareness.note_line_ready, elapsed=0, local=False)

        @awareness.delivery_turn
        def deliver_from_other_tab():
            group = {"reply_to": self.row(conv=2)}
            note = awareness.prepare_prompt(conversation=2, group=group, timeout=400, web=False)
            self.assertIn("felt your local language support struggle", note.text)
            awareness.acknowledge(note.token, group)

        fast.run(deliver_from_other_tab)
        self.assertIsNone(awareness._signals(self.path).strain)
        self.assertEqual(self.turn().text, "")
        self.assertEqual([e["kind"] for e in self.state()["journal"]], ["strain"])
        self.now += timedelta(seconds=awareness.STRAIN_COOLDOWN_S)
        slow.run(awareness.note_line_ready, elapsed=awareness.STRAIN_S + 1, local=True)
        self.now += timedelta(seconds=awareness.STRAIN_TTL_S)
        self.assertEqual(self.turn().text, "")
        self.assertIsNone(awareness._signals(self.path).strain)

    def test_b07_cancelled_and_superseded_turns_release_without_acknowledging(self):
        import chat
        import reply_jobs

        self.turn()
        self.commit = SHA_B

        @awareness.delivery_turn
        def interrupted(error):
            candidate = self.prepare()
            self.assertTrue(candidate.token)
            raise error

        for error in (reply_jobs.Cancelled(), chat.GreetingSuperseded()):
            with self.assertRaises(type(error)) as caught:
                interrupted(error)
            self.assertIs(caught.exception, error)
            self.assertIsNone(awareness._signals(self.path).lease)
            self.assertEqual(self.state()["journal"], [])
        self.assertIn("maintenance", self.turn(delivered_on={"greeting_group": 41}).text)
        self.assertFalse(self.turn().text)
        self.assertEqual(len(self.state()["journal"]), 1)

    def test_b12_drain_mixed_deltas_in_priority_order_within_limits(self):
        self.turn()
        state = self.state()
        for kind, title, urgent in (
                ("upgrade", "Update was applied.", False), ("milestone", "Milestone arrived.", False),
                ("upgrade", "Maintenance was applied.", False), ("voice", "Voice recovered.", False),
                ("memory", "Recall went offline.", True), ("processor", "Processor changed.", False),
                ("strain", "Processing slowed.", False), ("glitch", "A reply failed.", True)):
            awareness._add(state, kind, title, self.now, urgent=urgent)
        expected = sorted(state["pending_deltas"], key=lambda e: not e["urgent"])
        awareness._write(self.path, state)
        for group in range(1, len(expected) + 1):
            if not self.state()["pending_deltas"]:
                break
            note = self.turn(delivered_on={"greeting_group": group})
            self.assertTrue(note.event_ids)
            self.assertLessEqual(len(note.event_ids), awareness.MAX_NEWS_ITEMS)
            self.assertLessEqual(awareness.context_window.count_text(note.text), awareness.LEGACY_NOTE_TOKENS)
        self.assertEqual([e["id"] for e in self.state()["journal"]], [e["id"] for e in expected])
        self.assertEqual(self.state()["pending_deltas"], [])

    def test_b13_sensitive_explicit_self_ask_gets_card_and_holds_update(self):
        self.turn()
        self.commit = SHA_B
        self.override(awareness.meaning, "cached_vector", return_value=[1.0])
        self.override(awareness.meaning, "available", return_value=True)
        self.override(awareness.meaning, "awareness_kind", return_value="self")
        self.override(awareness.meaning, "capability_request", return_value=None)
        self.override(self_judge.moment_recall, "sensitive_vector", return_value=True)
        note = self.turn(text="A sensitive moment and a question about your app")
        self.assertIn("You can talk with the user across separate chats.", note.card)
        self.assertNotIn("maintenance", note.text)
        self.assertIsNone(note.token)
        self.assertEqual([e["kind"] for e in self.state()["pending_deltas"]], ["upgrade"])

    def _card_with(self, version, kind, *, key=None, cached_tag=None, installed=None):
        state = {"snapshot": {**self.vitals, "version": version}, "first_met": None}
        checker = Mock()
        checker._read.return_value = {"release": {"tag": cached_tag}} if cached_tag else {}
        checker.installed_version.return_value = installed
        with patch.object(awareness.update_check, "UpdateCheck", return_value=checker):
            return awareness._card(state, (key, kind), self.now)

    def test_restart_with_vitals_reads_as_sentences(self):
        self.vitals.update(background="Qwen", voice="off", web=True)
        awareness._signals(self.path).sidecar = "available"
        self.turn()
        self.row(self.now - timedelta(minutes=1), role="assistant")
        self.override(awareness, "_STARTED", new=self.now)
        self.override(awareness.store, "load_ceremony_state", return_value="done")
        awareness._SIGNALS.clear()
        self.override(awareness, "_card_questions", return_value=((None, "vital"), True))
        text = self.turn().text
        self.assertIn("you came back online after a brief restart.", text)
        self.assertIn(f"Around {self.now:%d %b at %H:%M}, you were relying on Gemma", text)
        self.assertIn("You also had Qwen to help with routine memory work.", text)
        self.assertIn("Your voice was switched off, leaving you with text only.", text)
        self.assertIn("Your long-term recall was available.", text)
        self.assertIn("You had web access.", text)
        self.assertNotIn("System check", text)
        self.assertNotRegex(text, r"(?<!\d):")
        self.assertLessEqual(awareness.context_window.count_text(text), awareness._budget(None, awareness.CARD_SHARE))

    def test_vitals_distinguish_unknown_off_and_offline(self):
        card = self._card_with("3.5.0", "vital")
        self.assertIn("Your voice was enabled.", card)
        self.assertIn("couldn't tell yet whether your long-term recall was available.", card)
        self.assertIn("Your web access was off.", card)
        self.assertNotIn("routine memory work", card)
        self.vitals.update(voice="offline", memory="offline")
        card = self._card_with("3.5.0", "vital")
        self.assertIn("Your voice was offline.", card)
        self.assertIn("Your long-term recall was offline.", card)
        self.vitals.update(memory="off")
        self.assertIn("Your long-term recall was off.", self._card_with("3.5.0", "vital"))

    def test_card_always_states_the_running_version_first(self):
        for kind in ("self", "vital"):
            with self.subTest(kind=kind):
                card = self._card_with("3.5.0", kind)
                self.assertTrue(card.startswith("You are running version 3.5.0."))
                self.assertLessEqual(awareness.context_window.count_text(card), awareness._budget(None, awareness.CARD_SHARE))
        card = self._card_with("3.5.0", None, key="pc_files")
        self.assertTrue(card.startswith("You are running version 3.5.0."))
        # A capability that is available adds no card at all (no version-only card).
        self.assertEqual(self._card_with("3.5.0", None, key="chat"), "")
        self.assertNotRegex(awareness.SELF_CARD, r"\d")

    def test_screen_capability_card_says_she_cannot_see_the_screen(self):
        card = self._card_with("3.5.0", None, key="screen")
        self.assertIn("You cannot see the user's screen or camera live.", card)
        self.assertNotIn("You can talk with the user", card)  # not the self card
        self.assertNotIn("See the user's screen", self._card_with("3.5.0", "self"))  # planned: not listed

    def test_card_says_the_version_is_unknown_instead_of_guessing(self):
        for version in (None, "", "not a version"):
            with self.subTest(version=version):
                card = self._card_with(version, "self")
                self.assertTrue(card.startswith("Your running version is unknown."))
                self.assertNotIn("running version 3", card)

    def test_unjudged_turn_carries_the_lone_version_line(self):
        # Fix round 9 (run 5): right after a start the matcher cannot judge, no
        # card can be sent, and cloud brains guessed "3.4.x" from the history.
        self.override(awareness, "UNJUDGED_VERSION_LINE", new=True)
        line = "You are running version 3.4.0."
        note = self.turn(text="What version are you on now?")  # no vector: cannot judge
        self.assertEqual(note.card, line)
        self.assertEqual(note.text.count(line), 1)
        with patch.object(self_judge, "available", return_value=False):
            self.assertEqual(self.turn(mode="fresh").card, "")  # greetings answer no question

    def test_judged_turn_has_no_lone_version_line(self):
        self.override(awareness, "UNJUDGED_VERSION_LINE", new=True)
        no = self_judge.Judgement(self_judge.NONE, 0.9)
        with patch.object(self_judge, "asks_about_self", return_value=no), \
                patch.object(self_judge, "capability_request", return_value=no):
            note = self.turn(text="Nice weather today.")
        self.assertEqual(note.card, "")
        self.assertNotIn("version", note.text)
        self.assertEqual(self.turn(mode="fresh").card, "")  # greeting
        # A card already states the version: never a second line.
        with patch.object(self_judge, "asks_about_self", return_value=self_judge.Judgement("self", 0.9)), \
                patch.object(self_judge, "capability_request", return_value=no):
            note = self.turn(text="What are you?")
        self.assertTrue(note.card.startswith("You are running version 3.4.0."))
        self.assertIn("You can talk with the user across separate chats.", note.card)
        self.assertEqual(note.text.count("running version"), 1)
        # Switched off: the old behaviour.
        self.override(awareness, "UNJUDGED_VERSION_LINE", new=False)
        self.assertEqual(self.turn(text="What version are you on now?").card, "")

    def test_unjudged_line_says_unknown_without_a_version_file(self):
        self.override(awareness, "UNJUDGED_VERSION_LINE", new=True)
        self.version = None
        note = self.turn(text="Which version is this?")
        self.assertEqual(note.card, "Your running version is unknown.")
        self.assertNotIn("version 3", note.text)

    def test_card_names_running_version_and_newer_release_waiting(self):
        card = self._card_with("3.5.0", "self", cached_tag="3.6.0", installed="3.5.0")
        self.assertIn("You are running version 3.5.0.", card)
        self.assertIn("A release check had found version 3.6.0 available.", card)
        self.assertLess(card.index("3.5.0"), card.index("3.6.0"))
        self.assertLessEqual(awareness.context_window.count_text(card), awareness._budget(None, awareness.CARD_SHARE))

    def test_b15_corrupt_file_at_start_and_while_cached_reseeds_silently(self):
        self.version = "3.5.0b"
        self.row(self.now - timedelta(days=40))
        bad = self.path.with_suffix(".json.bad")
        for invalid in ("{", '{"unrecognized": true}'):
            with self.subTest(invalid=invalid):
                self.path.write_text(invalid, encoding="utf-8")
                scope = self.assertLogs(awareness.__name__, "WARNING") if not bad.exists() else self.assertNoLogs(
                    awareness.__name__, "WARNING")
                with scope:
                    self.assertEqual(self.turn().text, "")
                self.assertEqual(bad.read_text(encoding="utf-8"), invalid)
                self.assertEqual(self.state()["pending_deltas"], [])
                self.assertEqual(self.state()["seen_milestones"], ["7d", "30d"])
                self.assertEqual(self.state()["seen_release"], "3.5.0")

    def test_corrupt_reseed_keeps_untold_highlights_from_a_readable_bad_file(self):
        self.version = "3.5.0"
        first = self.row(self.now - timedelta(days=40))
        self.turn({"reply_to": first})
        tampered = self.state()
        untold = awareness._add(tampered, "upgrade", "Your system gained a Gallery.", self.now,
                                release_highlight=True)
        untold["offers"] = [{"reply_to": 3}]
        expired = awareness._add(tampered, "upgrade", "An expired highlight.", self.now,
                                 expires=self.now - timedelta(minutes=1), release_highlight=True)
        voice = awareness._add(tampered, "voice", "An old voice outage.", self.now, urgent=True)
        voice.update(channel="voice", before="enabled", after="offline")
        tampered["processor_ids"] = []  # makes the whole file invalid
        self.path.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertLogs(awareness.__name__, "WARNING"):
            self.turn()
        kept, = self.state()["pending_deltas"]
        self.assertEqual((kept["id"], kept["text"], kept["offers"]),
                         (untold["id"], untold["text"], [{"reply_to": 3}]))
        self.assertNotIn(expired["id"], json.dumps(self.state()))
        self.assertEqual(self.state()["seen_release"], "3.5.0")

    def test_corrupt_reseed_ignores_an_older_bad_file_and_ids_already_journaled(self):
        self.version = "3.5.0"
        first = self.row(self.now - timedelta(days=40))
        self.turn({"reply_to": first})
        old = self.state()
        told = awareness._add(old, "upgrade", "An old highlight told long ago.", self.now,
                              release_highlight=True)
        bad = self.path.with_suffix(".json.bad")
        bad.write_text(json.dumps(old), encoding="utf-8")
        # A corrupt file that cannot be set aside: the older .json.bad is not read.
        self.path.write_text("{", encoding="utf-8")
        real_replace = os.replace

        def replace(source, target):
            if str(target).endswith(".json.bad"):
                raise OSError("in use")
            return real_replace(source, target)

        with patch.object(awareness.os, "replace", side_effect=replace), \
                self.assertLogs(awareness.__name__, "WARNING"):
            self.turn()
        self.assertNotIn(told["id"], json.dumps(self.state()))
        # A file this load sets aside: an id its journal already has is skipped.
        tampered = self.state()
        again = awareness._add(tampered, "upgrade", "A highlight told before.", self.now,
                               release_highlight=True)
        fresh = awareness._add(tampered, "upgrade", "A highlight not told yet.", self.now,
                               release_highlight=True)
        tampered["journal"].append({**again, "delivered_on": {"reply_to": 2},
                                    "delivered_at": self.now.isoformat(), "result": "told"})
        tampered["processor_ids"] = []
        self.path.write_text(json.dumps(tampered), encoding="utf-8")
        self.turn()
        self.assertEqual([item["id"] for item in self.state()["pending_deltas"]], [fresh["id"]])
        self.assertEqual(awareness._SET_ASIDE, {})

    def test_hand_edited_state_with_invalid_fields_is_quarantined_and_reseeded(self):
        self.version = "3.5.0"
        first = self.row(self.now - timedelta(days=40))
        self.turn({"reply_to": first})
        bad = self.path.with_suffix(".json.bad")

        def missing_transition(state, key):
            event = awareness._add(state, "voice", "An old voice outage.", self.now, urgent=True)
            event.update(channel="voice", before="enabled", after="offline")
            del event[key]

        edits = {
            "seen_release": lambda state: state.update(seen_release=[]),
            "last_strain": lambda state: state.update(last_strain={"invalid": True}),
            "processor_ids": lambda state: state.update(processor_ids=[]),
            "event without before": lambda state: missing_transition(state, "before"),
            "event without after": lambda state: missing_transition(state, "after"),
        }
        for field, edit in edits.items():
            with self.subTest(field=field):
                tampered = self.state()
                edit(tampered)
                self.path.write_text(json.dumps(tampered), encoding="utf-8")
                logs = self.assertNoLogs if bad.exists() else self.assertLogs
                with logs(awareness.__name__, "WARNING"):
                    self.assertEqual(self.turn().text, "")
                self.assertEqual(json.loads(bad.read_text(encoding="utf-8")), tampered)
                self.assertEqual(self.state()["pending_deltas"], [])
                self.assertEqual(self.state()["seen_release"], "3.5.0")
                self.assertEqual(self.state()["seen_milestones"], ["7d", "30d"])

    def test_acknowledgement_keeps_offer_and_verdict_in_memory_when_cache_entry_is_missing(self):
        # Every ordinary offer now has a judge, so a failed write is logged
        # and kept in memory instead of failing the committed reply.
        self.turn()
        self.commit = SHA_B
        primary_error = PermissionError("state file could not be replaced")

        def fail_write(path, state):
            awareness._CACHE.pop(path, None)
            raise primary_error

        @awareness.delivery_turn
        def commit_then_fail():
            note = self.prepare()
            self.assertTrue(note.token)
            with patch.object(awareness, "_write", side_effect=fail_write) as write:
                awareness.acknowledge.__wrapped__(note.token, {"greeting_group": 55})
            self.assertEqual(write.call_count, 2)

        commit_then_fail()
        self.assertIn(self.path, awareness._UNSAVED_ACKS)
        self.assertEqual(self.turn().text, "")
        self.assertEqual(len(self.state()["journal"]), 1)
        self.assertNotIn(self.path, awareness._UNSAVED_ACKS)

    def test_b16_midnight_reaches_milestone_alongside_update_without_clock_time(self):
        rollover = self.now.replace(hour=0, minute=0)
        self.now = rollover - timedelta(days=7)
        self.turn({"reply_to": self.row()})
        self.now = rollover - timedelta(minutes=1)
        self.assertEqual(self.turn().text, "")
        self.now = rollover
        self.commit = SHA_B
        delivered = self.turn(delivered_on={"greeting_group": 51})
        events = self.state()["journal"]
        self.assertEqual([e["kind"] for e in events], ["upgrade", "milestone"])
        milestone = awareness._note_text([events[-1]])
        self.assertIn(f"On {rollover:%d %b}", milestone)
        self.assertNotRegex(milestone, r"\d{2}:\d{2}")
        self.assertTrue(delivered.text.endswith(milestone))
        self.assertEqual(self.turn().text, "")

    def test_pending_cap_prefers_urgent_and_expired_strain_is_discarded(self):
        self.turn()
        state = self.state()
        awareness._add(state, "strain", "Old strain.", self.now - timedelta(seconds=awareness.STRAIN_TTL_S))
        awareness._add(state, "voice", "Keep urgent.", self.now, urgent=True)
        for i in range(awareness.MAX_PENDING):
            awareness._add(state, "upgrade", f"Update {i} arrived.", self.now)
        awareness._write(self.path, state)
        self.turn()
        queued = self.state()["pending_deltas"]
        self.assertEqual(len(queued), awareness.MAX_PENDING)
        self.assertEqual(queued[0]["kind"], "voice")
        self.assertNotIn("Update 0 arrived.", [e["text"] for e in queued])
        self.assertNotIn("strain", [e["kind"] for e in queued])

    def test_stale_milestones_are_marked_seen_without_announcing(self):
        self.turn({"reply_to": self.row()})
        self.now += timedelta(days=7 + awareness.MILESTONE_FRESH_DAYS + 1)
        self.assertEqual(self.turn().text, "")
        self.assertIn("7d", self.state()["seen_milestones"])

    def test_processor_and_memory_round_trips_cancel_pending_deltas(self):
        awareness.note_sidecar_status("ok")
        self.turn()
        self.vitals["primary"] = "Qwen"
        awareness.note_sidecar_status("down")
        awareness.note_sidecar_status("error")
        self.assertEqual(len(self.turn().event_ids), 2)
        self.vitals["primary"] = "Gemma"
        awareness.note_sidecar_status("ok")
        self.assertEqual(self.turn().text, "")
        self.assertEqual(self.state()["pending_deltas"], [])

    def test_read_only_sqlite_timeout_leaves_the_turn_without_a_note(self):
        with patch.object(awareness.sqlite3, "connect", side_effect=sqlite3.OperationalError) as connect:
            self.assertEqual(self.turn().text, "")
        self.assertEqual(connect.call_args.kwargs["timeout"], awareness.SQLITE_TIMEOUT_S)
        self.assertTrue(connect.call_args.kwargs["uri"])
        self.assertTrue(connect.call_args.args[0].endswith("?mode=ro"))
        self.assertFalse(self.path.exists())

    def test_windows_replace_retry_and_failed_read_soft_fail(self):
        replace = awareness.os.replace
        trials = [PermissionError(), PermissionError()]

        def flaky(src, dest):
            if trials:
                raise trials.pop()
            return replace(src, dest)

        with patch.object(awareness.os, "replace", side_effect=flaky) as writer, \
                patch.object(awareness.time, "sleep") as sleep:
            self.assertEqual(self.turn().text, "")
            self.assertEqual(writer.call_count, awareness.REPLACE_ATTEMPTS)
            self.assertEqual(sleep.call_count, awareness.REPLACE_ATTEMPTS - 1)
        self.assertTrue(self.path.exists())
        self.path.write_text("{", encoding="utf-8")
        awareness._CACHE.clear()
        with self.assertLogs(awareness.__name__, level="WARNING") as logged:
            self.assertEqual(self.turn().text, "")
            self.assertEqual(self.turn().text, "")
        self.assertEqual(len(logged.output), 1)

    def test_unexpected_hook_failures_leave_plain_replies_available(self):
        with patch.object(awareness, "_vitals", side_effect=RuntimeError("settings error")), \
                self.assertLogs(awareness.__name__, level="WARNING") as logged:
            self.assertEqual(self.turn().text, "")
            self.assertEqual(awareness.status()["pending_deltas"], [])
            self.assertFalse(self.path.exists())
        self.assertEqual(len(logged.output), 1)

        @awareness.delivery_turn
        def body():
            return "answer"

        with patch.object(awareness, "setting_path", side_effect=RuntimeError("state path error")):
            self.assertEqual(body(), "answer")

    def test_cleanup_does_not_mask_the_callers_exception(self):
        original = TimeoutError("reply deadline")

        @awareness.delivery_turn
        def expired():
            awareness._TURN.get().token = "lease"
            raise original

        with patch.object(awareness, "_signals", side_effect=RuntimeError("lease cleanup error")), \
                self.assertLogs(awareness.__name__, level="WARNING") as logged:
            with self.assertRaises(TimeoutError) as caught:
                expired()
        self.assertIs(caught.exception, original)
        self.assertEqual(len(logged.output), 1)
        self.assertIsNone(awareness._TURN.get())

    def test_builtin_16k_upgrade_fits_full_release_with_header_and_no_timestamps(self):
        self.version = "3.7.0"
        self.turn()
        self.version = "3.7.1"
        note = self.sized(13832)  # exact 16K built-in ceiling
        highlights = awareness._latest_release("3.7.1")["highlights"]
        self.assertEqual(len(note.event_ids), len(highlights))
        self.assertTrue(note.has_upgrade)
        self.assertTrue(note.delivered_text.startswith(awareness.UPGRADE_HEADER + " "))
        self.assertEqual(note.delivered_text.count(awareness.UPGRADE_HEADER), 1)
        self.assertNotIn("Around ", note.delivered_text)
        for line in highlights:
            self.assertIn(line, note.delivered_text)

    def test_multi_version_jump_prioritizes_newest_release_first(self):
        self.version = "3.6.0"
        self.turn()
        self.version = "3.7.1"
        note = self.sized(13832)  # 16K built-in ceiling; 9 total highlights capped to 8
        latest = awareness._latest_release("3.7.1")["highlights"]
        for line in latest:
            self.assertIn(line, note.delivered_text)
        # All 4 v3.7.1 highlights appear first, before any earlier v3.7.0 highlight.
        self.assertGreaterEqual(len(note.event_ids), len(latest))
        latest_positions = [note.delivered_text.index(line) for line in latest]
        self.assertEqual(latest_positions, sorted(latest_positions))
        earlier = [h for h in awareness._latest_release("3.7.0")["highlights"] if h in note.delivered_text]
        for old_line in earlier:
            self.assertGreater(note.delivered_text.index(old_line), latest_positions[-1])

    def test_explicit_self_ask_sees_highlights_while_mention_judge_is_running(self):
        self.version = "3.7.0"
        self.turn()
        self.version = "3.7.1"
        held = self.sized(30000)
        self.assertEqual(len(held.event_ids), 4)
        signals = awareness._signals(self.path)
        for eid in held.event_ids:
            signals.judging[eid] = 1
        signals.lease = None
        self.override(awareness, "_card_questions", return_value=((None, "self"), True))
        self.override(awareness.update_check, "UpdateCheck", return_value=Mock(installed_version=lambda: None,
                                                                               _read=lambda: {}))
        card = self.sized(30000)
        for line in awareness._latest_release("3.7.1")["highlights"]:
            self.assertIn(line, card.card)
        # Sensitive-moment holdback still suppresses them even while judging.
        self.override(self_judge.moment_recall, "sensitive_vector", return_value=True)
        sensitive = self.turn(text="I feel awful, what changed in you?")
        for line in awareness._latest_release("3.7.1")["highlights"]:
            self.assertNotIn(line, sensitive.card)

    def test_explicit_self_ask_replay_while_judging_never_duplicates_highlights(self):
        self.version = "3.7.0"
        self.turn()
        self.version = "3.7.1"
        self.override(awareness, "_card_questions", return_value=((None, "self"), True))
        self.override(awareness.update_check, "UpdateCheck", return_value=Mock(installed_version=lambda: None,
                                                                               _read=lambda: {}))
        group = {"reply_to": 77}

        @awareness.delivery_turn
        def offer_once():
            note = awareness.prepare_prompt(conversation=1, group=group, timeout=400,
                                            web=False, user_text="What's new?", ceiling=30000)
            awareness.acknowledge(note.token, group, "ja", "en")
            return note

        # Hold the mention judge open so signals.judging still holds the offered IDs.
        with patch.object(awareness, "_start_judgment", lambda *a, **k: None):
            first = offer_once()
        self.assertTrue(first.event_ids)
        self.assertTrue(set(first.event_ids) <= set(awareness._signals(self.path).judging))

        @awareness.delivery_turn
        def replay_while_judging():
            return awareness.prepare_prompt(conversation=1, group=group, timeout=400,
                                            web=False, user_text="What's new?", ceiling=30000,
                                            reserve=False)

        replayed = replay_while_judging()
        for line in awareness._latest_release("3.7.1")["highlights"]:
            self.assertEqual(replayed.text.count(line), 1)

    def test_fresh_non_letter_note_gets_greeting_cue_while_personal_letter_does_not(self):
        self.row()
        self.fresh_record([{"id": "plain-news", "text": "You gained a fresh tweak."}])
        plain = self.sized(16000)
        self.assertTrue(plain.has_upgrade)
        self.assertFalse(plain.letter)
        self.assertNotIn(awareness.UPGRADE_HEADER, plain.delivered_text)

        self.fresh_record([{"id": "letter-news", "text": "You gained a feature.",
                            "from": "Author", "message": "Hi there!"}])
        letter = self.sized(16000)
        self.assertFalse(letter.has_upgrade)
        self.assertTrue(letter.letter)

    def test_multi_version_jump_keeps_releases_contiguous_ahead_of_milestone(self):
        self.version = "3.6.0"
        self.turn()
        self.version = "3.7.1"
        self.turn()
        state = self.state()
        awareness._add(state, "milestone", "It had been 7 days since you first talked.", self.now)
        awareness._write(self.path, state)
        note = self.sized(64000)
        milestone_pos = note.delivered_text.find("It had been 7 days")
        if milestone_pos != -1:
            for line in awareness._latest_release("3.7.1")["highlights"]:
                self.assertLess(note.delivered_text.index(line), milestone_pos)


class _AwarenessAppTests(_FreshAppTests):
    def override(self, module, name, **kwargs):
        p = patch.object(module, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def setUp(self):
        super().setUp()
        self.override(awareness.store, "PATH_TO_MEMORY",
                      new=str(Path(self.directory.name) / "awareness-test.sqlite"))
        self.override(awareness, "_CACHE", new={})
        self.override(awareness, "_SIGNALS", new={})
        self.override(awareness, "_FAILED_PATHS", new=set())
        self.override(awareness, "_UNSAVED_ACKS", new=set())
        self.override(awareness, "_SET_ASIDE", new={})

    def assertJudgeBudget(self, timeout):
        self.assertGreater(timeout, 0)
        self.assertLessEqual(timeout, self_judge.JUDGE_WAIT_S)


class StatusAndPromptTests(_AwarenessAppTests):
    def test_b20_status_is_local_read_only_and_projects_settings(self):
        path = awareness.setting_path()
        self.override(awareness, "_version_snapshot", return_value=("3.5.0", SHA_A))
        self.override(awareness.builtin_llm, "active", return_value=False)
        self.override(awareness.chatgpt_llm, "active", return_value=False)
        model_path = path.with_name("test-model.txt")
        web_path = path.with_name("test-web.txt")
        self.override(awareness.store, "PATH_TO_LLM_MODEL", new=str(model_path))
        self.override(awareness.store, "PATH_TO_WEB_ACCESS", new=str(web_path))
        self.override(awareness.helper_llm, "effective_mode", return_value="custom_server")
        self.override(awareness.helper_llm, "load_raw", return_value={
            "model": "https://private.example/model", "api_key": "dummy-secret",
            "server_url": "https://private.example/server",
        })
        self.override(awareness.voice_engine, "is_enabled", return_value=False)
        route = "/self-awareness/status"
        local = self.client.get(route)
        self.assertEqual(local.status_code, 200)
        self.assertIn("no-store", local.headers["Cache-Control"])
        self.assertEqual(set(local.json), {
            "version", "commit", "snapshot", "pending_deltas", "vital_signs",
            "journal", "preview_text", "avatar_hint",
        })
        self.assertIsNone(local.json["avatar_hint"])
        self.assertEqual(local.json["snapshot"], {})
        self.assertEqual(local.json["vital_signs"]["primary"], "a local/custom processor")
        self.assertEqual(local.json["vital_signs"]["background"], "a local/custom processor")
        self.assertFalse(path.exists())
        self.assertFalse(model_path.exists())
        self.assertFalse(web_path.exists())
        self.assertEqual(awareness._SIGNALS, {})
        self.assertEqual(awareness._CACHE, {})
        self.assertEqual(self.client.get(route, headers={"X-Forwarded-For": "100.64.0.7"}).status_code, 403)
        self.assertEqual(self.client.get(route, environ_overrides={"REMOTE_ADDR": "192.0.2.12"}).status_code, 403)
        self.assertEqual(self.client.get(route, headers={"Origin": "https://bad.example"}).status_code, 403)
        state = awareness._seed("3.5.0", SHA_A, local.json["vital_signs"])
        path.write_text(json.dumps(state), encoding="utf-8")
        model_path.write_text("C:/secret/assistant.gguf", encoding="utf-8")
        signals = awareness._signals(path)
        holder = awareness._Turn(path)
        signals.lease = awareness._Lease("lease", 100, (), "", ref(holder))
        before = path.read_bytes()
        again = self.client.get(route)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json["snapshot"], state["snapshot"])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(signals.lease.token, "lease")
        self.assertEqual(awareness._CACHE, {})
        body = again.get_data(as_text=True)
        for secret in ("C:/secret", "https://private", "dummy-secret", "gguf", "lease"):
            self.assertNotIn(secret, body)

    def test_prompt_sites_and_static_greeting(self):
        chat, store = self.chat, self.memory
        wire = []
        mode = "typed"
        timing = {"role": "system", "content": "AWARENESS TEST TIMING"}
        jps, eng = "こんにちは、今日は穏やかね。", "Hello. It's quiet today."
        client = SimpleNamespace()
        client.with_structured_output = lambda *a, **k: client
        client.bind_tools = lambda *a, **k: client

        def context(*args, **kwargs):
            return chat.context_window.HistoryDraft(
                1, [{"role": "user", "content": "Hello there", "_window_ids": (1,)}],
                None, proactive=kwargs.get("proactive", False))

        def invoke(_client, messages, **_kwargs):
            wire.append(messages)
            if mode == "edit":
                return SimpleNamespace(content=jps)
            if mode in ("greeting", "touch"):
                return SimpleNamespace(content="", tool_calls=[{
                    "name": "AmadeusPack",
                    "args": {"assistant_reply_JPS": jps, "assistant_reply_ENG": eng},
                }])
            if mode == "voice":
                return chat.AmadeusReply(assistant_reply_JPS=jps)
            return chat.AmadeusPack(assistant_reply_JPS=jps, assistant_reply_ENG=eng)

        for module, name, value in (
                (chat.inner_thoughts, "is_on", lambda: False),
                (chat, "_reply_llm", lambda **_: client),
                (chat, "_translation_llm", lambda *a, **k: client),
                (chat, "get_llm", lambda *a, **k: client),
                (chat, "_is_local", lambda _: mode == "edit"),
                (chat, "_invoke_reply_model", invoke),
                (chat, "_finalize", lambda pack, _: pack),
                (chat, "_ensure_japanese_jps", lambda line, _: line),
                (chat, "_display_is_japanese", lambda: False),
                (chat, "_display_line_ok", lambda *a: True),
                (chat, "_right_now_note", lambda: True),
                (chat, "_append_only_server", lambda: False),
                (chat, "_reply_recall", lambda *a, **k: None),
                (chat, "_reply_memory_block", lambda *a, **k: None),
                (chat.cross_tab, "catch_up_block", lambda *_: None),
                (chat.attachments, "picture_index_message", lambda *_: None),
                (chat.attachments, "with_pictures", lambda messages, *a, **k: messages),
                (chat.attachments, "note_reaction", lambda *_: None),
                (store, "build_prompt_messages", context),
                (store, "load_internal_context", lambda **_: timing),
                (store, "load_web_access", lambda: False),
                (store, "load_character_book_messages", lambda _: []),
                (store, "latest_user_message_id", lambda _: 0),
                (store, "append_greeting_if_quiet", lambda *a, **k: 10),
                (awareness.meaning, "available", lambda: False),
        ):
            self.override(module, name, new=value)
        prepare = self.override(awareness, "prepare_prompt", return_value=awareness.PromptNote(
            SYSTEM_NOTE, "delivery-token", SYSTEM_NOTE))
        acknowledge = self.override(awareness, "acknowledge")
        # Keep an eligible scope around every entry point, including those
        # where the dynamic block must remain excluded.
        for name, fn, expected in (
                ("typed", lambda: chat.getResponsePacked(context(), timing), True),
                ("voice", lambda: chat.getResponsePackedVoiceFirst(context(), timing), True),
                ("greeting", lambda: chat.generate_greeting(conversation_id=1), True),
                ("touch", lambda: chat.generate_touch_pack(
                    1, lambda *revision: None if revision else (0, "A quick tap"),
                    chat.time.monotonic() + 30), False),
                ("attach", lambda: chat._attach_line(1, context(), "picture shared", timing), False),
                ("edit", lambda: chat.voice_line_for_edit("Edited", "Previous question"), False),
        ):
            with self.subTest(prompt=name):
                mode = name
                wire.clear()
                prepare.reset_mock()
                awareness.delivery_turn(fn)()
                self.assertTrue(wire)
                system = "\n\n".join(message["content"] for message in wire[-1]
                                     if message["role"] == "system")
                self.assertEqual(SYSTEM_NOTE in system, expected)
                self.assertEqual(prepare.called, expected)
                if expected:
                    # The note is the end of the prompt, after the timing block.
                    self.assertGreater(system.index(SYSTEM_NOTE), system.index(timing["content"]))
                    self.assertIn(SYSTEM_NOTE, wire[-1][-1]["content"])
                    self.assertNotIn(SYSTEM_NOTE, wire[-1][0]["content"])
        acknowledge.assert_called_once_with("delivery-token", {"greeting_group": 10}, jps, eng)
        mode = "greeting"
        self.override(store, "compute_greeting_situation", return_value={"situation": "continuous"})
        self.override(chat, "_greeting_time_lie_check", return_value="contradiction")
        self.override(chat, "_greeting_correction_line", return_value="Correct the greeting.")
        self.override(chat, "_greeting_fallback_pack", return_value=chat.AmadeusPack(
            assistant_reply_JPS="おはよう。", assistant_reply_ENG="Good morning."))
        self.override(chat, "_greeting_timing_log_line", return_value="")
        pack, _, _ = chat.generate_greeting(conversation_id=1)
        self.assertIsNone(pack._awareness_token)
        acknowledge.assert_called_with(None, {"greeting_group": 10}, "おはよう。", "Good morning.")

    def test_generated_pack_needs_actual_prompt_text_for_delivery(self):
        chat = self.chat
        pack = chat.AmadeusPack(assistant_reply_JPS="こんにちは。", assistant_reply_ENG="Hello.")
        note = awareness.PromptNote(SYSTEM_NOTE, "token", SYSTEM_NOTE)
        draft = chat.context_window.HistoryDraft(1, [], None)
        draft.last_history = chat.context_window.PromptHistory(1, [
            {"role": "system", "content": "The actual prompt lost the note."}], ())
        before_budgeting = [{"role": "system", "content": SYSTEM_NOTE, "_window_owner": draft}]
        self.assertIsNone(chat._with_prompt_ids(pack, before_budgeting, note)._awareness_token)
        draft.last_history.messages[0]["content"] = SYSTEM_NOTE
        self.assertEqual(chat._with_prompt_ids(pack, before_budgeting, note)._awareness_token, "token")

    def test_prompt_helpers_keep_original_messages_on_unexpected_failure(self):
        chat = self.chat
        messages = [{"role": "system", "content": "TIMING"}]
        history = chat.context_window.PromptHistory(1, messages, ())
        broken = SimpleNamespace(resolve=lambda: object())
        request = chat._ReplyAwareness(SimpleNamespace(), 1, "", False)
        self.assertEqual(request.resolve().text, "")
        self.assertIs(chat._plan_with_awareness(history, messages, None, 100, None, None, False,
                                                (("right_now", ""), broken), {}), history)


class DeliveryOverlapTests(_AwarenessAppTests):
    """Exercise prompt and save entry points with one in-process model double."""

    def setUp(self):
        super().setUp()
        chat, store = self.chat, self.memory
        self.conv = store.load_active_conversation()
        # These tests read the newest prompt and thread: no thought after a reply.
        self.override(chat.inner_thoughts, "is_on", return_value=False)
        self.now = datetime.now().astimezone()
        self.version, self.commit = "3.4.0", SHA_A
        self.mode, self.local, self.display = "typed", False, "en"
        self.line = "Hello. It's quiet today."
        self.japanese = "こんにちは、今日は穏やかね。"
        self.wire = []
        self.vectors = {}
        self.meaning_enabled = True
        self.model_delay = 0
        self.mono = 100.0
        self.model = SimpleNamespace()
        self.model.with_structured_output = lambda *a, **k: self.model
        self.model.bind_tools = lambda *a, **k: self.model
        self.model.bind = lambda *a, **k: self.model
        self.timing = {"role": "system", "content": "TEST TIMING"}
        self.memory_text = ""
        self.search_text = ""
        self.last_diagnostic = None
        self.last_plan = None
        self.said = True
        plan_history = chat.context_window.plan_history

        def plan(messages, owner, ceiling, **kwargs):
            result = plan_history(messages, owner, ceiling, **kwargs)
            self.last_plan = (result, kwargs.get("schema"))
            return result

        for module, name, value in (
                (awareness, "_now", lambda: self.now),
                (awareness, "_STARTED", self.now - timedelta(hours=1)),
                (awareness, "_version_snapshot", lambda: (self.version, self.commit)),
                # Delivered notes are judged at once: `self.said` (True = the
                # reply mentioned it, None = the judge could not answer).
                (awareness, "_start_judgment", awareness._judge_offers),
                (self_judge, "reply_mentions_many", lambda notes, *_, **__: [
                    None if self.said is None else self_judge.Judgement(self.said, 1.0) for _ in notes]),
                (awareness, "question_vector", lambda _text: None),
                (awareness, "_vitals", lambda signals, web: {
                    "primary": "Gemma", "background": None, "voice": "enabled",
                    "memory": signals.sidecar, "web": bool(web)}),
                (awareness.update_check, "_on_main_or_packaged", lambda *_: True),
                (awareness.meaning, "available", lambda: self.meaning_enabled),
                (awareness.meaning, "cached_vector", lambda text: self.vectors.get(text)),
                (awareness.meaning, "awareness_kind",
                 lambda text, *, vector: "self" if vector == [1.0] else None),
                (awareness.meaning, "capability_request", lambda *a, **k: None),
                (self_judge.moment_recall, "sensitive_vector", lambda *_: False),
                (chat, "_reply_llm", lambda **_: self.model),
                (chat, "_translation_llm", lambda *a, **k: self.model),
                (chat, "get_llm", lambda *a, **k: self.model),
                (chat, "_is_local", lambda _: self.local),
                (chat, "_invoke_reply_model", self.invoke),
                (chat, "_finalize", lambda pack, _: pack),
                (chat, "_ensure_english", lambda pack, _: pack),
                (chat, "_display_line_ok", lambda *a: True),
                (chat, "_translate_reply_en", lambda *a, **k: self.line),
                (chat, "_right_now_note", lambda: True),
                (chat, "_append_only_server", lambda: False),
                (chat, "_reply_recall", self.recall),
                (chat, "_save_memory_turn", lambda *a, **k: None),
                (chat, "_note_reply_feelings", lambda: None),
                (chat, "maybe_schedule_trust_rescore", lambda: None),
                (chat.context_window, "encoding_for", lambda _: None),
                (chat.context_window, "plan_history", plan),
                (chat.recall_diag, "emit", self.capture_diagnostic),
                (chat.cm_bridge, "fetch_memory_block", self.fetch_memory),
                (chat.cross_tab, "catch_up_block", lambda *_: None),
                (chat.attachments, "picture_index_message", lambda *_: None),
                (chat.attachments, "with_pictures", lambda messages, *a, **k: messages),
                (chat.attachments, "note_reaction", lambda *_: None),
                (chat.display_lang, "get", lambda: self.display),
                (chat.stats, "load_stat", lambda *_: 50),
                (chat.stats, "record_trust_peak", lambda *_: 50),
                (chat.feelings, "feelings_line", lambda **_: ""),
                (chat.concerns, "prompt_line", lambda *a, **k: ""),
                (chat.ja_voice, "build_voice_rules", lambda: {"role": "system", "content": "VOICE"}),
                (chat.ja_voice, "build_closeness_context", lambda *_: {
                    "role": "system", "content": "CLOSENESS"}),
                (store, "load_default_personality_messages",
                 lambda: [{"role": "system", "content": "PERSONALITY"}]),
                (store, "load_internal_context", lambda **_: self.timing),
                (store, "load_web_access", lambda: False),
                (store, "load_ceremony_state", lambda: "done"),
                (store, "load_character_book_messages", lambda _: []),
                (chat, "_greeting_time_lie_check", lambda *a: None),
        ):
            self.override(module, name, new=value)

    def capture_diagnostic(self, diagnostic):
        self.last_diagnostic = diagnostic

    def fetch_memory(self, _conversation, *, query=None, meta_out=None, **kwargs):
        if meta_out is not None:
            meta_out.update(status="ok" if self.memory_text else "empty", chars=len(self.memory_text))
            if query in self.vectors:
                meta_out["typed_query_vector"] = self.vectors[query]
        return {"role": "system", "content": self.memory_text} if self.memory_text else None

    def recall(self, context, query, conversation_id):
        if not self.search_text:
            return None

        def search(*a, **k):
            context.reply_recall.last_diag = {"outcome": "hit", "anchor_id": 21}
            block = {"role": "system", "content": self.search_text}
            if getattr(self, "reserve_recall", None):
                block["_window_release_recall"] = self.reserve_recall()
            return block

        context.reply_recall = SimpleNamespace(last_diag=None)
        return {"role": "system", "_window_recall": search}

    def invoke(self, _client, messages, **kwargs):
        self.wire.append(messages)
        self.mono += self.model_delay
        if self.local or self.mode == "edit":
            return SimpleNamespace(content=self.japanese)
        if self.mode == "voice":
            return self.chat.AmadeusReply(assistant_reply_JPS=self.japanese)
        if self.mode in ("greeting", "touch"):
            return SimpleNamespace(content="", tool_calls=[{
                "name": "AmadeusPack",
                "args": {"assistant_reply_JPS": self.japanese, "assistant_reply_ENG": self.line},
            }])
        pack = self.chat.AmadeusPack(assistant_reply_JPS=self.japanese, assistant_reply_ENG=self.line)
        pack._static_line = self.mode == "static"
        return pack

    def say(self, text):
        self.wire.clear()
        return self.chat.getOutputPacked(text, conversation_id=self.conv)

    @awareness.delivery_turn
    def direct_prompt(self, text):
        self.wire.clear()
        draft = self.chat.context_window.HistoryDraft(
            self.conv, [{"role": "user", "content": text}], None)
        pack = self.chat.getResponsePacked(draft, self.timing)
        return pack, draft

    def system(self):
        self.assertTrue(self.wire)
        return "\n\n".join(m["content"] for m in self.wire[-1] if m["role"] == "system")

    def state(self):
        return json.loads(awareness.setting_path().read_text(encoding="utf-8"))

    def pend_update(self):
        self.say("First typed message")
        self.commit = SHA_B
        self.direct_prompt("Check for observations")
        self.assertTrue(self.state()["pending_deltas"])

    def queue_judges(self, scores=None):
        queued = []
        self.override(awareness, "_start_judgment", new=lambda *args: queued.append(args))
        self.override(self_judge, "reply_mentions_many", new=REPLY_MENTIONS_MANY)
        if scores is not None:
            # Each note line scores the same against both reply lines.
            self.override(awareness.meaning, "response_line_similarities", side_effect=[
                (values if values is None else [(v, v) for v in values], reason)
                for values, reason in scores])
        return queued

    def test_greeting_replans_smaller_before_leasing_and_legacy_uses_default(self):
        self.say("Seed")
        state = self.state()
        for index in range(4):
            awareness._add(state, "upgrade", str(index) + "x" * 190, self.now)
        awareness._write(awareness.setting_path(), state)
        chat, window = self.chat, self.chat.context_window
        history = window.PromptHistory(self.conv, [{"role": "user", "content": "Arrival"}], ())

        @awareness.delivery_turn
        def fit():
            request = chat._ReplyAwareness(None, self.conv, "", False, greeting=("wake", 10))
            with patch.object(window, "plan_history", side_effect=[window.PromptTooLarge(), history]):
                result = chat._fit_awareness(history, [], None, 64000, None, None, False,
                                             ("user", ""), request, {})
            self.assertEqual(len(request.note.event_ids), 2)
            self.assertIn(request.note.delivered_text, result.messages[-1]["content"])
            awareness.acknowledge(request.note.token, {"greeting_group": 10})

        @awareness.delivery_turn
        def legacy():
            request = chat._ReplyAwareness(None, self.conv, "", False, greeting=("wake", 11))
            self.assertEqual(len(request.resolve().event_ids), 1)

        fit()
        self.assertEqual(len(self.state()["journal"]), 2)
        self.assertEqual(len(self.state()["pending_deltas"]), 2)
        self.assertFalse(any("offers" in item for item in self.state()["pending_deltas"]))
        legacy()

    def test_note_fits_a_long_japanese_history_with_every_counter(self):
        # Live 2026-12-12 (built-in, ceiling 13.8k): the sent pieces were never
        # measured, the 2-tokens-per-character estimate said 21-25k against a
        # real 8.3k, and the note never fitted. Room is now kept for the note
        # with the planner's own counter, so it fits whatever counter is used.
        self.pend_update()
        chat, window = self.chat, self.chat.context_window
        ceiling = 13800
        lines = ["今日は駅前のカフェで少し休んだよ。", "そうなの？ゆっくりできた？",
                 "うん、新しいケーキを試したの。", "いいわね、また話を聞かせて。"]
        history = []
        for index in range(1500):
            for role, offset in (("user", 0), ("assistant", 1)):
                history.append({"role": role, "content": lines[(2 * index + offset) % 4],
                                "_window_exchange": index, "_window_ids": (2 * index + offset + 1,)})
        history.append({"role": "user", "content": "次の話です。", "_window_ids": (3001,)})

        def real_count(text):
            return max(1, int(len(text) * 0.8))  # ~2.5x below the estimate for Japanese

        def tokenize(_url, *, json, **_kwargs):
            return SimpleNamespace(raise_for_status=lambda: None,
                                   json=lambda: {"tokens": list(range(real_count(json["content"])))})

        offline = SimpleNamespace(side_effect=window.requests.ConnectionError("no server"))
        cloud = SimpleNamespace(encode_ordinary=lambda text: list(range(real_count(text))))
        counters = {
            "local, counts unknown (estimate)": ("local", offline),
            "local, measured": ("local", SimpleNamespace(side_effect=tokenize)),
            "cloud, no tokenizer (estimate)": (None, None),
            "cloud, tokenizer": (cloud, None),
        }

        @awareness.delivery_turn
        def check(encoding, right_now):
            note = awareness.prepare_prompt(conversation=self.conv, group={}, timeout=400,
                                            web=False, reserve=False)
            self.assertEqual(len(note.event_ids), 1)
            draft = window.HistoryDraft(self.conv, [dict(m) for m in history], None)
            request = chat._ReplyAwareness(draft, self.conv, "次の話です。", False, note=note)
            messages = chat._ordered_prompt(chat._PLAIN_RULES_JA, chat.NO_WEB_BLOCK, [
                {"role": "system", "_window_awareness": request}, self.timing,
            ], draft, right_now=right_now)
            slot = messages[0]["_window_awareness"]
            recorded = {}
            first = window.plan_history(chat._with_renderers(messages, chat._recorder(recorded)),
                                        draft, ceiling, encoding=encoding, builtin=True)
            planned = chat._plan_with_awareness(first, messages, draft, ceiling, None, encoding,
                                                True, slot, recorded)
            self.assertIn(note.text, planned.messages[-1]["content"])
            self.assertNotIn(note.text, planned.messages[0]["content"])
            self.assertEqual(planned.messages[0], first.messages[0])
            self.assertTrue(request.note.token)
            self.assertLessEqual(len(planned.verbatim_message_ids), len(first.verbatim_message_ids))
            self.assertIn(3001, planned.verbatim_message_ids)
            check_encoding = (window._LocalTokenizer("http://tokenizer.test", "local")
                              if isinstance(encoding, window._LocalTokenizer) else encoding)
            with patch.object(window, "_token_counts", new=OrderedDict()):
                total = window.REQUEST_FRAMING + sum(window.message_cost(m, check_encoding)
                                                     for m in planned.messages)
            self.assertLessEqual(total, ceiling)

        for name, (kind, post) in counters.items():
            for right_now in (True, False):
                with self.subTest(counter=name, right_now=right_now), \
                        patch.object(window, "_token_counts", new=OrderedDict()), \
                        patch.object(window.requests, "post", **(vars(post) if post else {})), \
                        patch.object(window, "TOKENIZE_BUDGET_SECONDS", 60):
                    encoding = (window._LocalTokenizer("http://tokenizer.test", "local")
                                if kind == "local" else kind)
                    check(encoding, right_now)

    def test_meaning_warm_up_with_a_ready_vector_warms_the_examples_within_the_reply(self):
        # Right after a start the memory fetch already gives the message's
        # vector, but the examples are not warm yet: fetch them now (bounded).
        question = "What can you do in this application?"
        self.meaning_enabled = False
        self.vectors[question] = [1.0]
        calls = []

        def warm():
            calls.append(question)
            self.meaning_enabled = True
            return True

        with patch.object(awareness, "warm_examples", side_effect=warm), \
                patch.object(awareness, "question_vector", side_effect=AssertionError):
            self.direct_prompt(question)
        self.assertEqual(calls, [question])
        self.assertIn("You can talk with the user across separate chats.", self.wire[-1][-1]["content"])

    def test_available_embedder_fills_a_missing_question_vector_with_bounded_wait(self):
        question = "What can you do in this application?"
        with patch.object(awareness, "question_vector", new=QUESTION_VECTOR), \
                patch.object(awareness.meaning, "_recent_vecs", new={}), \
                patch.object(awareness.meaning, "_embed_vectors", return_value=[[1.0]]) as embed:
            self.direct_prompt(question)
        # The wait is what is left of the total budget, so a fine-grained clock
        # (Linux) gives a hair under the full value (GitHub run 2026-12-17).
        embed.assert_called_once()
        (texts, wait), options = embed.call_args
        self.assertEqual(texts, [question])
        self.assertTrue(0 < wait <= awareness.AWARENESS_EMBED_WAIT_S, wait)
        self.assertEqual(options, {"background": False, "report_busy": True})
        self.assertIn("You can talk with the user across separate chats.", self.system())

    def test_unavailable_embedder_never_waits_for_a_question_vector(self):
        self.meaning_enabled = False
        with patch.object(awareness.meaning, "ENABLED", False), \
                patch.object(awareness, "question_vector", side_effect=AssertionError) as fetch, \
                patch.object(awareness.meaning, "_embed_vectors") as embed, \
                patch.object(self.chat, "time", SimpleNamespace(monotonic=lambda: self.mono)):
            before = self.mono
            self.direct_prompt("What can you do in this application?")
            self.assertLess(self.mono - before, 0.1)
        fetch.assert_not_called()
        embed.assert_not_called()
        self.assertNotIn("You can talk with the user across separate chats.", self.system())

    def test_recall_reporting_sidecar_down_skips_question_wait_even_with_warm_examples(self):
        def down(_conversation, *, meta_out, **_kwargs):
            meta_out["status"] = "down"
            return None

        with patch.object(self.chat.cm_bridge, "fetch_memory_block", side_effect=down), \
                patch.object(awareness, "question_vector", side_effect=AssertionError) as fetch:
            self.direct_prompt("What can you do in this application?")
        fetch.assert_not_called()
        self.assertNotIn("You can talk with the user across separate chats.", self.system())

    def test_question_embed_timeout_logs_once_and_preserves_pending_updates(self):
        self.pend_update()
        with patch.object(awareness, "question_vector", new=QUESTION_VECTOR), \
                patch.object(awareness.meaning, "_recent_vecs", new={}), \
                patch.object(awareness.meaning, "_embed_vectors", side_effect=TimeoutError), \
                self.assertLogs(awareness.__name__, "WARNING") as logs:
            self.direct_prompt("First question")
            self.direct_prompt("Second question")
        self.assertEqual(len(logs.output), 1)
        self.assertIn("maintenance update", self.system())

    def test_typed_note_is_told_only_after_a_background_mention(self):
        self.pend_update()
        checked = self.override(awareness.meaning, "response_line_similarities",
                                return_value=([(self_judge.SAID_MIN, self_judge.SAID_MIN)], None))
        queued = self.queue_judges()
        _, user_id, _, _ = self.say("A typed reply")
        event, = self.state()["pending_deltas"]
        self.assertEqual(event["offers"], [{"reply_to": user_id}])
        self.assertEqual(self.state()["journal"], [])
        awareness._judge_offers(*queued.pop())
        checked.assert_called_once()
        self.assertEqual(checked.call_args.args, (
            [self.japanese, self.line, "Hello.", "It's quiet today."], [event["text"]]))
        self.assertJudgeBudget(checked.call_args.kwargs["timeout"])
        entry, = self.state()["journal"]
        self.assertEqual(entry["result"], "told")
        self.say("A new question")
        self.assertNotIn("maintenance update", self.system())

    def test_unsaid_note_reoffers_then_drops_quietly_at_limit(self):
        self.pend_update()
        queued = self.queue_judges(scores=[([0.0], None)] * awareness.MAX_OFFERS)
        groups = []
        for offer in range(awareness.MAX_OFFERS):
            _, user_id, _, _ = self.say(f"Question {offer}")
            groups.append({"reply_to": user_id})
            event, = self.state()["pending_deltas"]
            self.assertEqual(event["offers"], groups)
            self.assertIn("maintenance update", self.system())
            awareness._judge_offers(*queued.pop())
        self.assertEqual(self.state()["pending_deltas"], [])
        entry, = self.state()["journal"]
        self.assertEqual((entry["result"], entry["offers"]), ("offered_not_said", groups))
        self.say("A question after the limit")
        self.assertNotIn("maintenance update", self.system())

    def _judge_cannot_ever_answer(self, reason):
        # Sidecar off/down: no judge will come, so the note is never repeated.
        self.pend_update()
        queued = self.queue_judges(scores=[(None, reason)])
        _, user_id, _, _ = self.say(f"The embedder is {reason} after this reply")
        awareness._judge_offers(*queued.pop())
        entry, = self.state()["journal"]
        self.assertEqual((entry["result"], entry["offers"]), ("told", [{"reply_to": user_id}]))
        self.assertEqual(self.state()["pending_deltas"], [])
        self.say("The next question")
        self.assertNotIn("maintenance update", self.system())

    def test_sidecar_down_at_judgment_counts_as_told_after_one_offer(self):
        self._judge_cannot_ever_answer("down")

    def test_embedder_off_at_judgment_counts_as_told_after_one_offer(self):
        self._judge_cannot_ever_answer("off")

    def test_judge_needs_no_examples_and_holds_no_lock_while_waiting(self):
        self.pend_update()
        queued = self.queue_judges()
        self.say("A reply right after a start")
        free = []

        def mentions(notes, *_args, timeout):
            self.assertEqual(timeout, self_judge.JUDGE_WAIT_S)
            probe = threading.Thread(target=lambda: free.append(
                awareness._LOCK.acquire(timeout=1) and (awareness._LOCK.release() or True)))
            probe.start()
            probe.join(2)
            return self_judge.Verdicts(self_judge.Judgement(True, 1.0) for _ in notes)

        with patch.object(awareness.meaning, "self_ready", return_value=False), \
                patch.object(awareness.meaning, "warm_self_examples", side_effect=AssertionError), \
                patch.object(self_judge, "reply_mentions_many", new=mentions):
            awareness._judge_offers(*queued.pop())
        self.assertEqual(free, [True])
        self.assertEqual(self.state()["journal"][0]["result"], "told")

    def test_busy_judge_defers_without_reoffering_then_judges_again(self):
        self.pend_update()
        queued = self.queue_judges(scores=[(None, "busy")] * 3 + [(None, "loading"), ([1.0], None)])
        sleeps = []
        _, user_id, _, _ = self.say("A reply while the embedder is busy")
        work = queued.pop()

        def sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 1:
                # While the judge waits, the note is held: a new turn does not offer it again.
                self.say("Another question meanwhile")
                self.assertNotIn("maintenance update", self.system())
                self.assertEqual(self.state()["pending_deltas"][0]["offers"], [{"reply_to": user_id}])

        with patch.object(awareness, "JUDGE_DEFER_S", 30), \
                patch.object(awareness, "_judge_pause", side_effect=sleep), \
                patch.object(self_judge, "JUDGE_WAIT_S", 0.0001):
            awareness._judge_offers(*work)
        self.assertEqual(sleeps, [30] * 4)
        entry, = self.state()["journal"]
        self.assertEqual((entry["result"], entry["offers"]), ("told", [{"reply_to": user_id}]))

    def test_failure_after_the_lease_releases_it_and_keeps_the_news(self):
        self.pend_update()
        seen = []
        plan_with_awareness = self.chat._plan_with_awareness

        def watch(*args):
            result = plan_with_awareness(*args)
            seen.append((awareness._signals(awareness.setting_path()).lease, args[7][1].note))
            return result

        self.override(self.chat, "_plan_with_awareness", new=watch)
        with patch.object(self.chat, "_place_awareness", side_effect=RuntimeError("placement")), \
                self.assertLogs(awareness.__name__, "WARNING"):
            self.say("A reply whose note placement fails")
        self.assertTrue(seen)
        self.assertEqual(seen[-1], (None, awareness.PromptNote()))
        self.assertNotIn("maintenance update", self.system())
        event, = self.state()["pending_deltas"]
        self.assertFalse(event.get("offers"))
        self.say("The next reply")
        self.assertIn("maintenance update", self.system())

    def test_unknown_mention_verdict_counts_as_one_offer_then_drops_quietly(self):
        # Busy past every deferred attempt: one offer, not told.
        self.pend_update()
        tries = awareness.JUDGE_DEFER_TRIES + 1
        queued = self.queue_judges(scores=[(None, "busy")] * (tries * awareness.MAX_OFFERS))
        with patch.object(self_judge, "JUDGE_WAIT_S", 0.0001):
            for turn in range(awareness.MAX_OFFERS):
                self.say(f"A reply while the embedder is busy {turn}")
                awareness._judge_offers(*queued.pop())
                if turn < awareness.MAX_OFFERS - 1:
                    event, = self.state()["pending_deltas"]
                    self.assertEqual(len(event["offers"]), turn + 1)
                    self.assertEqual(self.state()["journal"], [])
        self.assertEqual(self.state()["pending_deltas"], [])
        self.assertEqual([e["result"] for e in self.state()["journal"]], ["offered_not_said"])

    def test_regenerated_reply_judges_again_without_counting_another_offer(self):
        self.pend_update()
        queued = self.queue_judges(scores=[([0.0], None), ([1.0], None)])
        _, user_id, _, _ = self.say("A reply to regenerate")
        awareness._judge_offers(*queued.pop())
        self.chat.regenerateReply(conversation_id=self.conv)
        self.assertIn("maintenance update", self.system())
        self.assertEqual(self.state()["pending_deltas"][0]["offers"], [{"reply_to": user_id}])
        awareness._judge_offers(*queued.pop())
        entry, = self.state()["journal"]
        self.assertEqual((entry["result"], entry["offers"]), ("told", [{"reply_to": user_id}]))

    def test_two_highlights_receive_separate_cosine_verdicts(self):
        self.say("Seed")
        state = self.state()
        highlights = awareness._releases()[-1]["highlights"][:2]
        for highlight in highlights:
            awareness._add(state, "upgrade", highlight, self.now, release_highlight=True)
        awareness._write(awareness.setting_path(), state)
        queued = self.queue_judges()
        self.say("A reply that mentions just one highlight")
        with patch.object(awareness.meaning, "_embed_vectors", side_effect=[
                [[1, 0], [0, 1], [-1, 0], [-1, 0]], [[1, 1], [0, 1]]]) as embed:
            awareness._judge_offers(*queued.pop())
        self.assertEqual([call.args[0] for call in embed.call_args_list],
                         [[self.japanese, self.line, "Hello.", "It's quiet today."], highlights])
        for call in embed.call_args_list:
            self.assertJudgeBudget(call.args[1])
            self.assertEqual(call.kwargs, {"background": True, "report_busy": True})
        self.assertEqual([e["text"] for e in self.state()["journal"]], highlights[:1])
        self.assertEqual([e["text"] for e in self.state()["pending_deltas"]], highlights[1:])

    def test_in_flight_judge_blocks_a_second_tab_and_a_late_verdict_cannot_overwrite_told(self):
        self.pend_update()
        queued = self.queue_judges(scores=[([1.0], None), ([0.0], None)])
        first_tab = self.conv
        self.say("First offer")
        self.conv = self.memory.create_conversation("Other tab")
        self.say("Other tab while the first judge is running")
        self.assertNotIn("maintenance update", self.system())
        self.assertEqual(len(queued), 1)
        self.conv = first_tab
        self.chat.regenerateReply(conversation_id=self.conv)
        self.assertEqual(len(queued), 2)
        awareness._judge_offers(*queued.pop())  # The regeneration finishes first.
        journal = self.state()["journal"]
        awareness._judge_offers(*queued.pop())
        self.assertEqual(self.state()["journal"], journal)
        self.assertEqual(journal[0]["result"], "told")

    def test_greeting_records_an_offer_then_judges_both_lines(self):
        self.pend_update()
        queued = self.queue_judges(scores=[([1.0], None)])
        self.mode = "greeting"
        _, assistant_id, _ = self.chat.generate_greeting(conversation_id=self.conv)
        self.assertEqual(self.state()["pending_deltas"][0]["offers"], [{"greeting_group": assistant_id}])
        self.assertEqual(queued[0][-2:], (self.japanese, self.line))
        awareness._judge_offers(*queued.pop())
        self.assertEqual(self.state()["journal"][0]["delivered_on"], {"greeting_group": assistant_id})

    def test_voice_first_records_offer_at_spoken_commit_and_judges_after_translation(self):
        self.pend_update()
        queued = self.queue_judges(scores=[([1.0], None)])
        self.mode = "voice"
        translations = []

        def fake_thread(*, target, daemon, name):
            self.assertTrue(daemon)
            self.assertEqual(name, "voice-first-en")
            return SimpleNamespace(start=lambda: translations.append(target))

        with patch.object(self.chat, "threading", SimpleNamespace(Event=Event, Thread=fake_thread)), \
                patch.object(self.chat, "_backfill_english",
                             side_effect=lambda turn, *_: turn._set_en(self.line)):
            turn = self.chat.getOutputPackedVoiceFirst("A voice-first reply", conversation_id=self.conv)
            self.assertEqual(self.state()["pending_deltas"][0]["offers"], [{"reply_to": turn.user_id}])
            self.assertEqual(queued, [])
            translations.pop()()
        self.assertEqual(queued[0][-2:], (self.japanese, self.line))
        awareness._judge_offers(*queued.pop())
        self.assertEqual(self.state()["journal"][0]["result"], "told")

    def test_judge_launches_daemon_with_copied_context(self):
        self.pend_update()
        self.override(awareness, "_start_judgment", new=START_JUDGMENT)
        self.override(self_judge, "reply_mentions_many", new=REPLY_MENTIONS_MANY)
        captured = {}

        def fake_thread(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(start=lambda: captured.update(started=True))

        with patch.object(awareness.threading, "Thread", side_effect=fake_thread), \
                patch.object(awareness.meaning, "response_line_similarities", return_value=([(1.0, 1.0)], None)):
            self.say("A reply with a background judgment")
            self.assertTrue(captured["daemon"] and captured["started"])
            self.assertEqual(self.state()["journal"], [])
            self.assertIsNone(awareness._TURN.get())
            captured["target"](*captured["args"])
        self.assertEqual(self.state()["journal"][0]["result"], "told")

    def test_urgent_note_is_still_told_on_commit_without_a_judge(self):
        self.say("Seed")
        state = self.state()
        awareness._add(state, "voice", "Your speech service became unavailable.", self.now, urgent=True)
        awareness._write(awareness.setting_path(), state)
        queued = self.queue_judges()
        self.say("Reply carrying an urgent outage")
        self.assertEqual(queued, [])
        self.assertEqual(self.state()["journal"][0]["result"], "told")

    def test_b01_fitted_meaning_card_keeps_sidecar_memory_and_fixed_prefix(self):
        self.memory_text = "LONG-TERM MEMORY: she likes the night train."
        ask = "What can you do here?"
        self.direct_prompt(ask)
        plain_prefix = self.wire[-1][0]["content"].encode()
        self.assertIn(self.memory_text, self.system())
        self.vectors[ask] = [1.0]
        with patch.object(awareness.meaning, "cached_vector", return_value=None):
            self.direct_prompt(ask)
        self.assertEqual(self.wire[-1][0]["content"].encode(), plain_prefix)
        self.assertIn("You can talk with the user across separate chats.", self.system())
        self.assertIn(self.memory_text, self.system())
        self.assertEqual(self.last_diagnostic.sidecar["status"], "ok")

    def test_b02_typed_output_commits_and_acknowledges_exactly_once(self):
        self.pend_update()
        pack, user_id, _, _ = self.say("Ready for the next turn")
        self.assertTrue(pack._awareness_token)
        self.assertIn("maintenance update", self.system())
        self.assertEqual([e["delivered_on"] for e in self.state()["journal"]], [{"reply_to": user_id}])
        self.say("A different turn")
        self.assertNotIn("maintenance update", self.system())
        self.assertEqual(len(self.state()["journal"]), 1)

    def test_b05_natural_touch_leaves_pending_update_for_typed_reply(self):
        self.pend_update()
        pending = self.state()["pending_deltas"]
        self.mode = "touch"
        self.chat.generate_touch_pack(self.conv, lambda prior=None: (1, "The user tapped your head.")
                                      if prior is None else None, time.monotonic() + 30)
        self.assertNotIn("maintenance update", self.system())
        self.assertEqual(self.state()["pending_deltas"], pending)
        self.mode = "typed"
        self.say("Reply after the touch")
        self.assertIn("maintenance update", self.system())
        self.assertEqual(len(self.state()["journal"]), 1)

    def test_photo_only_prompt_keeps_update_pending_without_logging_a_failure(self):
        self.pend_update()
        pending = self.state()["pending_deltas"]
        photo = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}]
        with self.assertNoLogs(awareness.__name__, "WARNING"), \
                patch.object(awareness.meaning, "cached_vector",
                             side_effect=AttributeError("a photo has no text")) as cached:
            pack, draft = self.direct_prompt(photo)
            raw = self.chat._ReplyAwareness(draft, self.conv, photo, False)
            self.assertEqual(raw.resolve().text, "")
            cached.assert_not_called()
        self.assertNotIn("maintenance update", self.system())
        self.assertIsNone(pack._awareness_token)
        self.assertEqual(self.state()["pending_deltas"], pending)

    def test_b06_attachment_proactive_and_edit_use_no_pending_awareness(self):
        self.pend_update()
        pending = self.state()["pending_deltas"]

        def attach():
            ctx = self.memory.build_prompt_messages(conversation_id=self.conv, proactive=True)
            return self.chat._attach_line(self.conv, ctx, "A picture arrived", self.timing)

        def proactive():
            ctx = self.memory.build_prompt_messages(conversation_id=self.conv)
            run = self.chat._AsideRun()
            self.chat._write_aside(run, "trains", ctx, self.conv, lambda *_: None)
            self.assertIsNotNone(run.saved_id)

        for name, outcome in (
                ("attach", attach), ("aside", proactive),
                ("edit", lambda: self.chat.voice_line_for_edit("A changed line", "Earlier question"))):
            with self.subTest(name=name):
                self.mode = name
                self.wire.clear()
                outcome()
                self.assertNotIn("maintenance update", self.system())
                self.assertEqual(self.state()["pending_deltas"], pending)
                self.assertEqual(self.state()["journal"], [])

    def test_b09_regeneration_replays_same_note_without_another_receipt(self):
        self.pend_update()
        _, user_id, _, _ = self.say("This answer can be regenerated")
        journal = self.state()["journal"]
        self.assertEqual(journal[0]["delivered_on"], {"reply_to": user_id})
        delivered_text = awareness._note_text(journal)
        self.wire.clear()
        pack, _ = self.chat.regenerateReply(conversation_id=self.conv)
        self.assertIn(delivered_text, self.system())
        self.assertIsNone(pack._awareness_token)
        self.assertEqual(self.state()["journal"], journal)

    def test_b10_static_pack_does_not_consume_pending_update(self):
        self.pend_update()
        pending = self.state()["pending_deltas"]
        self.mode = "static"
        pack, *_ = self.say("A static response")
        self.assertIn("maintenance update", self.system())
        self.assertIsNone(pack._awareness_token)
        self.assertEqual(self.state()["pending_deltas"], pending)
        self.assertEqual(self.state()["journal"], [])
        self.mode = "typed"
        self.say("An actual response")
        self.assertIn("maintenance update", self.system())
        self.assertEqual(len(self.state()["journal"]), 1)

    def test_b11_greeting_delivers_update_after_the_arrival_line(self):
        self.pend_update()
        self.mode = "greeting"
        _, assistant_id, _ = self.chat.generate_greeting(conversation_id=self.conv)
        self.assertIn("maintenance update", self.system())
        arrival, note = self.wire[-1][-2:]
        self.assertEqual(arrival["role"], "user")
        self.assertEqual(note["role"], "system")
        self.assertTrue(note["content"].startswith(self.chat._RIGHT_NOW_LABEL))
        self.assertIn(awareness.UPGRADE_HEADER, note["content"])
        self.assertIn("maintenance update", note["content"])
        self.assertIn(self.chat._GREETING_UPDATE_CUE, arrival["content"])
        self.assertNotIn("maintenance update", self.wire[-1][0]["content"])
        self.assertEqual(self.state()["journal"][0]["delivered_on"], {"greeting_group": assistant_id})
        self.mode = "typed"
        self.say("The first typed turn after greeting")
        self.assertNotIn("maintenance update", self.system())
        self.assertNotIn(self.chat._GREETING_UPDATE_CUE, self.wire[-1][-2]["content"])
        self.assertEqual(len(self.state()["journal"]), 1)

    def test_greeting_update_cue_only_on_startup_and_restart_with_plain_upgrade(self):
        # No pending update -> startup greeting gets no update cue.
        self.mode = "greeting"
        self.chat.generate_greeting(conversation_id=self.conv)
        arrival = self.wire[-1][-1] if self.wire[-1][-1]["role"] == "user" else self.wire[-1][-2]
        self.assertNotIn(self.chat._GREETING_UPDATE_CUE, arrival["content"])

        # Pending update on restart -> gets update cue inside the bracketed arrival line.
        self.pend_update()
        self.wire.clear()
        self.chat.generate_greeting(mode="restart", conversation_id=self.conv)
        arrival = self.wire[-1][-2]
        self.assertEqual(arrival["role"], "user")
        self.assertTrue(arrival["content"].endswith(self.chat._GREETING_UPDATE_CUE + "]"))

        # Pending update on switch -> stays free of the startup/restart update cue.
        self.commit = SHA_C
        self.wire.clear()
        self.chat.generate_greeting(mode="switch", conversation_id=self.conv)
        arrival = self.wire[-1][-2]
        self.assertIn("maintenance update", self.wire[-1][-1]["content"])
        self.assertNotIn(self.chat._GREETING_UPDATE_CUE, arrival["content"])

        # Order A server (mode="user") still inserts the cue inside [...] before RIGHT NOW,
        # and keeps non-English reply_lang.tail_line() at the very end.
        placed = self.chat._place_awareness(
            [{"role": "system", "content": "SYS"},
             {"role": "user", "content": "[The user just opened the app.]\n\nTAIL"}],
            f"{awareness.UPGRADE_HEADER} You gained X.", ("user", "TAIL"), greeting_update=True,
        )
        self.assertIn(self.chat._GREETING_UPDATE_CUE + "]\n\n" + self.chat._RIGHT_NOW_LABEL,
                      placed[-1]["content"])
        self.assertTrue(placed[-1]["content"].endswith("\n\nTAIL"))

    def test_b14_without_sidecar_vector_matchers_are_unknown_and_reply_stays_normal(self):
        self.meaning_enabled = False
        with patch.object(awareness.meaning, "awareness_kind") as ask, \
                patch.object(awareness.meaning, "capability_request") as guard:
            pack, *_ = self.say("Tell me what your app can do")
        self.assertEqual(pack.assistant_reply_ENG, self.line)
        self.assertNotIn("You can talk with the user across separate chats.", self.system())
        for matcher in (ask, guard):
            matcher.assert_not_called()

    def test_b18_japanese_and_chinese_self_asks_keep_malay_or_hindi_translation(self):
        for display, prompt, line in (
                ("ms", "このアプリでは何ができますか？", "Saya boleh membantu."),
                ("hi", "你在这个应用里能做什么？", "मैं मदद कर सकती हूँ।")):
            with self.subTest(display=display):
                self.display, self.line = display, line
                self.vectors[prompt] = [1.0]
                pack, *_ = self.say(prompt)
                note = self.wire[-1][-1]["content"]
                self.assertIn("You can talk with the user across separate chats.", note)
                self.assertTrue(note.endswith(self.chat.reply_lang.tail_line()))
                self.assertEqual(pack.assistant_reply_ENG, line)

    def test_b21_fixed_prefix_stays_byte_identical_across_five_turns(self):
        prefixes, starts = [], []
        for text in ("first", "update", "ordinary", "system ask", "ordinary again"):
            if text == "update":
                self.commit = SHA_B
            if text == "system ask":
                self.vectors[text] = [1.0]
            self.say(text)
            prefixes.append(self.wire[-1][0]["content"].encode())
            starts.append(self.chat._reply_prompt_start(self.chat._PACK_RULES, self.chat.NO_WEB_BLOCK))
        self.assertEqual(prefixes, [prefixes[0]] * 5)
        self.assertEqual(starts, [starts[0]] * 5)
        self.assertIn(awareness.SELF_CARD.encode(), prefixes[0])

    def test_b17_strain_uses_model_time_and_provider_with_existing_reply_form(self):
        clock = SimpleNamespace(monotonic=lambda: self.mono)
        self.override(self.chat, "time", new=clock)
        self.override(self.api.timing, "line_ready")
        self.override(self.api, "_register_speech")
        self.override(self.api.summary_policy, "is_main_local_provider", new=lambda: self.local)
        recall = self.fetch_memory

        def tools_before_model(*args, **kwargs):
            self.mono += 500
            return recall(*args, **kwargs)

        self.override(self.chat.cm_bridge, "fetch_memory_block", new=tools_before_model)

        def observe_finished(pack, user_id, assistant_id, conv_id):
            turn = SimpleNamespace(pack=pack, assistant_id=assistant_id, user_id=user_id, conv_id=conv_id,
                                   wait_en=lambda **_: pack.assistant_reply_ENG)
            self.assertEqual([event["phase"] for event in self.api._voice_first_events(
                turn, {"voice_muted": True}, 0)], ["voice", "text"])

        self.model_delay = awareness.STRAIN_S
        observe_finished(*self.say("Slow tool phase, ordinary model phase"))
        self.assertIsNone(awareness._signals(awareness.setting_path()).strain)
        self.model_delay = awareness.STRAIN_S + 1
        self.local = True
        observe_finished(*self.say("Slow local model"))
        self.say("A local reply following slow generation")
        note = self.wire[-1][-1]["content"]
        self.assertIn("felt your local language support struggle", note)
        self.assertNotIn("assistant_reply_ENG", note)
        self.assertIn(self.chat._PLAIN_RULES_JA["content"], self.wire[-1][0]["content"])
        self.now += timedelta(seconds=awareness.STRAIN_COOLDOWN_S + 1)
        self.local, self.display = False, "ms"
        observe_finished(*self.say("Slow cloud model"))
        self.say("A cloud reply following slow generation")
        note = self.wire[-1][-1]["content"]
        self.assertIn("slow connection to your remote language support", note)
        self.assertTrue(note.endswith(self.chat.reply_lang.tail_line()))

    def test_b19_raising_awareness_hooks_leave_reply_greeting_and_speech_available(self):
        self.say("Seed a normal turn")
        failure = RuntimeError("optional hook failed")
        for name in ("setting_path", "_begin_turn", "in_delivery_turn", "prepare_prompt",
                     "observe_recall", "acknowledge", "_finish_turn"):
            with self.subTest(hook=name), patch.object(awareness, name, side_effect=failure) as hook:
                self.mode = "typed"
                self.say("Keep answering")
                self.assertNotIn("maintenance update", self.system())
                self.mode = "greeting"
                self.chat.generate_greeting(conversation_id=self.conv)
                self.assertNotIn("maintenance update", self.system())
                hook.assert_called()
                self.assertIsNone(awareness._TURN.get())
        self.mode = "typed"
        self.commit = SHA_B
        with patch.object(awareness, "reserve_note", side_effect=failure) as reserve:
            self.say("A note cannot be reserved")
            reserve.assert_called()
            self.assertNotIn("maintenance update", self.system())
        self.assertEqual(len(self.state()["pending_deltas"]), 1)
        self.assertEqual(self.state()["journal"], [])

        with patch.object(awareness, "note_sidecar_status", side_effect=failure) as sidecar:
            self.say("Recall health could not be recorded")
            sidecar.assert_called()
        job = self.chat.reply_jobs.Job(self.conv, None, None, recovery=True)
        with self.chat.reply_jobs.work(job), patch.object(awareness, "note_reply_outcome",
                                                          side_effect=failure) as outcome:
            user = self.chat._save_user_for_reply(self.conv, "A failed reply", None, None, None, None)
            job.on_outcome("failed")
            outcome.assert_called_once_with(self.conv, user, "failed")
            self.assertEqual(self.memory.load_reply_outcome(self.conv, user), "failed")

        pack, user_id, assistant_id, conv_id = self.say("An answer for speech")
        turn = SimpleNamespace(pack=pack, assistant_id=assistant_id, user_id=user_id, conv_id=conv_id,
                               wait_en=lambda **_: pack.assistant_reply_ENG)
        with patch.object(awareness, "note_line_ready", side_effect=failure) as ready, \
                patch.object(self.api, "_register_speech"):
            self.assertEqual(len(list(self.api._voice_first_events(turn, {"voice_muted": True},
                                                                   time.monotonic()))), 2)
            ready.assert_called_once()
        for name, chunks, expected in (("note_speech_success", [b"voice"], 200),
                                       ("note_speech_failure", [], 502)):
            with self.subTest(hook=name), patch.object(awareness, name, side_effect=failure) as speech, \
                    patch.object(self.api, "streamVoiceChunks", return_value=(chunk for chunk in chunks)), \
                    patch.object(self.api, "_voice_for_speech", return_value=(self.japanese, "ja")), \
                    patch.object(self.api.voice_engine, "is_enabled", return_value=True):
                self.api._speech_requests["ticket"] = (time.monotonic(), self.japanese, None)
                response = self.client.get("/speech/ticket", buffered=True)
                self.assertEqual(response.status_code, expected)
                speech.assert_called_once()
        with patch.object(awareness, "status", side_effect=failure):
            self.assertEqual(self.client.get("/self-awareness/status").json, awareness.empty_status())

    def budget_of_last_plan(self):
        window = self.chat.context_window
        history, schema = self.last_plan
        return (window.REQUEST_FRAMING + sum(window.message_cost(m) for m in history.messages)
                + (window.MESSAGE_FRAMING + window.count_text(json.dumps(schema, ensure_ascii=False))
                   if schema else 0))

    def test_tight_budget_holds_update_with_both_recall_blocks_and_no_lease(self):
        self.pend_update()
        self.memory_text, self.search_text = "LONG-TERM MEMORY: night train.", "CHAT RECALL: the tickets."
        self.direct_prompt("Same prompt at a tighter budget")
        budget = self.budget_of_last_plan()

        def no_lease(*a, **k):
            self.assertIsNone(awareness._signals(awareness.setting_path()).lease)
            return self.invoke(*a, **k)

        with patch.object(self.chat.context_window, "input_ceiling", return_value=budget), \
                patch.object(self.chat, "_invoke_reply_model", side_effect=no_lease):
            pack, _ = self.direct_prompt("Same prompt at a tighter budget")
        self.assertIsNone(pack._awareness_token)
        self.assertIn(self.memory_text, self.system())
        self.assertIn(self.search_text, self.system())
        self.assertNotIn("maintenance update", self.system())
        self.assertEqual(self.last_diagnostic.search["outcome"], "hit")
        self.say("The next turn has space")
        self.assertIn("maintenance update", self.system())
        self.assertEqual(len(self.state()["journal"]), 1)

    def test_tight_budget_drops_only_transcript_recall_for_urgent_card(self):
        self.memory_text = "LONG-TERM MEMORY: night train."
        self.search_text = "CHAT RECALL: " + "The last conversation was about a train. " * 24
        question = "What can you do here?"
        self.direct_prompt(question)
        budget = self.budget_of_last_plan()
        self.vectors[question] = [1.0]
        cadence = self_judge.moment_recall.Cadence()
        transcript = self.memory.PATH_TO_MEMORY
        scene = frozenset({21})

        def claim():
            allowed, release = cadence.claim_for_prompt(transcript, 25, [25], scene)
            self.assertTrue(allowed)
            self.assertIsNotNone(release)
            return release

        self.reserve_recall = claim
        with patch.object(self.chat.context_window, "input_ceiling", return_value=budget), \
                patch.object(awareness.meaning, "cached_vector", return_value=None):
            self.direct_prompt(question)
        self.assertIn(self.memory_text, self.system())
        self.assertNotIn("CHAT RECALL:", self.system())
        self.assertIn("You can talk with the user across separate chats.", self.system())
        self.assertEqual(self.last_diagnostic.search, {"outcome": "budget_skip"})
        self.assertEqual(self.last_diagnostic.sidecar["status"], "ok")
        self.assertTrue(cadence.claim(transcript, 26, [26, 25], scene))

    def test_discarding_a_reused_cadence_claim_preserves_the_earlier_slot(self):
        cadence = self_judge.moment_recall.Cadence()
        transcript = self.memory.PATH_TO_MEMORY
        scene = frozenset({21})
        allowed, release = cadence.claim_for_prompt(transcript, 25, [25], scene)
        self.assertTrue(allowed)
        self.assertEqual(cadence.claim_for_prompt(transcript, 25, [25], scene), (True, None))
        release()
        self.assertFalse(cadence.claim(transcript, 26, [26, 25], scene))

    def test_append_only_wire_is_separate_from_the_planned_history(self):
        expected = {"role": "system", "content": "An older retained note."}
        with patch.object(self.chat.prompt_reuse, "needs_append_only", return_value=True), \
                patch.object(self.chat.prompt_reuse, "apply", side_effect=lambda _conv, wire, **_: [
                    *wire, expected]), \
                patch.object(self.chat, "_append_only_server", return_value=False):
            _, draft = self.direct_prompt("A normal reply")
        self.assertNotIn(expected, draft.last_history.messages)
        self.assertEqual(draft.last_wire[-1], expected)

    def test_cancelled_save_and_superseded_greeting_keep_the_lease_pending(self):
        self.pend_update()

        def cancel_before_save(*args, **kwargs):
            self.assertIsNotNone(awareness._signals(awareness.setting_path()).lease)
            self.invoke(*args, **kwargs)
            raise self.chat.reply_jobs.Cancelled()

        with patch.object(self.chat, "_invoke_reply_model", side_effect=cancel_before_save):
            with self.assertRaises(self.chat.reply_jobs.Cancelled):
                self.say("Cancelled mid-reply")
        self.assertEqual(self.state()["journal"], [])
        self.assertIsNone(awareness._signals(awareness.setting_path()).lease)
        self.mode = "greeting"
        with patch.object(self.memory, "append_greeting_if_quiet", return_value=None):
            with self.assertRaises(self.chat.GreetingSuperseded):
                self.chat.generate_greeting(conversation_id=self.conv)
        self.assertIn("maintenance update", self.system())
        self.assertEqual(self.state()["journal"], [])
        self.assertIsNone(awareness._signals(awareness.setting_path()).lease)
        self.mode = "typed"
        self.say("A reply that reaches the user")
        self.assertIn("maintenance update", self.system())
        self.assertEqual(len(self.state()["journal"]), 1)

class WarmUpTests(unittest.TestCase):
    """Meaning warm-up right after a start, with a local stand-in embedder."""

    def setUp(self):
        meaning = awareness.meaning
        meaning.reset()
        self.addCleanup(meaning.reset)
        self.calls = []
        self.own = set(meaning.SELF_AWARENESS_ASK)
        self.vital = set(meaning.VITAL_SIGNS_ASK)

    def vector(self, text):
        if text in self.own or text.startswith("Q:"):
            return [1.0, 0.0, 0.0]
        return [0.0, 1.0, 0.0] if text in self.vital else [0.0, 0.0, 1.0]

    def embed(self, texts, timeout, **_kwargs):
        self.calls.append((list(texts), timeout))
        return [self.vector(text) for text in texts]

    def clock(self, per_text=0.0):
        """A fake clock for meaning.py; the stand-in embedder costs `per_text`
        seconds per text and gives up (None) when its timeout runs out."""
        meaning = awareness.meaning
        self.now, self.per_text = 1000.0, per_text
        self.override_time = patch.object(meaning, "time", SimpleNamespace(
            monotonic=lambda: self.now, sleep=lambda _s: None))
        self.override_time.start()
        self.addCleanup(self.override_time.stop)

        def embed(texts, timeout, **_kwargs):
            self.calls.append((list(texts), timeout))
            cost = self.per_text * len(texts)
            if cost > timeout:
                self.now += timeout
                return None
            self.now += cost
            return [self.vector(text) for text in texts]
        return embed

    def test_self_groups_come_first_in_chunks_and_stay_when_later_chunks_fail(self):
        meaning = awareness.meaning
        own = meaning._self_examples()
        chunks = -(-len(own) // meaning.WARM_CHUNK)
        results = iter([True] * chunks + [False])

        def embed(texts, timeout, **kwargs):
            self.calls.append((list(texts), timeout))
            return [self.vector(t) for t in texts] if next(results, False) else None

        with patch.object(meaning, "_embed", side_effect=embed):
            self.assertFalse(meaning._warm())
        self.assertTrue(all(len(texts) <= meaning.WARM_CHUNK for texts, _ in self.calls))
        self.assertEqual([t for texts, _ in self.calls[:chunks] for t in texts][:len(own)], own)
        self.assertEqual(own[:len(meaning.SELF_AWARENESS_ASK)], list(meaning.SELF_AWARENESS_ASK))
        self.assertTrue(meaning.self_ready())
        self.assertFalse(meaning.available())
        self.calls.clear()
        with patch.object(meaning, "_embed", side_effect=self.embed):
            self.assertTrue(meaning._warm())
        self.assertTrue(all(len(texts) <= meaning.WARM_CHUNK for texts, _ in self.calls))
        self.assertTrue(set(own).isdisjoint(text for texts, _ in self.calls for text in texts))
        self.assertTrue(meaning.available())

    def test_first_self_question_right_after_start_gets_a_card_answer(self):
        meaning = awareness.meaning
        question = "Q: what version are you on now?"
        with patch.object(meaning, "_embed", side_effect=self.clock(per_text=0.001)):
            vector = QUESTION_VECTOR(question)
        self.assertEqual(vector, [1.0, 0.0, 0.0])
        self.assertTrue(all(len(texts) <= meaning.WARM_CHUNK for texts, _ in self.calls))
        self.assertEqual(self.calls[0][0][-1], question)
        self.assertEqual(sum(texts.count(question) for texts, _ in self.calls), 1)
        self.assertEqual(sorted(t for texts, _ in self.calls for t in texts if t != question),
                         sorted(meaning._self_examples()))
        self.assertTrue(all(timeout <= awareness.AWARENESS_EMBED_WAIT_S for _, timeout in self.calls))
        self.assertTrue(meaning.self_ready())
        self.assertEqual(self_judge.asks_about_self(question, vector).value, "self")

    def test_slow_sidecar_keeps_the_budget_and_what_arrived(self):
        meaning = awareness.meaning
        per_text = 0.02   # one 16-text request = 0.32 s of a 1.5 s budget
        embed = self.clock(per_text=per_text)
        question = "Q: are your voice and memory working?"
        with patch.object(meaning, "_embed", side_effect=embed):
            start = self.now
            vector = QUESTION_VECTOR(question)
            self.assertLessEqual(self.now - start, awareness.AWARENESS_EMBED_WAIT_S + 1e-9)
        self.assertIsNotNone(meaning.cached_vector(question))
        self.assertIsNotNone(vector)
        self.assertFalse(meaning.self_ready())
        cached = [t for t in meaning._self_examples() if t in meaning._examples]
        self.assertGreaterEqual(len(cached), 2 * meaning.WARM_CHUNK)
        self.assertEqual(cached, meaning._self_examples()[:len(cached)])
        # The last request ran out of time: no new attempt for WARM_RETRY_S.
        self.calls.clear()
        with patch.object(meaning, "_embed", side_effect=embed):
            self.assertFalse(meaning.warm_self_examples(awareness.AWARENESS_EMBED_WAIT_S))
        self.assertEqual(self.calls, [])
        self.now += meaning.WARM_RETRY_S
        self.per_text = 0.001
        with patch.object(meaning, "_embed", side_effect=embed):
            self.assertTrue(meaning.warm_self_examples(awareness.AWARENESS_EMBED_WAIT_S))
        fetched = [t for texts, _ in self.calls for t in texts]
        self.assertTrue(set(cached).isdisjoint(fetched))

    def test_dead_sidecar_never_waits_beyond_the_budget(self):
        meaning = awareness.meaning

        def dead(texts, timeout, **_kwargs):
            self.calls.append((list(texts), timeout))
            return None

        with patch.object(meaning, "_embed", side_effect=dead):
            self.assertIsNone(QUESTION_VECTOR("Q: are you running?"))
            self.assertIsNone(QUESTION_VECTOR("Q: are you running now?"))
        self.assertEqual(len(self.calls), 1)
        self.assertLessEqual(len(self.calls[0][0]), meaning.WARM_CHUNK)
        self.assertLessEqual(self.calls[0][1], awareness.AWARENESS_EMBED_WAIT_S)
        self.assertFalse(meaning.self_ready())

    def test_no_on_demand_fetch_while_a_warm_up_request_is_in_flight(self):
        meaning = awareness.meaning
        meaning._fetch_slot.acquire()
        self.addCleanup(meaning._fetch_slot.release)
        with patch.object(meaning, "_embed", side_effect=self.embed):
            started = time.monotonic()
            self.assertIsNone(QUESTION_VECTOR("Q: what can you do?"))
            self.assertFalse(meaning.warm_self_examples(awareness.AWARENESS_EMBED_WAIT_S))
            self.assertLess(time.monotonic() - started, 0.5)
        self.assertEqual(self.calls, [])

    def test_background_warm_up_and_a_reply_never_fetch_the_same_texts_at_once(self):
        meaning = awareness.meaning
        inside = threading.Event()
        release = threading.Event()
        active = []

        def embed(texts, timeout, **_kwargs):
            active.append(1)
            self.assertEqual(len(active), 1)
            self.calls.append((list(texts), timeout))
            if len(self.calls) == 1:
                inside.set()
                release.wait(5)
            active.pop()
            return [self.vector(text) for text in texts]

        with patch.object(meaning, "_embed", side_effect=embed):
            worker = threading.Thread(target=meaning._warm)
            worker.start()
            self.assertTrue(inside.wait(5))
            self.assertIsNone(QUESTION_VECTOR("Q: what changed in you?"))
            release.set()
            worker.join(5)
        self.assertTrue(meaning.available())
        fetched = [t for texts, _ in self.calls for t in texts]
        self.assertEqual(len(fetched), len(set(fetched)))
        self.assertNotIn("Q: what changed in you?", fetched)

    def test_failed_warm_attempts_back_off(self):
        meaning = awareness.meaning
        delays = []
        outcomes = iter([False] * 7 + [True])
        with patch.object(meaning, "_warm", side_effect=lambda: next(outcomes)):
            meaning._warm_loop(sleep=delays.append)
        self.assertEqual(delays, [5, 10, 20, 40, 60, 60, 60])
        self.assertEqual(meaning.WARM_RETRY_S, 5)
