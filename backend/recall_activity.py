"""Bounded session diagnostics. Never retain prompts, paths or file names."""
from collections import deque
from threading import Lock
import time

HISTORY = 16
_lock = Lock()
_recent = deque(maxlen=HISTORY)
_checks = _passed = 0


def record(turn, outcome, elapsed, *, reason="", candidate=None, fit=None, prep=0, unready=0):
    global _checks, _passed
    item = {"turn": int(turn or 0), "outcome": outcome, "reason": reason,
            "ms": round(elapsed * 1000), "prep": round(prep * 1000), "at": time.time()}
    if candidate is not None:
        item["candidate"] = int(candidate)
    if fit is not None:
        item["fit"] = round(fit, 3)
    if unready:
        item["unready"] = int(unready)
    with _lock:
        _checks += 1
        _passed += int(not reason)
        _recent.appendleft(item)
    print("[Amadeus] Decision:", item, flush=True)


def fallback(turn, row, fit, mode):
    with _lock:
        for item in _recent:
            if item["turn"] == turn and item["reason"]:
                item.update(candidate=row["id"], fit=round(fit, 3), fallback=mode)
                break
    print(f"[Amadeus] Embedder: turn={turn} candidate={row['id']} fit={fit:.3f} mode={mode}")


def health(since):
    """Only a coarse result leaves the backend, never per-turn metadata."""
    with _lock:
        if not _recent or _recent[0]["at"] < since:
            return "idle"
        return "fallback" if _recent[0]["reason"] else "ok"


def snapshot():
    with _lock:
        return {"checks": _checks, "passed": _passed, "recent": [dict(r) for r in _recent]}
