"""Cloud stalled-request hedge resend policy (adaptive patience + budget).

Background jobs (rolling summaries, trust/feelings checks, captions, sidecar
extraction, etc.) NEVER trigger duplicate in-flight cloud requests. Only
interactive user-visible jobs (reply, greeting, touch/attach reaction,
translation) may resend after the patience threshold, capped by a rolling
resend budget so a slow cloud provider is never flooded with duplicates.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Optional

# ============================== TUNABLES =====================================
# Interactive user-visible jobs allowed to use stalled-request hedge resend.
RESEND_JOBS = frozenset({
    "reply",
    "greeting",
    "touch_reaction",
    "attach_reaction",
    "translation",
})
# Background / internal jobs that must NEVER fire duplicate in-flight sends.
NON_RESEND_JOBS = frozenset({
    "summary",
    "trust_feelings",
    "caption",
    "doc_summary",
    "video_watch_memory",
    "voice_backfill",
    "name_reading",
    "concerns_seed",
    "web_triage",
    "web_reader",
    "settings_test",
    "sidecar_extract",
    "sidecar_profile_refresh",
})
SMALL_PROMPT_CHARS = 8000
SMALL_PATIENCE_S = 20.0
LARGE_PATIENCE_S = 45.0
EFFORT_MULTIPLIERS = {"medium": 2.0, "high": 3.0}
ADAPTIVE_WINDOW = 20          # recent successful latencies remembered per key
ADAPTIVE_MIN_SAMPLES = 4      # wait for at least this many samples before adapting
ADAPTIVE_P90_MULT = 1.5       # wait at least 1.5x recent p90 before resending
MAX_PATIENCE_S = 180.0
RESEND_BUDGET_COUNT = 3       # at most N cloud resends per rolling window
RESEND_BUDGET_WINDOW_S = 600.0
# =============================================================================

_lock = threading.Lock()
_latencies: dict[tuple[str, str, str], deque[float]] = {}
_resend_times: dict[str, deque[float]] = {}


def base_patience(prompt_chars: int, effort: Optional[str]) -> float:
    """Base wait time in seconds before considering a stalled cloud resend."""
    base = SMALL_PATIENCE_S if int(prompt_chars) < SMALL_PROMPT_CHARS else LARGE_PATIENCE_S
    mult = EFFORT_MULTIPLIERS.get(str(effort or "").lower(), 1.0)
    return base * mult


def job_allows_resend(job: Optional[str], *, has_env_override: bool = False) -> bool:
    """True when this job may fire a stalled-request backup copy."""
    clean = str(job or "other").strip().lower()
    if clean in NON_RESEND_JOBS:
        return False
    if clean in RESEND_JOBS:
        return True
    # Direct unit-test/support calls with an explicit AMADEUS_CLOUD_PATIENCE
    # override and no job tag ("other") still respect the explicit override.
    return bool(has_env_override and clean == "other")


def adaptive_floor(provider: str, model: str, job: str, tier: str = "standard") -> float:
    """Return ``ADAPTIVE_P90_MULT * p90`` of recent successes, or 0.0."""
    key = (str(provider or ""), str(model or ""), str(job or ""), str(tier or "standard").lower())
    with _lock:
        samples = list(_latencies.get(key, ()))
    if len(samples) < ADAPTIVE_MIN_SAMPLES:
        return 0.0
    samples.sort()
    idx = min(len(samples) - 1, max(0, math.ceil(0.9 * len(samples)) - 1))
    return min(float(MAX_PATIENCE_S), float(samples[idx]) * float(ADAPTIVE_P90_MULT))


def patience_for(
    *,
    job: Optional[str],
    prompt_chars: int,
    effort: Optional[str],
    provider: str = "",
    model: str = "",
    tier: str = "standard",
    env_override: Optional[str] = None,
) -> float:
    """Final patience in seconds (0.0 disables hedge resend)."""
    tier_clean = str(tier or "standard").strip().lower()
    if tier_clean == "flex":
        # Flex requests queue on sheddable capacity; never fire duplicate copies.
        return 0.0
    has_override = env_override is not None
    if not job_allows_resend(job, has_env_override=has_override):
        return 0.0
    if has_override:
        try:
            seconds = float(env_override)
        except (TypeError, ValueError):
            seconds = 0.0
        return seconds if seconds > 0 else 0.0
    table = base_patience(prompt_chars, effort)
    adapt = adaptive_floor(provider, model, str(job or "other").strip().lower(), tier=tier_clean)
    return min(float(MAX_PATIENCE_S), max(table, adapt))


def record_success(provider: str, model: str, job: str, elapsed_s: float, tier: str = "standard") -> None:
    """Record a successful cloud call duration for adaptive patience."""
    try:
        secs = float(elapsed_s)
    except (TypeError, ValueError):
        return
    if secs <= 0 or not math.isfinite(secs):
        return
    key = (str(provider or ""), str(model or ""), str(job or "other").strip().lower(),
           str(tier or "standard").strip().lower())
    with _lock:
        dq = _latencies.get(key)
        if dq is None:
            dq = deque(maxlen=max(1, int(ADAPTIVE_WINDOW)))
            _latencies[key] = dq
        dq.append(secs)


def has_resend_budget(provider: str, now: Optional[float] = None) -> bool:
    if RESEND_BUDGET_COUNT <= 0:
        return False
    t = time.monotonic() if now is None else float(now)
    cutoff = t - float(RESEND_BUDGET_WINDOW_S)
    prov = str(provider or "cloud").lower()
    with _lock:
        dq = _resend_times.get(prov)
        if not dq:
            return True
        while dq and dq[0] < cutoff:
            dq.popleft()
        return len(dq) < int(RESEND_BUDGET_COUNT)


def consume_resend_budget(provider: str, now: Optional[float] = None) -> bool:
    """Atomically claim one resend slot for ``provider``; False if budget exhausted."""
    if RESEND_BUDGET_COUNT <= 0:
        return False
    t = time.monotonic() if now is None else float(now)
    cutoff = t - float(RESEND_BUDGET_WINDOW_S)
    prov = str(provider or "cloud").lower()
    with _lock:
        dq = _resend_times.get(prov)
        if dq is None:
            dq = deque()
            _resend_times[prov] = dq
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= int(RESEND_BUDGET_COUNT):
            return False
        dq.append(t)
        return True


def reset_state() -> None:
    """Clear adaptive history and resend budget (tests / settings change)."""
    with _lock:
        _latencies.clear()
        _resend_times.clear()
