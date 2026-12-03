"""Rolling-summary pacing, chunking, progress, and error-pause policy.

Keeps background rolling summaries quiet, language-fair, and cache-friendly:
- Chunks are measured in estimated tokens (not UTF-8 bytes), so Japanese,
  Chinese, Hindi, and Tamil chats do not pay ~3x more summary calls.
- Output token caps are separate from input chunk size.
- Permanent model/server errors (400/401/403/404, ModelNotFound) immediately
  stop the summary worker and pause that (server, model) until settings change.
- Transient errors (timeouts, 429, 5xx) stop the current run and back off
  exponentially.
- Completed chunk progress is held in memory per (db, conversation) validated
  against a source fingerprint of covered messages so new replies never discard
  finished chunks and never rewrite the visible summary mid-batch (protecting
  NInfer prompt-cache reuse).
"""
from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass
from typing import Iterable, Optional

import context_window as window

# ============================== TUNABLES =====================================
INPUT_CHUNK_TOKENS = 4000       # estimated tokens per merge chunk (input)
OUTPUT_CAP_TOKENS = 1200        # max tokens requested for one merged summary
REBUILD_MAX_CHUNKS = 3          # from-scratch rebuild folds at most the newest N chunks
SHRINK_ON_CAP_CHANGE = True     # shrink existing valid summary in 1 call instead of full rebuild
IDLE_DEBOUNCE_LOCAL_S = 15.0    # wait for quiet before starting summary on local/Ninfer
IDLE_DEBOUNCE_CLOUD_S = 5.0     # wait briefly on cloud before starting summary
LOCAL_MAX_CHUNKS_PER_BURST = 2  # cap consecutive chunks per worker wake on local servers
TRANSIENT_BACKOFF_BASE_S = 60.0
TRANSIENT_BACKOFF_MAX_S = 600.0
# =============================================================================

_PERMANENT_ERROR_NAMES = frozenset({
    "OpenAIModelNotFoundError",
    "OpenAIInvalidRequestError",
    "OpenAIAuthError",
    "NotFoundError",
    "BadRequestError",
    "AuthenticationError",
    "PermissionDeniedError",
})

_lock = threading.Lock()
# provider_key -> {"permanent": bool, "until": float, "failures": int, "error": str}
_pause_state: dict[tuple[str, str], dict] = {}
# (db_path, conversation_id) -> _ChunkProgress
_progress: dict[tuple[str, int], "_ChunkProgress"] = {}


@dataclass(frozen=True)
class _ChunkProgress:
    covered_mid: int
    fingerprint: str
    text: str
    text_cap: int
    budget: int


def is_permanent_error(exc: BaseException) -> bool:
    """True for config/model/auth errors that retrying cannot fix until settings change."""
    name = type(exc).__name__
    if name in _PERMANENT_ERROR_NAMES:
        return True
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and status in (400, 401, 403, 404, 422):
        return True
    return False


def current_provider_key() -> tuple[str, str]:
    """Current configured (server_url, model) for error-pause keying."""
    try:
        import llm
        import memory as store
        server = str(store.load_llm_server() or llm._server_url() or "").strip()
        model = str(store.load_llm_model() or "").strip()
        return (server, model)
    except Exception:
        return ("", "")


def is_local_provider() -> bool:
    """True when the active LLM server is local/LAN/built-in."""
    try:
        import llm
        import memory as store
        if store.load_llm_provider() == "builtin":
            return True
        server = str(store.load_llm_server() or llm._server_url() or "").strip()
        return bool(server and llm._is_local_host(server))
    except Exception:
        return False


def is_paused(provider_key: Optional[tuple[str, str]] = None,
              now: Optional[float] = None) -> bool:
    """True if summary calls for this (server, model) are paused after an error."""
    key = current_provider_key() if provider_key is None else provider_key
    t = time.monotonic() if now is None else now
    with _lock:
        entry = _pause_state.get(key)
        if not entry:
            return False
        if entry.get("permanent"):
            return True
        if t < float(entry.get("until", 0.0)):
            return True
        return False


def record_error(exc: BaseException,
                 provider_key: Optional[tuple[str, str]] = None,
                 now: Optional[float] = None) -> tuple[bool, float]:
    """Record a merger error and return ``(permanent, cooldown_seconds)``."""
    key = current_provider_key() if provider_key is None else provider_key
    t = time.monotonic() if now is None else now
    perm = is_permanent_error(exc)
    with _lock:
        prev = _pause_state.get(key) or {}
        failures = int(prev.get("failures", 0)) + 1
        if perm:
            _pause_state[key] = {
                "permanent": True,
                "until": float("inf"),
                "failures": failures,
                "error": type(exc).__name__,
            }
            return True, float("inf")
        cooldown = min(
            float(TRANSIENT_BACKOFF_MAX_S),
            float(TRANSIENT_BACKOFF_BASE_S) * (2 ** max(0, failures - 1)),
        )
        _pause_state[key] = {
            "permanent": False,
            "until": t + cooldown,
            "failures": failures,
            "error": type(exc).__name__,
        }
        return False, cooldown


def record_success(provider_key: Optional[tuple[str, str]] = None) -> None:
    key = current_provider_key() if provider_key is None else provider_key
    with _lock:
        _pause_state.pop(key, None)


def clear_pause() -> None:
    """Clear all error pauses (called when provider/model/server settings change)."""
    with _lock:
        _pause_state.clear()


def debounce_seconds(is_local: Optional[bool] = None) -> float:
    local = is_local_provider() if is_local is None else bool(is_local)
    return max(0.0, float(IDLE_DEBOUNCE_LOCAL_S if local else IDLE_DEBOUNCE_CLOUD_S))


def max_chunks_per_burst(is_local: Optional[bool] = None) -> Optional[int]:
    local = is_local_provider() if is_local is None else bool(is_local)
    if local and LOCAL_MAX_CHUNKS_PER_BURST > 0:
        return int(LOCAL_MAX_CHUNKS_PER_BURST)
    return None


def covered_fingerprint(pairs: Iterable[tuple[int, str]]) -> str:
    """Stable hash of ``(message_id, text)`` pairs up to a summary cutoff."""
    h = hashlib.sha256()
    for mid, text in pairs:
        h.update(f"{int(mid)}:".encode("ascii"))
        h.update((text or "").encode("utf-8", errors="replace"))
        h.update(b"\x00")
    return h.hexdigest()


def save_progress(key: tuple[str, int], covered_mid: int, fingerprint: str,
                  text: str, text_cap: int, budget: int) -> None:
    if covered_mid <= 0 or not text:
        return
    with _lock:
        _progress[key] = _ChunkProgress(
            covered_mid=int(covered_mid),
            fingerprint=str(fingerprint),
            text=text,
            text_cap=int(text_cap),
            budget=int(budget),
        )


def load_progress(key: tuple[str, int]) -> Optional[_ChunkProgress]:
    with _lock:
        return _progress.get(key)


def clear_progress(key: Optional[tuple[str, int]] = None) -> None:
    with _lock:
        if key is None:
            _progress.clear()
        else:
            _progress.pop(key, None)


def chunk_exchanges(items: Iterable[tuple[int, str]],
                    max_tokens: Optional[int] = None) -> list[tuple[int, str]]:
    """Pack ``(last_mid, exchange_text)`` chronologically into token-bounded chunks.

    Returns a list of ``(chunk_last_mid, chunk_text)`` measured in estimated
    tokens (``context_window._estimate_text``), fair across Latin and non-Latin
    scripts. Splits even a single huge exchange safely.
    """
    limit = max(64, int(INPUT_CHUNK_TOKENS if max_tokens is None else max_tokens))
    chunks: list[tuple[int, str]] = []
    buf: list[str] = []
    size = 0
    last_mid = 0

    def flush():
        nonlocal buf, size
        joined = "".join(buf).strip()
        if joined:
            chunks.append((last_mid, joined))
        buf, size = [], 0

    for mid, exchange in items:
        if not exchange:
            continue
        piece = exchange + "\n"
        cost = window._estimate_text(piece)
        if cost <= limit:
            if buf and size + cost > limit:
                flush()
            buf.append(piece)
            size += cost
            last_mid = int(mid)
            continue
        # Single exchange larger than limit: split by character chunks.
        if buf:
            flush()
        last_mid = int(mid)
        for ch in piece:
            ch_cost = window._estimate_text(ch)
            if buf and size + ch_cost > limit:
                flush()
            buf.append(ch)
            size += ch_cost
    if buf:
        flush()
    return chunks
