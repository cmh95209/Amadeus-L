"""Saved vectors of the user's file descriptions (meaning.py keeps them in memory).

Preparing ("embedding") a description takes a fraction of a second on the
processor, so 1000 files take minutes. They are therefore kept beside
memory.db: only the first start after an update, or a new embedder, does that
work again. Each row is a hash of the description, the embedder's fingerprint
and the vector - never the description itself. The file is a cache: deleting it
only costs that work again, and every failure here is silent for the same
reason.
"""
import hashlib
import math
import os
import sqlite3
from array import array
from contextlib import closing

# ---- TUNABLES ----------------------------------------------------------------
FILE_NAME = "file_vectors.sqlite3"
FORMAT = 1                  # bump when the stored form or the described text changes
LOCK_WAIT_S = 0.3           # never hold up a reply for longer than this
READ_BATCH = 400            # keys per query (SQLite allows 999 values)
# ------------------------------------------------------------------------------


def _key(text: str) -> str:
    return hashlib.sha256(f"{FORMAT}:{text}".encode("utf-8")).hexdigest()


def _open(path):
    conn = sqlite3.connect(path, timeout=LOCK_WAIT_S)
    try:
        conn.execute("PRAGMA synchronous = OFF")      # a cache: no forced disk write per file
        conn.execute("PRAGMA secure_delete = ON")     # a forgotten row leaves no bytes behind
        conn.execute("CREATE TABLE IF NOT EXISTS vectors "
                     "(key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, vector BLOB NOT NULL)")
    except Exception:
        conn.close()
        raise
    return conn


def _unusable(path, exc) -> None:
    """A damaged file is removed so that the next save starts a new one."""
    if isinstance(exc, sqlite3.DatabaseError) and not isinstance(exc, sqlite3.OperationalError):
        try:
            os.remove(path)
        except OSError:
            pass


def load(path, fingerprint, texts) -> dict:
    """{text: vector} for the texts saved with this embedder."""
    if not fingerprint or not texts or not os.path.exists(path):
        return {}
    by_key = {_key(t): t for t in texts}
    keys, out = list(by_key), {}
    try:
        with closing(_open(path)) as conn:
            for i in range(0, len(keys), READ_BATCH):
                part = keys[i:i + READ_BATCH]
                rows = conn.execute(
                    f"SELECT key, vector FROM vectors WHERE fingerprint = ? AND key IN ({','.join('?' * len(part))})",
                    (fingerprint, *part))
                for key, blob in rows:
                    if not blob or len(blob) % 4:
                        continue
                    vector = array("f")
                    vector.frombytes(blob)
                    if all(map(math.isfinite, vector)):
                        out[by_key[key]] = vector
    except Exception as exc:
        _unusable(path, exc)
    return out


def save(path, fingerprint, pairs) -> bool:
    if not fingerprint:
        return False
    try:
        rows = [(_key(t), fingerprint, array("f", v).tobytes()) for t, v in pairs]
        with closing(_open(path)) as conn, conn:
            conn.executemany("INSERT OR REPLACE INTO vectors VALUES (?, ?, ?)", rows)
        return True
    except Exception as exc:
        _unusable(path, exc)
        return False


def keep_only(path, texts) -> None:
    """Forget every description not in `texts` (deleted, renamed or old files)."""
    if not os.path.exists(path):
        return
    try:
        keep = {_key(t) for t in texts}
        with closing(_open(path)) as conn, conn:
            gone = [(k,) for (k,) in conn.execute("SELECT key FROM vectors").fetchall() if k not in keep]
            conn.executemany("DELETE FROM vectors WHERE key = ?", gone)
    except Exception as exc:
        _unusable(path, exc)
