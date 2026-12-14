"""Rolling-summary pacing, token sizing, and provider error pauses."""
from __future__ import annotations

import hashlib
import threading
import time
from typing import Iterable, Optional

import context_window as window

# ============================== TUNABLES =====================================
INPUT_CHUNK_TOKENS = 4000       # maximum tokens of dialogue in one merge
OUTPUT_CAP_TOKENS = 1200        # max tokens requested for one merged summary
CHUNK_BUDGET_SHARE = 0.5        # leave the rest of steady verbatim room for instructions and the seed
MIN_CHUNK_TOKENS = 64          # keep pieces usable on very small prompt budgets
MIN_SUMMARY_TEXT_TOKENS = 64   # save usable text even when this turn has no room to show it
CAP_CHANGE_TOLERANCE_TOKENS = 32  # keep the current job through small tokenizer differences
PUBLISH_EVERY_PIECES = 3        # publish during a rebuild at the next complete exchange boundary
IDLE_DEBOUNCE_LOCAL_S = 15.0    # wait for quiet before starting summary on local/Ninfer
IDLE_DEBOUNCE_CLOUD_S = 45.0    # wait for a chat pause on cloud so summaries don't bust prompt cache
LOCAL_MAX_CHUNKS_PER_BURST = 2  # cap consecutive chunks per worker wake on local servers
CLOUD_MAX_CHUNKS_PER_BURST = 2  # cap consecutive chunks per worker wake on cloud providers
CLOUD_MAX_WAIT_S = 300.0        # anti-starvation cap: run cloud summary once reply finishes after 5 min
CLOUD_BUSY_COOLDOWN_S = 60.0    # pause cloud background work briefly after a recent 429/503
IDLE_POLL_S = 0.25             # how often the worker checks foreground and voice activity
TRANSIENT_BACKOFF_BASE_S = 60.0
TRANSIENT_BACKOFF_MAX_S = 600.0
# Google Vertex signs in with a one-hour pass that the app renews itself, so a
# "not signed in" (401) there usually means "the pass was just renewed" (PC
# woke from sleep, startup): back off and retry like a busy server this many
# times in a row before pausing until settings change (a truly broken key).
VERTEX_401_TRIES_BEFORE_PAUSE = 3
# =============================================================================

_PERMANENT_ERROR_NAMES = frozenset({
    "OpenAIModelNotFoundError",
    "OpenAIInvalidRequestError",
    "OpenAIAuthenticationError",
    "NotFoundError",
    "BadRequestError",
    "AuthenticationError",
    "PermissionDeniedError",
})

_lock = threading.Lock()
# provider_key -> {"permanent": bool, "until": float, "failures": int, "error": str}
_pause_state: dict[tuple[str, str], dict] = {}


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
    """Use the effective summary provider/model (Helper when configured, else main)
    without probing any server ports."""
    import helper_llm

    return helper_llm.effective_provider_key()


def is_local_provider(provider_key=None) -> bool:
    """True when the effective background/summary LLM server is local/LAN/built-in."""
    import llm

    server, _ = current_provider_key() if provider_key is None else provider_key
    if server.startswith("builtin:"):
        return True
    checker = getattr(llm, "_is_local_host", None)
    if callable(checker):
        return bool(checker(server))
    return server.startswith(("http://localhost", "http://127.0.0.1"))


def is_main_local_provider() -> bool:
    """True when the MAIN reply brain (ignoring any Helper model) is local/built-in."""
    import builtin_llm
    import chatgpt_llm
    import llm

    if chatgpt_llm.active():
        return False
    if builtin_llm.active():
        return True
    fn = getattr(llm, "_configured_server_url", None)
    server = fn() if callable(fn) else "http://localhost:8080/v1"
    checker = getattr(llm, "_is_local_host", None)
    if callable(checker):
        return bool(checker(server))
    return server.startswith(("http://localhost", "http://127.0.0.1"))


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
        if perm and is_pass_renewal_error(exc, key) and failures < VERTEX_401_TRIES_BEFORE_PAUSE:
            perm = False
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


def is_pass_renewal_error(exc: BaseException, provider_key=None) -> bool:
    """A 401 from Google Vertex (its pass may just have been renewed): worth
    a retry after a short wait, unlike a 401 from a plain API key."""
    server = (provider_key or ("", ""))[0] or ""
    status = getattr(exc, "status_code", None)
    return status == 401 and "aiplatform.googleapis.com" in server.lower()


def record_success(provider_key: Optional[tuple[str, str]] = None) -> None:
    key = current_provider_key() if provider_key is None else provider_key
    with _lock:
        _pause_state.pop(key, None)


def retry_delay(provider_key):
    with _lock:
        entry = _pause_state.get(provider_key)
        if entry is None:
            return 0.0
        return None if entry["permanent"] else max(0.0, entry["until"] - time.monotonic())


def clear_pause() -> None:
    """Clear all error pauses (called when provider/model/server settings change)."""
    with _lock:
        _pause_state.clear()


def debounce_seconds(is_local: Optional[bool] = None) -> float:
    local = is_local_provider() if is_local is None else bool(is_local)
    return max(0.0, float(IDLE_DEBOUNCE_LOCAL_S if local else IDLE_DEBOUNCE_CLOUD_S))


def max_chunks_per_burst(is_local: Optional[bool] = None) -> Optional[int]:
    local = is_local_provider() if is_local is None else bool(is_local)
    limit = LOCAL_MAX_CHUNKS_PER_BURST if local else CLOUD_MAX_CHUNKS_PER_BURST
    return int(limit) if limit > 0 else None


def covered_fingerprint(pairs: Iterable[tuple[int, str]]) -> str:
    """Stable hash of ``(message_id, text)`` pairs up to a summary cutoff."""
    h = hashlib.sha256()
    for mid, text in pairs:
        h.update(f"{int(mid)}:".encode("ascii"))
        h.update((text or "").encode("utf-8", errors="replace"))
        h.update(b"\x00")
    return h.hexdigest()


def chunk_exchanges(items: Iterable[tuple[int, str]], max_tokens: Optional[int] = None):
    return [(mid, text) for mid, _, text in iter_pieces(items, max_tokens)]


def iter_pieces(items: Iterable[tuple[int, str]], max_tokens: Optional[int] = None, *,
                encoding=None, piece_budget=None):
    """Yield (exchange ID, offset within it, text). Rebudget after every saved seed."""
    max_piece = max(1, INPUT_CHUNK_TOKENS if max_tokens is None else max_tokens)

    def capacity():
        resolved = piece_budget() if piece_budget else None
        if resolved is None:
            return max_piece, window.fresh_encoding(encoding)
        room, counter = resolved
        if room <= 0:
            raise window.PromptTooLarge()
        return min(max_piece, room), counter

    buf = ""
    last_mid = 0
    limit = None
    for mid, exchange in items:
        if limit is None:
            limit, counter = capacity()
        if window.count_text(buf + exchange + "\n", counter) > limit:
            if buf:
                yield last_mid, 0, buf.rstrip()
                limit, counter = capacity()
                buf = ""
            offset = 0
            while window.count_text(exchange[offset:], counter) > limit:
                end = offset + _fitting_prefix(exchange[offset:], limit, counter)
                yield mid, end, exchange[offset:end]
                limit, counter = capacity()
                offset = end
            exchange = exchange[offset:]
        buf += exchange + "\n"
        last_mid = mid
    if buf:
        yield last_mid, 0, buf.rstrip()


def _fitting_prefix(text, limit, encoding):
    """Find a fitting character boundary for an oversized exchange."""
    low, high = 1, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if window.count_text(text[:mid], encoding) <= limit:
            low = mid
        else:
            high = mid - 1
    return low
