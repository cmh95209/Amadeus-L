"""Browser-side voice playback diagnostics: one "[Voice]" log line per small
client event (context state on arrival, wake result, real sound start on the
device, early stop reason, "Tap to hear her" fallback, Replay tap outcomes).

Measure-only: never carries her spoken text or raw User-Agent strings, validates
and clamps every field against strict whitelists, rate-limits bursts, and never
raises on bad input. Same print/log style as backend/timing.py's "[Timing]"
lines so both sit together in logs/backend.log.
"""
from collections import deque
import json
import math
import threading
import time

# ---- TUNABLES ---------------------------------------------------------------
ENABLED = True
# Hard cap on raw request body size (bytes) before JSON decoding.
MAX_BODY_BYTES = 2048
# Sliding-window rate limit across client diagnostic posts.
RATE_WINDOW_S = 10.0
RATE_MAX_EVENTS = 60
# Numeric field clamps.
MAX_REPLY_ID = 10**9
MAX_DELAY_MS = 600_000
MAX_DURATION_S = 3600.0
# -----------------------------------------------------------------------------

ALLOWED_EVENTS = frozenset({
    "line_arrived",
    "wake_failed",
    "sound_started",
    "line_finished",
    "stopped_early",
    "tap_to_hear_shown",
    "tap_to_hear_tapped",
    "replay_tapped",
    "context_state",
})

ALLOWED_DEVICES = frozenset({"phone", "tablet", "pc", "unknown"})

ALLOWED_SOURCES = frozenset({
    "reply",
    "greeting",
    "touch",
    "attach",
    "replay",
    "aside",
    "poke",
    "regenerate",
    "tap_to_hear",
    "other",
})

ALLOWED_STATES = frozenset({
    "running",
    "suspended",
    "interrupted",
    "closed",
    "none",
    "unknown",
})

ALLOWED_REASONS = frozenset({
    "replay",
    "new_message",
    "touch",
    "chat_switch",
    "page_hidden",
    "error",
    "destroyed",
    "superseded",
    "visibility",
    "gesture",
    "stall",
    "other",
})

ALLOWED_OUTCOMES = frozenset({
    "ok",
    "played",
    "playing_saved",
    "voicing",
    "silent",
    "audio_blocked",
    "still_blocked",
    "no_id",
    "no_player",
    "stale",
    "superseded",
    "failed",
    "error",
})


class RateLimiter:
    """Thread-safe sliding-window limiter for incoming diagnostic events."""

    def __init__(self, max_events: int = RATE_MAX_EVENTS, window_s: float = RATE_WINDOW_S,
                 clock=time.monotonic):
        self.max_events = max_events
        self.window_s = window_s
        self.clock = clock
        self._hits: deque = deque()
        self._lock = threading.Lock()

    def allow(self) -> bool:
        now = self.clock()
        cutoff = now - self.window_s
        with self._lock:
            while self._hits and self._hits[0] <= cutoff:
                self._hits.popleft()
            if len(self._hits) >= self.max_events:
                return False
            self._hits.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_limiter = RateLimiter()


def reset_rate_limit() -> None:
    """Clear rate-limit history (for tests)."""
    _limiter.reset()


def _enum(value, allowed: frozenset) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    return cleaned if cleaned in allowed else None


def _bool(value) -> bool | None:
    return value if isinstance(value, bool) else None


def _int_id(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if 1 <= value <= MAX_REPLY_ID:
        return value
    return None


def _clamped_ms(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value):
        return None
    return max(0, min(MAX_DELAY_MS, int(round(value))))


def _clamped_seconds(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value):
        return None
    return round(max(0.0, min(MAX_DURATION_S, float(value))), 2)


def validate_event(raw) -> dict | None:
    """Return a sanitized dict for a whitelisted event, or None if invalid.

    Unknown keys (including any free-form text or UA strings) are discarded so
    message text can never reach the log even if a broken client sends it.
    """
    if not isinstance(raw, dict):
        return None
    event = _enum(raw.get("event"), ALLOWED_EVENTS)
    if event is None:
        return None

    clean: dict = {"event": event}

    reply_id = _int_id(raw.get("reply_id"))
    if reply_id is not None:
        clean["reply_id"] = reply_id

    for key, allowed in (
        ("device", ALLOWED_DEVICES),
        ("source", ALLOWED_SOURCES),
        ("state", ALLOWED_STATES),
        ("state_before", ALLOWED_STATES),
        ("state_after", ALLOWED_STATES),
        ("reason", ALLOWED_REASONS),
        ("outcome", ALLOWED_OUTCOMES),
    ):
        val = _enum(raw.get(key), allowed)
        if val is not None:
            clean[key] = val

    for key in ("woke", "started", "hidden"):
        val = _bool(raw.get(key))
        if val is not None:
            clean[key] = val

    for key in ("delay_ms", "wake_ms"):
        val = _clamped_ms(raw.get(key))
        if val is not None:
            clean[key] = val

    for key in ("played_s", "audio_s"):
        val = _clamped_seconds(raw.get(key))
        if val is not None:
            clean[key] = val

    return clean


def format_line(event: dict) -> str:
    """Format one validated event as a single "[Voice]" backend log line."""
    reply_id = event.get("reply_id")
    who = f"reply {reply_id}" if reply_id else "reply ?"
    parts = [event["event"]]

    if "device" in event:
        parts.append(f"device={event['device']}")
    if "source" in event:
        parts.append(f"source={event['source']}")

    if "state_before" in event or "state_after" in event:
        before = event.get("state_before", "?")
        after = event.get("state_after", "?")
        parts.append(f"state={before}->{after}")
    elif "state" in event:
        parts.append(f"state={event['state']}")

    if "woke" in event:
        parts.append(f"woke={'yes' if event['woke'] else 'no'}")
    if "wake_ms" in event:
        parts.append(f"wake_ms={event['wake_ms']}")
    if "delay_ms" in event:
        parts.append(f"delay_ms={event['delay_ms']}")
    if "reason" in event:
        parts.append(f"reason={event['reason']}")
    if "outcome" in event:
        parts.append(f"outcome={event['outcome']}")
    if "started" in event:
        parts.append(f"started={'yes' if event['started'] else 'no'}")
    if "played_s" in event:
        parts.append(f"played_s={event['played_s']:.2f}")
    if "audio_s" in event:
        parts.append(f"audio_s={event['audio_s']:.2f}")
    if "hidden" in event:
        parts.append(f"hidden={'yes' if event['hidden'] else 'no'}")

    return f"[Voice] {who}: {' '.join(parts)}"


def parse_body(raw_bytes: bytes) -> tuple[dict | None, int]:
    """Decode and size-check a raw HTTP request body -> (dict|None, status_code)."""
    if raw_bytes is None:
        return None, 400
    if len(raw_bytes) > MAX_BODY_BYTES:
        return None, 413
    if not raw_bytes.strip():
        return None, 400
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, 400
    if not isinstance(parsed, dict):
        return None, 400
    return parsed, 200


def record(raw, *, limiter: RateLimiter | None = None) -> tuple[bool, int]:
    """Validate, rate-limit and log one diagnostic event -> (logged, http_status).

    Never raises: a logging hiccup must never break the page or backend.
    """
    try:
        if not ENABLED:
            return False, 204
        clean = validate_event(raw)
        if clean is None:
            return False, 400
        gate = limiter if limiter is not None else _limiter
        if not gate.allow():
            return False, 429
        print(format_line(clean), flush=True)
        return True, 204
    except Exception:
        return False, 204
