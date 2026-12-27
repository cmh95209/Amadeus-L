# -*- coding: utf-8 -*-
"""File descriptions prepared for the recall check: saved on disk
(file_vectors.py), warmed in the background (meaning.py), and a check that
goes on while a few are still missing (recall_judge.py). A fake sidecar
answers; nothing here reaches a real one."""
import contextlib
import io
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import attachments  # noqa: E402
import decision_engine  # noqa: E402
import file_vectors  # noqa: E402
import meaning  # noqa: E402
import memory as store  # noqa: E402
import recall_activity  # noqa: E402
import recall_judge  # noqa: E402
from test_recall_judge import JudgeBase, TEXT  # noqa: E402

REAL_FITS = meaning.fits


def wait_until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


class Sidecar:
    """Plays /embed: `answer(texts)` may raise or return EMBED_BUSY."""

    def __init__(self, fingerprint="model-a"):
        self.fingerprint = fingerprint
        self.calls = []            # (texts, background)
        self.answer = None

    def __call__(self, texts, timeout, *, with_fingerprint=False, background=False, recall_turn=None):
        self.calls.append((list(texts), background))
        if self.answer:
            got = self.answer(texts)
            if got is not None:
                return got
        vectors = [[1.0, float(len(t))] for t in texts]
        return (self.fingerprint, vectors) if with_fingerprint else vectors

    def texts(self):
        return [t for batch, _ in self.calls for t in batch]


class WarmBase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / file_vectors.FILE_NAME)
        self.sidecar = Sidecar()
        self.addCleanup(meaning.reset)
        for p in (patch.object(meaning, "_disk_cache_path", lambda: str(Path(folder.name) / "x.json")),
                  patch.object(meaning, "_http_embed", self.sidecar),
                  patch.object(meaning, "DESC_WARM_GAP_S", 0), patch.object(meaning, "DESC_WARM_HOLD_S", 0),
                  patch.object(meaning, "DESC_WARM_RETRY_S", 0.01)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: wait_until(lambda: not meaning._desc_warming))
        self.restart()

    def restart(self):
        self.assertTrue(wait_until(lambda: not meaning._desc_warming))
        meaning.reset()
        meaning._ready = True
        meaning._fingerprint = self.sidecar.fingerprint     # learned from the examples
        self.sidecar.calls.clear()

    def warm(self, descs, **kwargs):
        meaning.warm_descriptions(descs, **kwargs)
        self.assertTrue(wait_until(lambda: not meaning._desc_warming))


class FileVectorsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / file_vectors.FILE_NAME)

    def test_round_trip_per_embedder_and_no_text_on_disk(self):
        self.assertEqual(file_vectors.load(self.path, "a", ["x"]), {})
        self.assertFalse(Path(self.path).exists())
        texts = ["SECRET cat", "黒い子猫", "黑色小猫"] + [f"file {i}" for i in range(900)]
        self.assertTrue(file_vectors.save(self.path, "a", [(t, [0.5, float(i)]) for i, t in enumerate(texts)]))
        got = file_vectors.load(self.path, "a", texts + ["unknown"])
        self.assertEqual(len(got), len(texts))
        self.assertEqual(list(got["黑色小猫"]), [0.5, 2.0])
        self.assertEqual(file_vectors.load(self.path, "b", texts), {})
        self.assertNotIn(b"SECRET", Path(self.path).read_bytes())

    def test_keep_only_forgets_the_rest(self):
        file_vectors.save(self.path, "a", [("x", [1.0]), ("y", [2.0])])
        file_vectors.keep_only(self.path, ["y"])
        self.assertEqual(set(file_vectors.load(self.path, "a", ["x", "y"])), {"y"})

    def test_a_forgotten_vector_leaves_no_bytes(self):
        vector = [0.123, 4.567, 8.9] * 40
        file_vectors.save(self.path, "a", [("x", vector), ("y", [2.0])])
        blob = meaning.array("f", vector).tobytes()
        self.assertIn(blob, Path(self.path).read_bytes())
        file_vectors.keep_only(self.path, ["y"])
        self.assertNotIn(blob, Path(self.path).read_bytes())

    def test_a_damaged_file_is_replaced(self):
        Path(self.path).write_bytes(b"not a database, long enough to be read as one" * 40)
        self.assertEqual(file_vectors.load(self.path, "a", ["x"]), {})
        self.assertTrue(file_vectors.save(self.path, "a", [("x", [1.0])]))
        self.assertEqual(list(file_vectors.load(self.path, "a", ["x"])["x"]), [1.0])

    def test_a_locked_file_never_raises_or_waits_long(self):
        file_vectors.save(self.path, "a", [("x", [1.0])])
        with contextlib.closing(sqlite3.connect(self.path)) as conn:
            conn.execute("BEGIN EXCLUSIVE")
            start = time.monotonic()
            self.assertFalse(file_vectors.save(self.path, "a", [("y", [1.0])]))
            self.assertLess(time.monotonic() - start, 3)
            conn.rollback()
        self.assertIn("x", file_vectors.load(self.path, "a", ["x"]))


class WarmTests(WarmBase):
    def test_a_restart_embeds_only_what_is_new(self):
        descs = [f"file {i}" for i in range(1000)]
        self.warm(descs)
        self.assertEqual(sorted(self.sidecar.texts()), sorted(descs))
        self.assertTrue(all(bg and len(batch) == 1 for batch, bg in self.sidecar.calls))
        self.assertEqual(meaning.missing_descriptions(descs), [])
        self.restart()
        self.warm(descs + ["a new file"])
        self.assertEqual(self.sidecar.texts(), ["a new file"])
        self.assertEqual(meaning.missing_descriptions(descs), [])

    def test_another_embedder_prepares_everything_again(self):
        self.warm(["a", "b"])
        self.sidecar.fingerprint = "model-b"
        self.restart()
        self.warm(["a", "b"])
        self.assertEqual(self.sidecar.texts(), ["a", "b"])

    def test_an_embedder_changed_while_running_drops_the_old_vectors(self):
        self.warm(["a"])
        self.sidecar.fingerprint = "model-b"
        self.warm(["b"])
        self.assertEqual(meaning.missing_descriptions(["a", "b"]), ["a"])

    def test_new_files_go_first(self):
        gate = threading.Event()
        self.sidecar.answer = lambda texts: gate.wait(5) and None
        meaning.warm_descriptions([f"old {i}" for i in range(12)])
        self.assertTrue(wait_until(lambda: self.sidecar.calls))
        meaning.warm_descriptions(["old 11", "just sent"], first=True)
        gate.set()
        self.assertTrue(wait_until(lambda: not meaning._desc_warming))
        self.assertEqual(self.sidecar.texts()[1:3], ["old 11", "just sent"])
        self.assertEqual(len(self.sidecar.texts()), 13)            # none twice

    def test_a_message_holds_the_preparation_back(self):
        with patch.object(meaning, "DESC_WARM_HOLD_S", 0.6):
            self.assertTrue(meaning.prime_queries(["a message"], 1))
            asked = time.monotonic()
            self.warm(["a"])
            self.assertGreaterEqual(time.monotonic() - asked, 0.5)
        self.assertEqual(self.sidecar.texts(), ["a message", "a"])

    def test_a_long_busy_time_loses_nothing(self):
        left = [40]

        def busy(_texts):
            left[0] -= 1
            return meaning.EMBED_BUSY if left[0] > 0 else None
        self.sidecar.answer = busy
        self.warm(["a", "b"])
        self.assertEqual(meaning.missing_descriptions(["a", "b"]), [])

    def test_a_bad_chunk_is_skipped_and_a_dead_sidecar_ends_the_run(self):
        def bad(texts):
            if "bad" in texts:
                raise ConnectionError
        self.sidecar.answer = bad
        self.warm(["bad", "b1", "b2", "b3", "good"])
        self.assertEqual(meaning.missing_descriptions(["bad", "good"]), ["bad"])

        def dead(_texts):
            raise ConnectionError
        self.restart()
        self.sidecar.answer = dead
        self.warm([f"file {i}" for i in range(400)])
        self.assertEqual(len(self.sidecar.calls), meaning.DESC_WARM_MAX_RETRIES * meaning.DESC_WARM_MAX_SKIPPED)
        self.assertEqual(meaning._desc_pending, [])

    def test_partial_scores_mark_the_missing_and_queue_them(self):
        self.warm(["ready"])
        meaning._remember("message", [1.0, 0.0])
        with patch.object(meaning, "warm_descriptions") as warm:
            got = meaning.fits("message", ["ready", "", "older", "newest"], block=False,
                               cached_only=True, partial=True)
            self.assertEqual(got, [1.0, 0.0, None, None])
            self.assertEqual(list(warm.call_args.args[0]), ["newest", "older"])
            self.assertIsNone(meaning.fits("message", ["ready", "older"], block=False, cached_only=True))

    def test_a_full_cache_drops_the_unused_first(self):
        with patch.object(meaning, "DESC_KEEP", 3):
            self.warm(["a", "b", "c"])
            meaning._remember("message", [1.0, 0.0])
            meaning.fits("message", ["a"], block=False)
            self.warm(["d"])
            self.assertEqual(meaning.missing_descriptions(["a", "b", "c", "d"]), ["b"])

    def test_injected_embedder_never_writes(self):
        meaning.use_embedder(lambda texts: [[1.0, 0.0] for _ in texts])
        self.assertTrue(meaning.prepare_now(["a"], 1))
        self.assertFalse(Path(self.path).exists())


class RecallBase(JudgeBase):
    """The real meaning.fits over a fake sidecar: the message fits "cat"."""

    def setUp(self):
        super().setUp()
        self.addCleanup(meaning.reset)
        self.sidecar = Sidecar()

        def answer(texts):
            return ("model-a", [[0.7, 0.7] if "cat" in t.lower() else [0.0, 1.0]
                                if t.startswith("file") else [1.0, 0.0] for t in texts])
        self.vectors = answer
        self.slow = lambda texts: None
        meaning.reset()
        meaning._ready = True
        meaning._fingerprint = "model-a"

        def http(texts, timeout, *, with_fingerprint=False, background=False, recall_turn=None):
            self.sidecar.calls.append((list(texts), background))
            self.slow(texts)
            got = self.vectors(texts)
            return got if with_fingerprint else got[1]
        # Other test files can leave copies of these modules behind; the app's
        # late imports must find the ones patched here.
        import cross_files
        ours = {m.__name__: m for m in (attachments, cross_files, meaning, store, recall_judge)}
        for p in (patch.dict(sys.modules, ours), patch.object(meaning, "fits", REAL_FITS), patch.object(meaning, "_http_embed", http),
                  patch.object(meaning, "DESC_WARM_GAP_S", 0), patch.object(meaning, "DESC_WARM_HOLD_S", 0), patch.object(meaning, "DESC_WARM_RETRY_S", 0.01)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: wait_until(lambda: not meaning._desc_warming))

    def last(self):
        return recall_activity.snapshot()["recent"][0]


class RecallTests(RecallBase):
    def test_one_new_file_no_longer_cancels_the_check(self):
        """MH 2026-12-22 23:35: one picture sent before -> the check gave up."""
        self.judge_on(pick={"file_1": 0.9})
        # Keep the new description cold until foreground preparation.
        with patch.object(meaning, "warm_descriptions", return_value=False):
            row, mode = self.pick_other()
        self.assertEqual((row["id"], mode), (self.cat["id"], "note"))
        self.assertEqual(self.last()["reason"], "")
        self.assertIn(([attachments.describe(self.cat)], False), self.sidecar.calls)

    def test_none_with_every_file_ready_is_a_judgement(self):
        self.judge_on(pick={"none": 0.9})
        newest = self.user()
        self.assertEqual(recall_judge.decide(1, newest, TEXT)["kind"], "none")

    def many(self):
        """Several files missing at once and a sidecar too slow to help."""
        for i in range(5):
            self.add_file(1, 1, caption="x", name=f"file{i}.png")
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.slow = lambda texts: gate.wait(5) if any(t.startswith("file") for t in texts) else None

    def test_a_match_among_the_ready_files_is_used(self):
        self.many()
        meaning._store_descs([(attachments.describe(self.cat), [0.7, 0.7])], meaning._desc_gen)
        self.judge_on(pick={"file_1": 0.9})
        self.assertEqual(self.pick_other()[0]["id"], self.cat["id"])

    def test_none_while_files_are_missing_is_no_judgement(self):
        self.many()
        meaning._store_descs([(attachments.describe(self.cat), [0.7, 0.7])], meaning._desc_gen)
        self.judge_on(pick={"none": 0.9}, noul={"hint": 1.0})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertIsNone(recall_judge.decide(1, self.user(), TEXT))
        self.assertEqual((self.last()["reason"], self.last()["unready"]), (recall_judge.NOT_READY, 5))
        self.assertEqual(recall_activity.health(0), "fallback")
        self.assertEqual(len(self.calls), 1)                       # no hint asked
        self.assertNotIn("SECRETWORDS", out.getvalue())

    def test_no_ready_candidate_while_files_are_missing(self):
        self.many()
        self.fit_of = None
        self.judge_on(pick={"none": 0.9})
        self.assertIsNone(recall_judge.decide(1, self.user(), TEXT))
        self.assertEqual(self.calls, [])
        self.assertEqual((self.last()["reason"], self.last()["unready"]), (recall_judge.NOT_READY, 6))

    def test_the_wait_for_a_missing_file_leaves_the_judge_its_time(self):
        seen = []

        def prepare(texts, timeout):
            seen.append(timeout)
            return False
        self.judge_on(pick={"file_1": 0.9})
        # A background warm can legitimately finish before the budget check.
        # Hold the description missing so this always exercises the wait.
        with patch.object(meaning, "warm_descriptions", return_value=False), \
                patch.object(meaning, "prepare_now", prepare):
            recall_judge.decide(1, self.user(), TEXT)
        self.assertEqual(len(seen), 1)
        self.assertGreater(seen[0], 0)
        self.assertLessEqual(seen[0], recall_judge.TURN_BUDGET_CARD_S - recall_judge.JUDGE_RESERVE_CARD_S)

    def timed(self, missing, query_s=0.47, file_s=0.6):
        """A sidecar as slow as MH's, one request at a time: the message alone
        finds nothing, with the message before it fits the cat."""
        busy = threading.Lock()
        files = [self.add_file(1, 1, caption="x", name=f"file{i}.png") for i in range(missing)]
        labels = {attachments.describe(f) for f in files}

        def slow(texts):
            with busy:
                time.sleep(sum(file_s if t in labels else query_s for t in texts))

        def answer(texts):
            return ("model-a", [[0.0, 1.0] if t in labels else [1.0, 0.0] if "kitten" in t
                                else [0.0, 0.0] for t in texts])
        self.slow, self.vectors = slow, answer
        meaning._store_descs([(attachments.describe(self.cat), [0.7, 0.7])], meaning._desc_gen)
        store.append_message("user", "I was thinking about the kitten", conversation_id=1)
        return files

    def test_missing_files_never_cost_the_context_search(self):
        for missing in (1, 2, 3):
            with self.subTest(missing=missing):
                self.timed(missing)
                self.judge_on(pick={"file_1": 0.9})
                newest = self.user("what did it look like?")
                with patch.object(meaning, "DESC_WARM_HOLD_S", 2):
                    got = recall_judge.decide(1, newest, "")
                self.assertEqual((got or {}).get("kind"), "pick", self.last())
                self.assertEqual(got["row"]["id"], self.cat["id"])
                self.assertTrue(wait_until(lambda: not meaning._desc_warming, 10))

    def test_a_clear_message_leaves_time_for_a_new_file(self):
        files = self.timed(1, query_s=0.3, file_s=0.4)
        self.judge_on(pick={"none": 0.9})
        # Long and clearly about the cat: no second search, so the file is prepared.
        text = "the kitten " * 12
        with patch.object(recall_judge, "DIRECT_FIT", 0.5):
            self.assertEqual(recall_judge.decide(1, self.user(text), "")["kind"], "none")
        self.assertEqual(self.last()["reason"], "")
        self.assertEqual(meaning.missing_descriptions([attachments.describe(files[0])]), [])

    def test_deleting_a_file_forgets_its_saved_vector(self):
        path = meaning._file_vectors_path()
        mine = attachments.describe(self.cat)
        file_vectors.save(path, "model-a", [(mine, [1.0, 0.0]), ("a deleted file", [1.0, 0.0])])
        with patch.object(meaning, "_started", True), patch.object(meaning, "FORGET_DELAY_S", 0):
            store.remove_attachment_files(["none/gone.png"])
            self.assertTrue(wait_until(lambda: not file_vectors.load(path, "model-a", ["a deleted file"])))
        self.assertEqual(set(file_vectors.load(path, "model-a", [mine])), {mine})

    def test_a_file_deleted_while_it_waits_is_not_saved(self):
        path, mine = meaning._file_vectors_path(), attachments.describe(self.cat)
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.slow = lambda texts: gate.wait(5)
        with patch.object(meaning, "_started", True), patch.object(meaning, "FORGET_DELAY_S", 0):
            meaning.warm_descriptions(["deleted, in progress", "deleted, queued", mine])
            self.assertTrue(wait_until(lambda: self.sidecar.calls))
            meaning.forget_deleted_files()
            self.assertTrue(wait_until(lambda: meaning._forget_again))
            gate.set()
            self.assertTrue(wait_until(lambda: not meaning._desc_warming))
            gone = ["deleted, in progress", "deleted, queued"]
            self.assertTrue(wait_until(lambda: set(file_vectors.load(path, "model-a", gone + [mine])) == {mine}))
        self.assertNotIn("deleted, queued", self.sidecar.texts())

    def test_a_saved_caption_is_prepared_at_once(self):
        for text in ("A black kitten.", "黒い子猫。", "黑色的小猫。"):
            attachments.save_caption(self.cat["id"], text)
            row = store.attachments_where("id = ?", (self.cat["id"],))[0]
            self.assertIn(text, attachments.describe(row))
            self.assertTrue(wait_until(lambda: not meaning.missing_descriptions([attachments.describe(row)])))
        meaning.reset()                                            # not started: nothing is asked
        self.sidecar.calls.clear()
        attachments.save_caption(self.cat["id"], "again")
        self.assertEqual(self.sidecar.calls, [])

    def test_startup_covers_every_file_the_check_reads(self):
        for i in range(150):                                       # one chat, more than cross_files.MAX_FILES
            self.add_file(1, 1, caption=f"photo {i}", name=f"file{i}.png")
        old = self.add_file(1, 1, caption="long ago", name="file-old.png")
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE attachments SET created_at = ? WHERE id = ?",
                     ((datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d %H:%M"), old["id"]))
        conn.commit()
        conn.close()
        meaning._warm_recent_file_descriptions()
        self.assertTrue(wait_until(lambda: not meaning._desc_warming))
        self.assertIn("photo 149", self.sidecar.calls[0][0][0])    # newest first
        self.assertFalse(any("long ago" in t for t in self.sidecar.texts()))
        self.sidecar.calls.clear()
        self.judge_on(pick={"none": 0.9})
        self.assertEqual(recall_judge.decide(1, self.user(), TEXT)["kind"], "none")
        self.assertFalse(any(t.startswith("file") for t in self.sidecar.texts()))


if __name__ == "__main__":
    unittest.main()
